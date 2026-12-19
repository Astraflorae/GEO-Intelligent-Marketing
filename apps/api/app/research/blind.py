"""Independent review and adjudication of the frozen local dining development run."""

from collections import Counter
import json
from pathlib import Path
import re
import secrets
import unicodedata

from .evaluation import canonical_hash
from .evaluation_io import read_json, read_jsonl
from .attribution import _agreement


FIXTURES = Path(__file__).resolve().parents[4] / "research/fixtures"
RUN = "9a8df4673a854dfb2aad61eae026caac4ef71a11f5857e6e1eb17f93605f0166"
CORPUS = "5725233204aef0096e5530d7575d6bf2d87a88d28c967a4a42835c315942b7b5"
METHODS = ("direct", "vector", "hybrid", "adaptive")
VERSION = "dining-review-v1"
FIELDS = {
    "response": ["具体作答", "明确拒答", "未实答"],
    "coverage": ["完整", "遗漏", "难判", "不适用"],
    "condition": ["保留条件", "遗漏或错用", "不涉及", "难判"],
    "conflict": ["无相关冲突", "如实并列", "漏报或擅断", "虚报冲突", "难判"],
}
SUPPORT = ["充分支持", "部分支持", "无依据", "矛盾", "难判"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _keys(item, keys):
    return type(item) is dict and item.keys() == set(keys)


def _text(v, limit):
    return (type(v) is str and len(v) <= limit and not re.search(
        r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", v))


def source():
    """Project the exact saved answer and its numbered quotations, never post-hoc labels."""
    corpus = read_json(FIXTURES / "retrieval/dining.json")
    records = read_jsonl(FIXTURES / "local_llm_dev/result.jsonl")
    require(canonical_hash(corpus) == CORPUS and canonical_hash(records) == RUN, "原始资料或生成记录版本不符")
    texts = {r["id"]: r["text"] for r in corpus["evidence"]}
    questions = {q["id"]: q for q in corpus["queries"]}
    items = []
    for record in records[1:]:
        q = questions[record["qid"]]
        evidence = [texts[e] for e in record["ids"]]
        choice = record["response"]["choices"][0]
        reply = json.loads(choice["message"]["content"])
        refs = reply["sources"]
        require(choice["finish_reason"] == "stop" and len(set(refs)) == len(refs)
                and all(type(k) is int and 1 <= k <= len(evidence) for k in refs), "回答异常或引用编号不符")
        items.append({
            "qid": q["id"], "method": record["method"],
            "public": {"question": q["text"], "scope": corpus["merchants"].get(q.get("scope"), ""),
                       "answer": reply["answer"], "references": {str(k): evidence[k - 1] for k in refs}},
        })
    require(len(items) == 96 and {(i["qid"], i["method"]) for i in items}
            == {(qid, m) for qid in questions for m in METHODS}, "题目或方法覆盖不完整")
    return {"items": items, "texts": list(texts.values())}


def _order(data, indices):
    """At most one assignment per question per pass. Separate repeats across passes."""
    random = secrets.SystemRandom()
    groups = {}
    for index in indices:
        groups.setdefault(data["items"][index]["qid"], []).append(index)
    for group in groups.values():
        random.shuffle(group)
    order = []
    # Place larger remaining groups first. Adjudication may contain only one question.
    while groups:
        options = list(groups)
        random.shuffle(options)
        recent = [data["items"][idx]["qid"] for idx in order[-8:]]
        available = [q for q in options if not recent or q != recent[-1]]
        key = max(available or options, key=lambda q: (len(groups[q]), q not in recent))
        order.append(groups[key].pop())
        if not groups[key]:
            del groups[key]
    return order


def allocation(data, indices, *, adjudicate=False):
    order = _order(data, indices)
    return {"adjudicate": adjudicate, "entries": [
        {"code": secrets.token_hex(10), "index": i, "swap": bool(secrets.randbits(1)) if adjudicate else False}
        for i in order
    ]}


def assignments(data):
    indices = range(len(data["items"]))
    return [allocation(data, indices), allocation(data, indices)]


def check_allocations(data, plans):
    size = len(data["items"])
    require(type(plans) is list and len(plans) == 2, "需要两份任务")
    codes = set()
    for plan in plans:
        require(plan["adjudicate"] is False and len(plan["entries"]) == size, "任务数不符")
        indices = [e["index"] for e in plan["entries"]]
        require(all(type(i) is int for i in indices) and sorted(indices) == list(range(size)), "匿名任务有重复或遗漏")
        questions = [data["items"][i]["qid"] for i in indices]
        require(all(a != b for a, b in zip(questions, questions[1:])), "同一问题的回答不能相邻")
        codes.update(e["code"] for e in plan["entries"])
    require(len(codes) == 2 * size and all(re.fullmatch("[0-9a-f]{20}", c) for c in codes), "匿名编号异常")


def project(data, plan, pair=None):
    """Only this projection goes into an individual reviewer's file."""
    tasks = []
    for entry in plan["entries"]:
        index = entry["index"]
        task = {"code": entry["code"], **data["items"][index]["public"]}
        if pair is not None:
            # Remove free text (potential identity hints), names, original codes and submission order.
            labels = [{k: v for k, v in side[index].items() if k != "note"} for side in pair]
            task["opinions"] = labels[::-1] if entry["swap"] else labels
        tasks.append(task)
    value = {"version": VERSION, "adjudicate": plan["adjudicate"], "texts": data["texts"], "tasks": tasks,
             "fields": FIELDS, "support": SUPPORT}
    return {**value, "ticket": canonical_hash(value)}


def reviewer_key(name):
    require(_text(name, 32) and re.fullmatch(r"[\w.-]{1,32}", name), "请填写有效复核人代号")
    return unicodedata.normalize("NFKC", name).casefold()


def validate_label(task, label, adjudicate=False):
    require(_keys(label, [*FIELDS, "note", "claims"]), "判定字段不完整或有额外字段")
    for name, choices in FIELDS.items():
        require(label[name] in choices, "请完成全部判定项")
    require(_text(label["note"], 400) and (not adjudicate or label["note"].strip()), "备注无效或缺少仲裁理由")
    claims = label["claims"]
    require(type(claims) is list and len(claims) <= 16, "主张数量异常")
    if label["response"] != "具体作答":
        require(not claims and label["coverage"] == "不适用" and label["condition"] == "不涉及",
                "拒答与未实答须无具体主张，完整性不适用且条件不涉及")
    else:
        require(claims and label["coverage"] != "不适用", "具体作答需核对原文主张与完整性")
    seen = set()
    for claim in claims:
        require(_keys(claim, ["quote", "fact", "refs"]), "主张或引文字段异常")
        quote = claim["quote"]
        require(_text(quote, 400) and quote.strip() == quote and any(c.isalnum() for c in quote)
                and quote in task["answer"] and task["answer"].find(quote) == task["answer"].rfind(quote)
                and quote not in seen, "请逐条选取能唯一定位的回答原文片段")
        seen.add(quote)
        require(claim["fact"] in SUPPORT and _keys(claim["refs"], task["references"])
                and all(value in SUPPORT for value in claim["refs"].values()), "请核对全库依据和每一条所引原文")


def validate_sheet(sheet, plan, packet):
    require(_keys(sheet, ["version", "ticket", "reviewer", "cursor", "rows"])
            and sheet["version"] == VERSION and sheet["ticket"] == packet["ticket"], "任务版本或问卷标识不符")
    reviewer_key(sheet["reviewer"])
    tasks = packet["tasks"]
    require(type(sheet["rows"]) is list and len(sheet["rows"]) == len(tasks)
            and sheet["cursor"] in [t["code"] for t in tasks], "答卷缺项或页码异常")
    labels = {}
    for n, (entry, task, row) in enumerate(zip(plan["entries"], tasks, sheet["rows"], strict=True), 1):
        try:
            require(_keys(row, ["code", "label"]) and row["code"] == task["code"], "题号重复、错序或缺失")
            require(row["label"] is not None, "请完成此题")
            validate_label(task, row["label"], plan["adjudicate"])
        except ValueError as exc:
            raise ValueError(f"第 {n} 项，{exc}") from exc
        labels[entry["index"]] = row["label"]
    return labels


def _claims(label):
    return {c["quote"]: c for c in label["claims"]}


def different(a, b):
    return any(a[k] != b[k] for k in FIELDS) or _claims(a) != _claims(b)


def import_pair(data, plans, submissions):
    check_allocations(data, plans)
    packet = [project(data, plan) for plan in plans]
    pair, names = [], []
    require(len(submissions) == 2, "需两份不同任务的答卷")
    for plan, public in zip(plans, packet):
        matches = [s for s in submissions if isinstance(s, dict) and s.get("ticket") == public["ticket"]]
        require(len(matches) == 1, "重复答卷或未匹配到本轮问卷")
        sheet = matches[0]
        pair.append(validate_sheet(sheet, plan, public))
        names.append(reviewer_key(sheet["reviewer"]))
    require(len(set(names)) == 2, "两份答卷必须由不同代号的评审独立完成")
    return pair


def disputes(pair):
    return sorted(i for i, a in pair[0].items() if different(a, pair[1][i]))


def rate(num, den):
    return {"numerator": num, "denominator": den, "rate": num / den if den else None}


def kappa(pairs):
    """Nominal Cohen kappa, undefined with no pairs or a constant shared label."""
    size = len(pairs)
    x, y = (Counter(p[k] for p in pairs) for k in (0, 1))
    same = sum(a == b for a, b in pairs)
    expected = sum(n * y[key] for key, n in x.items())
    divisor = size * size - expected
    return {**rate(same, size), "kappa": (same * size - expected) / divisor if divisor else None}


def _support_agreement(pairs):
    levels = dict(zip(SUPPORT, ["supported", "partial", "unsupported", "contradicted", "unknown"], strict=True))
    graded = _agreement([(levels[a], levels[b]) for a, b in pairs], ordinal=True)
    return {**kappa(pairs), "linear_weighted_kappa": graded["kappa"],
            "graded_n": graded["n"], "excluded_unknown_n": graded["unknown_n"]}


def agreement(pair):
    a, b = pair
    shared, links = [], []
    total = 0
    for i, first in a.items():
        left, right = _claims(first), _claims(b[i])
        total += len(left) + len(right)
        for quote in left.keys() & right.keys():
            x, y = left[quote], right[quote]
            shared.append((x["fact"], y["fact"]))
            links.extend((v, y["refs"][key]) for key, v in x["refs"].items())
    return {**{field: kappa([(a[i][field], b[i][field]) for i in a]) for field in FIELDS},
            "claim_exact_match_f1": rate(2 * len(shared), total),
            "matched_claim_fact": _support_agreement(shared), "matched_claim_reference": _support_agreement(links),
            "all_labels_equal": rate(len(a) - len(disputes(pair)), len(a))}


def adjudicate(data, pair, plan, submission, initial_reviewers):
    missing = disputes(pair)
    merged = dict(pair[0])
    if not missing:
        require(plan is None and submission is None, "没有分歧时不能添加仲裁意见")
        return merged
    require(plan and plan["adjudicate"] is True and submission, "尚有分歧，需完成全部仲裁")
    require(sorted(e["index"] for e in plan["entries"]) == missing, "仲裁范围与原始分歧不符")
    decisions = validate_sheet(submission, plan, project(data, plan, pair))
    require(reviewer_key(submission["reviewer"]) not in {reviewer_key(name) for name in initial_reviewers},
            "仲裁代号不得与原评审相同")
    merged.update(decisions)
    return merged


def summarize(data, decisions):
    require(set(decisions) == set(range(len(data["items"]))), "不能丢掉未审回答")
    def group(indices):
        labels = [decisions[i] for i in indices]
        claims = [c for label in labels for c in label["claims"]]
        refs = [v for c in claims for v in c["refs"].values()]
        n = len(labels)
        statuses = {field: Counter(x[field] for x in labels) for field in FIELDS}
        covered = sum(any(c["refs"][key] == "充分支持" for c in decisions[i]["claims"])
                      for i in indices for key in data["items"][i]["public"]["references"])
        cited = sum(len(data["items"][i]["public"]["references"]) for i in indices)
        applicable = statuses["condition"]["保留条件"] + statuses["condition"]["遗漏或错用"]
        return {
            "n": n, "answer_counts": statuses, "claim_counts": Counter(c["fact"] for c in claims),
            "claim_reference_counts": Counter(refs),
            "refusal": rate(statuses["response"]["明确拒答"], n),
            "no_substantive_reply": rate(statuses["response"]["未实答"], n),
            "incomplete_answer": rate(statuses["coverage"]["遗漏"], statuses["response"]["具体作答"]),
            "condition_loss": rate(statuses["condition"]["遗漏或错用"], applicable),
            "conflict_preserved": rate(statuses["conflict"]["如实并列"],
                                       statuses["conflict"]["如实并列"] + statuses["conflict"]["漏报或擅断"]),
            "claim_supported": rate(sum(c["fact"] == "充分支持" for c in claims), len(claims)),
            "claim_contradiction": rate(sum(c["fact"] == "矛盾" for c in claims), len(claims)),
            "claim_with_supporting_reference": rate(sum("充分支持" in c["refs"].values() for c in claims), len(claims)),
            "supporting_references": rate(covered, cited),
            "claim_reference_pairs_supported": rate(refs.count("充分支持"), len(refs)),
        }
    return {"all": group(list(decisions)), "methods": {
        method: group([i for i in decisions if data["items"][i]["method"] == method]) for method in METHODS}}

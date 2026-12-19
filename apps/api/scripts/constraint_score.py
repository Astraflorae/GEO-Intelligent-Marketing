"""Verify the original two-sector trial, then recompute all measures without a DB or model."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from statistics import mean
import argparse
import json
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import constraint_run as trial
from scripts.constraint_run import BASE, METHODS, digest, public_data, read_json, require
from app.research.evaluation_io import _parse, read_jsonl

TERMINAL = "b2006457525b707338c93e354d0495f9aa010bee04d577f2369c0429e9155784"
ASSERT = {"支持", "反驳"}


def labels(data):
    gold = {}
    for tag, expected in trial.GOLD.items():
        part = read_json(BASE / (tag + "_gold.json"))
        require(digest(part) == expected and part["origin"] == "synthetic" and part["split"] == "development",
                "reference drift")
        qs = {q["id"]: q["scope"] for q in data["queries"] if q["sector"] == tag}
        docs = {d["id"] for d in data["evidence"] if d["sector"] == tag}
        judgments = part["judgments"]
        require(Counter(j["id"] for j in judgments) == Counter(qs.keys()), "reference inventory")
        for j in judgments:
            needed = j["requires"]
            require(j["decision"] in trial.DECISIONS and set(needed) <= docs and len(set(needed)) == len(needed)
                    and all(x[0] == qs[j["id"]] for x in needed) and bool(needed) == (j["decision"] != "未知")
                    and (j["decision"] != "冲突" or len(needed) >= 2), "bad reference scope")
            gold[j["id"]] = j
    return gold


def verify(records, tasks):
    require(len(tasks) == len(records) == 144, "expected exactly 144 attempts")
    prev, seen = trial.FROZEN_PLAN, set()
    for n, (r, task) in enumerate(zip(records, tasks, strict=True), 1):
        fields = {k: v for k, v in task.items() if k != "messages"}
        require(set(r) == set(fields) | {"elapsed_ms", "error", "response", "started_at", "index", "prev", "sha256"}
                and all(r[k] == v for k, v in fields.items()) and r["index"] == n and r["prev"] == prev
                and trial._time(r["elapsed_ms"]) and datetime.fromisoformat(r["started_at"]).utcoffset() == timedelta(0),
                "attempt order, binding, timing or predecessor changed")
        prev = digest({k: v for k, v in r.items() if k != "sha256"})
        require(r["sha256"] == prev, "attempt checksum")
        res = r["response"]
        if res is None:
            require(isinstance(r["error"], str) and r["error"], "unexplained missing response")
            continue
        require(r["error"] is None and res["model"] == trial.OPTIONS["model"]
                and res["system_fingerprint"] == trial.FINGERPRINT and res["id"] and res["id"] not in seen
                and res["object"] == "chat.completion", "wrong runtime or duplicate completion")
        seen.add(res["id"])
        usage = res["usage"]
        require(all(type(usage[k]) is int and usage[k] >= 0 for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
                and usage["prompt_tokens"] + usage["completion_tokens"] == usage["total_tokens"]
                and usage["completion_tokens"] <= trial.OPTIONS["max_tokens"]
                and usage["prompt_tokens_details"]["cached_tokens"] == 0, "token accounting or cache drift")
    require(prev == TERMINAL, "observations differ from the frozen run")


def decode(res):
    choices = res.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return None, "结构错误"
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        return None, "截断或异常停止"
    try:
        message = choice["message"]
        if message["role"] != "assistant":
            return None, "角色错误"
        obj = _parse(message["content"])
    except (TypeError, KeyError, ValueError, RecursionError):
        return None, "解析失败"
    if (type(obj) is not dict or set(obj) != {"decision", "citations"} or obj["decision"] not in trial.DECISIONS
            or type(obj["citations"]) is not list or len(obj["citations"]) > trial.TOP
            or any(type(c) is not dict or set(c) != {"source", "quote"} or type(c["source"]) is not int
                   or type(c["quote"]) is not str for c in obj["citations"])):
        return None, "格式错误"
    return obj, None


def check_quotes(decision, citations, ids, docs):
    """No reference labels here. Count a correctly located source at most once."""
    exact = set()
    for ref in citations:
        pos, quote = ref["source"], ref["quote"].strip()
        if type(pos) is int and 1 <= pos <= len(ids) and len(quote) >= 4 and quote in docs[ids[pos - 1]]:
            exact.add(ids[pos - 1])
    count = len(exact)
    gate = count == len(citations) and (
        (decision == "未知" and count == 0)
        or (decision == "冲突" and count >= 2)
        or (decision in ASSERT and count >= 1)
    )
    return gate, exact


def assess(record, docs, ref):
    reply, error = (None, record["error"]) if record["error"] else decode(record["response"])
    choice = reply["decision"] if reply else "失败"
    cites = reply["citations"] if reply else []
    ids = record["ids"]
    gate, exact = check_quotes(choice, cites, ids, docs)
    required, gold = set(ref["requires"]), ref["decision"]
    correct = choice == gold
    hit = len(required.intersection(ids))
    usage = (record["response"] or {}).get("usage", {})
    return dict(decision=choice, citations=cites, gate=gate, correct=correct, error=error,
                gold=gold, requires=ref["requires"], reason=ref["reason"],
                prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
                strict=correct and gate and required == exact, wrong_assertion=choice in ASSERT and not correct,
                cited=len(required & exact), exact=sorted(exact), top1=bool(ids and ids[0] in required),
                covers=bool(required) and hit == len(required), recall=hit / len(required) if required else None)


def replay():
    retrieval, tasks = trial.pinned()
    records = read_jsonl(BASE / "answers.jsonl")
    verify(records, tasks)
    data = public_data()
    refs = labels(data)
    questions = {q["id"]: q for q in data["queries"]}
    traces = {(t["qid"], t["method"]): t for t in retrieval["traces"]}
    rows = []
    for r in records:
        q = questions[r["qid"]]
        docs = {d["id"]: d["text"] for d in data["evidence"] if d["id"][0] == q["scope"]}
        trace = traces.get((q["id"], r["method"]), {})
        basic = {k: r[k] for k in ("index", "qid", "method", "ids", "prompt", "elapsed_ms")}
        rows.append(dict(**basic, sector=q["sector"], scope=q["scope"], merchant=data["merchants"][q["scope"]],
                         claim=q["text"], docs=docs, channel=trace.get("channel", "direct"), search_ms=trace.get("ms"),
                         output=digest(r["response"]["choices"]) if r["response"] is not None else None,
                         **assess(r, docs, refs[q["id"]])))
    return rows



def ratio(num, den):
    return round(num / den, 6) if den else None


def quantile(ordered, p):
    return ordered[math.ceil(len(ordered)*p) - 1]


def latency(rows, key):
    values = sorted(r[key] for r in rows if r[key] is not None)
    if not values:
        return None
    return dict(n=len(values), mean_ms=round(mean(values), 4), p95_ms=quantile(values, 0.95))


def metrics(rows):
    n = len(rows)
    recalls = [r["recall"] for r in rows if r["requires"]]
    errors = [r for r in rows if r["wrong_assertion"]]
    asserted = sum(r["decision"] in ASSERT for r in rows)
    necessary = sum(len(r["requires"]) for r in rows)
    cited = sum(r["cited"] for r in rows)
    correct = sum(r["correct"] for r in rows)
    gate_good = sum(r["correct"] and r["gate"] for r in rows)
    return {
        "n": n, "correct": correct, "accuracy": ratio(correct, n), "wrong_assertion": len(errors),
        "asserted": asserted, "error_all": ratio(len(errors), n), "error_asserted": ratio(len(errors), asserted),
        "opposite": sum(r["gold"] in ASSERT for r in errors),
        "over_unknown": sum(r["gold"] == "未知" for r in errors),
        "over_conflict": sum(r["gold"] == "冲突" for r in errors),
        "miss_conflict": sum(r["gold"] == "冲突" and not r["correct"] for r in rows),
        "failed": dict(Counter(r["error"] for r in rows if r["error"])),
        "decisions": dict(Counter(r["decision"] for r in rows)),
        "channels": dict(Counter(r["channel"] for r in rows)),
        "cited": cited, "necessary": necessary, "quote_recall": ratio(cited, necessary),
        "strict": sum(r["strict"] for r in rows),
        "strict_unknown": sum(r["strict"] and r["gold"] == "未知" for r in rows),
        "passed": sum(r["gate"] for r in rows),
        "review": sum(not r["gate"] and not r["error"] for r in rows),
        "gate_correct": gate_good, "lost_correct": correct - gate_good,
        "blocked_errors": sum(not r["gate"] for r in errors), "gate_errors": sum(r["gate"] for r in errors),
        "eligible": len(recalls), "top1": sum(r["top1"] for r in rows),
        "macro_recall": round(mean(recalls), 6) if recalls else None,
        "covers": sum(r["covers"] for r in rows),
        "correct_on_covered": sum(r["correct"] and r["covers"] for r in rows),
        "tokens_missing": sum(r["prompt_tokens"] is None for r in rows),
        "prompt_tokens": sum(r["prompt_tokens"] or 0 for r in rows),
        "completion_tokens": sum(r["completion_tokens"] or 0 for r in rows),
        "search": latency(rows, "search_ms"), "generation": latency(rows, "elapsed_ms")
    }


def compare(rows, other):
    a = {r["qid"]: r for r in rows if r["method"] == "adaptive"}
    b = {r["qid"]: r for r in rows if r["method"] == other}
    require(len(a) == 24 and a.keys() == b.keys(), "incomplete pairs")
    strata = [sorted({r["scope"] for r in a.values() if r["sector"] == s}) for s in trial.PUBLIC]
    stores = sum(strata, [])
    require(len(stores) == 6 and all(len(l) == 3 for l in strata)
            and Counter(r["scope"] for r in a.values()) == {s: 4 for s in stores}, "incomplete clusters")
    result = {"same_prompt": sum(r["prompt"] == b[i]["prompt"] for i, r in a.items())}
    for field in ("correct", "strict", "wrong_assertion"):
        dif = {i: int(r[field]) - int(b[i][field]) for i, r in a.items()}
        by = {s: sum(dif[i] for i, r in a.items() if r["scope"] == s) for s in stores}
        resampled = sorted(round(100 * sum(by[s] for s in draw) / len(a), 4)
                           for draw in product(*([strata[0]] * 3 + [strata[1]] * 3)))
        result[field] = dict(by_store=by, plus=sum(v > 0 for v in dif.values()), minus=sum(v < 0 for v in dif.values()),
                             delta_pp=round(100 * sum(dif.values()) / len(a), 4), combinations=len(resampled),
                             low=quantile(resampled, 0.025), high=quantile(resampled, 0.975))
    return result


def summarize(rows):
    require(len(rows) == len({(r["qid"], r["method"]) for r in rows}) == 144, "trial inventory")
    prompts = defaultdict(list)
    for r in rows:
        prompts[r["prompt"]].append(r["output"])
    groups = {}
    for method in METHODS:
        subset = [r for r in rows if r["method"] == method]
        groups[method] = {"overall": metrics(subset)}
        for key in ("scope", "sector", "gold"):
            groups[method][key] = {value: metrics([r for r in subset if r[key] == value])
                                   for value in sorted({r[key] for r in subset})}
    return dict(study=trial.VERSION, origin="synthetic", split="development", plan=trial.FROZEN_PLAN,
                terminal=TERMINAL, attempts=len(rows), unique_prompts=len(prompts),
                repeated_prompts=sum(len(g) > 1 for g in prompts.values()),
                differing_outputs=sum(len(set(g) - {None}) > 1 for g in prompts.values()),
                methods=groups, adaptive_minus={k: compare(rows, k) for k in METHODS if k != "adaptive"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path, help="new, full report JSON")
    parser.add_argument("--verify", type=Path, help="verify every field against a saved report")
    args = parser.parse_args()
    report = summarize(replay())
    if args.verify:
        require(digest(report) == digest(read_json(args.verify)), "score discrepancy")
    if args.save:
        with args.save.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, ensure_ascii=False, allow_nan=False, indent=2)
            out.write("\n")
    print("仅合成开发题 | 24 题 × 6 种方案 | 144 次本地尝试 | 正式样本 0")
    print("方案 | 判断正确 | 错误断言 | 严格命中 | 校验后正确 | 放行错误断言 | 必要资料引用")
    for method, group in report["methods"].items():
        m = group["overall"]
        print(method, m["correct"], m["wrong_assertion"], m["strict"], m["gate_correct"],
              m["gate_errors"], str(m["cited"]) + "/" + str(m["necessary"]), sep=" | ")
    print("SHA-256", digest(report))


if __name__ == "__main__":
    main()

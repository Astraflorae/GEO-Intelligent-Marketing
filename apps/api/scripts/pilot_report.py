"""Replay observed surface features only. Human judgements remain absent."""

from collections import Counter
from datetime import datetime
from itertools import product
import json
from math import isfinite

from app.research import attribution, evaluation as ev
from scripts import pilot_qa as qa

NAMES = {"jia": "青铃小馆", "yi": "云芽面屋", "bing": "豆灯粥铺"}


def response(row, task, seen):
    checked = {key: value for key, value in row.items() if key != "sha256"}
    if (row["sha256"] != qa.llm.digest(checked) or set(checked) != set(task) | {
            "started_at", "response", "error", "elapsed_ms"}
            or qa.llm.digest({k: row[k] for k in task}) != qa.llm.digest(task)):
        raise ValueError("trial record changed or incorrect schedule")
    elapsed = row["elapsed_ms"]
    if (type(elapsed) not in (int, float) or not isfinite(elapsed) or elapsed < 0
            or not datetime.fromisoformat(row["started_at"]).tzinfo):
        raise ValueError("invalid request time")
    usage = dict(cost_cny=0, latency_ms=elapsed, input_tokens=None, output_tokens=None)
    raw = row["response"]
    if raw is None:
        if not ev._text(row["error"]):
            raise ValueError("missing failure reason")
        return {"status": "failed", "reason": row["error"], "usage": usage}
    if (row["error"] is not None or not ev._text(raw["id"]) or raw["id"] in seen
            or raw["model"] != qa.CONFIG["model"] or raw["system_fingerprint"] != "b13368-7b923e60a"
            or len(raw["choices"]) != 1):
        raise ValueError("invalid response identity")
    seen.add(raw["id"])
    nums = raw["usage"]
    p, c = nums["prompt_tokens"], nums["completion_tokens"]
    if (type(p) is not int or type(c) is not int or not 0 < p <= 2048 or not 0 <= c <= qa.CONFIG["max_tokens"]
            or nums["total_tokens"] != p + c or nums["prompt_tokens_details"]["cached_tokens"] != 0):
        raise ValueError("invalid token counts or reused prompt")
    usage.update(input_tokens=p, output_tokens=c)
    choice = raw["choices"][0]
    if choice["finish_reason"] != "stop":
        return dict(status="incomplete", reason="finish=" + str(choice["finish_reason"]), usage=usage)
    content = choice["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        return dict(status="invalid", reason="empty", usage=usage)
    return dict(status="succeeded", answer=content, usage=usage)


def observations(spec, records):
    # The T07 contract requires a complete set with unique probe IDs per repeat.
    tasks = {t["probe_id"]: t for t in attribution.build_review_tasks(spec.plan, spec.audit, spec.contexts, records)}
    audit = {a["probe_id"]: a for a in spec.audit}
    for record in records:
        pid = record["probe_id"]
        trace = audit[pid]
        item = dict(q=trace["question_id"], arm=trace["arm"], merchant=trace["target_merchant_id"],
                    status=record["status"], usage=record["usage"], reason=record.get("reason"))
        if pid in tasks:
            task = tasks[pid]
            sent = {s["citation_id"] for s in task["sources"]}
            cited = {m["citation_id"] for m in task["markers"]}
            target = {entry["citation_id"] for entry in trace["context_map"]
                      if entry["document_id"] == trace["target_document_id"]} & sent
            item.update(mention=NAMES[item["merchant"]] in task["answer"], target_marker=bool(target & cited),
                        out_of_range=sorted(cited - sent), target_in_prompt=bool(target),
                        text_hash=qa.llm.digest(task["answer"]), task_hash=task["task_hash"])
        yield item


def counts(rows):
    ok = [r for r in rows if r["status"] == "succeeded"]
    return dict(scheduled=len(rows), valid=len(ok), failures=dict(Counter(r["reason"] for r in rows if r["reason"])),
                target_in_prompt_valid=sum(r["target_in_prompt"] for r in ok),
                target_mention=sum(r["mention"] for r in ok), target_marker=sum(r["target_marker"] for r in ok),
                answers_with_invalid_marker=sum(bool(r["out_of_range"]) for r in ok),
                unique_texts=len({r["text_hash"] for r in ok}), usage=ev._resources([r["usage"] for r in rows]))


def contrast(rows, metric, base, alternative):
    lookup = {(r["q"], r["arm"], r["repeat"]): r[metric] for r in rows if r["status"] == "succeeded"}
    effects, by_question, changes = {}, {}, []
    for q in sorted({r["q"] for r in rows}):
        diffs = [int(lookup[q, alternative, rep]) - int(lookup[q, base, rep])
                 for rep in range(1, len(qa.SEEDS) + 1)
                 if (q, alternative, rep) in lookup and (q, base, rep) in lookup]
        changes.extend(diffs)
        if diffs:
            by_question[q] = diffs
        if len(diffs) == len(qa.SEEDS):
            effects[q] = sum(diffs) / len(diffs)
    # Six designed questions are not an independent population sample. Describe
    # sensitivity to omitting one complete question, not a confidence interval.
    leave_one_out = [(sum(changes) - sum(group)) / (len(changes) - len(group))
                     for group in by_question.values()] if len(by_question) > 1 else []
    return dict(paired=len(changes), gain=changes.count(1), loss=changes.count(-1), tied=changes.count(0),
                pairs_per_question={q: len(group) for q, group in by_question.items()},
                delta=sum(changes) / len(changes) if changes else None, complete_question_deltas=effects,
                leave_one_question_out=[min(leave_one_out), max(leave_one_out)] if leave_one_out else None)


def exposed(spec):
    prompts = {(row["question_id"], row["arm"]): spec.prompts[row["probe_id"]] for row in spec.audit}
    return sorted(q for q, arm in prompts if arm == "D" and prompts[q, arm] != prompts[q, "A"])


def verify(path):
    header, schedule, spec, short = qa.prepare()
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) != 1 + len(schedule) or qa.llm.digest(json.loads(lines[0])) != qa.llm.digest(header):
        raise ValueError("missing records or unexpected protocol")
    seen, rows = set(), []
    batches = {i: [] for i in range(1, len(qa.SEEDS) + 1)}
    for task, line in zip(schedule, lines[1:], strict=True):
        result = response(json.loads(line), task, seen)
        batches[task["repeat"]].append(dict(**result, actual_sources=json.loads(task["messages"][1]["content"])["sources"],
                                            synthetic=True, probe_id=task["probe_id"], scope_hash=ev.canonical_hash(spec.plan)))
    for repeat, records in batches.items():
        rows.extend(dict(item, repeat=repeat) for item in observations(spec, records))
    return dict(verified=True, study=header["study"], file_sha256=qa.llm.file_hash(path),
                distinct_prompts=len({qa.llm.digest(t["messages"]) for t in schedule}),
                distinct_prompt_seeds=len({qa.llm.digest([t["messages"], t["seed"]]) for t in schedule}),
                distinct_success_texts=len({r["text_hash"] for r in rows if r["status"] == "succeeded"}),
                different_AD_prompts={"96": exposed(short), "256": exposed(spec)},
                attempts=len(rows), total_usage=ev._resources([r["usage"] for r in rows]),
                arms={a: counts([r for r in rows if r["arm"] == a]) for a in ev.ARMS},
                questions={q: {a: counts([r for r in rows if r["q"] == q and r["arm"] == a]) for a in ev.ARMS}
                           for q in sorted({r["q"] for r in rows})},
                merchants={m: {a: counts([r for r in rows if r["merchant"] == m and r["arm"] == a])
                               for a in ev.ARMS} for m in NAMES},
                comparisons={metric + "_" + a + "_minus_" + b: contrast(rows, metric, b, a)
                             for metric, (a, b) in product(["target_marker", "mention"], [("D", "A"), ("D", "B"), ("B", "A")])},
                supported_target_citation=None, positive_recommendation=None, factual_accuracy=None,
                independent_reviews=0, observations=rows)

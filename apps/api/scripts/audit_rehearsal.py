"""Read-only replay of one frozen six-question fictional exercise. No model or credentials."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, evaluation as ev, trial
from app.research.evaluation_io import _parse
from app.research.manifest import canonical_hash as digest

PLAN = "80e5f5b5ef79a5be298735674f234df03c24aaca9d85bcc096025c3b50da1e08"
RUN = "6199a5de794a7933cd8a0447be8c496eb5c74a2ef9863f0ceaeb24b8efd028c3"
ANSWERS = "152fff718007c6e7bb50c9ef41e87732893207fe372bed44b632e78a7f0c62f2"
TAIL = "43cd84b6e6638d27617c1756bad2f572726723d0a08edf263c473108664497a8"
REPEAT = ("a7a452374ea304c9fd97e126d802fb8c2f9cba107341f5434813e7266cb24142",
          "504104c06b66c55044a20729e1f386f9e170d988b951279da6ecde598c6058ff",
          "04c9938149264878977d287237dc678546bc5acc613736ad533dd6a0339af5b1")


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _read(folder, name):
    path = folder / name
    _check(path.is_file() and not path.is_symlink() and path.stat().st_size < 1_000_000, "invalid ledger file")
    data = path.read_bytes()
    _check(not data or data.endswith(b"\n"), "unfinished ledger file")
    if name.endswith(".jsonl"):
        return [_parse(line.decode()) for line in data.splitlines()]
    return _parse(data.decode())


def _inputs(folder, run=None):
    # Do not load an answer ledger or its private prompts without this exact dev protocol.
    plan = _read(folder, "plan.json")
    _check(plan.get("mode") == "synthetic" and digest(plan) == PLAN, "only the pinned fictional plan is supported")
    meta = _read(folder, "trial.json")
    _check(meta.pop("run_hash") == (run or RUN) == digest(meta) and meta["scope_hash"] == PLAN, "wrong rehearsal")
    settings = meta["settings"]
    _check(settings["fictional_materials"] is True and settings["network_allowed"] is False, "not local development")
    audit = _read(folder, "audit.jsonl")
    contexts = _read(folder, "contexts.jsonl")
    order = _read(folder, "schedule.jsonl")
    repairs = _read(folder, "repairs.jsonl")
    for key, rows in (("trace", audit), ("context", contexts), ("schedule", order), ("repairs", repairs)):
        _check(digest(rows) == meta[key + "_hash"], "changed source records")
    _check(len(order) == len(audit) == len(contexts) == 18 and all(r["synthetic"] is True for r in audit)
           and order == list(trial.interleave(audit, settings["order_seed"])), "incomplete or reordered requests")
    prompts = {ctx["probe_id"]: trial._prompt(ctx["question"], trial.pack_sources(ctx["sources"],
               settings["source_chars"])) for ctx in contexts}
    _check(digest(prompts) == meta["prompts_hash"], "changed prompts")
    return plan, audit, contexts, order, prompts, settings["model_options"]


def _journal(events, order, prompts, options, run=None):
    run = run or RUN
    _check(len(events) == 1 + 2 * len(order), "missing claim or response")
    previous = None
    rows = []
    for i, event in enumerate(events):
        signed = {k: v for k, v in event.items() if k != "digest"}
        _check(set(signed) == {"previous", "kind", "recorded_at", "data"} and event["digest"] == digest(signed)
               and signed["previous"] == previous and datetime.fromisoformat(event["recorded_at"]).tzinfo,
               "journal mismatch")
        previous = event["digest"]
        data = event["data"]
        if i == 0:
            _check(event["kind"] == "created" and data == run, "wrong first event")
            continue
        n = (i + 1) // 2
        pid = order[n - 1]["probe_id"]
        messages = prompts[pid]
        key = dict(ordinal=n, probe_id=pid, attempt_id=digest([run, n]), prompt_hash=digest(messages))
        if i % 2:
            _check(event["kind"] == "claim" and digest(data) == digest(dict(key, messages=messages)),
                   "claim differs from reconstructed request")
            continue
        _check(event["kind"] == "result" and set(data) == {"response", "local_elapsed_ns"}, "invalid result")
        elapsed = data["local_elapsed_ns"]
        row = data["response"]
        _check(digest({k: row[k] for k in key}) == digest(key) and row["run_hash"] == run and row["scope_hash"] == PLAN
               and row["synthetic"] is True and row["split"] == "dev", "response identity mismatch")
        usage = ev._usage(row)
        _check(usage["cost_cny"] == 0
               and all(usage[k] is None or usage[k] <= options[limit]
                       for k, limit in (("input_tokens", "max_input_tokens"), ("output_tokens", "max_new_tokens"))),
               "invalid usage or token overrun")
        _check((type(elapsed) is int and elapsed >= 0) or (elapsed is None and row["status"] == "incomplete"),
               "invalid elapsed time")
        sent = _parse(messages[1]["content"])["sources"] if usage["input_tokens"] else []
        _check(digest(row["actual_sources"]) == digest(sent), "reported model input differs from request")
        if row["status"] == "succeeded":
            _check(usage["input_tokens"] and usage["output_tokens"] and usage["latency_ms"] is not None,
                   "success lacks usage")
        else:
            _check(not row["answer"] and bool(row["reason"]), "failure lacks reason or retains answer")
        rows.append(row)
    return rows, previous


def _footprint(trace, row):
    mapping = {s["citation_id"]: s["document_id"] for s in trace["context_map"]}
    sent = {s["citation_id"] for s in row["actual_sources"]}
    target = {cid for cid in sent if mapping[cid] == trace["target_document_id"]}
    markers = {m["citation_id"] for m in attribution.markers(row["answer"])}
    return dict(target_sent=bool(target), target_marker=bool(target & markers),
                unmapped_marker=bool(markers - sent), no_sources=not sent,
                any_marker=bool(markers), rank=trace["target_rank"])


def _metrics(audit, rows):
    traced = {r["probe_id"]: r for r in audit}
    cells, arms, pairs = {}, {}, {}
    for row in rows:
        t = traced[row["probe_id"]]
        cells[t["question_id"], t["arm"]] = (row, _footprint(t, row))
    for arm in ev.ARMS:
        selected = [(row, facts) for (_, a), (row, facts) in cells.items() if a == arm]
        valid = [facts for row, facts in selected if row["status"] == "succeeded"]
        arms[arm] = dict(planned=len(selected), valid=len(valid), failures=dict(Counter(
            row["reason"] for row, _ in selected if row["status"] != "succeeded")),
            resources=ev._resources([r["usage"] for r, _ in selected]),
            **{key: sum(f[key] for f in valid)
               for key in ("target_sent", "target_marker", "unmapped_marker", "any_marker", "no_sources")})
    for left, right in (("A", "B"), ("A", "D"), ("B", "D")):
        changed, compared, changed_output, switches = [], 0, [], []
        for qid in sorted({q for q, _ in cells}):
            a, af = cells[qid, left]
            b, bf = cells[qid, right]
            if a["prompt_hash"] != b["prompt_hash"]:
                changed.append(qid)
            if a["status"] == b["status"] == "succeeded":
                compared += 1
                if a["answer"] != b["answer"]:
                    changed_output.append(qid)
                if af["target_marker"] != bf["target_marker"]:
                    switches.append(qid)
        pairs[left + right] = dict(different_planned_inputs=changed, comparable=compared,
                                   different_answers=changed_output, target_marker_changes=switches)
    return dict(arms=arms, pairs=pairs, cells={q + "-" + a: dict(ordinal=row["ordinal"], status=row["status"], **facts)
                                             for (q, a), (row, facts) in sorted(cells.items())})


def audit_run(folder, *, check_reference=False, repeat=False):
    folder = Path(folder)
    run, expected, chain = REPEAT if repeat else (RUN, ANSWERS, TAIL)
    plan, audit, contexts, order, prompts, options = _inputs(folder, run)
    rows, tail = _journal(_read(folder, "journal.jsonl"), order, prompts, options, run)
    _check(digest(rows) == digest(_read(folder, "answers.jsonl")), "answers differ from journal")
    # T07 validates span mappings to the ranked excerpt and actual received text.
    tasks = attribution.build_review_tasks(plan, audit, contexts, rows)
    _check(digest(tasks) == digest(_read(folder, "review_tasks.jsonl")), "changed review tasks")
    statuses = Counter(r["status"] for r in rows)
    summary = dict(mode="local_development", run_hash=run, planned=18, recorded=len(rows),
                   successful_answers=statuses["succeeded"], formal_answer_count=0, statuses=dict(statuses),
                   failure_reasons=dict(Counter(r["reason"] for r in rows if r["status"] != "succeeded")),
                   resources=ev._resources([r["usage"] for r in rows]), answer_ledger_hash=digest(rows),
                   journal_tail=tail, state="awaiting_review", review_tasks=len(tasks), review_tasks_hash=digest(tasks))
    _check(digest(summary) == digest(_read(folder, "summary.json")), "summary mismatch")
    matched = digest(rows) == expected and tail == chain
    _check(not check_reference or matched, "another run, not the reported observation")
    return dict(verified=True, matches_reference=matched, summary=summary, **_metrics(audit, rows))


def compare_rehearsals(first, second):
    first, second = Path(first), Path(second)
    initial = audit_run(first, check_reference=True)
    repeat = audit_run(second, check_reference=True, repeat=True)
    for field in ("model_identity", "model_options", "source_chars", "order_seed"):
        _check(_read(first, "trial.json")["settings"][field] == _read(second, "trial.json")["settings"][field],
               "different model or generation parameters")
    for name in ("audit.jsonl", "contexts.jsonl", "schedule.jsonl"):
        _check(_read(first, name) == _read(second, name), "different materials or schedule")
    left, right = [_read(d, "answers.jsonl") for d in (first, second)]
    def same(*keys):
        return sum(all(a[k] == b[k] for k in keys) for a, b in zip(left, right, strict=True))
    return dict(first=initial, repeat=repeat["summary"], compared=len(left),
                same_inputs=same("prompt_hash", "actual_sources"),
                same_answers=same("status", "answer", "reason"),
                same_token_counts=sum(all(a["usage"][k] == b["usage"][k] for k in ("input_tokens", "output_tokens"))
                                      for a, b in zip(left, right, strict=True)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check-reference", action="store_true", help="also check the original timed run")
    parser.add_argument("--compare", type=Path, help="compare the two frozen runs, checking both references")
    args = parser.parse_args()
    try:
        report = (compare_rehearsals(args.folder, args.compare) if args.compare
                  else audit_run(args.folder, check_reference=args.check_reference))
    except (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError, OverflowError, RecursionError):
        parser.exit(1, "rehearsal check failed, inspect the frozen exercise and all ten ledger files\n")
    print(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False))

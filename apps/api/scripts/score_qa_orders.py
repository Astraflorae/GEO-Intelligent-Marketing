"""Recompute evidence coverage on the previously seen transfer questions."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_orders as run, score_qa_transfer as base

OBS = run.HERE / "observed"
HISTORY = "3fa4c477480881b12f4ab8b8053bfb6a603150bea0bc11a6ffd9941ffb1bcb73"


def verify():
    base.require(base.digest(base.summarize()) == HISTORY, "historical results changed")
    archive = base.verify()
    meta = base.read(OBS / "plan.json")
    base.require(meta == run.plan(), "plan mismatch")
    _, items, questions, _ = base.run.documents()
    previous = base.digest(meta["orders"])
    lines = (OBS / "orders.jsonl").read_bytes().splitlines()
    base.require(len(lines) == len(questions) == 32, "incomplete run")
    after = {}
    for qid, line in zip(questions, lines, strict=True):
        row = json.loads(line, object_pairs_hook=base.legacy.unique)
        previous = base.verify_row(row, "orders", previous, qid, questions, items)
        after[qid] = row
    return {q: archive["later/" + q] for q in questions}, after


def summarize():
    before, after = verify()
    _, items, questions, pairs = base.run.documents()
    result = {"plan": base.digest(run.plan()), "changes": {}}
    for label, rows in (("before", before), ("after", after)):
        group = result[label] = {"terminal": list(rows.values())[-1]["sha256"]}
        for name, owners in (("all", "abxy"), ("dining", "ab"), ("mouse", "xy"), *[(k, k) for k in "abxy"]):
            subset = {k: v for k, v in rows.items() if k[0] in owners}
            selected = {k: v for k, v in pairs.items() if k[0] in owners}
            stats = group[name] = base.breakdown(subset, selected, items)
            stats["complete_but_unverified"] = [
                q for q, row in subset.items()
                if (refs := selected[q.split("-")[0]]["requires"])
                and set(refs) <= set(row["cited"]) and row["trust"] != "grounded"
            ]
    for q in questions:
        result["changes"][q] = [k for k in ("sources", "cited", "content", "trust", "status", "refuse_reason")
                                 if before[q][k] != after[q][k]]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--save", action="store_true")
    args = parser.parse_args()
    data = summarize()
    target = run.HERE / "summary.json"
    if args.save:
        base.save(target, data)
    else:
        base.require(base.digest(data) == base.digest(base.read(target)), "summary mismatch")
    for stage in ("before", "after"):
        print(stage, data[stage]["all"])
    print("digest", base.digest(data))

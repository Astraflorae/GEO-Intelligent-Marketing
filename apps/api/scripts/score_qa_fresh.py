"""Check a frozen mixed-merchant ledger and separate repeat from new questions."""
import argparse
from collections import Counter
from random import SystemRandom
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_fresh as run, score_qa_orders as old, score_qa_transfer as base

OBS = run.HERE / "observed"
HISTORY = "2f47cca18b7c071e17f6bae2b5c7479ee727db69896026f34891fb117daaa51d"


def verify():
    plan = base.read(OBS / "plan.json")
    base.require(plan == run.plan(), "plan mismatch")
    _, items, questions, _ = run.documents()
    previous = base.digest(plan["fresh"])
    lines = (OBS / "fresh.jsonl").read_bytes().splitlines()
    base.require(len(lines) == len(questions) == 64, "incomplete run")
    rows = {}
    for qid, line in zip(questions, lines, strict=True):
        row = json.loads(line, object_pairs_hook=base.legacy.unique)
        previous = base.verify_row(row, "fresh", previous, qid, questions, items)
        rows[qid] = row
    return rows


def cards(rows, keys):
    merchants, items, questions, _ = run.documents()
    base.require(len(keys) == len(rows) and set(keys) == set(rows), "bad order")
    return [dict(card=f"{i:02d}", merchant=merchants[q[0]][0], question=questions[q][1],
                 facts=[v["text"] for k, v in items.items() if k[0] == q[0]], response=rows[q]["content"])
            for i, q in enumerate(keys, 1)]


def prepare(folder):
    rows = verify()
    folder.mkdir(exist_ok=False)
    order = {}
    for judge in base.JUDGES:
        order[judge] = list(rows)
        SystemRandom().shuffle(order[judge])
        batch = cards(rows, order[judge])
        base.save(folder / (judge + ".json"), dict(cards=base.digest(batch), records=batch))
    base.save(folder / "order.json", order)


def reviews(rows):
    mapping = base.read(run.HERE / "order.json")
    base.require(set(mapping) == set(base.JUDGES), "judge list changed")
    result = {}
    for judge, keys in mapping.items():
        batch = cards(rows, keys)
        record = base.read(run.HERE / ("review_" + judge + ".json"))
        base.require(record["cards"] == base.digest(batch) and record["judge"] == judge, "batch mismatch")
        marks = record["ratings"]
        base.require(set(marks) == {c["card"] for c in batch}, "incomplete ratings")
        result[judge] = {}
        for card, q in zip(batch, keys, strict=True):
            mark = marks[card["card"]]
            base.require(mark["label"] in base.legacy.CLASSES and mark["reason"].strip(), "invalid review")
            result[judge][q] = mark["label"]
    return result


def summarize():
    base.require(base.digest(old.summarize()) == HISTORY, "historical results changed")
    _, previous = old.verify()
    rows = verify()
    _, items, _, pairs = run.documents()
    labels = reviews(rows)
    result = {"terminal": list(rows.values())[-1]["sha256"], "previous": HISTORY}
    result["changed_replies"] = [q for q in previous if previous[q]["content"] != rows[q]["content"]]
    result["disagreements"] = [q for q in rows if labels["A"][q] != labels["B"][q]]
    for group, food, retail in (("seen", "ab", "xy"), ("fresh", "ef", "cd")):
        group_result = result[group] = {}
        keys = food + retail
        for name, owners in (("all", keys), ("dining", food), ("mouse", retail), *[(k, k) for k in keys]):
            part = {k: v for k, v in rows.items() if k[0] in owners}
            selected = {k: v for k, v in pairs.items() if k[0] in owners}
            stats = group_result[name] = base.breakdown(part, selected, items)
            stats["reviews"] = {
                judge: {kind: dict(Counter(marks[q] for q in part
                                           if bool(selected[q.split("-")[0]]["requires"]) == eligible))
                        for kind, eligible in (("answerable", True), ("unknown", False))}
                for judge, marks in labels.items()
            }
            stats["complete_but_unverified"] = []
            stats["unknown_cited"] = []
            stats["missing_candidates"] = []
            stats["failed_after_retrieval"] = []
            for q, r in part.items():
                refs = set(selected[q.split("-")[0]]["requires"])
                if not refs:
                    if r["cited"]:
                        stats["unknown_cited"].append(q)
                elif not refs <= set(r["sources"]):
                    stats["missing_candidates"].append(q)
                elif not refs <= set(r["cited"]):
                    stats["failed_after_retrieval"].append(q)
                elif r["trust"] != "grounded":
                    stats["complete_but_unverified"].append(q)
            base.require(stats["reference_questions"] == stats["complete_refs"]
                         + len(stats["missing_candidates"]) + len(stats["failed_after_retrieval"]),
                         "inconsistent coverage")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--save", action="store_true")
    mode.add_argument("--prepare", type=Path)
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
        sys.exit(0)
    data = summarize()
    target = run.HERE / "summary.json"
    if args.save:
        base.save(target, data)
    else:
        base.require(base.digest(data) == base.digest(base.read(target)), "summary mismatch")
    for group in ("seen", "fresh"):
        print(group, data[group]["all"])
    print("digest", base.digest(data))

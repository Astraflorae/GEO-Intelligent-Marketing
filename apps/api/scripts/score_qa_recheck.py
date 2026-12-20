"""Audit the follow-up ledger, compare exact sources and count references, without scoring truth."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_recheck as experiment

score = experiment.score
require, digest = score.require, score.digest
HERE = experiment.HERE
OBS = HERE / "observed"
TERMINAL = "7cb47a4397fe501f0275ce3906c96ce44f7c7bc9d1546aca3093bfcd2ee852e5"
SUMMARY = "d18b3f507b78debb9eac52c6cdaaa5b473bd540070b8c4234e527b3d81a4ef93"


def validate(rows, baseline, meta):
    _, items, questions = score.run.replay.documents()
    require(meta == experiment.plan(), "changed setup")
    require(len(rows) == len(questions) == 24, "incomplete follow-up")
    previous = digest(meta["header"])
    for qid, row in zip(questions, rows, strict=True):
        require(row["sources"] == sorted(set(row["sources"])), "duplicate or unordered evidence")
        require(row["status"] in ("completed", "failed"), "incomplete response")
        old = baseline[qid]
        # Check actual prompt, model metadata and usage via the historical
        # verifier for generated rows. Local paths may now have multiple quotes.
        if row["requests"]:
            trace = dict(id=qid, question=old["question"], sources=old["sources"], outcome="generation_requested")
            previous = score.verify_line(row, experiment.STAGE, previous, qid, trace, questions, items)
        else:
            require(row["previous"] == previous and row["sha256"] == digest(
                    {k: v for k, v in row.items() if k != "sha256"}), "broken ledger")
            require(row["stage"] == experiment.STAGE and row["question_id"] == qid and
                    row["question"] == old["question"], "different question")
            require(all(k in items and k.startswith(questions[qid][0]) for k in row["sources"]),
                    "wrong merchant")
            require(row["cited"] == sorted(set(row["cited"])) and set(row["cited"]) <= set(row["sources"]),
                    "unlisted references")
            previous = row["sha256"]
        if row["trust"] == "grounded" and not row["requests"]:
            require(row["cited"] and all(items[k]["text"] in row["content"] for k in row["cited"]),
                    "untraceable local quote")
        if row["requests"]:
            require(row["requests"][0]["messages"] == old["requests"][0]["messages"], "changed initial prompt")
            require(row["status"] == "failed" or all("failure" not in c for c in row["requests"]),
                    "failure missing")
    require(previous == TERMINAL, "not the frozen observation")
    return previous


def summarize():
    raw = score.verify()
    old = {r["question_id"]: r for r in raw.values() if r["stage"] == "after"}
    rows = [json.loads(line, object_pairs_hook=score.unique)
            for line in (OBS / "recheck.jsonl").read_bytes().splitlines()]
    meta = score.read(OBS / "plan.json")
    terminal = validate(rows, old, meta)
    gold = {q["id"]: q for sector in ("dining", "mouse")
            for q in score.read(score.GOLD / (sector + "_gold.json"))["judgments"]}
    require(len(gold) == 24 and gold.keys() == old.keys(), "wrong development labels")
    result = dict(terminal=terminal, protocol=digest(meta), baseline=old["m12"]["sha256"],
                  gold=digest(gold), groups={}, changes=[])
    for stage, records in (("after", list(old.values())), ("recheck", rows)):
        result["groups"][stage] = {}
        for sector, prefix in (("all", ""), ("dining", "d"), ("mouse", "m")):
            selected = [r for r in records if r["question_id"].startswith(prefix)]
            stats = score.stats(selected, gold)
            stats["extra_refs"] = sum(len(set(r["cited"]) - set(gold[r["question_id"]]["requires"]))
                                      for r in selected)
            stats["cited_without_requirement"] = sum(bool(r["cited"]) and not gold[r["question_id"]]["requires"]
                                                     for r in selected)
            result["groups"][stage][sector] = stats
    for row in rows:
        qid = row["question_id"]
        before = old[qid]
        is_same = bool(row["requests"]) and ([r["messages"] for r in row["requests"]] ==
                                              [r["messages"] for r in before["requests"]])
        result["changes"].append(dict(
            id=qid, sources_equal=before["sources"] == row["sources"],
            answer_equal=before["content"] == row["content"],
            raw_equal=([r.get("raw") for r in row["requests"]] ==
                       [r.get("raw") for r in before["requests"]]) if is_same else None,
            before=before["cited"], now=row["cited"], required=gold[qid]["requires"],
            reason=row["refuse_reason"], calls=len(row["requests"])))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--save", action="store_true")
    args = parser.parse_args()
    result = summarize()
    require(digest(result) == SUMMARY, "unexpected result")
    target = HERE / "summary.json"
    if args.save:
        score.save(target, result)
    else:
        require(digest(result) == digest(score.read(target)), "summary mismatch")
    print(json.dumps(result["groups"]["recheck"]["all"], ensure_ascii=False))
    print(digest(result))

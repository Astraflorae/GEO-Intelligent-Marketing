"""Offline comparison of two application ledgers. Counts links, not answer accuracy."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_policy as trial, score_qa_recheck as prior

score = trial.score
digest, require = score.digest, score.require
OBS = trial.HERE / "observed"
SUMMARY = trial.HERE / "summary.json"
TERMINAL = "648aaf05bc43b1542838136d5e8b70d10cccfdf9add3eb8c57ead1f42e315822"


def read_rows(folder, stage):
    return [json.loads(line, object_pairs_hook=score.unique)
            for line in (folder / (stage + ".jsonl")).read_bytes().splitlines()]


def validate(meta, rows, old, questions, items):
    require(meta == trial.plan(), "setup mismatch")
    previous = digest(meta["header"])
    require(len(rows) == len(old) == len(questions) == 24, "wrong sample size")
    for qid, row, baseline in zip(questions, rows, old, strict=True):
        merchant, question = questions[qid]
        require(qid == baseline["question_id"] == row["question_id"] and row["question"] == question,
                "question mismatch")
        require(row["stage"] == trial.STAGE and row["status"] in {"completed", "failed"}, "status mismatch")
        require(row["previous"] == previous and row["sha256"] ==
                digest({k: v for k, v in row.items() if k != "sha256"}), "broken chain")
        require(row["sources"] == sorted(set(row["sources"])) and
                all(k in items and k.startswith(merchant) for k in row["sources"]), "invalid sources")
        require(row["cited"] == sorted(set(row["cited"])) and set(row["cited"]) <= set(row["sources"]),
                "invalid reference")
        if row["requests"]:
            trace = dict(id=qid, question=question, sources=baseline["sources"], outcome="generation_requested")
            score.verify_line(row, trial.STAGE, previous, qid, trace, questions, items)
        elif row["trust"] == "grounded":
            require(row["cited"] and all(items[k]["text"] in row["content"] for k in row["cited"]),
                    "missing quotation")
        else:
            require(row["refuse_reason"] and row["trust"] == "unverified", "unexplained abstention")
        previous = row["sha256"]
    require(previous == TERMINAL, "unrecognized terminal")


def compare():
    require(digest(prior.summarize()) == prior.SUMMARY, "prior study changed")
    old = read_rows(prior.OBS, "recheck")
    rows = read_rows(OBS, trial.STAGE)
    _, items, questions = trial.run.replay.documents()
    meta = score.read(OBS / "plan.json")
    validate(meta, rows, old, questions, items)
    gold = {q["id"]: q for name in ("dining", "mouse")
            for q in score.read(score.GOLD / (name + "_gold.json"))["judgments"]}
    require(digest(gold) == score.read(prior.HERE / "summary.json")["gold"], "development key mismatch")
    result = dict(terminal=TERMINAL, plan=digest(meta), baseline=prior.TERMINAL, groups={}, rows=[])
    for stage, records in (("recheck", old), ("policy", rows)):
        result["groups"][stage] = {}
        for name, prefix in (("all", ""), ("dining", "d"), ("mouse", "m")):
            sample = [r for r in records if r["question_id"].startswith(prefix)]
            group = score.stats(sample, gold)
            group["extra_refs"] = sum(len(set(r["cited"]) - set(gold[r["question_id"]]["requires"])) for r in sample)
            result["groups"][stage][name] = group
    for x, y in zip(old, rows, strict=True):
        qid = x["question_id"]
        result["rows"].append(dict(
            id=qid, added=sorted(set(y["sources"]) - set(x["sources"])),
            removed=sorted(set(x["sources"]) - set(y["sources"])),
            before=x["cited"], after=y["cited"], required=gold[qid]["requires"],
            body_changed=x["content"] != y["content"], reason=y["refuse_reason"],
            calls=len(y["requests"]), same_model_io=(
                [(c["messages"], c.get("raw")) for c in x["requests"]] ==
                [(c["messages"], c.get("raw")) for c in y["requests"]]) if y["requests"] else None))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--save", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report = compare()
    if args.save:
        score.save(SUMMARY, report)
    else:
        require(digest(report) == digest(score.read(SUMMARY)), "comparison mismatch")
    print(json.dumps(report["groups"]["policy"]["all"], ensure_ascii=False))
    print(digest(report))

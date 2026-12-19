"""Verify the frozen local QA supplement and score it without loading an app or model."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_generation as run

HERE = run.HERE
OBS = HERE / "observed"
GOLD = run.replay.BASE
digest, require = run.cpu.digest, run.require
CLASSES = ("correct", "partial", "wrong", "abstain")
JUDGES = ("A", "B")


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate key")
    return d


def read(p):
    return json.loads(p.read_bytes(), object_pairs_hook=unique)


def verify_line(row, stage, previous, qid, expected, questions, items):
    require(row["sha256"] == digest({k: v for k, v in row.items() if k != "sha256"})
            and row["previous"] == previous, "broken ledger")
    scope, question = questions[qid]
    require(row["question_id"] == qid == expected["id"] and row["stage"] == stage
            and row["question"] == question == expected["question"], "changed question")
    require(row["sources"] == expected["sources"] and all(i in items and i.startswith(scope) for i in row["sources"]),
            "changed merchant evidence")
    require(row["cited"] == sorted(set(row["cited"])) and set(row["cited"]) <= set(row["sources"]),
            "unlisted references")
    calls = row["requests"]
    require(bool(calls) == (expected["outcome"] == "generation_requested"), "different path")
    if not calls:
        require(row["content"] == expected["text"] and row["cited"] == expected["cited"]
                and row["trust"] == expected["trust"], "changed deterministic output")
    for i, call in enumerate(calls):
        if i == 0:
            require(len(call["messages"]) == 2 and call["messages"][0]["role"] == "system"
                    and call["messages"][1]["role"] == "user", "unexpected historical messages")
            prompt = call["messages"][1]["content"]
            require(question in prompt, "missing question")
            for key in items:
                token = run.uid("item-" + key)
                require((token in prompt) == (key in row["sources"]), "prompt/source discrepancy")
                if token in prompt:
                    require(items[key]["text"] in prompt, "changed passage")
        else:
            require(calls[i-1].get("finish") == "length", "unexpected retry")
        if "failure" in call:
            require(row["status"] == "failed", "failure not preserved")
            continue
        require(call["response_model"] == run.SETTINGS["model"] and isinstance(call["raw"], str)
                and call["finish"] in ("length", "stop"), "unexpected generation")
        counts = call.get("usage")
        if counts is not None:
            p, c = counts["prompt_tokens"], counts["completion_tokens"]
            require(type(p) is int and type(c) is int and p > 0 and 0 <= c <= run.SETTINGS["max_tokens"]
                    and counts["total_tokens"] == p+c, "invalid usage")
    return row["sha256"]


def verify():
    plan = read(OBS / "plan.json")
    require(plan == {s: run.header(s) for s in run.REVISIONS}, "generation plan mismatch")
    _, items, questions = run.replay.documents()
    rows = {}
    for stage, meta in plan.items():
        expected = read(GOLD.parent / "scoped_qa" / (stage + ".json"))["rows"]
        lines = (OBS / (stage + ".jsonl")).read_bytes().splitlines()
        require(len(expected) == len(questions) == len(lines) == 24, "incomplete run")
        previous = digest(meta)
        for qid, trace, line in zip(questions, expected, lines, strict=True):
            row = json.loads(line, object_pairs_hook=unique)
            previous = verify_line(row, stage, previous, qid, trace, questions, items)
            rows[stage + "/" + qid] = row
    return rows


def save(p, data):
    with p.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")


def cards(rows, mapping):
    require(sorted(mapping) == list(JUDGES), "missing judge")
    result = {}
    for name, keys in mapping.items():
        require(len(keys) == len(rows) and set(keys) == rows.keys(), "incomplete assignment")
        result[name] = [{"id": f"{name}{i:02d}", "q": rows[key]["question_id"], "text": rows[key]["content"]}
                        for i, key in enumerate(keys, 1)]
    return result


def prepare(folder):
    require(not folder.exists(), "new review folder required")
    rows = verify()
    rng = random.SystemRandom()
    mapping = {name: rng.sample(list(rows), len(rows)) for name in JUDGES}
    tasks = cards(rows, mapping)
    folder.mkdir()
    save(folder / "mapping.json", mapping)
    for judge, batch in tasks.items():
        save(folder / (judge + ".json"), batch)
    print("mapping digest", digest(mapping))


def labels(rows):
    assignment = read(HERE / "mapping.json")
    batches = cards(rows, assignment)
    result = {}
    for name, batch in batches.items():
        review = read(HERE / ("review_" + name + ".json"))
        require(review["cards"] == digest(batch) and review["identity"] == "assistant-" + name,
                "review batch mismatch")
        scores = review["scores"]
        require(scores.keys() == {c["id"] for c in batch} and set(scores.values()) <= set(CLASSES),
                "incomplete or invalid review")
        result[name] = {key: scores[card["id"]] for key, card in zip(assignment[name], batch, strict=True)}
    return result


def stats(rows, gold):
    records = list(rows)
    calls = [c for r in records for c in r["requests"]]
    required = [(set(gold[r["question_id"]]["requires"]), r) for r in records
                if gold[r["question_id"]]["requires"]]
    known = [c["usage"] for c in calls if c.get("usage")]
    return {
        "answers": len(records), "generation_questions": sum(bool(r["requests"]) for r in records),
        "calls": len(calls), "unique_prompts": len({digest(c["messages"]) for c in calls}),
        "status": dict(Counter(r["status"] for r in records)),
        "trust": dict(Counter(r["trust"] for r in records)),
        "failed_requests": sum("failure" in c for c in calls),
        "truncated_requests": sum(c.get("finish") == "length" for c in calls),
        "unknown_usage": len(calls)-len(known),
        "tokens": {k: sum(u[k] for u in known) for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
                  if len(calls) == len(known) else None,
        "answer_elapsed_ms": round(sum(r["elapsed_ms"] for r in records), 2),
        "answers_with_citations": sum(bool(r["cited"]) for r in records),
        "reference_questions": len(required),
        "required_refs": sum(len(refs) for refs, _ in required),
        "covered_refs": sum(len(refs.intersection(r["cited"])) for refs, r in required),
        "complete_refs": sum(refs <= set(r["cited"]) for refs, r in required),
    }


def summarize():
    rows = verify()
    judgments = labels(rows)
    gold = {q["id"]: q for f in ("dining", "mouse") for q in read(GOLD / (f + "_gold.json"))["judgments"]}
    result = dict(mapping=digest(read(HERE / "mapping.json")), judgments=digest(judgments), gold=digest(gold),
                  versions={}, transitions={}, disagreements=[], transfers=[])
    require(len(gold) == 24 and set(gold) == {r["question_id"] for r in rows.values()}, "label alignment")
    for stage in run.REVISIONS:
        group = {k: v for k, v in rows.items() if v["stage"] == stage}
        result["versions"][stage] = summary = {"terminal": group[stage + "/m12"]["sha256"]}
        for sector, prefix in (("all", ""), ("dining", "d"), ("mouse", "m")):
            sample = {k: v for k, v in group.items() if v["question_id"].startswith(prefix)}
            summary[sector] = dict(stats(sample.values(), gold),
                                   reviews={j: dict(Counter(judgments[j][k] for k in sample)) for j in JUDGES})
    for key in rows:
        if judgments["A"][key] != judgments["B"][key]:
            result["disagreements"].append(key)
    for j in JUDGES:
        result["transitions"][j] = dict(Counter(
            judgments[j]["before/" + q] + ">" + judgments[j]["after/" + q] for q in gold))
    for q in gold:
        x, y = rows["before/" + q], rows["after/" + q]
        result["transfers"].append(dict(id=q, equal_text=x["content"] == y["content"],
            equal_calls=[c["messages"] for c in x["requests"]] == [c["messages"] for c in y["requests"]],
            scores={j: [judgments[j]["before/" + q], judgments[j]["after/" + q]] for j in JUDGES}))
    result["agreements"] = len(rows) - len(result["disagreements"])
    result["unique_prompts"] = len({digest(c["messages"]) for r in rows.values() for c in r["requests"]})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--save", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
    else:
        summary = summarize()
        if args.save:
            save(HERE / "summary.json", summary)
        else:
            require(digest(summary) == digest(read(HERE / "summary.json")), "unexpected summary")
        print(json.dumps({k: v["all"] for k, v in summary["versions"].items()}, ensure_ascii=False, indent=2))
        print("agreement", summary["agreements"], "of", len(summary["transfers"])*2, digest(summary))

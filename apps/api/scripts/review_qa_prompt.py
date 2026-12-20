"""Blind body review across arms. Never derive truth from citation syntax."""
import argparse
from collections import Counter
from pathlib import Path
from random import SystemRandom
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import score_qa_prompt as score

base = score.base
HERE = score.run.HERE
PIN = "846882720c2ddda6e3b0cde56bd985e15f25cea2dd4cab47f6357bb5920fea2b"


def batch():
    base.require(base.digest(score.summarize()) == PIN, "unrecognized results")
    merchants, items, questions, _ = score.run.archive.run.documents()
    cards, arms = {}, {}
    for r in score.verify():
        q = r["question"]
        body = score.classify(r)["body"]
        token = base.digest([q, body])
        cards[token] = dict(question=questions[q][1], merchant=merchants[q[0]][0],
                            facts=[v["text"] for k, v in items.items() if k[0] == q[0]], body=body)
        arms.setdefault(token, []).append((q, r["arm"]))
    return cards, arms


def blind(cards, order):
    base.require(len(order) == len(cards) and set(order) == set(cards), "invalid cards")
    return [dict(id=f"{i:02d}", **cards[k]) for i, k in enumerate(order, 1)]


def prepare(dest):
    dest.mkdir(exist_ok=False)
    cards, _ = batch()
    mapping = {}
    for judge in base.JUDGES:
        keys = mapping[judge] = list(cards)
        SystemRandom().shuffle(keys)
        rows = blind(cards, keys)
        base.save(dest / (judge + ".json"), dict(cards=base.digest(rows), records=rows))
    base.save(dest / "order.json", mapping)



def judgments():
    cards, arms = batch()
    mapping = base.read(HERE / "order.json")
    base.require(set(mapping) == set(base.JUDGES), "incomplete judges")
    labels = {}
    for judge, keys in mapping.items():
        marks = base.read(HERE / ("review_" + judge + ".json"))
        rows = blind(cards, keys)
        base.require(marks["judge"] == judge and marks["cards"] == base.digest(rows), "batch changed")
        ratings = marks["ratings"]
        base.require({r["id"] for r in rows} == set(ratings), "incomplete ratings")
        label = labels[judge] = {}
        for row, k in zip(rows, keys, strict=True):
            mark = ratings[row["id"]]
            base.require(mark["label"] in base.legacy.CLASSES and mark["reason"].strip(), "invalid mark")
            for q, arm in arms[k]:
                label[q, arm] = mark["label"]
    return labels, arms


def summarize():
    labels, arms = judgments()
    rows = [(r, score.classify(r)) for r in score.verify()]
    result = dict(source=PIN, cards=len(arms), disagreements=[], reviews={})
    for q, arm in labels["A"]:
        if labels["A"][q, arm] != labels["B"][q, arm]:
            result["disagreements"].append([q, arm])
    result["disagreements"].sort()
    for judge, marks in labels.items():
        ratings = result["reviews"][judge] = {}
        for name in ("all", "complete", "partial", "unknown"):
            group = ratings[name] = {}
            for arm in score.run.ARMS:
                chosen = [(marks[r["question"], arm], c) for r, c in rows if r["arm"] == arm
                          and name in ("all", c["group"])]
                group[arm] = dict(labels=dict(Counter(k for k, _ in chosen)),
                                  correct_covered=sum(k == "correct" and c["covered"] for k, c in chosen),
                                  correct_relaxed=sum(k == "correct" and c["relaxed"] for k, c in chosen))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--save", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
    else:
        result = summarize()
        target = HERE / "judgments.json"
        if args.save:
            base.save(target, result)
        else:
            base.require(base.digest(result) == base.digest(base.read(target)), "review changed")
        print("digest", base.digest(result))
        print("disagreements", result["disagreements"])

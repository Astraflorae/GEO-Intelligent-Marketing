"""Audit paired development queries, mask identical replies and recompute paired coverage."""
import argparse
from collections import Counter
import json
from pathlib import Path
from random import SystemRandom
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_transfer as run, score_qa_generation as legacy

HERE, OBS = run.HERE, run.HERE / "observed"
read, save, digest, require = legacy.read, legacy.save, legacy.digest, legacy.require
JUDGES = ("A", "B")
STYLES = ("short", "casual")


def prompt_refs(row, items):
    if not row["requests"]:
        return []
    prompt = row["requests"][0]["messages"][1]["content"]
    return sorted(k for k in items if run.uid("item-" + k) in prompt)


def verify_row(row, stage, previous, qid, questions, items):
    require(row["previous"] == previous and
            row["sha256"] == digest({k: v for k, v in row.items() if k != "sha256"}), "broken ledger")
    owner, question = questions[qid]
    require(row["question_id"] == qid and row["question"] == question and row["stage"] == stage,
            "question or version mismatch")
    sources = row["sources"]
    require(sources == sorted(set(sources)) and all(k in items and k.startswith(owner) for k in sources),
            "foreign or duplicate source")
    require(row["cited"] == sorted(set(row["cited"])) and set(row["cited"]) <= set(sources), "invalid citation")
    require(row["status"] in ("completed", "failed", "no_knowledge"), "unexpected status")
    if row["requests"]:
        refs = prompt_refs(row, items)
        require(set(refs) <= set(sources), "hidden input")
        # The app can further filter displayed candidates before sending a prompt.
        for idx, call in enumerate(row["requests"]):
            messages = call["messages"]
            if not idx:
                require([m["role"] for m in messages] == ["system", "user"], "unexpected history")
                prompt = messages[-1]["content"]
                require(question in prompt and all(items[k]["text"] in prompt for k in refs),
                        "question or evidence missing from prompt")
                require(set(re.findall(r"条目 ([a-f0-9-]{36})", prompt)) ==
                        {run.uid("item-" + k) for k in refs}, "unknown prompt reference")
            else:
                require(row["requests"][idx-1].get("finish") == "length", "unexpected continuation")
            if "failure" in call:
                require(row["status"] == "failed", "unrecorded failure")
                continue
            require(call["response_model"] == run.SETTINGS["model"] and call["finish"] in ("stop", "length")
                    and isinstance(call["raw"], str), "model mismatch")
            if call.get("usage") is not None:
                u = call["usage"]
                n, m = u["prompt_tokens"], u["completion_tokens"]
                require(type(n) is int and type(m) is int and n > 0 and 0 <= m <= run.SETTINGS["max_tokens"]
                        and n + m == u["total_tokens"], "usage mismatch")
    elif row["trust"] == "grounded":
        require(row["cited"] and all(items[k]["text"] in row["content"] for k in row["cited"]),
                "untraceable local quote")
    return row["sha256"]


def verify():
    meta = read(OBS / "plan.json")
    require(meta == {s: run.header(s) for s in run.REVISIONS}, "plan mismatch")
    _, items, questions, _ = run.documents()
    rows = {}
    for stage, setup in meta.items():
        previous = digest(setup)
        lines = (OBS / (stage + ".jsonl")).read_bytes().splitlines()
        require(len(lines) == len(questions) == 32, "incomplete run")
        for qid, line in zip(questions, lines, strict=True):
            row = json.loads(line, object_pairs_hook=legacy.unique)
            previous = verify_row(row, stage, previous, qid, questions, items)
            rows[stage + "/" + qid] = row
    return rows


def distinct(rows):
    grouped = {}
    for key, row in rows.items():
        grouped.setdefault((row["question_id"], row["content"]), []).append(key)
    return {digest(k): keys for k, keys in grouped.items()}


def cards(rows, order):
    merchants, items, questions, _ = run.documents()
    grouped = distinct(rows)
    require(len(order) == len(grouped) and set(order) == set(grouped), "review mapping mismatch")
    batch = []
    for idx, token in enumerate(order, 1):
        row = rows[grouped[token][0]]
        owner, q = questions[row["question_id"]]
        body = re.sub(r"\b[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\b", "〔编号〕", row["content"])
        batch.append(dict(card=f"{idx:02d}", merchant=merchants[owner][0], question=q,
                          facts=[v["text"] for k, v in items.items() if k.startswith(owner)], response=body))
    return batch


def prepare(folder):
    rows = verify()
    folder.mkdir(exist_ok=False)
    order = {}
    for name in JUDGES:
        keys = list(distinct(rows))
        SystemRandom().shuffle(keys)
        order[name] = keys
        batch = cards(rows, keys)
        save(folder / (name + ".json"), dict(cards=digest(batch), records=batch))
    save(folder / "order.json", order)


def reviews(rows):
    groups = distinct(rows)
    order = read(HERE / "order.json")
    require(set(order) == set(JUDGES), "judges mismatch")
    ratings = {}
    for name, keys in order.items():
        batch = cards(rows, keys)
        record = read(HERE / ("review_" + name + ".json"))
        require(record["cards"] == digest(batch) and record["judge"] == name, "batch mismatch")
        marks = record["ratings"]
        require(set(marks) == {c["card"] for c in batch}, "incomplete ratings")
        ratings[name] = {}
        for card, token in zip(batch, keys, strict=True):
            mark = marks[card["card"]]
            require(mark["label"] in legacy.CLASSES and mark["reason"].strip(), "invalid review")
            for key in groups[token]:
                ratings[name][key] = mark["label"]
    return ratings


def paired(pairs, rows, field):
    counts = Counter()
    for key, pair in pairs.items():
        if not pair["requires"]:
            continue
        states = [set(pair["requires"]) <= set(rows[key + "-" + style][field]) for style in STYLES]
        counts[("neither", "casual_only", "short_only", "both")[2 * states[0] + states[1]]] += 1
    return {k: counts[k] for k in ("both", "short_only", "casual_only", "neither")}


def breakdown(rows, pairs, items):
    sample = list(rows.values())
    gold = {qid: pairs[qid.split("-")[0]] for qid in rows}
    stats = legacy.stats(sample, gold)
    stats["unknown_requested"] = sum(bool(r["requests"]) for r in sample if not gold[r["question_id"]]["requires"])
    stats["paired_refs"] = paired(pairs, rows, "cited")
    stats["paired_candidates"] = paired(pairs, rows, "sources")
    stats["extras"] = sum(len(set(r["cited"]) - set(gold[r["question_id"]]["requires"])) for r in sample)
    stats["unknown_with_citations"] = sum(bool(r["cited"]) for r in sample if not gold[r["question_id"]]["requires"])
    stats["by_style"] = {}
    for style in STYLES:
        out = Counter()
        for qid, row in rows.items():
            if not qid.endswith(style):
                continue
            refs = set(gold[qid]["requires"])
            if not refs:
                out["unknown"] += 1
                continue
            out["answerable"] += 1
            out["candidate_complete"] += refs <= set(row["sources"])
            out["citation_complete"] += refs <= set(row["cited"])
            if row["requests"]:
                out["requested"] += 1
                out["prompt_complete"] += refs <= set(prompt_refs(row, items))
        stats["by_style"][style] = dict(out)
    return stats


def summarize():
    rows = verify()
    marks = reviews(rows)
    _, items, questions, pairs = run.documents()
    different = [k for k in rows if marks["A"][k] != marks["B"][k]]
    groups = distinct(rows)
    data = dict(unique_cards=len(groups), card_disagreements=sum(keys[0] in different for keys in groups.values()),
                disagreements=different, reviews=digest(marks), versions={}, comparisons=[])
    for stage in run.REVISIONS:
        part = {qid: rows[stage + "/" + qid] for qid in questions}
        version = data["versions"][stage] = {"terminal": list(part.values())[-1]["sha256"]}
        for name, owners in (("all", "abxy"), ("dining", "ab"), ("mouse", "xy"), *[(k, k) for k in "abxy"]):
            subset = {k: v for k, v in part.items() if k[0] in owners}
            selected = {k: v for k, v in pairs.items() if k[0] in owners}
            stats = breakdown(subset, selected, items)
            stats["judgments"] = {}
            for judge, labels in marks.items():
                by_split = {}
                for split, eligible in (("answerable", True), ("unknown", False)):
                    by_split[split] = dict(Counter(labels[stage + "/" + q] for q in subset
                                                  if bool(pairs[q.split("-")[0]]["requires"]) == eligible))
                stats["judgments"][judge] = by_split
            version[name] = stats
    for qid in questions:
        left, right = (rows[stage + "/" + qid] for stage in run.REVISIONS)
        data["comparisons"].append(dict(
            id=qid, required=pairs[qid.split("-")[0]]["requires"], same_content=left["content"] == right["content"],
            same_sources=left["sources"] == right["sources"],
            same_requests=[r["messages"] for r in left["requests"]] == [r["messages"] for r in right["requests"]],
            decisions={n: [v[s + "/" + qid] for s in run.REVISIONS] for n, v in marks.items()}))
    return data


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
        result = summarize()
        target = HERE / "summary.json"
        if args.save:
            save(target, result)
        else:
            require(digest(result) == digest(read(target)), "summary mismatch")
        for stage, group in result["versions"].items():
            print(stage, json.dumps(group["all"], ensure_ascii=False))
        print("unique cards", result["unique_cards"], "digest", digest(result))

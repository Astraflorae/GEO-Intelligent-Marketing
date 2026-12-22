"""Post-hoc citation-to-sentence review of the two locked, public development runs."""
from collections import Counter
import re

from . import case_order_report, case_questions as qa

VERSION = "open-case-links-dev-1"
LABELS = ("full", "partial", "contradicts", "other", "absent", "unclear")
STOPS = re.compile(r"[。！？!?；;]")
GAP = " \t\r\n"


def adjacent(answer, marker):
    """Use a single adjacent sentence, including a sentence-final citation cluster.

    Offsets index the original answer in Python code points. Replacing only
    the strict markers by equal-length spaces keeps the offsets unambiguous.
    """
    blank = qa.MARKER.sub(lambda m: " " * len(m[0]), answer)
    left = blank.rfind("\n", 0, marker.start()) + 1
    right = blank.find("\n", marker.end())
    if right < 0:
        right = len(blank)
    before = blank[left:marker.start()].rstrip(GAP)
    center = left + len(before)
    if before and STOPS.fullmatch(before[-1]):
        # "[S1] [S2]" after a sentence belongs to that sentence, not the next.
        center -= 1
    separators = list(STOPS.finditer(blank, left, center))
    start = separators[-1].end() if separators else left
    following = STOPS.search(blank, center, right)
    end = following.end() if following else right
    while start < end and blank[start] in GAP:
        start += 1
    while end > start and blank[end - 1] in GAP:
        end -= 1
    return start, end, qa.MARKER.sub("", answer[start:end]).strip()


def occurrences(cell):
    if cell["status"] != "succeeded":
        return []
    src = {s["citation_id"]: s for s in cell["sources"]}
    qa.require(len(src) == len(cell["sources"]), "duplicate source identifier")
    out = []
    for m in qa.MARKER.finditer(cell["answer"]):
        qa.require(m[1] in src, "unmapped citation")
        s = src[m[1]]
        start, end, sentence = adjacent(cell["answer"], m)
        task = {"question": cell["question"], "sentence": sentence, "evidence": s["text"]}
        key = qa.digest([VERSION, task])[:12]
        out.append(dict(id=key, citation=m[1], start=m.start(), end=m.end(),
                        span=[start, end], source=s["id"], target=s["id"] == cell["case_id"], task=task))
    return out


def prepare(bundle):
    unique, events = {}, []
    for cell in bundle["cells"]:
        links = occurrences(cell)
        if cell["status"] == "succeeded":
            qa.require(cell["target_marker"] is any(link["target"] for link in links), "target mapping drift")
        for link in links:
            task = link.pop("task")
            qa.require(unique.setdefault(link["id"], task) == task, "task id collision")
        events.append(links)
    return dict(sorted(unique.items())), events


def validate(reader, name, tasks):
    qa.require(isinstance(reader, dict) and reader.keys() == {
        "protocol", "origin", "reader", "tasks_hash", "votes"
    }, "unexpected developer record")
    qa.require(reader["protocol"] == VERSION and reader["origin"] == "ai_development_only"
               and reader["reader"] == name and reader["tasks_hash"] == qa.digest(tasks),
               "wrong developer record or source binding")
    votes = reader["votes"]
    qa.require(isinstance(votes, dict) and votes.keys() == tasks.keys()
               and all(v in LABELS for v in votes.values()), "developer labels or coverage invalid")
    return votes


def flags(links, core):
    targets = [m["state"] for m in links if m["target"]]
    certain = [state == "full" for state in targets]
    possible = [state in ("full", "unclear", "disputed") for state in targets]
    return dict(marker=bool(targets), any_full=any(certain), any_upper=any(possible),
                all_full=bool(targets) and all(certain), all_upper=bool(targets) and all(possible),
                core_and_all=core == "P" and bool(targets) and all(certain))


MEASURES = ("marker", "any_full", "any_upper", "all_full", "all_upper", "core_and_all")


def distribution(links):
    counts = Counter(m["state"] for m in links)
    return dict(total=len(links), **{k: counts[k] for k in (*LABELS, "disputed")})


def describe(rows):
    valid = [r for r in rows if r["status"] == "succeeded"]
    links = [m for r in valid for m in r["links"]]
    return dict(planned=len(rows), valid=len(valid),
                failures=dict(Counter(r["reason"] for r in rows if r["status"] != "succeeded")),
                no_marker=sum(not r["links"] for r in valid),
                only_other=sum(bool(r["links"]) and not r["flags"]["marker"] for r in valid),
                answers={k: sum(r["flags"][k] for r in valid) for k in MEASURES},
                all_links=distribution(links), target_links=distribution([m for m in links if m["target"]]),
                core_by_support={k: dict(Counter(r["reading"]["state"] for r in valid if r["flags"][k]))
                                 for k in ("marker", "any_full", "all_full")})


def compare(rows):
    # The original design's pairing logic keys on case, wording, position,
    # number and round. Change only the outcome, never the recorded marker.
    if not any(r["text"] == "candidate" for r in rows):
        return None
    comparisons = {}
    for measure in ("marker", "any_full", "all_full", "core_and_all"):
        outcomes = [{**r, "target_marker": r["flags"][measure] if r["flags"] else None} for r in rows]
        comparisons[measure] = case_order_report.contrast(outcomes, "text")
    return comparisons


def summarize(rows):
    return dict(**describe(rows), by_text={t: describe([r for r in rows if r["text"] == t])
                                          for t in sorted({r["text"] for r in rows})},
                paired=compare(rows))


def review(bundle, first, second):
    tasks, events = prepare(bundle)
    a, b = validate(first, "a", tasks), validate(second, "b", tasks)
    rows = []
    for cell, links in zip(bundle["cells"], events, strict=True):
        for item in links:
            key = item["id"]
            item.update(a=a[key], b=b[key], state=a[key] if a[key] == b[key] else "disputed",
                        sentence=tasks[key]["sentence"], evidence=tasks[key]["evidence"])
        ok = cell["status"] == "succeeded"
        rows.append({**cell, "links": links, "flags": flags(links, cell["reading"]["state"]) if ok else None})
    rounds = {}
    for uniform, name in ((False, "mixed"), (True, "uniform")):
        current = [r for r in rows if r["uniform"] == uniform]
        cases = {}
        for case in bundle["cases"]:
            subset = [r for r in current if r["case_id"] == case["id"]]
            cases[case["id"]] = dict(**summarize(subset), wording={
                k: summarize([r for r in subset if r["kind"] == k]) for k in ("original", "paraphrase")})
        rounds[name] = dict(**describe(current), cases=cases)
    summary = dict(protocol=VERSION, run_hashes=bundle["hashes"], tasks_hash=qa.digest(tasks),
                   reviewers_hash=qa.digest([first, second]), formal_answers=0, human_reviews=0,
                   distinct=len(tasks), disputed_ids=[k for k in tasks if a[k] != b[k]],
                   combined=describe(rows), rounds=rounds)
    return summary, {**bundle, "cells": rows}

"""Descriptive within-question comparisons. A literal marker is not a support label."""
from collections import Counter, defaultdict
from math import fsum

from . import case_order as study
from . import case_questions as qa
from .evaluation_io import read_json

AXES = ("text", "position", "number", "uniform")
CONTRASTS = {
    "text": ("original", "candidate"),
    "position": ("last", 1),
    "number": ("last", 1),
    "uniform": (False, True),
}


def cell(job, response, uniform):
    ids = {s["citation_id"] for s in job["sources"]}
    target = f"S{job['number']}"
    citations = set(qa.MARKER.findall(response["answer"]))
    ok = response["status"] == "succeeded"
    return dict(**job, uniform=uniform, target_marker=(target in citations) if ok else None,
                other_marker=bool(citations & (ids - {target})) if ok else None,
                unmapped=sorted(citations - ids),
                **{k: response[k] for k in ("ordinal", "answer", "status", "reason", "usage")})


def data(first, uniform):
    rows = []
    for i, packet in enumerate((first, uniform)):
        protocol = study.verify(packet)
        qa.require(packet["plan_hash"] == (study.UNIFORM if i else study.PLAN), "switched trials")
        rows.extend(cell(j, r, bool(i)) for j, r in zip(protocol["jobs"], packet["responses"], strict=True))
    qa.require(qa.digest(first["model"]) == qa.digest(uniform["model"]), "model changed across runs")
    return dict(cases=qa.corpus(), cells=rows, hashes=[first["run_hash"], uniform["run_hash"]])


def contrast(rows, axis):
    """Keep the exact question and every other treatment fixed. Omit intermediate levels only here."""
    slots = defaultdict(dict)
    for row in rows:
        levels = tuple(len(row["sources"]) if k == "last" else k for k in CONTRASTS[axis])
        if row[axis] not in levels:
            continue
        key = (row["case_id"], row["kind"], *(row[k] for k in AXES if k != axis))
        side = levels.index(row[axis])
        qa.require(side not in slots[key], "duplicate cell")
        slots[key][side] = row
    if axis == "text" and all(1 not in pair for pair in slots.values()):
        return None
    qa.require(slots and all(set(pair) == {0, 1} for pair in slots.values()), "unmatched contrast")
    patterns = Counter()
    changed = 0
    changes = []
    for a, b in ((pair[0], pair[1]) for pair in slots.values()):
        x, y = a["target_marker"], b["target_marker"]
        if None in (x, y):
            patterns["both_missing" if x is y else "left_missing" if x is None else "right_missing"] += 1
            continue
        key = "both" if x and y else "neither" if not (x or y) else "gain" if y else "loss"
        patterns[key] += 1
        changed += a["answer"] != b["answer"]
        if x != y:
            changes.append(dict(kind=a["kind"], left=a["ordinal"], right=b["ordinal"], event=key))
    n = sum(patterns[k] for k in ("both", "neither", "gain", "loss"))
    return dict(planned=len(slots), valid=n, both=patterns["both"], neither=patterns["neither"],
                gain=patterns["gain"], loss=patterns["loss"], answer_changed=changed,
                difference_pp=(patterns["gain"] - patterns["loss"]) * 100 / n if n else None,
                left_missing=patterns["left_missing"], right_missing=patterns["right_missing"],
                both_missing=patterns["both_missing"], transitions=changes)


def describe(rows):
    ok = [r for r in rows if r["status"] == "succeeded"]
    return dict(planned=len(rows), valid=len(ok), failures=dict(Counter(r["reason"] for r in rows
                if r["status"] != "succeeded")), target=sum(r["target_marker"] for r in ok),
                other=sum(r["other_marker"] for r in ok), unmapped=sum(bool(r["unmapped"]) for r in ok),
                no_marker=sum(not (r["unmapped"] or r["other_marker"] or r["target_marker"]) for r in ok),
                pairs={axis: contrast(rows, axis) for axis in ("text", "position", "number")})


def overlap(rows):
    old = qa.verify(read_json(qa.BASE / "case_answers.json"))
    qa.require(old["run_hash"] == qa.RUN_HASH, "historical release drift")
    by_hash = {r["prompt_hash"]: r for r in rows}
    grouped = defaultdict(list)
    for r in old["responses"]:
        grouped[r["prompt_hash"]].append(r)
    checks = []
    for key, previous in grouped.items():
        current = by_hash.get(key)
        if current:
            valid = all(r["status"] == "succeeded" for r in [*previous, current])
            checks.append(dict(ordinal=current["ordinal"], historical=[r["ordinal"] for r in previous],
                               identical=all(r["answer"] == current["answer"] for r in previous) if valid else None))
    return dict(old_prompts=len(grouped), matches=len(checks), compared=sum(c["identical"] is not None for c in checks),
                identical=sum(c["identical"] is True for c in checks), cells=checks)


def summary(bundle):
    report = dict(run_hashes=bundle["hashes"], formal_answers=0, cases={}, runs={})
    for case in bundle["cases"]:
        key = case["id"]
        pool = [r for r in bundle["cells"] if r["case_id"] == key]
        description = dict(punctuation=contrast(pool, "uniform"))
        for uniform, run in ((False, "mixed"), (True, "uniform")):
            rows = [r for r in pool if r["uniform"] == uniform]
            description[run] = dict(all=describe(rows), **{
                kind: describe([r for r in rows if r["kind"] == kind]) for kind in ("original", "paraphrase")})
        report["cases"][key] = description
    for uniform, run in ((False, "mixed"), (True, "uniform")):
        cells = [r for r in bundle["cells"] if r["uniform"] == uniform]
        usage = [r["usage"] for r in cells]
        tokens = {k: sum(u[k] for u in usage) if all(u[k] is not None for u in usage) else None
                  for k in ("input_tokens", "output_tokens")}
        report["runs"][run] = dict(planned=len(cells), valid=sum(r["status"] == "succeeded" for r in cells),
                                   historical=overlap(cells), latency_ms=round(fsum(u["latency_ms"] for u in usage), 3),
                                   cost_cny=sum(u["cost_cny"] for u in usage), **tokens)
    return report

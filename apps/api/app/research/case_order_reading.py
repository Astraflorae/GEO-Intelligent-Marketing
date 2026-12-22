"""Developer review of the response body, separated from machine-counted citation events."""
from collections import Counter

from . import case_order as study
from . import case_questions as qa
from .manifest import canonical_hash as digest

VERSION = "open-case-dev-reading-1"
LABELS = ("P", "E", "I")


def item(job, result):
    body = qa.MARKER.sub("", result["answer"]).strip()
    return dict(id=digest([VERSION, job["case_id"], job["kind"], body])[:12], case=job["case_id"],
                kind=job["kind"], question=job["question"], body=body)


def tasks(packets):
    pool = {}
    for packet in packets:
        plan = study.verify(packet)
        for job, result in zip(plan["jobs"], packet["responses"], strict=True):
            if result["status"] == "succeeded":
                row = item(job, result)
                qa.require(pool.setdefault(row["id"], row) == row, "ambiguous reading id")
    return dict(sorted(pool.items()))


def labels(data, required):
    qa.require(set(data) == {"version", "origin", "reader", "judgments"} and data["version"] == VERSION
               and data["origin"] == "ai_development_only" and data["reader"] in ("a", "b"),
               "unrecognized review type")
    rows = data["judgments"]
    qa.require(isinstance(rows, dict) and rows.keys() == required.keys() and all(x in LABELS for x in rows.values()),
               "review coverage or label invalid")
    return rows


def review(packets, bundle, readers):
    required = tasks(packets)
    qa.require([r["reader"] for r in readers] == ["a", "b"], "two separate developer readings required")
    left, right = [labels(r, required) for r in readers]
    rows = []
    for cell in bundle["cells"]:
        if cell["status"] == "succeeded":
            key = item(cell, cell)["id"]
            a, b = left[key], right[key]
            state = a if a == b else "disputed"
        else:
            key = a = b = None
            state = "failed"
        rows.append(dict(id=key, a=a, b=b, state=state, **{k: cell[k] for k in
                         ("case_id", "kind", "text", "position", "number", "ordinal", "uniform", "target_marker")}))
    cases = {}
    for case in bundle["cases"]:
        groups = {}
        for row in rows:
            if row["case_id"] != case["id"]:
                continue
            group = ("uniform" if row["uniform"] else "mixed") + "_" + row["text"]
            tally = groups.setdefault(group, dict(all=Counter(), with_target_marker=Counter()))
            tally["all"][row["state"]] += 1
            if row["target_marker"]:
                tally["with_target_marker"][row["state"]] += 1
        cases[case["id"]] = groups
    return dict(version=VERSION, origin="ai_development_only", human_reviews=0, distinct=len(required),
                disputed_ids=[k for k in required if left[k] != right[k]], cases=cases, cells=rows,
                reader_hashes=[digest(v) for v in readers])

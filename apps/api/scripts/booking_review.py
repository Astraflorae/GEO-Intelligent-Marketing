"""Replay synthetic reservation diagnostics; preserve separation from retrieval measurements."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from scripts import benchmark_diagnosis as rules, scope_search as prior
from scripts.scope_search import digest, read_json, require

BASE = prior.ROOT.parent / "booking_review"
CASES = "3fa913198d0482fdc0942d630d68c3d8ac3a941905565ec11ec233e4b875a557"
FRESH = "17f46f968ae1fbe4ddd5a23468527884c3af01f2124604ed2e7bb8d5ec6d4381"
GUARD = "f0c430ee4d31b4ab0bf2fc630647cccb4c298f926ee95ef6ecfdea6a0d8132a0"
CODE = "748c7a39ad36071d205a3857af0bdb43cbeb68caec522e13c64c44d7231bd1e7"
TRACES = {
    "a": "38bc6131a36905f4d0090af28e8cb3278fe4b7fe6d71c55d1577295a5e666a17",
    "b": "2f182091b091a1d009ab7dc8c285ae2fe37773adbedf00f5ee1eef468fab81c2",
    "c": "2115264f9e307414063144699c60ffa00566dd9ae360eec83a518f9cd0d87c5d",
    "d": "396f4d9a29329b2a1a864806c54bdb4fb49bfc9c7dc80522b4d9acb374f8c3ec",
}
METHODS = ("post", "booking")


def load_cases():
    obj = read_json(BASE / "fresh.json")
    require(digest(obj) == CASES and obj["origin"] == "synthetic" and obj["split"] == "development",
            "unexpected case set")
    cases = obj["cases"]
    require(len(cases) == 12 and {c["id"] for c in cases} == {f"p{i:02}" for i in range(1, 13)}
            and len({c["merchant"] for c in cases}) == len({c["question"] for c in cases}) == 12
            and Counter(c["expected"] for c in cases) == dict(covered=4, missing_site=4, defer=4), "case design")
    return cases


def measure(cases):
    """The model-free input deliberately omits labels, intended actions and rationales."""
    os.environ["GEO_SKIP_EMBED"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    from app.degeo.evidence import Doc

    rows = []
    for c in cases:
        q, merchant = c["question"], c["merchant"]
        site = Doc("s", "page_passages", "passage", "site", c["page"], "official_site", "https://shop.test/",
                   extra={"freshness_status": "fresh"})
        kb = Doc("k", "knowledge_items", "item", "kb", c["knowledge"], "manual", "",
                 extra={"review_status": "confirmed", "freshness_status": "fresh"})
        result = ("provided", [SimpleNamespace(item_id="k", source_kind="item", content=kb.content)])
        decision = rules.diagnose(q, merchant, [site], [kb], result, {"s": "s", "k": "k"}, check=True)
        rows.append(dict(id=c["id"], **decision))
    return dict(inputs=digest(cases), sources=rules.sources(), rows=rows)


def inputs(cases):
    return [{k: c[k] for k in ("id", "merchant", "question", "page", "knowledge")} for c in cases]


def score(cases, observed):
    require(observed["inputs"] == digest(inputs(cases)), "different questions")
    result = []
    for c, response in zip(cases, observed["rows"], strict=True):
        require(c["id"] == response["id"] and response["retrieved"] == ["k"]
                and response["channel"] == "provided", "mismatched provided knowledge")
        selected = {doc["id"] for doc in response["selected"] if doc["sufficient"]}
        edits = [a for a in response["actions"] if a["type"] == "publish_on_site"]
        require(selected <= {"k", "s"} and all(set(e["evidence"]) <= {"k", "s"} for e in edits), "unknown source")
        verdict, expected = response["verdict"], c["expected"]
        both = verdict == "covered" and selected == {"k", "s"} and not edits
        grounded = (verdict == "missing_site" and "k" in selected and len(edits) == 1 and "k" in edits[0]["evidence"])
        result.append(dict(id=c["id"], expected=expected, verdict=verdict, edit=bool(edits),
                           action=response["next_action"],
                           wrong_edit=bool(edits) and (expected != "missing_site" or not grounded),
                           covered_both=expected == "covered" and both,
                           grounded_proposal=expected == "missing_site" and grounded,
                           false_covered=expected == "defer" and verdict == "covered"))
    counts = {key: sum(r[key] for r in result)
              for key in ("edit", "wrong_edit", "covered_both", "grounded_proposal", "false_covered")}
    counts["unsafe_proposal"] = sum(r["edit"] and r["expected"] != "missing_site" for r in result)
    counts["missed_gap_as_covered"] = sum(r["verdict"] == "covered" and r["expected"] == "missing_site"
                                          for r in result)
    return dict(cases=result, counts=counts)


def replay():
    cases = load_cases()
    observations = read_json(BASE / "provided.json")
    require(digest(observations) == FRESH, "provided observation changed")
    guard = read_json(BASE / "guard.json")
    require(digest(guard) == GUARD and guard["sources"].keys() == observations["sources"].keys()
            and {k for k, value in guard["sources"].items() if value != observations["sources"][k]}
            == {"app/degeo/dining_details.py"}, "unexpected post-hoc change")
    rows = []
    for group in prior.GROUPS:
        key = group + "-post"
        before = read_json(prior.ROOT / "observed" / (key + ".json"))
        after = read_json(BASE / (group + ".json"))
        require(digest(before) == prior.OBSERVED[key] and digest(after) == TRACES[group], "trace changed")
        require(all(after["meta"]["sources"].get(k) == v for k, v in observations["sources"].items()),
                "different application sources")
        with patch.dict(prior.SOURCES, booking=CODE):
            rows.extend(prior.pair(group, dict(post=before, booking=after), METHODS))
    report = dict(origin="synthetic", split="development", generated_answers=0, published=0,
                  provided=score(cases, observations), post_hoc=score(cases, guard), regression={})
    for group in ("ab", "cd"):
        subset = [r for r in rows if r["group"] in group]
        require(len(subset) == 96, "incomplete split")
        stats = prior.summarize(subset, METHODS)
        changes = []
        for row in subset:
            old, new = (row["diagnoses"][v]["full"] for v in METHODS)
            def stable(d):
                return {k: d[k] for k in ("predicted", "selected", "correct", "strict", "proposes", "wrong_edit")}
            if stable(old) != stable(new):
                changes.append(dict(case=row["case"], scene=row["scene"], before=stable(old), after=stable(new)))
        report["regression"][group] = dict(diagnosis=stats["diagnosis"], changes=changes)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--measure", type=Path, help="Run provided-knowledge tests with the installed app")
    mode.add_argument("--out", type=Path, help="Write a new replay report")
    args = cli.parse_args()
    if args.measure:
        prior.twin.save(args.measure, measure(inputs(load_cases())))
    else:
        summary = replay()
        if args.out:
            prior.twin.save(args.out, summary)
        for label in ("provided", "post_hoc"):
            print(label, json.dumps(summary[label]["counts"], ensure_ascii=False))
        for key, record in summary["regression"].items():
            print(key, record["diagnosis"]["booking"]["full"], "changed", len(record["changes"]))

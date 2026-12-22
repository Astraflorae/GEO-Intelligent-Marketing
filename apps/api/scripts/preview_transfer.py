"""Recompute the first two-sector preview trial and paired development regressions."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from scripts import booking_review as bookings, scope_search as study
from scripts.scope_search import digest, require, read_json

ROOT = bookings.BASE.parent / "preview_transfer"
INPUTS = {
    "dining": "63ca7866259cfde3fd0103f9ad543e9a5451035fe12f79d91ed8001174343e2e",
    "mouse": "cfbd1becdf392c9825452ddca6a5182d6439de1e0160f8ef72811d1367d9910e",
}
OBSERVED = {
    "before": "7a101c0186f68d99e9b93cce37af4334cf96eb1425408550a5e9ea42ea3bf657",
    "trial": "df2d026bdba9b993783e0167b08c6a559c1dad30273ee87d5186a533ba17a643",
    "display": "dd6d63249548a0a791455e0434fb193d287e63cb15bedb58fa0562770d17fd5f",
    "a": "ab361d946a3d09bd7651a6852ea10a2dc4dd26f2d00b3acc53899f06bca2e80f",
    "b": "87b3888bdeaab12670586636cb838f8191b81dd0ecea30b7deb5ac94617ac3fb",
    "c": "34c67c6e478a2f046bed27061d61295580b9e57e8e4817d7fecd2e4e0da2be28",
    "d": "4c6f7048b60f86127da855094cdcbbfcaa751f6d978c002c50e2afdf8ac4d326",
}
CODE = "81dff80fc0fa8671c086f4f805477579717094a74306a363a002aff504ea343f"
METHODS = ("booking", "preview")


def load_input(sector):
    packet = read_json(ROOT / (sector + ".json"))
    require(digest(packet) == INPUTS[sector] and packet["origin"] == "synthetic" and
            packet["split"] == "development", "case source changed")
    cases = packet["cases"]
    require(len(cases) == 12 and Counter(r["expected"] for r in cases) == dict(covered=4, missing_site=4, defer=4),
            "incomplete synthetic cohort")
    return cases


def cases():
    groups = {"seen_reservations": bookings.load_cases(), **{name: load_input(name) for name in INPUTS}}
    rows = [c for portion in groups.values() for c in portion]
    require(all(len({r[key] for r in rows}) == 36 for key in ("question", "merchant", "id")), "overlap")
    return groups, rows


def sealed(key):
    obj = read_json(ROOT / f"{key}.json")
    require(digest(obj) == OBSERVED[key], "changed observation " + key)
    return obj


def measure(items, check_display):
    """Optional fresh measurement in a full trusted local installation. Supply no labels."""
    observation = bookings.measure(items)
    if not check_display:
        return observation, None
    from app.degeo.preview import PreviewIn, preview
    views = []
    for c in items:
        form = PreviewIn(merchant_id="00000000-0000-4000-8000-000000000036",
                         **{k: c[k] for k in ("question", "page", "knowledge")})
        views.append(dict(id=c["id"], **preview(form, c["merchant"])))
    return observation, views


def verify_display(obs, views):
    for row, view in zip(obs["rows"], views, strict=True):
        edits = [a for a in row["actions"] if a["type"] == "publish_on_site"]
        require(row["id"] == view["id"] and row["verdict"] == view["verdict"]
                and row["conflict"] == view["conflict"] and bool(edits) == view["proposes_change"],
                "preview decision disagrees")
        for label, field in (("k", "knowledge"), ("s", "site")):
            supported = any(d["id"] == label and d["sufficient"] for d in row["selected"])
            require(supported == view[field]["sufficient"], "preview evidence disagrees")


def judge(cases, observations):
    scored = bookings.score(cases, observations)["cases"]
    for item, evidence in zip(scored, observations["rows"], strict=True):
        hold = (item["expected"] == "defer" and not item["edit"] and item["action"] == "abstain"
                and item["verdict"] in ("theme_only", "insufficient"))
        # booking_review used this field only for deferred cases. Include
        # missed gaps as well, consistently with the preview protocol.
        item["false_covered"] = item["expected"] != "covered" and item["verdict"] == "covered"
        item["correct"] = bool(hold or item["covered_both"] or item["grounded_proposal"])
        found = {m["id"] for m in evidence["selected"] if m["sufficient"]}
        edits = [a for a in evidence["actions"] if a["type"] == "publish_on_site"]
        item["ungrounded"] = sum("k" not in found or "k" not in a["evidence"] for a in edits)
    return {r["id"]: r for r in scored}


def provided_group(group, scores):
    selected = [scores[c["id"]] for c in group]
    return dict(n=len(selected), hit=sum(r["correct"] for r in selected),
                covered=sum(r["covered_both"] for r in selected),
                proposed=sum(r["grounded_proposal"] for r in selected),
                deferred=sum(r["correct"] and r["expected"] == "defer" for r in selected),
                abstained=sum(r["action"] == "abstain" for r in selected),
                wrong_edit=sum(r["edit"] and r["expected"] != "missing_site" for r in selected),
                false_covered=sum(r["false_covered"] for r in selected),
                ungrounded=sum(r["ungrounded"] for r in selected), cases=selected)


def transitions(ids, old, new):
    return dict(improved=[k for k in ids if not old[k] and new[k]], regressed=[k for k in ids if old[k] and not new[k]])


def compare(groups, scores):
    result = {}
    for name, group in groups.items():
        result[name] = {k: provided_group(group, v) for k, v in scores.items()}
        correct = [{key: r["correct"] for key, r in s.items()} for s in scores.values()]
        result[name].update(transitions([c["id"] for c in group], *correct))
    return result


def regression(trial):
    all_rows = []
    for g in study.GROUPS:
        before = read_json(bookings.BASE / f"{g}.json")
        after = sealed(g)
        require(digest(before) == bookings.TRACES[g], "prior trace changed")
        require(all(after["meta"]["sources"].get(k) == v for k, v in trial["sources"].items()), "source mismatch")
        with patch.dict(study.SOURCES, booking=bookings.CODE, preview=CODE):
            all_rows.extend(study.pair(g, dict(booking=before, preview=after), METHODS))
    return summarize_regression(all_rows, METHODS)


def summarize_regression(all_rows, methods):
    summary = {}
    for pair in ("ab", "cd"):
        rows = [r for r in all_rows if r["group"] in pair]
        require(len(rows) == 96, "scene count")
        summary[pair] = study.summarize(rows, methods)
        correct = [{r["case"] + "/" + r["scene"]: r["diagnoses"][v]["full"]["strict"] for r in rows}
                   for v in methods]
        summary[pair].update(transitions(list(correct[0]), *correct))
    return summary


def replay():
    groups, rows = cases()
    obs = {k: sealed(k) for k in ("before", "trial")}
    previous = read_json(bookings.BASE / "guard.json")
    require(digest(previous) == bookings.GUARD and obs["before"]["sources"] == previous["sources"]
            and obs["before"]["rows"][:12] == previous["rows"], "wrong baseline")
    verify_display(obs["trial"], sealed("display"))
    scores = {k: judge(rows, v) for k, v in obs.items()}
    return dict(origin="synthetic", split="development", formal_answers=0, published=0,
                provided=compare(groups, scores), regression=regression(obs["trial"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--measure", type=Path, help="New folder for current local application outputs")
    args = parser.parse_args()
    result = replay()
    if args.measure:
        groups, rows = cases()
        obs, views = measure(bookings.inputs(rows), True)
        verify_display(obs, views)
        metrics = compare(groups, {"trial": judge(rows, sealed("trial")), "current": judge(rows, obs)})
        args.measure.mkdir(exist_ok=False, parents=True)
        for name, data in (("observed", obs), ("display", views), ("same_inputs", metrics)):
            study.twin.save(args.measure / (name + ".json"), data)
    if args.out:
        study.twin.save(args.out, result)
    for name, scope in result["provided"].items():
        print(name, *(scope[k]["hit"] for k in ("before", "trial")), "of", scope["trial"]["n"])
    for name, scope in result["regression"].items():
        print(name, *(scope["diagnosis"][k]["full"]["strict"] for k in METHODS), "of", scope["n"])


if __name__ == "__main__":
    main()

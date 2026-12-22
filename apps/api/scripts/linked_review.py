"""Audit first decisions, proposed drafts, reversions and revoked references independently."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import preview_followup as earlier
from scripts.preview_transfer import bookings, digest, require, read_json
from scripts.twin_run import save

ROOT = earlier.ROOT.parent / "linked_review"
INPUTS = {
    "dining": "1cff529202ff2f927fca3f32597fbb625d6c880a305140014e1da86a54177b17",
    "mouse": "14157c48b83557464e7778a6f4a86bf82e507dc0e9cf7a492458d855583941b7",
}
PAGES = ("gap", "conflict", "covered")
EXPECTED = dict(gap="missing_site", conflict="defer", covered="covered")


def inputs():
    seen, second, _, old = earlier.cases()
    fresh, key = [], {}
    for sector, checksum in INPUTS.items():
        data = read_json(ROOT / (sector + ".json"))
        require(checksum == digest(data) and data["split"] == "development"
                and data["origin"] == "synthetic" and len(data["cases"]) == 4, "unexpected material")
        for i, item in enumerate(data["cases"]):
            for j in range(3):
                page = PAGES[(i + j) % 3]
                qid = f"x{1+len(fresh):02d}"
                fresh.append(dict(id=qid, merchant=item["merchant"], question=item["question"],
                                  page=item[page], knowledge=item["knowledge"],
                                  industry="餐饮" if sector == "dining" else "零售",
                                  kind="contact" if sector == "dining" else "products"))
                key[qid] = dict(case=item["id"], sector=sector, condition=page, expected=EXPECTED[page])
    require(all(len({r[k] for r in old + fresh}) == 56 for k in ("question", "merchant")), "unexpected overlap")
    return {**seen, **second}, old, fresh, key


def measure(previous, dest):
    from scripts.linked_observe import collect
    _, old, fresh, _ = inputs()
    collect(previous, dest, bookings.inputs(old), fresh)


OBSERVED = {
    "old": "7a95e64e7583df221fc211cbb9f813631fdbc77de699e102d3870bb6f4f41265",
    "trial": "c305b226c850480830da731874b6ac4fe3bb7864cfb18931952621c963251143",
    "linked": "0b7f1dc3ada011317f2f911cfbda3e12f7c6d23b1a30e34d6d55b6c217c5190a",
    "post": "465d8a0f967a0e11b670dac91e6961a9699ba67b2631bd55f28ed48315690ce4",
    "post-linked": "d85118cdc4f0b303dca584f28b7ebda2185b7aa7d8aeeb069aa4fa37dd925c89",
}


def sealed(label):
    packet = read_json(ROOT / "observed" / (label + ".json"))
    require(digest(packet) == OBSERVED[label], "edited observation " + label)
    return packet


def decision(view):
    return dict(verdict=view["verdict"], site=view["site"]["sufficient"], knowledge=view["knowledge"]["sufficient"],
                conflict=view["conflict"], propose=view["proposes_change"])


def hit(d, condition):
    if condition == "conflict":
        return d["conflict"] and not d["propose"]
    if d["conflict"]:
        return False
    if condition == "gap":
        return d["verdict"] == "missing_site" and d["knowledge"] and not d["site"] and d["propose"]
    return d["verdict"] == "covered" and d["knowledge"] and d["site"] and not d["propose"]


def manual(packet, old, fresh, key):
    observed, views = packet["obs"], packet["views"]
    earlier.first.verify_display(observed, views)
    questions = old + [dict(row, expected=key[row["id"]]["expected"]) for row in fresh]
    scored = earlier.first.judge(questions, observed)
    results = {}
    for view in views[len(old):]:
        qid = view["id"]
        condition = key[qid]["condition"]
        d = decision(view)
        # Compare explicit conflict recognition, not reward abstention alone.
        correct = hit(d, condition) if condition == "conflict" else scored[qid]["correct"]
        results[qid] = dict(d, correct=correct)
    return scored, results


def linked_outcome(case, observation, condition):
    require(case["id"] == observation["id"], "unexpected order")
    info = observation
    original = info["original"]
    for phase in ("original", "draft", "restored", "revoked"):
        response = info[phase]
        text = case["page"] + (case["knowledge"] if phase == "draft" else "")
        request = dict(merchant_id=info["merchant_id"], knowledge=info["knowledge"], passage=info["passage"],
                       question=case["question"], page=text)
        require(response["payload_hash"] == digest(request), "different input, source or version")
        if phase == "revoked":
            continue
        body = response["body"]
        require(response["status"] == 200 and body["merchant_id"] == info["merchant_id"]
                and body["knowledge_revision"] == info["knowledge"]["revision"]
                and body["passage_revision"] == info["passage"]["revision"]
                and body["page_origin"] == ("draft" if phase == "draft" else "captured"),
                "wrong source or missing observation")
    initial = decision(original["body"])
    draft = decision(info["draft"]["body"])
    before = {**original["body"], "checked_at": None}
    restored = {**info["restored"]["body"], "checked_at": None}
    return dict(linked=dict(initial, correct=hit(initial, condition)), draft=draft,
                restored=restored == before, revoked=info["revoked"]["status"] == 409)


def linked_records(data, fresh, key, source):
    require(data["inputs"] == digest(fresh) and data["sources"] == source, "wrong study inputs or code")
    refs, output = {}, {}
    for case, observation in zip(fresh, data["rows"], strict=True):
        qid = case["id"]
        owner = key[qid]["case"]
        identity = (observation["merchant_id"], observation["knowledge"]["id"], observation["knowledge"]["revision"])
        require(refs.setdefault(owner, identity) == identity, "knowledge changed within group")
        output[qid] = linked_outcome(case, observation, key[qid]["condition"])
    require(len({v[0] for v in refs.values()}) == 8 and len({r["passage"]["id"] for r in data["rows"]}) == 24,
            "duplicate merchant or page")
    return output


def totals(rows, mode):
    part = lambda kind: [row for row in rows if row["condition"] == kind]
    counts = {k: sum(row[mode]["correct"] for row in part(k)) for k in PAGES}
    all_three = [c for c in sorted({row["case"] for row in rows})
                 if all(row[mode]["correct"] for row in rows if row["case"] == c)]
    return dict(n=len(rows), hit=sum(counts.values()), by_condition=counts, all_three=all_three,
                passive_conflict=sum(not r[mode]["conflict"] and not r[mode]["propose"] and
                                     r[mode]["verdict"] in {"theme_only", "insufficient"} for r in part("conflict")),
                wrong_edit=sum(r[mode]["propose"] and r["condition"] != "gap" for r in rows),
                false_coverage=sum(r[mode]["verdict"] == "covered" and r["condition"] != "covered" for r in rows))


def summarize(rows):
    require(len(rows) == 12 and all(sum(r["condition"] == k for r in rows) == 4 for k in PAGES), "incomplete group")
    conflicts = [r for r in rows if r["condition"] == "conflict"]
    gaps = [r for r in rows if r["condition"] == "gap"]
    return dict(**{m: totals(rows, m) for m in ("old", "trial", "linked")},
                different=[r["id"] for r in rows if r["trial"] != r["linked"]],
                gap_draft_covered=sum(hit(r["draft"], "covered") for r in gaps),
                conflict_draft_identified=sum(hit(r["draft"], "conflict") for r in conflicts),
                conflict_draft_false_covered=sum(r["draft"]["verdict"] == "covered" for r in conflicts),
                conflict_draft_wrong_edit=sum(r["draft"]["propose"] for r in conflicts),
                restored=sum(r["restored"] for r in rows), revoked=sum(r["revoked"] for r in rows))


def score(before, candidate, linked):
    groups, old, fresh, key = inputs()
    original = earlier.sealed("guard")
    require(before["obs"]["sources"] == original["sources"]
            and before["obs"]["rows"][:len(old)] == original["rows"], "baseline does not reproduce")
    previous, baseline = manual(before, old, fresh, key)
    new, supplied = manual(candidate, old, fresh, key)
    stored = linked_records(linked, fresh, key, candidate["obs"]["sources"])
    result = dict(origin="synthetic", split="development", formal_answers=0, published=0,
                  seen=earlier.first.compare(groups, {"old": previous, "current": new}), sectors={})
    for sector in INPUTS:
        rows = [dict(id=k, **info, old=baseline[k], trial=supplied[k], **stored[k])
                for k, info in key.items() if info["sector"] == sector]
        result["sectors"][sector] = dict(summarize(rows), cases=rows)
    return result


def replay():
    return score(*(sealed(k) for k in ("old", "trial", "linked")))


def post_hoc():
    return score(sealed("old"), sealed("post"), sealed("post-linked"))


def case_text():
    inputs()
    return {c["id"]: c for sector in INPUTS for c in read_json(ROOT / (sector + ".json"))["cases"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, help="Recomputed decisions, split by observation stage")
    cli.add_argument("--html", type=Path)
    cli.add_argument("--measure", type=Path, help="Collect the installed application into a new directory")
    args = cli.parse_args()
    result = dict(first=replay(), post_hoc=post_hoc())
    summaries = result.copy()
    if args.measure:
        measure(None, args.measure)
        current = score(sealed("old"), read_json(args.measure / "trial.json"), read_json(args.measure / "linked.json"))
        save(args.measure / "scores.json", current)
        summaries["new_run"] = current
    if args.out:
        save(args.out, result)
    if args.html:
        from app.research.linked_view import render
        html = render(result["first"], result["post_hoc"], case_text())
        with args.html.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(html)
    for stage, packet in summaries.items():
        for sector, stats in packet["sectors"].items():
            print(stage, sector, "linked", stats["linked"]["hit"], "of", stats["linked"]["n"],
                  "restored", stats["restored"], "revoked", stats["revoked"])


if __name__ == "__main__":
    main()

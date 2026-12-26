"""Independently recompute which booking questions transfer to unfamiliar wording."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import linked_review as lr
from scripts.preview_transfer import bookings, digest, read_json, require, verify_display, judge
from scripts.twin_run import save

ROOT = lr.ROOT.parent / "call_transfer"
SOURCES = ("9f3a94bdb9db2a80de5e0da850e78cb2424a4c7fb9e09d560dd91d808b171fa9",
           "38d3836535b0f3c4c6f80737b3a05b9c18d282642e9823408fb9e61fc59de33a")
INPUTS = dict(a="c78c7f3b2a6532afd854ffc355f08980a079b12f8403d26659745f8826350cb3",
              b="57460e33d8056e77236d33587781e09e2a03dba64181dd0d25dd05ab5ab53007")
KINDS = ("gap", "conflict", "covered", "ambiguous")


def inputs():
    _, earlier, known, _ = lr.inputs()
    used = bookings.inputs(earlier + known)
    cases, key, items = {}, {}, []
    for group, checksum in INPUTS.items():
        records = read_json(ROOT / f"{group}.json")
        require(digest(records) == checksum and len(records) == 4, "changed questions")
        for i, r in enumerate(records, 1):
            case = r["id"]
            require(case == f"{group}{i:02}" and len(set(r[k] for k in KINDS)) == 4, "invalid case")
            cases[case] = r
            for pos in range(4):
                kind = KINDS[(pos + i) % 4]
                ident = f"u{len(items)+1:02}"
                items.append(dict(id=ident, merchant=r["merchant"], question=r["question"], page=r[kind],
                                  knowledge=r["knowledge"], kind="contact", industry="餐饮"))
                key[ident] = dict(case=case, condition=kind)
    for field in ("merchant", "question"):
        prior = {c[field] for c in used}
        current = {c[field] for c in items}
        require(len(current) == 8 and not prior & current, "repeated material")
    return used, cases, items, key


def observe(previous, dest):
    from scripts.linked_observe import collect
    used, _, items, _ = inputs()
    collect(previous, dest, used, items)


OBSERVED = dict(old="d200d294b2e94aa4b95477a1d0a9416188b370e9ccf69bd28856acca7b33628f",
                trial="2d65d4bdb20e5b7216c11a41f6970033e41f92e286d7f761d711fc9ffb716cad",
                linked="38bca91eb07c70fba4f31927fb7ed3b98ac29b0cd173ab1f55ea2e222e32d591",
                wording="07ee46941e917bb615abfefbdcc07049933eac7f4198fce5d8a8cbcdc87ba4db")


def sealed(version):
    packet = read_json(ROOT / "observed" / f"{version}.json")
    require(digest(packet) == OBSERVED[version], "edited observation " + version)
    return packet


def correct(row, kind):
    require(kind in KINDS, "unknown condition")
    if kind == "ambiguous":
        return not row["conflict"] and not row["propose"] and row["verdict"] in ("theme_only", "insufficient")
    return lr.hit(row, kind)


def validate(packet, items, source, *, prior_count=0):
    obs, views = packet["obs"], packet["views"]
    require(digest(obs["sources"]) == source and obs["inputs"] == digest(bookings.inputs(items)),
            "changed code or wording")
    verify_display(obs, views)
    decisions = {}
    # The historical mouse block and new calls both use u01..u12.
    # Preserve all recorded IDs and namespace the predeclared history block.
    for pos, (item, view, trace) in enumerate(zip(items, views, obs["rows"], strict=True)):
        uid = ("prior/" if pos < prior_count else "") + item["id"]
        require(uid not in decisions and item["id"] == view["id"] and trace["channel"] == "provided"
                and trace["retrieved"] == ["k"], "unexpected item")
        decisions[uid] = lr.decision(view)
        if decisions[uid]["propose"]:
            require(any("k" in a["evidence"] and a["type"] == "publish_on_site" for a in trace["actions"]),
                    "proposal without knowledge")
    return decisions


def linked(packet, cases, items, key, source):
    require(packet["inputs"] == digest(items) and packet["sources"] == source, "unpaired linked data")
    identities, pages, output = {}, set(), {}
    for item, obs in zip(items, packet["rows"], strict=True):
        uid = item["id"]
        case, condition = key[uid]["case"], key[uid]["condition"]
        identity = (obs["merchant_id"], obs["knowledge"]["id"], obs["knowledge"]["revision"])
        require(identities.setdefault(case, identity) == identity, "knowledge changed during comparison")
        pages.add(obs["passage"]["id"])
        record = lr.linked_outcome(item, obs, condition)
        record["linked"]["correct"] = correct(record["linked"], condition)
        output[uid] = record
    require(set(identities) == set(cases) and len({i[0] for i in identities.values()}) == 8
            and len(pages) == len(items) == 32, "unexpected merchant or page sharing")
    return output


def summarize(rows, field):
    sets = {r["case"] for r in rows}
    require(len(rows) == len(sets)*4 and all({r["condition"] for r in rows if r["case"] == i}
                                             == set(KINDS) for i in sets), "missing page")
    hits = {k: {r["case"] for r in rows if r["condition"] == k and r[field]["correct"]} for k in KINDS}
    wrong = {k: sum(r["condition"] == k and r[field]["propose"] for r in rows) for k in KINDS[1:]}
    return dict(n=len(rows), by_kind={k: len(v) for k, v in hits.items()},
                clear_complete=sorted(set.intersection(*(hits[k] for k in KINDS[:3]))),
                complete=sorted(set.intersection(*hits.values())), wrong_edit=sum(wrong.values()),
                wrong_edit_by_kind=wrong, knowledge=sum(r[field]["knowledge"] for r in rows),
                site=sum(r[field]["site"] for r in rows),
                plain_holds=sum(correct(r[field], "ambiguous") for r in rows))


def paired(rows):
    questions = {}
    for name in sorted({r["case"] for r in rows}):
        part = [r for r in rows if r["case"] == name]
        counts = {field: sum(r[field]["correct"] for r in part) for field in ("old", "trial", "linked")}
        delta = counts["trial"] - counts["old"]
        questions[name] = dict(**counts, outcome="win" if delta > 0 else "loss" if delta < 0 else "tie",
                               gained=[r["condition"] for r in part if r["trial"]["correct"] and not r["old"]["correct"]],
                               lost=[r["condition"] for r in part if r["old"]["correct"] and not r["trial"]["correct"]])
    return dict(questions=questions, **{k: sum(r["outcome"] == k for r in questions.values())
                                        for k in ("win", "tie", "loss")})


def evaluate(old, trial, stored, *, frozen=False):
    used, cases, fresh, key = inputs()
    source = digest(trial["obs"]["sources"])
    if frozen:
        require(source == SOURCES[1], "different application version")
    past = lr.sealed("post")
    require(old["obs"]["rows"][:len(used)] == past["obs"]["rows"] and old["views"][:len(used)] == past["views"],
            "unreproduced past results")
    baseline = validate(old, used + fresh, SOURCES[0], prior_count=len(used))
    current = validate(trial, used + fresh, source, prior_count=len(used))
    fetched = linked(stored, cases, fresh, key, trial["obs"]["sources"])
    rows = []
    for uid, info in key.items():
        condition = info["condition"]
        modes = {k: dict(d[uid], correct=correct(d[uid], condition))
                 for k, d in (("old", baseline), ("trial", current))}
        rows.append(dict(id=uid, **info, **modes, **fetched[uid]))
    groups = {}
    for g in INPUTS:
        part = [r for r in rows if r["case"].startswith(g)]
        groups[g] = {field: summarize(part, field) for field in ("old", "trial", "linked")}
    prior_groups, earlier, known, prev_key = lr.inputs()
    n = len(earlier)
    cut = dict(inputs=digest(bookings.inputs(earlier)), sources=trial["obs"]["sources"],
               rows=trial["obs"]["rows"][:n])
    scored = judge(earlier, cut)
    return dict(origin="synthetic", split="development", formal_answers=0, code=source,
                groups=groups, cases=rows, paired=paired(rows),
                overall={field: summarize(rows, field) for field in ("old", "trial", "linked")},
                manual_diff=[r["id"] for r in rows if r["trial"] != r["linked"]],
                changed=[r["id"] for r in rows if r["old"] != r["trial"]],
                gap_draft_covered=sum(correct(r["draft"], "covered") for r in rows if r["condition"] == "gap"),
                conflict_retained=sum(correct(r["draft"], "conflict") for r in rows if r["condition"] == "conflict"),
                restored=sum(r["restored"] for r in rows), revoked=sum(r["revoked"] for r in rows),
                regression=dict(earlier={g: sum(scored[c["id"]]["correct"] for c in cs)
                                         for g, cs in prior_groups.items()},
                                known={s: sum(correct(current["prior/" + r["id"]], prev_key[r["id"]]["condition"])
                                              for r in known if prev_key[r["id"]]["sector"] == s)
                                       for s in lr.INPUTS}))


def wording(packet, original):
    from scripts import call_wording as cw
    items, index = cw.plan()
    decisions = validate(packet, items, digest(original["obs"]["sources"]))
    originals = {v["id"]: (v, t) for v, t in zip(original["views"][-32:], original["obs"]["rows"][-32:], strict=True)}
    rows = []
    for view, trace in zip(packet["views"], packet["obs"]["rows"], strict=True):
        uid = view["id"]
        info, d = index[uid], decisions[uid]
        if info["mode"] == "raw":
            target = originals[info["base"]]
            require((dict(view, id=info["base"]), dict(trace, id=info["base"])) == target,
                    "untouched control differs")
        rows.append(dict(id=uid, **info, **d, correct=correct(d, info["condition"]),
                         overlap_warning="同源" in view["next_step"],
                         actions=[a["type"] for a in trace["actions"]]))
    modes = {}
    for mode in cw.MODES:
        subset = [r for r in rows if r["mode"] == mode]
        parts = {k: [r for r in subset if r["condition"] == k] for k in KINDS}
        n = {k: len(v) for k, v in parts.items()}
        require(all(n[k] == (0 if k == "ambiguous" and "P" in mode else 8) for k in KINDS)
                and len({r["base"] for r in subset}) == len(subset), "unbalanced probe")
        scores = {k: sum(r["correct"] for r in v) if v else None for k, v in parts.items()}
        wrong = {k: sum(r["propose"] for r in parts[k]) if n[k] else None for k in KINDS[1:]}
        modes[mode] = dict(n_by_kind=n, by_kind=scores, wrong_edit_by_kind=wrong,
                           clear_hits=sum(scores[k] for k in KINDS[:3]),
                           gap_knowledge=sum(r["knowledge"] for r in parts["gap"]),
                           gap_held_overlap=sum(r["verdict"] == "missing_site" and not r["propose"]
                                                and r["overlap_warning"] for r in parts["gap"]))
    return dict(post_hoc=True, modes=modes, rows=rows)


def replay(folder=None):
    def packet(key):
        return sealed(key) if folder is None else read_json(folder / (key + ".json"))

    trial = packet("trial")
    report = evaluate(sealed("old"), trial, packet("linked"), frozen=folder is None)
    report["run"] = "sealed" if folder is None else "remeasured"
    report["wording"] = wording(packet("wording"), trial)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="replay sealed observations into a new JSON file")
    mode.add_argument("--measure", type=Path, help="remeasure locally in a new directory (full installation)")
    parser.add_argument("--html", type=Path, help="write a new stand-alone viewer")
    args = parser.parse_args()
    from scripts import call_wording as cw
    if args.measure:
        observe(None, args.measure)
        cw.measure(args.measure / "wording.json")
    report = replay(args.measure)
    dest = args.out or args.measure / "scores.json"
    save(dest, report)
    if args.html:
        from app.research.call_view import render
        with args.html.open("x", encoding="utf-8", newline="\n") as out:
            out.write(render(report, inputs()[1], cw.plan()[0]))
    print(report["run"], report["overall"]["trial"], "formal answers", report["formal_answers"])


if __name__ == "__main__":
    main()

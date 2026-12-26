"""Score five correlated pages per new fictional booking question, without exposing answer keys."""
import argparse
from pathlib import Path
import re
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import call_transfer as ct
from scripts.twin_run import digest, require, save
from scripts.preview_transfer import read_json

ROOT = ct.ROOT.parent / "call_followup"
KINDS = ("gap", "covered", "conflict", "ambiguous", "trap")
CLEAR = KINDS[:3]
VERSION = "call-followup-1"


def design(groups, prior):
    """The 40 inputs carry only text and seed metadata. Keep conditions and explanations here."""
    require(set(groups) == {"c", "d"}, "expected two groups")
    items, key = [], {}
    fields = {"id", "merchant", "question", "knowledge", "why", "trap_why", *KINDS}
    for group in ("c", "d"):
        require(isinstance(groups[group], list) and len(groups[group]) == 4, "group size")
        for i, case in enumerate(groups[group], 1):
            owner = f"{group}{i:02}"
            require(set(case) == fields and case["id"] == owner
                    and all(isinstance(x, str) and x.strip() == x and x for x in case.values()),
                    "question fields")
            require(len({case[k] for k in KINDS}) == len(KINDS), "repeated page")
            order = sorted(KINDS, key=lambda k: digest([VERSION, owner, k]))
            for kind in order:
                uid = f"y{len(items)+1:02}"
                key[uid] = dict(case=owner, condition=kind)
                items.append(dict(id=uid, question=case["question"], merchant=case["merchant"],
                                  knowledge=case["knowledge"], page=case[kind],
                                  industry="餐饮", kind="contact"))
    for field in ("merchant", "question"):
        values = {item[field] for item in items}
        require(len(values) == 8 and not values.intersection(row[field] for row in prior), "repeated material")
    return items, key


def inputs():
    used, _, earlier, _ = ct.inputs()
    groups = {name: read_json(ROOT / f"{name}.json") for name in ("c", "d")}
    items, key = design(groups, used + earlier)
    return groups, items, key


def correct(decision, kind):
    require(kind in KINDS, "unknown condition")
    return ct.correct(decision, "ambiguous" if kind == "trap" else kind)


def manual(packet, items, source):
    decisions = ct.validate(packet, items, source)
    for view, trace in zip(packet["views"], packet["obs"]["rows"], strict=True):
        uid = view["id"]
        require(all(type(field) is bool for k, field in decisions[uid].items() if k != "verdict"),
                "invalid decision flags")
        require(view["merchant_id"] == "00000000-0000-4000-8000-000000000036", "unexpected form")
        require(all(s["id"] in ("s", "k") for s in trace["selected"])
                and all(set(a["evidence"]) <= {"s", "k"} for a in trace["actions"]), "unknown evidence")
    return decisions


def linked(packet, items, key, sources):
    require(packet["inputs"] == digest(items) and packet["sources"] == sources, "unpaired linked inputs")
    identities, pages, rows = {}, set(), {}
    for item, obs in zip(items, packet["rows"], strict=True):
        uid = item["id"]
        owner, kind = key[uid]["case"], key[uid]["condition"]
        kb, passage = obs["knowledge"], obs["passage"]
        for ref in (kb, passage):
            require(set(ref) == {"id", "revision"} and str(UUID(ref["id"])) == ref["id"]
                    and re.fullmatch("[0-9a-f]{64}", ref["revision"]), "malformed source reference")
        identity = obs["merchant_id"], kb["id"], kb["revision"]
        require(str(UUID(identity[0])) == identity[0] and identities.setdefault(owner, identity) == identity,
                "merchant or knowledge changed")
        pages.add(passage["id"])
        # This checks distinct original/draft/restore/revocation request hashes and response revisions.
        row = ct.lr.linked_outcome(item, obs, kind)
        row["linked"]["correct"] = correct(row["linked"], kind)
        for phase in ("original", "draft", "restored"):
            decision = ct.lr.decision(obs[phase]["body"])
            require(all(type(v) is bool for k, v in decision.items() if k != "verdict"), "invalid linked flags")
        rows[uid] = row
    require(len(pages) == len(rows) == 40 and len(identities) == 8 and
            all(len({identity[i] for identity in identities.values()}) == 8 for i in (0, 1)),
            "shared merchant or source")
    return rows


def summarize(rows, route):
    grouped = {}
    for row in rows:
        page = grouped.setdefault(row["case"], {})
        require(row["condition"] in KINDS and row["condition"] not in page, "duplicate condition")
        page[row["condition"]] = row[route]
    require(grouped and all(set(x) == set(KINDS) for x in grouped.values()), "incomplete question")
    hits = {kind: sum(x[kind]["correct"] for x in grouped.values()) for kind in KINDS}
    edits = {kind: sum(x[kind]["propose"] for x in grouped.values()) for kind in KINDS}
    wrong = {kind: sum(x[kind]["propose"] and not x[kind]["correct"] for x in grouped.values())
             for kind in KINDS}
    complete = [q for q, x in grouped.items() if all(x[k]["correct"] for k in KINDS)]
    clear = [q for q, x in grouped.items() if all(x[k]["correct"] for k in CLEAR)]
    return dict(n=len(rows), questions=len(grouped), by_kind=hits, clear_hits=sum(hits[k] for k in CLEAR),
                clear_complete=clear, complete=complete, proposed_by_kind=edits,
                wrong_edit_by_kind=wrong, wrong_edit=sum(wrong.values()),
                non_gap_proposals=sum(edits[k] for k in KINDS if k != "gap"),
                plain_holds=sum(correct(row[route], "ambiguous") for row in rows))


def paired(rows):
    questions = {}
    for owner in sorted({r["case"] for r in rows}):
        page = {r["condition"]: r for r in rows if r["case"] == owner}
        scores = {}
        for k, kinds in (("clear", CLEAR), ("all", KINDS)):
            hits = {route: sum(page[kind][route]["correct"] for kind in kinds)
                    for route in ("old", "trial", "linked")}
            delta = hits["trial"] - hits["old"]
            scores[k] = dict(**hits, outcome="win" if delta > 0 else "loss" if delta < 0 else "tie")
        scores["gained"] = [k for k in KINDS if page[k]["trial"]["correct"] and not page[k]["old"]["correct"]]
        scores["lost"] = [k for k in KINDS if page[k]["old"]["correct"] and not page[k]["trial"]["correct"]]
        questions[owner] = scores
    return dict(questions=questions, **{
        k: {label: sum(q[k]["outcome"] == label for q in questions.values()) for label in ("win", "tie", "loss")}
        for k in ("clear", "all")})


def evaluate(items, key, old, trial, stored):
    sources = trial["obs"]["sources"]
    previous = old["obs"]["sources"]
    for version in (previous, sources):
        require(isinstance(version, dict) and "app/degeo/call_window.py" in version and
                all(re.fullmatch("[0-9a-f]{64}", value) for value in version.values()), "source manifest")
    baseline = manual(old, items, digest(previous))
    current = manual(trial, items, digest(sources))
    fetched = linked(stored, items, key, sources)
    rows = []
    for uid, info in key.items():
        kind = info["condition"]
        decisions = {name: dict(d[uid], correct=correct(d[uid], kind))
                     for name, d in (("old", baseline), ("trial", current))}
        rows.append(dict(id=uid, **info, **decisions, **fetched[uid]))
    routes = ("old", "trial", "linked")
    return dict(version=VERSION, origin="synthetic", split="development", formal_answers=0,
                baseline_code=digest(previous), code=digest(sources),
                cases=rows, paired=paired(rows), overall={route: summarize(rows, route) for route in routes},
                groups={g: {route: summarize([r for r in rows if r["case"].startswith(g)], route)
                            for route in routes} for g in ("c", "d")},
                manual_diff=[r["id"] for r in rows if r["trial"] != r["linked"]],
                changed=[r["id"] for r in rows if r["old"] != r["trial"]],
                gap_draft_covered=sum(correct(r["draft"], "covered") for r in rows if r["condition"] == "gap"),
                conflict_retained=sum(correct(r["draft"], "conflict") for r in rows if r["condition"] == "conflict"),
                restored=sum(r["restored"] for r in rows), revoked=sum(r["revoked"] for r in rows))


def packets(folder):
    return {name: read_json(folder / (name + ".json")) for name in ("old", "trial", "linked")}


def receipt(groups, items, key, observations):
    return dict(version=VERSION, fixtures={g: digest(data) for g, data in groups.items()},
                inputs=digest(items), labels=digest(key),
                observed={name: digest(packet) for name, packet in observations.items()})


def replay(folder):
    groups, items, key = inputs()
    obs = packets(folder)
    seal = receipt(groups, items, key, obs)
    require(seal == read_json(folder / "seal.json"), "changed questions or observations")
    result = evaluate(items, key, obs["old"], obs["trial"], obs["linked"])
    result["seal"] = digest(seal)
    return result


def measure(dest, previous_api=None):
    from scripts import linked_observe
    groups, items, key = inputs()
    if previous_api is None:
        baseline = read_json(ROOT / "observed" / "old.json")
        manual(baseline, items, digest(baseline["obs"]["sources"]))
    linked_observe.collect(previous_api, dest, [], items)
    if previous_api is None:
        save(dest / "old.json", baseline)
    require(inputs() == (groups, items, key), "changed questions during collection")
    save(dest / "seal.json", receipt(groups, items, key, packets(dest)))
    return replay(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--measure", type=Path, help="fresh local run in a new folder")
    mode.add_argument("--replay", type=Path, help="validate and score an existing run")
    parser.add_argument("--previous-api", type=Path, help="trusted earlier apps/api tree, otherwise use observed/old.json")
    parser.add_argument("--out", type=Path, help="new JSON file, defaults to scores.json when measuring")
    args = parser.parse_args()
    if args.replay and (not args.out or args.previous_api):
        parser.error("replay requires --out and cannot use --previous-api")
    destination = args.out or args.measure / "scores.json"
    require(not destination.exists(), "output already exists")
    result = replay(args.replay) if args.replay else measure(args.measure, args.previous_api)
    save(destination, result)
    print("synthetic development", result["seal"])
    for name, summary in result["overall"].items():
        print(name, summary)
    print("paired", result["paired"]["clear"], result["paired"]["all"])
    print("restored", result["restored"], "revoked", result["revoked"], "formal", result["formal_answers"])


if __name__ == "__main__":
    main()

"""Separate the second frozen comparison from the safety change made after its results."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import preview_local, preview_transfer as first
from scripts.preview_transfer import ROOT, bookings, digest, read_json, require, study

NEW = {
    "reserve_new": "e9c2a55fdd0fc00a630fe95a42e19650f654167a366342a1c23c86b7e00f15fe",
    "device_new": "4786dfd8a353adb6a58464df0bea7f267f0288122f08544d45ee177484f19e16",
}
OBSERVED = {
    "final": "d311d991671bceeede0a9cba772052a0d3e43ecbff0467d04c08e6ded76077a9",
    "final_display": "73e4001040ae525d9d30c41cf9a975ee9a37f06702c4a298bbee669fc9d67fcc",
    "guard": "696978f09c55ffcb4448358a10241ead5cff3331f16a161f1b0f54416cc6ed7b",
    "guard_display": "6f7cdcae59d2d73004ed09f02ef138e73193e6f1f7cb8773bebc57eb550cdcc6",
    "a-latest": "6e9d8e590cf2213aa88e503e801a72462f103115cb9ce14063818c47f830ab05",
    "b-latest": "b67eb009181f3a334ef3fcee84eb8875260d20bd1024f673ad82e7824165e8e6",
    "c-latest": "c533d84036a0b08676010833e8d68a21a6570bce99eccb831675c622b69b35b2",
    "d-latest": "bbed808d8cc3897658b38043a948b2ff0a550140010276a52b676733d1858c75",
    "a-guard": "c4ab6ab92063fa2604ac76d33f356e6d7a9d5560397794b083b55599584e05a3",
    "b-guard": "8cd7b8bc580acb40aedaa1bbfb9e3b0327647aec1a6cb882280282117af47103",
    "c-guard": "0d84d6d18150cdba845676ea3ce23fe6c254cadf60b09bf1811d77eda6fc77dd",
    "d-guard": "410e4ecafebf1be3a21d34a1fd74604ddbc418810cc519393811fad53ad34e14",
}
CODE = "a9acce833d92761e260d6fd6d8d068045c26df5a304479af71be0870d57e9ca3"
GUARD_CODE = "399e1d2614cb8d2244c80ff0d47a6776f476c72ed24b111bc789d6c7f0ef2a51"


def sealed(name):
    obj = read_json(ROOT / (name + ".json"))
    require(digest(obj) == OBSERVED[name], "changed observation " + name)
    return obj


def cases():
    seen, previous = first.cases()
    fresh = {}
    for prefix, (name, checksum) in zip("ef", NEW.items(), strict=True):
        obj = read_json(ROOT / (name + ".json"))
        require(digest(obj) == checksum and obj["origin"] == "synthetic" and obj["split"] == "development",
                "changed input")
        rows = obj["cases"]
        require([row["id"] for row in rows] == [f"{prefix}{i:02}" for i in range(1, 7)]
                and Counter(row["expected"] for row in rows) == dict(covered=2, missing_site=2, defer=2),
                "incomplete new cohort")
        fresh[name] = rows
    all_cases = previous + [c for part in fresh.values() for c in part]
    require(all(len({c[k] for c in all_cases}) == 48 for k in ("id", "merchant", "question")), "overlap")
    return seen, fresh, previous, all_cases


def regression(obs, *, guard=False):
    methods = ("latest", "guard") if guard else ("preview", "latest")
    rows = []
    with patch.dict(study.SOURCES, preview=first.CODE, latest=CODE, guard=GUARD_CODE):
        for g in study.GROUPS:
            old = sealed(g + "-latest") if guard else first.sealed(g)
            new = sealed(g + "-" + methods[1])
            require(all(new["meta"]["sources"].get(k) == v for k, v in obs["sources"].items()), "source mismatch")
            rows.extend(study.pair(g, {methods[0]: old, methods[1]: new}, methods))
            if guard:
                for kind in ("search", "rules"):
                    for name, data in old[kind].items():
                        fields = {"elapsed_ms", "judge_ms", "supply_ms", "search_ms"}
                        for a, b in zip(data, new[kind][name], strict=True):
                            require(a.keys() == b.keys() and all(a[k] == b[k] for k in a.keys() - fields),
                                    "guard changed search or diagnosis")
    return first.summarize_regression(rows, methods)


def replay():
    seen, fresh, previous, items = cases()
    trial = first.sealed("trial")
    first.verify_display(trial, first.sealed("display"))
    baseline = first.judge(previous, trial)
    frozen, guard = sealed("final"), sealed("guard")
    before, after = frozen["sources"], guard["sources"]
    require(before.keys() == after.keys() and {k for k in before if before[k] != after[k]} ==
            {"app/degeo/booking_calendar.py", "app/degeo/call_window.py"}, "unexpected guard change")
    displayed = sealed("final_display")
    first.verify_display(frozen, displayed)
    first.verify_display(guard, sealed("guard_display"))
    latest, fixed = first.judge(items, frozen), first.judge(items, guard)
    report = dict(origin="synthetic", split="development", formal_answers=0, published=0,
                  same_inputs=first.compare(seen, dict(trial=baseline, latest=latest)),
                  new_inputs={k: first.provided_group(group, latest) for k, group in fresh.items()},
                  regression=regression(frozen),
                  guard_regression=regression(guard, guard=True),
                  post_hoc=first.compare({**seen, **fresh}, dict(latest=latest, guard=fixed)),
                  changed=[k for k in latest if latest[k] != fixed[k]])
    local = {row["id"]: row for part in preview_local.replay()["rows"].values() for row in part}
    require(set(local) == {c["id"] for name in first.INPUTS for c in seen[name]}, "wrong model cohort")
    records = []
    for case, view in zip(items, displayed, strict=True):
        key = case["id"]
        if key in local or key not in baseline:
            records.append(dict(case=case, trial=baseline.get(key), latest=latest[key], display=view,
                                local=local.get(key), guard=fixed[key]))
    return report, records


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--html", type=Path)
    cli.add_argument("--measure", type=Path, help="New directory for a fresh comparison using the installed app")
    args = cli.parse_args()
    report, records = replay()
    if args.measure:
        seen, fresh, _, items = cases()
        obs, views = first.measure(bookings.inputs(items), True)
        first.verify_display(obs, views)
        metrics = first.compare({**seen, **fresh}, dict(guard=first.judge(items, sealed("guard")),
                                                        current=first.judge(items, obs)))
        args.measure.mkdir(exist_ok=False, parents=True)
        for name, data in (("observed", obs), ("display", views), ("comparison", metrics)):
            study.twin.save(args.measure / (name + ".json"), data)
    if args.out:
        study.twin.save(args.out, report)
    if args.html:
        from app.research.preview_view import render
        page = render(records)
        with args.html.open("x", encoding="utf-8", newline="\n") as out:
            out.write(page)
    for key, counts in report["new_inputs"].items():
        print(key, counts["hit"], "of", counts["n"], "wrong proposals", counts["wrong_edit"])
    print("post-hoc changes", report["changed"])


if __name__ == "__main__":
    main()

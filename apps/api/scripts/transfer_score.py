"""Recompute the frozen transfer comparison and keep post-hoc development in its own column."""
import argparse
import json
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import observe_transfer as obs, twin_score as score
from scripts.twin_run import RULES, SEARCH, SCENES, digest, documents, plan, require, save
from app.research.evaluation_io import read_json

INPUTS = {
    "seen": "a7d78e797540695456b7254e89cb33865da6effa3066b22f4a29e86f9efd3f61",
    "a": "243e48b4aacc9550e7ce345eadcee3f6e3dd6d7c43b1173637d9d024dac2c2f3",
    "b": "51b656d1800ed52e3d22e3d088b66bdd8003bda2ff9a9f72f33fd2ea115eec0f",
}
LOCK = {
    "seen-before": "7f15c50d168ed499b1f34d090fc03e67a381ae3efb211914da780cc093ce423c",
    "seen-after": "40254eb472a5f693d7efa67c8851ac0e1dcfa2b31362e73ec9764dcd3ba53198",
    "a-before": "81f0ad710f2b01808e4100bd8b2bf57f3685c9de810d6170b8b276d4f35a3ae1",
    "a-after": "481850dc209c75e2359fa29fdfe8fc24cd231ff019564d1fb757bfa8bd45b7a9",
    "b-before": "127eff89c98bf941a6894b8deb19869693b4a1ffb1ea0e2a9de5dd711192f483",
    "b-after": "5137e8c22972524a8c654af3d6649aec6bd6f3ffd0a69fa937fc3bd99fc6d750",
    "seen-review": "aeda29cd62f00f1d9a6cc4ecb1cd31487a501609fd5acbe76e40f3d9e2110e59",
    "a-review": "63325040d0be37cab2c1ecd9d37dfd7f4214cdd6e93699cbf016cf1198a7a79b",
    "b-review": "acf66fe24d7fbd6bf011e7147da94fa15cd21bc143991a1c889ea5c53a0a8ee6",
}
VERSIONS = ("before", "after", "review")


def load(name):
    path = score.OBS / "recheck.json" if name == "seen-before" else obs.BASE / "observed" / (name + ".json")
    traces = read_json(path)
    require(digest(traces) == LOCK[name], "trace drift: " + name)
    return traces


def grade(data, key, trace, version):
    meta = trace["meta"]
    require(meta["inputs_hash"] == digest(data) and digest(meta["sources"]) == obs.SOURCE[version]
            and meta["llm_calls"] == meta["published"] == 0 and meta["top"] == 3, "source or input drift")
    plan(data, trace)  # Validate search order, ownership, index visibility and all method IDs.
    gold = {qid: dict(verdict=t["expected"], support=list(t["support"].values())) for qid, t in key.items()}
    legacy = score.benchmark_diagnosis.summarize(data, gold, trace["rules"])
    rows = {}
    for method in RULES:
        result = []
        for entry in trace["rules"][method]:
            qid = entry["id"]
            truth = key[qid]
            row = score.score(score.rule_prediction(entry, truth), truth)
            result.append(dict(row, id=qid, candidates=entry["selected"], conflict=entry["conflict"]))
        rows[method] = result
        totals = score.profiles(result, False)
        for a, b in (("correct", "diagnosis_accuracy"), ("wrong_edits", "wrong_site_proposals"),
                     ("internal_edits", "internal_intervention"), ("accepted", "evidence_coverage")):
            require(totals[a] == legacy[method][b]["n"], "inconsistent counters")
    return rows


def align(first, second):
    for k in ("inputs_hash", "vectors_hash", "vector_model", "dimensions", "kind_map", "rule_limit",
              "search_limit", "supply_conflicts", "indexed_conflicts", "fastembed", "onnxruntime"):
        require(first["meta"][k] == second["meta"][k], "environment drift: " + k)
    for field, methods, route, hit in (("rules", RULES, "channel", "retrieved"), ("search", SEARCH, "route", "hits")):
        for method in methods:
            for x, y in zip(first[field][method], second[field][method], strict=True):
                require((x["id"], x[route], x[hit]) == (y["id"], y[route], y[hit]), "paired retrieval drift")


def sensitivity(rows, later):
    """Pair by actual case and intervention, never by within-batch query ID alone."""
    grouped = defaultdict(dict)
    for row in rows:
        group = grouped[row["case"]]
        require(row["expected"] not in group, "duplicate scene")
        group[row["expected"]] = row
    require(len(grouped) > 1 and all(set(v) == SCENES.keys() for v in grouped.values()), "missing scene")
    delta = {k: sum(int(r[later]["correct"])-int(r["before"]["correct"]) for r in group.values())
             for k, group in grouped.items()}
    total = sum(delta.values())
    leave = [total - v for v in delta.values()]
    return dict(cases=len(delta), delta=delta, net=total, better=sum(v > 0 for v in delta.values()),
                tie=sum(v == 0 for v in delta.values()), worse=sum(v < 0 for v in delta.values()),
                omitted_one=[min(leave), max(leave)], denominator=len(rows)-6)


def replay():
    items = []
    search = {}
    for batch in obs.BATCHES:
        cases, data, key = obs.build(batch)
        require(digest([cases, data, key]) == INPUTS[batch], "case or answer drift")
        docs = documents(data)
        traces = {v: load(batch + "-" + v) for v in VERSIONS}
        grades = {v: grade(data, key, t, v) for v, t in traces.items()}
        for v in VERSIONS[1:]:
            align(traces["before"], traces[v])
        search[batch] = {v: {m: score.search_profile(data, key, t["search"][m]) for m in SEARCH}
                         for v, t in traces.items()}
        for case in cases:
            scenes = []
            for i, q in enumerate(data["questions"]):
                truth = key[q["id"]]
                if truth["case"] != case["id"]:
                    continue
                supply = [dict(d, required=k in truth["support"].values(),
                               indexed=d["layer"] == "site" or k in data["index_snapshot"])
                          for k, d in docs.items() if k[0] == q["merchant"]]
                methods = {m: {v: grades[v][m][i] for v in VERSIONS} for m in RULES}
                scenes.append(dict(expected=truth["expected"], qid=q["id"], case=case["id"], batch=batch,
                                   documents=supply, methods=methods))
            scenes.sort(key=lambda x: list(SCENES).index(x["expected"]))
            items.append(dict(id=case["id"], merchant=case["merchant"], question=case["question"],
                              sector=case["sector"], check=case["check"], batch=batch, scenes=scenes))
    totals, effects = {}, {}
    for label in ("fresh", "seen", "a", "b", "dining", "mouse"):
        rows = [s for c in items for s in c["scenes"] if c["batch"] == label or
                (c["batch"] != "seen" and label in ("fresh", c["sector"]))]
        totals[label] = {m: {v: score.profiles([s["methods"][m][v] for s in rows], False)
                             for v in VERSIONS} for m in RULES}
        effects[label] = sensitivity([dict(case=s["case"], expected=s["expected"], **s["methods"]["full"])
                                      for s in rows], "after")
    return dict(protocol="diagnosis-transfer-v1", origin="synthetic", split="development",
                formal_answers=0, human_reviews=0, llm_calls=0, published=0, matched_retrieval=True,
                versions=obs.SOURCE, traces=LOCK, input_hashes=INPUTS, posthoc="review",
                cases=items, search=search, totals=totals, effects=effects)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new directory for report.json and offline case viewer")
    args = parser.parse_args()
    report = replay()
    if args.out:
        from app.research.transfer_view import render
        html = render(report)
        args.out.mkdir(exist_ok=False, parents=True)
        save(args.out / "report.json", report)
        with (args.out / "见引-新题诊断对照.html").open("xb") as f:
            f.write(html.encode("utf-8"))
    print(json.dumps(dict(verified=True, report_hash=digest(report),
                          fresh=report["effects"]["fresh"], formal_answers=0), ensure_ascii=False, indent=2))

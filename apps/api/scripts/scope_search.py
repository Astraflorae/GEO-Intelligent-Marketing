"""Replay a paired same-question retrieval comparison. No live models on replay."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import median
import subprocess
import sys
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from app.research.evaluation_io import read_json
from scripts import observe_transfer, twin_run as twin, twin_score
from scripts.twin_run import digest, require

ROOT = API.parents[1] / "research/fixtures/scope_search"
FIXED = ("keyword", "vector", "hybrid")
VERSIONS = ("prev", "trial")
REGRESSION = ("trial", "post")
METHODS = FIXED + VERSIONS
GROUPS = ("a", "b", "c", "d")
SOURCES = {
    "post": "fd6887cd5ea06e74ec0d554de507a85d5d113c0eace7e7c969e8d5d50adf558b",
    "prev": "d30c25b5530b9d99ffab986e32c5d1dd5415404107a37c130ea6d310c667d208",
    "trial": "6e20fa1766aa11278bb97cc08a399bfcc0e740da22fb98ee15433710d06575ab",
}
CASES = {
    "a": "06b6a441cc4a00351f6bfe334f2f3c45c2e3183568bd8efd6b16961b0bf68690",
    "b": "a08a1b93d83625c8f625291d23630f8650a82dcb77bf65e709d176efdd04120a",
    "c": "9ee5e2bc3aac63e286fd66e48c75f41ff1ada9f535f49584fd2dc13fc37b02d8",
    "d": "92a64a47a901280e94d3203220fc5dec4c80f870fd047996de4048be4d298b54",
}
OBSERVED = {
    "a-post": "770435971f7c30555b7a1baaf77ec5613db5e38834fcd8d5cb163c59c48d365c",
    "b-post": "820974b7b5b1a2dd0dcd8d30ff6a6edb9255d84dd470ae4b5ae610904a864beb",
    "c-post": "ecac4c4ab96fd6af292491655fae9b6201db019e5f356f109c852fad6c0aa8d8",
    "d-post": "c1f03bc2acf152e81d15d6926884e6c7c3d1c5e1b370d4ff55f71922fe4fdca0",
    "a-prev": "17be4ad6196f6817e778f7b2d2ac719e88ad161d00ffd043d349ba893c534e83",
    "a-trial": "893c40859fcd8525d79b508465b5283db695f482bc06c1ebaed0d34e75fc78b2",
    "b-prev": "5285f7d731ee9e8e4b6b26968957fcf9f7470b7e9908533bdce9e9461ae1862d",
    "b-trial": "57c5de81e5b4084959efe5803d15baf31e9abb17913c66cd010b77b2b83748b7",
    "c-prev": "e07a5f34a7e8dc0ca5f194bd41f3bc021093f76a7da71c2e024e15e082b23f11",
    "c-trial": "eeb29b5dc3a4bbdd591fb2b8e48bb0f2149bcc7c508464a34c8bf2dc079895b3",
    "d-prev": "73c2ab650a4aa6cbf3e98f9a9a2ec11e4acf82f3b8a4fc15357f2c9937bbb5c0",
    "d-trial": "a20e7e97ead5a2dbb271ad583ddf39beddc3ccdbb2f1bb62d63bdb1bf2fb3b94"
}


def build(group):
    require(group in GROUPS, "unknown cohort")
    if group in ("a", "b"):
        cases, data, gold = observe_transfer.build(group)
        require(digest(cases) == CASES[group], "development questions changed")
    else:
        packet = read_json(ROOT / (group + ".json"))
        require(digest(packet) == CASES[group] and packet["origin"] == "synthetic"
                and packet["split"] == "development", "fresh questions changed")
        cases = [dict(item, sector="dining" if i < 4 else "mouse", industry="餐饮" if i < 4 else "零售")
                 for i, item in enumerate(packet["cases"])]
        require([c["id"] for c in cases] == [f"{group}{i+1}" for i in range(8)], "case order")
        with patch.object(twin, "cases", return_value=cases):
            data, gold = twin.build()
    require(len(cases) == 8 and len(gold) == 48, "wrong base or scene count")
    return cases, data, gold


def observe(group, api, output):
    """Run the trusted local app in its own interpreter, providing no answer key."""
    if output.exists():
        raise FileExistsError(output)
    _, data, _ = build(group)
    worker = """
import json, sys
sys.path.insert(0,sys.argv[1])
from scripts import twin_observe
print('RUN-RESULT'+json.dumps(twin_observe.run(json.load(sys.stdin)), allow_nan=False))
"""
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, str(api.resolve(strict=True))],
                          input=json.dumps(data).encode(), stdout=subprocess.PIPE, check=True)
    result, = [json.loads(line[10:]) for line in proc.stdout.splitlines() if line.startswith(b"RUN-RESULT")]
    require(result["meta"]["inputs_hash"] == digest(data), "worker input mismatch")
    twin.plan(data, result)
    twin.save(output, result)
    print(json.dumps(dict(group=group, sources=digest(result["meta"]["sources"]), trace=digest(result))))


def validate(data, gold, trace, version):
    meta = trace["meta"]
    require(meta["protocol"] == "twin-observe-v1" and meta["inputs_hash"] == digest(data)
            and digest(meta["sources"]) == SOURCES[version]
            and meta["search_limit"] == meta["rule_limit"] == 8 and meta["top"] == 3
            and meta["llm_calls"] == meta["published"] == 0 and meta["rule_embeddings"] is False
            and meta["dimensions"] == 512 and meta["vector_model"] == "BAAI/bge-small-zh-v1.5",
            "unexpected method, source or input")
    twin.plan(data, trace)  # Checks owner, index visibility, order and uniqueness; makes no model calls.
    targets = {qid: dict(verdict=t["expected"], support=list(t["support"].values())) for qid, t in gold.items()}
    twin_score.benchmark_diagnosis.summarize(data, targets, trace["rules"])
    for method, rows in trace["search"].items():
        for row in rows:
            twin_score.latency(row["elapsed_ms"])
            require(len(row["hits"]) == len(row["scores"]) == len(row["match_methods"])
                    and all(type(n) in (float, int) and isfinite(n) for n in row["scores"])
                    and row["reason"] and row["route"] and row["attempts"], "bad search record")
            if method in FIXED:
                require(row["route"] == method and row["attempts"] == [method], "fixed method changed")


def pair(group, pair_data, versions=VERSIONS):
    cases, data, gold = build(group)
    by_case = {item["id"]: item for item in cases}
    for version in versions:
        validate(data, gold, pair_data[version], version)
    old, new = [pair_data[k] for k in versions]
    def comparable(meta):
        return {k: v for k, v in meta.items() if k not in ("sources", "created_at")}
    require(comparable(old["meta"]) == comparable(new["meta"]), "unmatched environment or vectors")
    rows = []
    for i, question in enumerate(data["questions"]):
        qid, owner = question["id"], question["merchant"]
        key = gold[qid]
        case = by_case[key["case"]]
        docs = []
        for layer in ("site", "kb"):
            roles = {case[prefix + layer]: role for prefix, role in
                     (("", "target"), ("foil_", "foil"), ("unrelated_", "unrelated"))}
            require(len(roles) == 3, "ambiguous document role")
            for doc in data[layer]:
                if doc["id"][0] != owner:
                    continue
                role = roles[doc["text"]]
                require((role == "target") == (doc["id"] == key["support"].get(layer)), "target mismatch")
                docs.append(dict(id=doc["id"], text=doc["text"], layer=layer, role=role,
                                 indexed=layer == "site" or doc["id"] in data["index_snapshot"]))
        methods = {}
        for method in FIXED:
            baseline = old["search"][method][i]
            control = new["search"][method][i]
            require(dict(baseline, elapsed_ms=0) == dict(control, elapsed_ms=0), "changed fixed rankings")
            methods[method] = control
        diagnoses = {}
        for version in versions:
            packet = pair_data[version]
            methods[version] = packet["search"]["adaptive"][i]
            diagnoses[version] = {}
            for rule in twin.RULES:
                raw = packet["rules"][rule][i]
                row = twin_score.score(twin_score.rule_prediction(raw, key), key)
                diagnoses[version][rule] = {k: row[k] for k in (
                    "correct", "strict", "wrong_edit", "proposes", "predicted", "selected", "ms", "accepted", "extra")}
        rows.append(dict(split="seen" if group in ("a", "b") else "fresh", group=group,
                         case=case["id"], sector=case["sector"], merchant=case["merchant"],
                         question=question["text"], check=case["check"], scene=key["expected"],
                         documents=docs, methods=methods, diagnoses=diagnoses))
    return rows


def profile(rows, method):
    counts = Counter({k: 0 for k in ("first", "visible", "foil_first", "recovered", "available",
                                      "absent", "returned_when_absent", "empty", "retry")})
    per_case = Counter()
    times = []
    for row in rows:
        observed = row["methods"][method]
        hits = observed["hits"]
        roles = {d["id"]: d["role"] for d in row["documents"] if d["indexed"]}
        targets = {k for k, role in roles.items() if role == "target"}
        first = roles[hits[0]] if hits else ""
        counts.update(first=int(first == "target"), visible=int(bool(targets)), foil_first=int(first == "foil"),
                      recovered=len(targets.intersection(hits)), available=len(targets),
                      absent=int(not targets), returned_when_absent=int(not targets and bool(hits)),
                      empty=int(not hits), retry=int(len(observed["attempts"]) > 1))
        per_case[row["case"]] += int(first == "target")
        times.append(observed["elapsed_ms"])
    return dict(counts, per_case=dict(sorted(per_case.items())), median_ms=round(median(times), 4),
                p95_ms=sorted(times)[ceil(.95 * len(times))-1])


def summarize(rows, versions=VERSIONS):
    require(len(set((r["case"], r["scene"]) for r in rows)) == len(rows)
            and all(n == 6 for n in Counter(r["case"] for r in rows).values()), "incomplete scene block")
    metrics = {method: profile(rows, method) for method in FIXED + versions}
    comparisons = {}
    for base in (versions[0], "hybrid"):
        diff = {k: n - metrics[base]["per_case"][k] for k, n in metrics[versions[1]]["per_case"].items()}
        delta = sum(diff.values())
        leave = [delta - n for n in diff.values()]
        comparisons[base] = dict(delta=delta, wins=sum(n > 0 for n in diff.values()),
                                 ties=sum(n == 0 for n in diff.values()), losses=sum(n < 0 for n in diff.values()),
                                 by_case=diff, omitted_one=[min(leave), max(leave)], denominator=len(rows)-6)
    fields = ("correct", "strict", "wrong_edit", "proposes", "accepted", "extra")
    diagnoses = {v: {m: {k: sum(r["diagnoses"][v][m][k] for r in rows) for k in fields}
                     for m in twin.RULES} for v in versions}
    return dict(n=len(rows), search=metrics, comparison=comparisons, diagnosis=diagnoses)


def replay(*, post_check=False):
    versions = REGRESSION if post_check else VERSIONS
    rows = []
    for group in GROUPS:
        traces = {}
        for v in versions:
            key = group + "-" + v
            trace = read_json(ROOT / "observed" / (key + ".json"))
            require(digest(trace) == OBSERVED[key], "saved record changed: " + key)
            traces[v] = trace
        rows.extend(pair(group, traces, versions))
    require(all(len({row[k] for row in rows}) == 32 for k in ("merchant", "case", "question")), "overlapping cases")
    report = dict(origin="synthetic", split="development", formal_answers=0, generated_answers=0,
                  rows=rows, summary={}, post_check=post_check)
    for split in ("fresh", "seen"):
        subset = [r for r in rows if r["split"] == split]
        summary = summarize(subset, versions)
        summary["sectors"] = {s: summarize([r for r in subset if r["sector"] == s], versions)
                              for s in ("dining", "mouse")}
        report["summary"][split] = summary
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observe", choices=GROUPS, help="Optional new measurement on synthetic data")
    mode.add_argument("--post-check", action="store_true", help="Separate regression on already studied questions")
    parser.add_argument("--api", type=Path, help="Trusted local apps/api source directory with offline BGE cache")
    parser.add_argument("--out", type=Path, help="New measurement file or new replay folder")
    args = parser.parse_args()
    if args.observe:
        if not args.out:
            parser.error("provide a new --out file")
        return observe(args.observe, args.api or API, args.out)
    if args.api:
        parser.error("--api requires --observe")
    report = replay(post_check=args.post_check)
    if args.post_check:
        print("POST-HOC REGRESSION ONLY. Both groups used for development. No held-out questions.")
    if args.out:
        args.out.mkdir(exist_ok=False, parents=True)
        if args.post_check:
            twin.save(args.out / "post-hoc-regression.json", report)
        else:
            from app.research.scope_view import render
            page = render(report)
            twin.save(args.out / "summary.json", report["summary"])
            twin.save(args.out / "scenes.json", report["rows"])
            (args.out / "见引-检索证据对照.html").write_text(page, encoding="utf-8", newline="\n")
    for split, summary in report["summary"].items():
        print(split, summary["n"])
        for name, m in summary["search"].items():
            print(name, "first", m["first"], "eligible", m["visible"], "foil", m["foil_first"],
                  "recall", m["recovered"], "/", m["available"], "median_ms", m["median_ms"])


if __name__ == "__main__":
    main()

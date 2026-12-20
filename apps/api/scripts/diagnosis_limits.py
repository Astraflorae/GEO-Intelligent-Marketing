"""Post-hoc sensitivity of real rule diagnoses and proposed actions to candidate truncation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))
import benchmark_diagnosis as bench

FIXTURE = bench.FIXTURE.parent / "diagnosis_limits"
LIMITS = (1, 2, 3, 8)
STUDY = {
    "protocol": "diagnosis-limits-v1",
    "protocol_sha256_lf": "12a652fac8ea38e160b13343280760e0bcb5e4932dc0fbc2635a6f9408712c9c",
    "amendment_sha256_lf": "8d8ab0736b6b1bf8dc4ebf1d7b34cce4f143799f7776c8705f62d327839fa89e",
    "ranking_hash": "43b0d4c9cd1b685907ab787b7e35a004ccb50dcb1e23e70d6d10f41834efd668",
    "parent_hash": "1e14f63275c480510180f5df70333c889100e666270d56815401457bdcea8484",
    "origin": "synthetic", "split": "development", "post_hoc": True,
    "retrieval_limit": 8, "prefixes": list(LIMITS), "extra_retrieval": 0,
    "embeddings": False, "llm_calls": 0, "published": 0,
}
require = bench.require


def check_protocol():
    for name in ("protocol", "amendment"):
        text = (FIXTURE / (name + ".md")).read_text(encoding="utf-8")
        require(hashlib.sha256(text.encode()).hexdigest() == STUDY[name + "_sha256_lf"], "protocol drift")
    require(bench.LIMIT == STUDY["retrieval_limit"], "upstream retrieval limit changed")


def sources():
    paths = [*bench.sources(), "scripts/diagnosis_limits.py"]
    return {key: hashlib.sha256((bench.API / key).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for key in paths}


class Candidate(NamedTuple):
    item_id: str
    content: str
    source_kind: str


def frozen(data):
    """Restore exactly the three fields consumed by bench.diagnose, with no historical labels."""
    ranking = json.loads((FIXTURE / "ranking.json").read_text(encoding="utf-8"))
    require(bench.digest(ranking) == STUDY["ranking_hash"], "candidate projection drift")
    docs = {d["id"]: Candidate(bench.uid(d["id"]), d["text"], kind)
            for layer, kind in (("site", "passage"), ("kb", "item")) for d in data[layer]
            if layer == "site" or d["id"] in data["index_snapshot"]}
    return {(m, r["id"]): (r["channel"], [docs[key] for key in r["retrieved"]])
            for m, rows in ranking.items() for r in rows}


def observe(db, data):
    """Current rankings are diagnostics only. Never open gold or past verdicts here."""
    from app.degeo.evidence import load_kb_docs, load_site_docs

    bench.seed(db, data)
    ids = {bench.uid(d["id"]): d["id"] for d in data["kb"] + data["site"]}
    ranked = frozen(data)
    current = {m: [] for m in bench.METHODS if m != "no_fact_check"}
    for method, rows in current.items():
        for q in data["questions"]:
            channel, hits = bench.search(db, method, q["text"], bench.uid(q["merchant"]))
            rows.append({"id": q["id"], "channel": channel, "retrieved": [ids[h.item_id] for h in hits]})
    bench.seed(db, data, late=True)
    docs = {m: (load_site_docs(db, bench.uid(m)), load_kb_docs(db, bench.uid(m))) for m in data["merchants"]}
    runs = {}
    for k in LIMITS:
        runs[str(k)] = group = {m: [] for m in bench.METHODS}
        for method, rows in group.items():
            check = method != "no_fact_check"
            for q in data["questions"]:
                owner = q["merchant"]
                channel, hits = ranked[method if check else "full", q["id"]]
                result = bench.diagnose(q["text"], data["merchants"][owner], *docs[owner],
                                        (channel, hits[:k]), ids, check=check)
                rows.append({"id": q["id"], **result})
    return runs, current


def changes(rows, reference, fields=("verdict", "next_action", "actions")):
    """Record paired differences, including switches that leave aggregate counts unchanged."""
    return {
        field: [r["id"] for r, ref in zip(rows, reference, strict=True) if r[field] != ref[field]]
        for field in fields
    }


def score(runs, current):
    data = bench.load_inputs()
    gold = bench.gold_for(data)
    parent = json.loads((bench.FIXTURE / "combined.json").read_text(encoding="utf-8"))
    require(parent["record_hash"] == STUDY["parent_hash"], "wrong historical baseline")
    bench.replay(parent)
    require(set(runs) == {str(k) for k in LIMITS}, "missing or extra cutoff")
    require(set(current) == set(bench.METHODS) - {"no_fact_check"}, "incomplete current rankings")
    projection = frozen(data)
    eligible = set(data["index_snapshot"]) | {d["id"] for d in data["site"]}
    for method, rows in current.items():
        for r, base, query in zip(rows, parent["traces"][method], data["questions"], strict=True):
            ids = r["retrieved"]
            require(len(ids) == len(set(ids)) <= bench.LIMIT and set(ids) <= eligible
                    and all(i[0] == query["merchant"] for i in ids), "invalid current ranking")
            channel, hits = projection[method, base["id"]]
            require(r["id"] == base["id"] and channel == base["channel"]
                    and [h.item_id for h in hits] == [bench.uid(i) for i in base["retrieved"]],
                    "projection does not match historical retrieval")
    results = {}
    for k in LIMITS:
        group = runs[str(k)]
        table = bench.summarize(data, gold, group)
        for method, rows in group.items():
            old = parent["traces"][method]
            complete = runs["8"][method]
            for r, baseline, full in zip(rows, old, complete, strict=True):
                require(r["id"] == baseline["id"] and r["channel"] == baseline["channel"]
                        and r["retrieved"] == baseline["retrieved"][:k], "historical prefix mismatch")
                require(all(r.get(field) == full.get(field) for field in (
                    "selected", "requirements", "scope_check", "scene", "conflict")), "supply scan changed")
                if r["retrieved"] == full["retrieved"]:
                    require(r == full, "different decision on identical inputs")
            table[method]["vs_eight"] = changes(rows, complete)
            table[method]["vs_full"] = changes(rows, group["full"])
            if k == 8:
                table[method]["vs_archive"] = changes(rows, old)
                if method in current:
                    table[method]["current_drift"] = changes(current[method], old, ("retrieved", "channel"))
        results[str(k)] = table
    return results


def replay(record):
    check_protocol()
    content = {k: v for k, v in record.items() if k != "record_hash"}
    require(record["record_hash"] == bench.digest(content), "record drift")
    require(record["study"] == STUDY, "unexpected study")
    results = score(record["runs"], record["current"])
    require(record["summary"] == results, "summary mismatch")
    return results


def measure():
    bench.guard()
    check_protocol()
    port = urlsplit(os.environ["DATABASE_URL"]).port

    def offline(event, args):
        if event == "socket.connect" and args[1] != ("127.0.0.1", port):
            raise PermissionError("Only the disposable PostgreSQL endpoint is allowed")
        if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", b"127.0.0.1", None):
            raise PermissionError("External DNS disabled")

    sys.addaudithook(offline)
    sys.path.insert(0, str(bench.API))
    snapshot = sources()
    from app.db import SessionLocal

    data = bench.load_inputs()
    with SessionLocal() as db:
        try:
            runs, current = observe(db, data)
        finally:
            db.rollback()
    require(data == bench.load_inputs() and sources() == snapshot, "input or source changed during run")
    content = {"study": STUDY, "sources": snapshot, "python": list(sys.version_info[:3]),
               "runs": runs, "current": current, "summary": score(runs, current)}
    return {**content, "record_hash": bench.digest(content)}


def run_new(output):
    check_protocol()
    if output.exists():
        raise FileExistsError("choose a new observations file")
    output.parent.mkdir(parents=True, exist_ok=True)
    from isolated_check import cluster

    os.environ.pop("GEO_LIVE_CRAWL", None)
    os.environ.pop("GEO_TEST_GONGNIU_EXPORT", None)
    with cluster() as env:
        subprocess.run([sys.executable, "-B", "-m", "alembic", "upgrade", "head"],
                       cwd=bench.API, env=env, check=True)
        subprocess.run([sys.executable, "-I", "-B", SCRIPT, "--worker", output.resolve()],
                       cwd=bench.API, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="run the study on a disposable DB and create a new JSON file")
    mode.add_argument("--replay", type=Path, nargs="?", const=FIXTURE / "observed.json",
                      help="validate saved trajectories and recompute scores with the standard library only")
    mode.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.output:
        return run_new(args.output)
    record = measure() if args.worker else json.loads(args.replay.read_text(encoding="utf-8"))
    results = replay(record)
    if args.worker:
        with args.worker.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
            stream.write("\n")
    try:
        if record["sources"] != sources():
            print("Source files changed. Recomputed the saved observations only.", file=sys.stderr)
    except FileNotFoundError:
        print("Partial source package. Recomputed the saved observations only.", file=sys.stderr)
    print("record_hash", record["record_hash"])
    print("k method diagnosis recall accepted extra wrong missed internal changed_verdicts_vs_eight")
    for k, group in results.items():
        for method in bench.METHODS:
            row = group[method]

            def fraction(key):
                return f"{row[key]['n']}/{row[key]['d']}"

            print(k, method, fraction("diagnosis_accuracy"), fraction("kb_recall"), fraction("evidence_coverage"),
                  row["accepted_outside_gold"], fraction("wrong_site_proposals"), fraction("missed_site_proposals"),
                  fraction("internal_intervention"), ",".join(row["vs_eight"]["verdict"]) or "-")


if __name__ == "__main__":
    main()

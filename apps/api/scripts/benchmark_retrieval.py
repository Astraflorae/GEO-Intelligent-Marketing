"""Offline development benchmark. Synthetic restaurants, no model generation or business DB."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from statistics import mean
from uuid import NAMESPACE_URL, uuid5

API = Path(__file__).resolve().parents[1]
DATA = API.parents[1] / "research/fixtures/retrieval"
METHODS = ("keyword", "vector", "hybrid", "adaptive", "adaptive_no_graph")
LIMIT, K, REPEATS = 8, 3, 3


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, allow_nan=False,
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_inputs():
    data = json.loads((DATA / "dining.json").read_text(encoding="utf-8-sig"))
    labels = json.loads((DATA / "relevance.json").read_text(encoding="utf-8-sig"))
    docs = {row["id"] for row in data["evidence"]}
    queries = {q["id"]: q for q in data["queries"]}
    if (data["origin"] != "synthetic" or data["split"] != "development"
            or len(docs) != len(data["evidence"]) or len(queries) != len(data["queries"])
            or any(set(row) - {"text", "id", "scope"} for row in queries.values())):
        raise ValueError("expected unique synthetic development inputs without labels")
    gold = {}
    for category, items in labels["relevant"].items():
        for qid, ids in items.items():
            if qid in gold or not ids or len(set(ids)) != len(ids) or not set(ids) <= docs:
                raise ValueError("missing or duplicate relevance judgement")
            gold[qid] = (category, set(ids))
    if queries.keys() != gold.keys():
        raise ValueError("all and only fixture queries must be judged")
    return data, gold, {"fixture": digest(data), "relevance": digest(labels)}


def score(rows, gold):
    """One effectiveness observation per query. Repetitions only contribute to latency."""
    found, recalls, top, latencies = [], [], 0, []
    for row in rows:
        ids = row["evidence"][:K]
        expected = gold[row["qid"]][1]
        hits = len(set(ids) & expected)
        top += int(bool(ids) and ids[0] in expected)
        found.append(hits)
        recalls.append(hits / len(expected))
        latencies.extend(row["ms"])
    latencies.sort()
    return {"n": len(rows), "top1_correct": top, "accuracy_at_1": round(top / len(rows), 6),
            "recall_at_3_macro": round(mean(recalls), 6), "relevant_found_at_3": sum(found),
            "relevant_n": sum(len(gold[row["qid"]][1]) for row in rows),
            "all_relevant_at_3": recalls.count(1), "empty": sum(not row["evidence"] for row in rows),
            "latency_n": len(latencies), "p50_ms": latencies[math.ceil(0.50 * len(latencies)) - 1],
            "p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1]}


def summarize(traces, data, gold, vectors):
    docs = {row["id"] for row in data["evidence"]}
    if set(traces) != set(METHODS):
        raise ValueError("unaccounted method")
    summary = {}
    for name, rows in traces.items():
        if name == "vector" and not vectors:
            if rows:
                raise ValueError("unexpected results for unavailable vector model")
            summary[name] = {"status": "unavailable", "n": 0}
            continue
        if len(rows) != len(gold) or {row["qid"] for row in rows} != gold.keys():
            raise ValueError("unaccounted or duplicate query")
        groups = defaultdict(list)
        for row in rows:
            ids, ms = row["evidence"], row["ms"]
            if (len(set(ids)) != len(ids) or not set(ids) <= docs or len(ids) > LIMIT
                    or len(ms) != REPEATS or any(not math.isfinite(t) or t < 0 for t in ms)):
                raise ValueError("invalid retrieval trace")
            groups[gold[row["qid"]][0]].append(row)
        summary[name] = {"status": "measured" if vectors or name == "keyword" else "without_embeddings",
                         **score(rows, gold), "routes": dict(Counter(r["channel"] for r in rows)),
                         "by_group": {key: score(items, gold) for key, items in groups.items()}}
    return summary


def identity_hash(record):
    return digest({k: v for k, v in record.items() if k not in {"summary", "traces", "identity_hash"}})


def check_result(record):
    data, gold, identities = load_inputs()
    if (record["study"] != data["id"] or record["origin"] != "synthetic" or record["split"] != "development"
            or (record["k"], record["limit"], record["repeats"]) != (K, LIMIT, REPEATS)):
        raise ValueError("unexpected benchmark identity or parameters")
    if record["inputs"] != identities or record["trace_hash"] != digest(record["traces"]):
        raise ValueError("input or trace hash mismatch")
    if record.get("identity_hash") != identity_hash(record):
        raise ValueError("run identity hash mismatch")
    summary = summarize(record["traces"], data, gold, record["model"]["available"])
    if record["summary"] != summary:
        raise ValueError("reported figures differ from recomputation")
    return {key: {k: v for k, v in row.items() if k != "by_group"} for key, row in summary.items()}


def stable_id(key):
    return str(uuid5(NAMESPACE_URL, "https://benchmark.test/" + key))


def seed(db, data, vectors):
    from app.knowledge.service import refresh_conflicts
    from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage

    scopes, libraries, identifiers = {}, {}, {}
    for key, name in data["merchants"].items():
        scopes[key] = stable_id("merchant-" + key)
        db.add(Merchant(id=scopes[key], name=name, industry="餐饮", site=f"https://{key}.test"))
        libraries[key] = stable_id("library-" + key)
        db.add(KnowledgeLibrary(id=libraries[key], merchant_id=scopes[key]))
    db.flush()
    for row, vector in zip(data["evidence"], vectors, strict=True):
        rid, text = row["id"], row["text"]
        key = rid[0]
        shared = dict(library_id=libraries[key], content=text, evidence=text, source_url=f"https://{key}.test/{rid}",
                      credibility_score=80, source_class="official_site", freshness_status="fresh")
        item, passage = stable_id("item-" + rid), stable_id("page-" + rid)
        identifiers[item] = identifiers[passage] = rid
        db.add(KnowledgeItem(**shared, id=item, kind=row["kind"], trust_status="extracted",
                             review_status="confirmed"))
        db.add(PagePassage(**shared, id=passage, merchant_id=scopes[key], embedding=vector,
                           content_hash=hashlib.sha256(text.encode()).hexdigest()))
    db.flush()
    # Calculate conflicts in the production path before consulting the fixture labels.
    for library in libraries.values():
        refresh_conflicts(db, library)
    predicted = {rid for key, rid in identifiers.items() if key == stable_id("item-" + rid)
                 and db.get(KnowledgeItem, key).conflict_group_id}
    expected = {row["id"] for row in data["evidence"] if row.get("conflict")}
    if predicted != expected:
        raise ValueError(f"unexpected conflict assignments: {sorted(predicted ^ expected)}")
    return scopes, identifiers


def retrieve(db, method, text, scope):
    from app.retrieval.hybrid import retrieve_adaptive, retrieve_hybrid, retrieve_vectors
    from app.retrieval.service import search

    if method == "keyword":
        return search(db, text, scope, limit=LIMIT, record=False)
    if method == "vector":
        return retrieve_vectors(db, text, scope, limit=LIMIT)
    if method == "hybrid":
        return retrieve_hybrid(db, text, scope, limit=LIMIT)
    return retrieve_adaptive(db, text, scope, limit=LIMIT, use_graph=method == "adaptive")


def run_queries(db, data, vectors, model):
    from app.retrieval import embedder

    scopes, identifiers = seed(db, data, vectors)
    active = [m for m in METHODS if model["available"] or m != "vector"]
    traces = {name: [] for name in METHODS}
    for method in active:
        retrieve(db, method, "适合朋友聚餐的地方", "")
    for repeat in range(REPEATS):
        for method in active[repeat:] + active[:repeat]:
            for idx, query in enumerate(data["queries"]):
                scope = scopes[query["scope"]] if "scope" in query else ""
                db.expunge_all()
                # Avoid charging one method for another method's cached query vector.
                embedder._query_cache = None
                start = time.perf_counter_ns()
                result = retrieve(db, method, query["text"], scope)
                elapsed = round((time.perf_counter_ns() - start) / 1e6, 4)
                diagnostics = result.diagnostics or {}
                route = diagnostics.get("route", {})
                if model["available"] and diagnostics.get("embed_status") == "fail":
                    raise RuntimeError("unexpected embedding failure")
                ids = list(dict.fromkeys(identifiers[hit.item_id] for hit in result.hits))
                row = {"qid": query["id"], "channel": route.get("channel", method),
                       "attempts": route.get("attempts", [method]), "evidence": ids}
                if not repeat:
                    traces[method].append({**row, "ms": [elapsed]})
                else:
                    previous = traces[method][idx]
                    if any(previous[key] != value for key, value in row.items()):
                        raise RuntimeError(f"unstable ranking: {method} {query['id']}")
                    previous["ms"].append(elapsed)
    return traces


def installed_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def source_hashes():
    files = [Path(__file__), *sorted((API / "app/retrieval").glob("*.py")),
             *(API / "app/knowledge" / name for name in ("conflicts.py", "limits.py", "service.py", "credibility.py", "warranty.py"))]
    return {p.relative_to(API).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def measure():
    import re
    if (os.getenv("GEO_ISOLATED") != "1" or os.getenv("HF_HUB_OFFLINE") != "1"
            or not re.fullmatch(r"postgresql\+psycopg://geo_isolated:[0-9a-f]{48}@127\.0\.0\.1:\d+/postgres",
                                os.getenv("DATABASE_URL", ""))):
        raise RuntimeError("use the disposable PostgreSQL launcher")
    sys.path.insert(0, str(API))
    sources = source_hashes()
    from app.db import SessionLocal
    from app.retrieval import embedder
    from app.retrieval.hybrid import VECTOR_FLOOR

    data, gold, identities = load_inputs()
    docs = data["evidence"]
    vectors = embedder.embed_passages([row["text"] for row in docs])
    available = len(vectors) == len(docs) and all(vectors) and bool(embedder.embed_query("预热向量模型"))
    model = {"available": available, "name": embedder.MODEL_NAME, "status": embedder.embedding_status(),
             "vector_floor": VECTOR_FLOOR, "fastembed": installed_version("fastembed"),
             "onnxruntime": installed_version("onnxruntime")}
    if available:
        model["dimensions"] = len(vectors[0])
        model["vectors_hash"] = digest(vectors)
    else:
        os.environ["GEO_SKIP_EMBED"] = "1"
        vectors = [None] * len(docs)
    with SessionLocal() as db:
        traces = run_queries(db, data, vectors, model)
    if sources != source_hashes():
        raise RuntimeError("retrieval code changed during the benchmark")
    record = {"study": data["id"], "origin": "synthetic", "split": "development",
            "created_at": datetime.now(UTC).isoformat(), "inputs": identities, "sources": sources,
            "model": model, "k": K, "limit": LIMIT, "repeats": REPEATS,
            "traces": traces, "trace_hash": digest(traces), "summary": summarize(traces, data, gold, available)}
    record["identity_hash"] = identity_hash(record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path, help="new JSON file from a disposable local database")
    group.add_argument("--replay", type=Path, help="verify an existing result without PostgreSQL or BGE")
    group.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.output:
        if args.output.exists():
            raise FileExistsError(args.output)
        sys.path.insert(0, str(API / "scripts"))
        from isolated_check import cluster
        with cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
            env.pop("GEO_SKIP_EMBED", None)
            env["HF_HUB_OFFLINE"] = "1"
            subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--worker", str(args.output.resolve())],
                           cwd=API, env=env, check=True)
        return
    if args.worker:
        record = measure()
        summary = check_result(record)
        with args.worker.open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
    else:
        saved = json.loads(args.replay.read_text(encoding="utf-8"))
        summary = check_result(saved)
        if saved["sources"] != source_hashes():
            print("Recomputed saved observations. Current code differs from the measured snapshot.", file=sys.stderr)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

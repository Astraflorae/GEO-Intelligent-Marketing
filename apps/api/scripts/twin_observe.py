"""Observe synthetic twin scenes in a disposable database. No reference labels or inference."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(API))

from scripts import benchmark_diagnosis as rule, benchmark_retrieval as retrieval
from scripts.benchmark_diagnosis import digest, require, uid


METHODS = ("keyword", "vector", "hybrid", "adaptive")
TOP = 3
KIND_MAP = {"price": "products", "product": "products"}


def _validate(data):
    """Only the observation inventory belongs in this process."""
    require(isinstance(data, dict) and set(data) == {
        "merchants", "industries", "site", "kb", "index_snapshot", "questions"
    }, "unexpected inventory fields")
    owners = data["merchants"]
    require(isinstance(owners, dict) and owners and isinstance(data["industries"], dict)
            and owners.keys() == data["industries"].keys(), "missing merchant or industry")
    for key, name in owners.items():
        require(isinstance(key, str) and re.fullmatch("[a-zA-Z0-9]", key)
                and isinstance(name, str) and name.strip() and len(name) <= 80
                and data["industries"][key] in ("餐饮", "零售"), "invalid merchant")
    identifiers = set()
    for layer in ("site", "kb", "questions"):
        fields = {"id", "text"} | {"site": set(), "kb": {"kind"}, "questions": {"merchant"}}[layer]
        require(isinstance(data[layer], list), "invalid row list")
        seen = set()
        for row in data[layer]:
            require(isinstance(row, dict) and set(row) == fields
                    and isinstance(row["text"], str) and row["text"].strip()
                    and isinstance(row["id"], str) and row["id"].strip() and row["id"] not in seen,
                    "unexpected row or duplicate ID")
            seen.add(row["id"])
            if layer == "questions":
                require(row["merchant"] in owners, "unknown merchant")
            else:
                key = row["id"]
                require(len(key) == 3 and key[0] in owners and re.fullmatch("[0-9]{2}", key[1:])
                        and key not in identifiers, "invalid or duplicate document ID")
                identifiers.add(key)
                if layer == "kb":
                    require(isinstance(row["kind"], str) and row["kind"], "missing knowledge kind")
    require(len(data["questions"]) == len(owners)
            and {q["merchant"] for q in data["questions"]} == set(owners), "need one question per merchant")
    index = data["index_snapshot"]
    require(isinstance(index, list) and len(set(index)) == len(index)
            and set(index) <= {r["id"] for r in data["kb"]}, "invalid KB index")


def _sources():
    files = {**rule.sources(), **retrieval.source_hashes()}
    files["scripts/twin_observe.py"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return files


def _seed(db, data):
    """Reuse the benchmark's UUIDs, review status, source, timestamps and conflict refresh."""
    from app.knowledge.limits import KIND_KEYS
    from app.models import Merchant
    require(all(k["kind"] in KIND_KEYS for k in data["kb"]), "unknown KB kind")
    rule.seed(db, data)
    # The original fixture defaults all merchants to dining. Set the actual
    # industry before making any queries. Conflict refresh is per library.
    for key, industry in data["industries"].items():
        db.get(Merchant, uid(key)).industry = industry
    db.flush()


def _conflicts(db, ids):
    from sqlalchemy import select
    from app.models import KnowledgeItem
    statement = select(KnowledgeItem.id).where(KnowledgeItem.conflict_group_id.is_not(None))
    return sorted(ids[key] for key in db.scalars(statement))


def _check_hits(hits, owner, ids, available):
    for hit in hits:
        key = ids[hit.item_id]
        require(key[0] == owner and hit.merchant_id == uid(owner)
                and key in available and available[key] == hit.source_kind,
                "candidate outside the merchant or index snapshot")


def _elapsed(start):
    return round((time.perf_counter_ns() - start) / 1e6, 4)


def _rules(db, data, ids, available):
    from app.degeo.evidence import load_kb_docs, load_site_docs

    _seed(db, data)
    found = {}
    for i, q in enumerate(data["questions"]):
        methods = tuple(k for k in rule.METHODS if k != "no_fact_check")
        shift = i % len(methods)
        for method in methods[shift:] + methods[:shift]:
            db.expunge_all()
            start = time.perf_counter_ns()
            result = rule.search(db, method, q["text"], uid(q["merchant"]))
            found[method, q["id"]] = result, _elapsed(start)
            _check_hits(result[1], q["merchant"], ids, available)

    # A late fact can be seen by the supply scan, never by the preceding search.
    rule.seed(db, data, late=True)
    traces = {method: [] for method in rule.METHODS}
    for i, q in enumerate(data["questions"]):
        owner = q["merchant"]
        db.expunge_all()
        start = time.perf_counter_ns()
        site = load_site_docs(db, uid(owner))
        kb = load_kb_docs(db, uid(owner))
        load_ms = _elapsed(start)
        scoped = {key: v for key, v in ids.items() if v[0] == owner}
        require({doc.row_id for doc in site + kb} == set(scoped), "incomplete or foreign supply")
        shift = i % len(rule.METHODS)
        for method in rule.METHODS[shift:] + rule.METHODS[:shift]:
            check = method != "no_fact_check"
            result, search_ms = found[method if check else "full", q["id"]]
            start = time.perf_counter_ns()
            decision = rule.diagnose(q["text"], data["merchants"][owner], site, kb, result, scoped, check=check)
            judge_ms = _elapsed(start)
            traces[method].append(dict(id=q["id"], **decision, search_ms=search_ms, supply_ms=load_ms,
                                       judge_ms=judge_ms, elapsed_ms=round(search_ms + load_ms + judge_ms, 4)))
    return traces, _conflicts(db, ids)


def _search(db, data, ids, available):
    from app.models import PagePassage
    from app.retrieval import embedder
    from app.retrieval.hybrid import VECTOR_FLOOR

    _seed(db, data)
    flagged = _conflicts(db, ids)
    # Only crawled site passages are embedded, never the KB rows.
    with patch.dict(os.environ, GEO_SKIP_EMBED="0"):
        vectors = embedder.embed_passages([p["text"] for p in data["site"]])
        require(len(vectors) == len(data["site"]) and all(v and len(v) == 512 for v in vectors)
                and embedder.embed_query("预热向量模型"), "local embedding model unavailable")
        for doc, vector in zip(data["site"], vectors, strict=True):
            db.get(PagePassage, uid(doc["id"])).embedding = vector
        db.flush()
        for method in METHODS:
            retrieval.retrieve(db, method, "预热查询", uid(data["questions"][0]["merchant"]))
        traces = {method: [] for method in METHODS}
        for i, q in enumerate(data["questions"]):
            shift = i % len(METHODS)
            for method in METHODS[shift:] + METHODS[:shift]:
                db.expunge_all()
                embedder._query_cache = None
                start = time.perf_counter_ns()
                result = retrieval.retrieve(db, method, q["text"], uid(q["merchant"]))
                elapsed = _elapsed(start)
                diag = result.diagnostics or {}
                require(diag.get("embed_status") != "fail" and embedder.embedding_status() != "fail",
                        "unexpected query embedding failure")
                _check_hits(result.hits, q["merchant"], ids, available)
                route = diag.get("route") or {}
                unique = {}
                for hit in result.hits:
                    unique.setdefault(ids[hit.item_id], hit)
                top = list(unique)[:TOP]
                traces[method].append(dict(
                    id=q["id"], hits=top, scores=[unique[k].score for k in top],
                    match_methods=[unique[k].match_method for k in top],
                    route=route.get("channel", method), reason=route.get("reason", "固定检索方式"),
                    attempts=route.get("attempts", [method]), elapsed_ms=elapsed))
    return traces, dict(vector_model=embedder.MODEL_NAME, vector_floor=VECTOR_FLOOR, dimensions=512,
                        vectors_hash=digest(vectors), fastembed=version("fastembed"),
                        onnxruntime=version("onnxruntime"), indexed_conflicts=flagged)


def observe(data):
    """Worker only. Database imports occur strictly after the offline cluster guard."""
    rule.guard()
    require(os.getenv("GEO_TWIN_WORKER") == "1", "use run(data) with a fresh isolated cluster")
    _validate(data)
    sources = _sources()
    from app.db import SessionLocal
    from app.models import KnowledgeItem, Merchant, PagePassage
    from sqlalchemy import select
    from sqlalchemy.engine import make_url

    meta = dict(protocol="twin-observe-v1", created_at=datetime.now(UTC).isoformat(),
                inputs_hash=digest(data), kind_map=KIND_MAP, sources=sources,
                python=list(sys.version_info[:3]), rule_limit=rule.LIMIT, rule_embeddings=False,
                search_limit=retrieval.LIMIT, top=TOP, llm_calls=0, published=0)
    normalized = {**data, "kb": [{**r, "kind": KIND_MAP.get(r["kind"], r["kind"])} for r in data["kb"]]}
    ids = {uid(d["id"]): d["id"] for layer in ("site", "kb") for d in data[layer]}
    available = {r["id"]: "passage" for r in data["site"]}
    available.update({k: "item" for k in data["index_snapshot"]})
    def baseline(db):
        # Alembic adds six demonstration merchants but no search documents.
        require(all(db.scalar(select(model.id).limit(1)) is None for model in (KnowledgeItem, PagePassage)),
                "unexpected search data")
        return set(db.scalars(select(Merchant.id)))

    with SessionLocal() as db:
        require(db.get_bind().url == make_url(os.environ["DATABASE_URL"]), "unexpected database")
        original = baseline(db)
        require(original.isdisjoint(uid(k) for k in data["merchants"]), "unexpected scenario before trial")
        rules, late_conflicts = _rules(db, normalized, ids, available)
        db.rollback()
    with SessionLocal() as db:
        require(baseline(db) == original, "first trial did not roll back")
        search, details = _search(db, normalized, ids, available)
        db.rollback()
        require(baseline(db) == original, "second trial did not roll back")
    require(sources == _sources(), "application changed during observation")
    meta.update(**details, supply_conflicts=late_conflicts)
    return dict(rules=rules, search=search, meta=meta)


def run(data):
    """Start a temporary, empty database and discard it before returning the observations."""
    from scripts.isolated_check import cluster
    _validate(data)
    payload = json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
    with cluster() as env:
        env.pop("GEO_LIVE_CRAWL", None)
        env.pop("GEO_TEST_GONGNIU_EXPORT", None)
        env.update(GEO_TWIN_WORKER="1", HF_HUB_OFFLINE="1", GEO_SKIP_EMBED="1")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--worker"],
                              input=payload, cwd=API, env=env, stdout=subprocess.PIPE, check=True)
    result = json.loads(proc.stdout)
    require(result["meta"]["inputs_hash"] == digest(data), "worker input drift")
    return result


if __name__ == "__main__":
    require(sys.argv[1:] == ["--worker"], "call run(data) from the development runner")
    observation = observe(json.loads(sys.stdin.buffer.read()))
    sys.stdout.buffer.write(json.dumps(observation, ensure_ascii=False, allow_nan=False).encode("utf-8"))

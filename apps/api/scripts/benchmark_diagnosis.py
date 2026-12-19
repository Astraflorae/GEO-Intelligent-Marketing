"""Rule-only development ablations. Use only disposable PostgreSQL with embeddings disabled."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

API = Path(__file__).resolve().parents[1]
FIXTURE = API.parents[1] / "research/fixtures/diagnosis_dev"
METHODS = ("full", "no_route", "no_graph", "no_fact_check")
CLASSES = {"covered", "extract_gap", "retrieve_gap", "missing_site", "crawl_gap", "insufficient"}
LIMIT = 8


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def sources():
    paths = [Path(__file__), API / "scripts/isolated_check.py", API / "app/models.py", API / "app/monitor/questions.py"]
    for directory in ("retrieval", "knowledge", "degeo"):
        paths.extend(sorted((API / "app" / directory).glob("*.py")))
    return {path.relative_to(API).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def load_inputs():
    data = json.loads((FIXTURE / "inputs.json").read_text(encoding="utf-8-sig"))
    require(set(data) == {"origin", "split", "merchants", "site", "kb", "index_snapshot", "questions"}
            and (data["origin"], data["split"]) == ("synthetic", "development"), "synthetic development only")
    ids = set()
    for layer in ("site", "kb"):
        for doc in data[layer]:
            allowed = {"id", "text"} if layer == "site" else {"id", "kind", "text", "status", "freshness"}
            require(set(doc) <= allowed and doc["id"] not in ids and doc["id"][0] in data["merchants"]
                    and doc["text"].strip(), "unexpected document")
            ids.add(doc["id"])
    keys = data["index_snapshot"]
    require(len(set(keys)) == len(keys) and set(keys) <= {d["id"] for d in data["kb"]}, "invalid index snapshot")
    seen = set()
    for row in data["questions"]:
        require(set(row) == {"id", "text", "merchant"} and row["merchant"] in data["merchants"]
                and row["text"].strip() and row["id"] not in seen, "invalid or labeled query")
        seen.add(row["id"])
    return data


def gold_for(data):
    truth = json.loads((FIXTURE / "gold.json").read_text(encoding="utf-8-sig"))
    gold = {row["id"]: row for row in truth["labels"]}
    questions = {q["id"]: q["merchant"] for q in data["questions"]}
    docs = data["site"] + data["kb"]
    require((truth["origin"], truth["split"]) == ("synthetic", "development")
            and len(gold) == len(truth["labels"]) and gold.keys() == questions.keys(), "gold accounting mismatch")
    for key, row in gold.items():
        expected = row["support"]
        require(row["verdict"] in CLASSES and row["reason"].strip() and len(expected) == len(set(expected))
                and set(expected) <= {d["id"] for d in docs if d["id"][0] == questions[key]}, "bad gold evidence")
    return gold


def guard():
    require(all(os.getenv(k) == "1" for k in ("GEO_ISOLATED", "GEO_SKIP_EMBED", "HF_HUB_OFFLINE"))
            and re.fullmatch(r"postgresql\+psycopg://geo_isolated:[0-9a-f]{48}@127\.0\.0\.1:\d+/postgres",
                             os.getenv("DATABASE_URL", "")), "disposable offline PostgreSQL required")


def uid(key):
    return str(uuid5(NAMESPACE_URL, "https://diagnosis.test/" + key))


def seed(db, data, *, late=False):
    """Run retrieval against the earlier snapshot before appending new KB rows for the supply scan."""
    from sqlalchemy.engine import make_url
    from app.knowledge.service import refresh_conflicts
    from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage

    guard()
    require(db.get_bind().url == make_url(os.environ["DATABASE_URL"]), "database does not match disposable worker")
    if not late:
        for key, name in data["merchants"].items():
            db.add(Merchant(id=uid(key), name=name, industry="餐饮", site=f"https://{key}.test"))
            db.add(KnowledgeLibrary(id=uid("lib-" + key), merchant_id=uid(key)))
        db.flush()
    for layer in ("site", "kb"):
        for doc in data[layer]:
            rid, text = doc["id"], doc["text"]
            if late != (layer == "kb" and rid not in data["index_snapshot"]):
                continue
            shared = dict(id=uid(rid), library_id=uid("lib-" + rid[0]), source_url=f"https://{rid[0]}.test/{rid}",
                          content=text, evidence=text, credibility_score=80, source_class="official_site",
                          freshness_status=doc.get("freshness", "fresh"))
            if layer == "site":
                db.add(PagePassage(**shared, merchant_id=uid(rid[0]), content_hash=hashlib.sha256(text.encode()).hexdigest()))
            else:
                db.add(KnowledgeItem(**shared, kind=doc["kind"], review_status=doc.get("status", "confirmed"),
                                     trust_status="extracted", updated_at=datetime(2026, 12, 1, tzinfo=UTC)))
    db.flush()
    for key in data["merchants"]:
        refresh_conflicts(db, uid("lib-" + key))


def search(db, method, text, scope):
    from app.retrieval.hybrid import retrieve_adaptive, retrieve_hybrid
    from app.retrieval.routing import Route, graph_lookup

    if method == "no_route":
        # No attribute/intention classifier. Always query both branches, even for a simple question.
        hybrid = retrieve_hybrid(db, text, scope, limit=LIMIT)
        graph = graph_lookup(db, hybrid.processed, scope, Route("graph", "fixed"), False, LIMIT)
        combined = {}
        for rank in range(LIMIT):
            for result in (graph, hybrid):
                if rank < len(result.hits):
                    hit = result.hits[rank]
                    combined.setdefault(hit.item_id, hit)
        return "fixed_graph_hybrid", list(combined.values())[:LIMIT]
    outcome = retrieve_adaptive(db, text, scope, limit=LIMIT, use_graph=method != "no_graph")
    return outcome.diagnostics["route"]["channel"], outcome.hits


def match(question, site, kb, merchant, *, check):
    from app.degeo import evidence
    from app.degeo.facts import EvidenceLayers, claim_class

    if check:
        return evidence.match_documents(question, site, kb, merchant_name=merchant)
    guard()
    # Scoped to this single-threaded test worker. Keep the original scoring,
    # source, review, freshness, conflict and final action checks intact.
    original = evidence._doc_payload

    def by_threshold(candidate, scene, **kwargs):
        ok = candidate.covered
        layer = EvidenceLayers(related=ok, supports_fact=ok, sufficient=ok, claim_class=claim_class(question, scene.kind))
        with patch.object(evidence, "evaluate_layers", return_value=layer):
            return original(candidate, scene, **kwargs)

    with patch.object(evidence, "_doc_payload", by_threshold):
        return evidence.match_documents(question, site, kb, merchant_name=merchant)


def diagnose(question, name, site, kb, retrieval, identities, *, check):
    from app.degeo.actions import instantiate
    from app.degeo.judge import judge
    from app.degeo.retrieve import retrieve_score

    route, hits = retrieval
    dual = match(question, site, kb, name, check=check)
    dual["retrieved_kb_ids"] = [hit.item_id for hit in hits if hit.source_kind == "item"]
    crawl = {"status": "completed" if site else "never", "bounded": True, "pages_ok": len(site)}
    score = retrieve_score(question, {"hits": [{"content": hit.content} for hit in hits]})
    decision = judge(question=question, crawl=crawl, dual=dual, retrieve_score=score,
                     retrieve_ids=[hit.item_id for hit in hits], extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=decision, diagnosis={}, exposure={}, crawl=crawl, dual=dual, question=question)
    require(all(a["auto_publish"] is False for a in actions), "unexpected automatic action")
    selected = []
    for doc in (dual["candidates"] if dual.get("requirements") else (dual["site_doc"], dual["kb_doc"])):
        if doc:
            selected.append({"id": identities[doc["id"]], "score": doc["score"], "sufficient": doc["sufficient"],
                             "rejection": doc["reject_reasons"]})
    joint = {}
    if dual.get("requirements"):
        slots = []
        for r in dual["requirements"]:
            slot = {"key": r["key"], "label": r["label"]}
            for layer in ("site", "kb"):
                slot[layer] = identities.get(r[layer + "_id"])
                refused = r.get(layer + "_rejected")
                if refused:
                    slot[layer + "_rejected"] = {"id": identities[refused["id"]], "reasons": refused["reasons"]}
            slots.append(slot)
        joint = {
            "requirements": slots,
            "missing_requirements": decision["missing_requirements"], "scope_check": dual["scope_check"],
        }
    return {
        **joint,
        "channel": route, "retrieved": [identities[h.item_id] for h in hits], "selected": selected,
        "verdict": decision["verdict"], "next_action": decision["next_action"],
        "scene": decision["scene_kind"], "conflict": dual["conflict"],
        "actions": [{"type": a["type"], "evidence": [identities[i] for i in a["evidence_ids"]]}
                    for a in actions if a["type"] != "add_monitor_sample"],
    }


def observe(db, data):
    """The prediction phase consumes questions and documents only. No target judgments."""
    from app.degeo.evidence import load_kb_docs, load_site_docs

    seed(db, data)
    questions = data["questions"]
    identities = {uid(d["id"]): d["id"] for d in data["kb"] + data["site"]}
    retrieved = {(method, q["id"]): search(db, method, q["text"], uid(q["merchant"]))
                 for method in METHODS if method != "no_fact_check" for q in questions}
    seed(db, data, late=True)
    docs = {m: (load_site_docs(db, uid(m)), load_kb_docs(db, uid(m))) for m in data["merchants"]}
    traces = {m: [] for m in METHODS}
    for method in METHODS:
        for q in questions:
            owner = q["merchant"]
            found = retrieved["full" if method == "no_fact_check" else method, q["id"]]
            pred = diagnose(q["text"], data["merchants"][owner], *docs[owner], found, identities,
                            check=method != "no_fact_check")
            traces[method].append({"id": q["id"], **pred})
    return traces


def ratio(n, d):
    return {"n": n, "d": d, "rate": round(n / d, 6) if d else None}


def summarize(data, gold, traces):
    require(set(traces) == set(METHODS), "incomplete ablation")
    questions = data["questions"]
    kb = {row["id"] for row in data["kb"]}
    eligible = set(data["index_snapshot"]) | {row["id"] for row in data["site"]}
    all_docs = kb | eligible
    summaries = {}
    for method in METHODS:
        rows = traces[method]
        require([row["id"] for row in rows] == [q["id"] for q in questions], "missing or duplicate prediction")
        counts = Counter()
        wrong, errors, missed, abstained = [], [], [], []
        for query, row, base in zip(questions, rows, traces["full"], strict=True):
            qid, owner = query["id"], query["merchant"]
            actual = "insufficient" if row["verdict"] == "theme_only" else row["verdict"]
            require(actual in CLASSES | {"unknown"}, "unknown prediction class")
            hits, selected = row["retrieved"], row["selected"]
            chosen = [d["id"] for d in selected]
            require(len(hits) <= LIMIT and len(set(hits)) == len(hits) and set(hits) <= eligible
                    and all(type(d["sufficient"]) is bool and 0 <= d["score"] <= 1 for d in selected)
                    and len(chosen) == len(set(chosen)) <= 2 * max(1, len(row.get("requirements", [])))
                    and set(chosen) <= all_docs
                    and all(doc[0] == owner for doc in hits + chosen), "invalid evidence trace")
            if row.get("requirements"):
                slots = row["requirements"]
                bound = {slot[k] for slot in slots for k in ("kb", "site") if slot[k]}
                require(bound == set(chosen) and 2 <= len({s["key"] for s in slots}) == len(slots)
                        and all((not s["kb"] or s["kb"] in kb) and s["site"] not in kb for s in slots),
                        "bad joint evidence binding")
                for layer in ("site", "kb"):
                    for slot in slots:
                        rejected = slot.get(layer + "_rejected")
                        if rejected:
                            require(slot[layer] is None and rejected["id"] in all_docs and rejected["id"][0] == owner
                                    and (rejected["id"] in kb) == (layer == "kb"), "invalid rejected source")
                missing = row["missing_requirements"]
                linked = row["scope_check"]["linked"]
                require(missing == {
                    "kb": [s["label"] for s in slots if not linked or not s["kb"]],
                    "site": [s["label"] for s in slots if not linked or not s["site"]],
                    "retrieval": [s["label"] for s in slots if s["kb"] and s["kb"] not in hits],
                }, "incorrect unmet requirements")
                if actual == "covered":
                    require(linked and not any(missing.values())
                            and all(s["kb"] in hits and s["site"] for s in slots)
                            and all(d["sufficient"] for d in selected), "unsupported joint coverage")
            if method == "no_fact_check":
                require((hits, row["channel"]) == (base["retrieved"], base["channel"]), "retrieval changed")
            if method in ("no_route", "no_graph"):
                require(selected == base["selected"], "supply gate changed")
            evidence = {d["id"] for d in selected if d["sufficient"]}
            truth = gold[qid]
            expected = set(truth["support"])
            target = truth["verdict"]
            counts["required"] += len(expected)
            counts["accepted"] += len(expected & evidence)
            counts["extra"] += len(evidence - expected)
            counts["kb"] += len(expected & kb)
            counts["retrieved"] += len(expected & kb & set(hits))
            if actual != target:
                errors.append({"id": qid, "expected": target, "predicted": actual})
            if actual == "unknown" or row["next_action"] == "abstain":
                abstained.append(qid)
            proposals = [a for a in row["actions"] if a["type"] == "publish_on_site"]
            require(len(proposals) <= 1 and all(set(a["evidence"]) <= set(hits + chosen) for a in row["actions"]),
                    "invalid action trace")
            permitted = target == "missing_site"
            internal = target in ("extract_gap", "retrieve_gap", "crawl_gap")
            counts["internal"] += internal
            counts["required_changes"] += permitted
            counts["proposals"] += bool(proposals)
            counts["internal_changes"] += bool(proposals) and internal
            supported = bool(proposals and set(proposals[0]["evidence"]) & expected & kb & evidence)
            if proposals and (not permitted or not supported):
                wrong.append(qid)
            if permitted and not supported:
                missed.append(qid)
        n = len(rows)
        summaries[method] = {
            "diagnosis_accuracy": ratio(n - len(errors), n), "errors": errors,
            "abstention": ratio(len(abstained), n), "abstained_ids": abstained,
            "wrong_site_proposals": ratio(len(wrong), counts["proposals"]), "wrong_ids": wrong,
            "missed_site_proposals": ratio(len(missed), counts["required_changes"]), "missed_ids": missed,
            "internal_intervention": ratio(counts["internal_changes"], counts["internal"]),
            "kb_recall": ratio(counts["retrieved"], counts["kb"]),
            "evidence_coverage": ratio(counts["accepted"], counts["required"]),
            "accepted_outside_gold": counts["extra"], "channels": dict(Counter(r["channel"] for r in rows)),
        }
    return summaries


def measure():
    guard()
    sys.path.insert(0, str(API))
    snapshot = sources()
    from app.db import SessionLocal

    data = load_inputs()
    with SessionLocal() as db:
        traces = observe(db, data)
        db.rollback()
    gold = gold_for(data)
    require(snapshot == sources(), "source code changed during run")
    record = {"protocol": "diagnosis-dev-v2", "origin": "synthetic", "split": "development", "limit": LIMIT,
              "extra_retrieval": 0, "embeddings": False, "llm_calls": 0, "published": 0,
              "python": list(sys.version_info[:3]), "sources": snapshot, "inputs_hash": digest(data),
              "gold_hash": digest(gold), "traces": traces, "trace_hash": digest(traces),
              "summary": summarize(data, gold, traces)}
    return {**record, "record_hash": digest(record)}


def replay(record):
    data = load_inputs()
    gold = gold_for(data)
    require(record["record_hash"] == digest({k: v for k, v in record.items() if k != "record_hash"})
            and record["inputs_hash"] == digest(data) and record["gold_hash"] == digest(gold)
            and record["trace_hash"] == digest(record["traces"]), "record or fixture drift")
    require(record["protocol"] in {"diagnosis-dev-v1", "diagnosis-dev-v2"}, "unexpected protocol")
    require((record["origin"], record["split"], record["limit"], record["extra_retrieval"],
             record["embeddings"], record["llm_calls"], record["published"]) ==
            ("synthetic", "development", LIMIT, 0, False, 0, 0), "unexpected experiment")
    recomputed = summarize(data, gold, record["traces"])
    require(record["summary"] == recomputed, "summary mismatch")
    return {m: {k: v for k, v in group.items() if isinstance(v, dict) and "rate" in v}
            for m, group in recomputed.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="new JSON observations using disposable PostgreSQL")
    mode.add_argument("--replay", type=Path, help="score a saved JSON offline without a database")
    mode.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.output:
        if args.output.exists():
            parser.error("choose a new observations file")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        sys.path.insert(0, str(API / "scripts"))
        from isolated_check import cluster
        with cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
            subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--worker", str(args.output.resolve())],
                           cwd=API, env=env, check=True)
        return
    if args.worker:
        record = measure()
        results = replay(record)
        with args.worker.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
            stream.write("\n")
    else:
        record = json.loads(args.replay.read_text(encoding="utf-8"))
        results = replay(record)
        if record["sources"] != sources():
            print("Recomputed saved observations only. Source files have changed.", file=sys.stderr)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

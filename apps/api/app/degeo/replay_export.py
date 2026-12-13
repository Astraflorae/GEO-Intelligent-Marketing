"""Offline replay of a persisted DE-GEO job export.

This is not a live crawl, not a paid-API rerun, and not a rewrite of the
saved job. It rebuilds dual-match from exported passages/items only.
"""

from __future__ import annotations

from typing import Any

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, _doc_payload, _norm_text, best_match
from app.degeo.facts import claim_class, claim_requires_support
from app.degeo.judge import judge
from app.degeo.labels import TAU_KB, TAU_SITE
from app.degeo.scenes import detect_scene
from app.degeo.tasks import fingerprint


def docs_from_export(payload: dict[str, Any]) -> tuple[list[Doc], list[Doc]]:
    sources = payload.get("evidence_sources") or {}
    site: list[Doc] = []
    kb: list[Doc] = []
    for row in sources.get("page_passages") or []:
        site.append(
            Doc(
                row_id=str(row.get("id") or ""),
                table="page_passages",
                kind="passage",
                layer="site",
                content=str(row.get("content") or ""),
                source_class=str(row.get("source_class") or "official_site"),
                source_url=str(row.get("source_url") or ""),
            )
        )
    for row in sources.get("knowledge_items") or []:
        doc = Doc(
            row_id=str(row.get("id") or ""),
            table="knowledge_items",
            kind="item",
            layer="kb",
            content=str(row.get("content") or ""),
            source_class=str(row.get("source_class") or ""),
            source_url=str(row.get("source_url") or ""),
            extra={"item_kind": row.get("kind")},
        )
        kb.append(doc)
        if str(row.get("source_class") or "") in {"official_site", "same_brand_host"}:
            site.append(
                Doc(
                    row_id=doc.row_id,
                    table=doc.table,
                    kind=doc.kind,
                    layer="site",
                    content=doc.content,
                    source_class=doc.source_class,
                    source_url=doc.source_url,
                    extra=doc.extra,
                )
            )
    return site, kb


def match_question(
    question: str,
    site_docs: list[Doc],
    kb_docs: list[Doc],
    *,
    merchant_name: str = "",
    question_type: str = "",
) -> dict[str, Any]:
    scene = detect_scene(question, question_type)
    site = best_match(question, site_docs, None, TAU_SITE, scene.kind)
    kb = best_match(question, kb_docs, None, TAU_KB, scene.kind)
    duplicate = False
    if site.doc and kb.doc:
        duplicate = bool(site.doc.source_url) and site.doc.source_url == kb.doc.source_url or _norm_text(site.doc.content) == _norm_text(kb.doc.content)
    site_payload = _doc_payload(site, scene, merchant_name=merchant_name, question=question)
    kb_payload = _doc_payload(kb, scene, merchant_name=merchant_name, question=question, duplicate=duplicate)
    return {
        "match_site_score": site.score,
        "match_kb_score": kb.score,
        "match_fused_score": max(site.score, kb.score),
        "site_covered": site.covered,
        "kb_covered": kb.covered,
        "site_n": site.size,
        "kb_n": kb.size,
        "site_doc": site_payload,
        "kb_doc": kb_payload,
        "evidence_ids": [eid for eid in ((site_payload or {}).get("id"), (kb_payload or {}).get("id")) if eid],
        "embed_skipped": True,
        "tau_site": TAU_SITE,
        "tau_kb": TAU_KB,
        "scene": scene.label,
        "scene_kind": scene.kind,
        "scene_region": scene.region,
        "claim_class": claim_class(question, scene.kind),
        "requires_fact": scene.requires_fact or claim_requires_support(question, scene.kind),
        "fact_site": bool(site_payload and site_payload.get("fact_supported")),
        "fact_kb": bool(kb_payload and kb_payload.get("fact_supported")),
        "related_site": bool(site_payload and site_payload.get("related")),
        "related_kb": bool(kb_payload and kb_payload.get("related")),
        "sufficient_site": bool(site_payload and site_payload.get("sufficient")),
        "sufficient_kb": bool(kb_payload and kb_payload.get("sufficient")),
        "duplicate_layers": duplicate,
        "site_kind": None if site_payload is None else site_payload.get("kind"),
        "kb_kind": None if kb_payload is None else kb_payload.get("kind"),
        "no_supply": site.size == 0 and kb.size == 0,
        "evidence_layers": {
            "retrieved_or_related": bool(site_payload and site_payload.get("related")) or bool(kb_payload and kb_payload.get("related")),
            "supports_required_facts": bool(site_payload and site_payload.get("supports_fact")) or bool(kb_payload and kb_payload.get("supports_fact")),
            "sufficient_to_answer": bool(site_payload and site_payload.get("sufficient")) or bool(kb_payload and kb_payload.get("sufficient")),
        },
    }


def _redact_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if not doc:
        return None
    url = str(doc.get("url") or "")
    path = url.split("://", 1)[-1]
    if "/" in path:
        path = "/" + "/".join(path.split("/")[1:])
    return {
        "kind": doc.get("kind"),
        "table": doc.get("table"),
        "url_path": path or None,
        "excerpt_len": len(str(doc.get("excerpt") or "")),
        "related": doc.get("related"),
        "supports_fact": doc.get("supports_fact"),
        "sufficient": doc.get("sufficient"),
        "reject_reasons": doc.get("reject_reasons") or [],
        "duplicate": doc.get("duplicate"),
    }


def replay_export(payload: dict[str, Any], *, merchant_name: str = "") -> dict[str, Any]:
    export_meta = payload.get("export") or {}
    job = payload.get("job") or {}
    site_docs, kb_docs = docs_from_export(payload)
    name = merchant_name or ((payload.get("report") or {}).get("sections") or {}).get("geo_overview", {}).get("merchant", {}).get("name") or ""
    crawl = {"status": "completed", "pages_ok": len(site_docs), "bounded": True, "max_pages": 10, "hit_page_cap": True}
    diagnosis = payload.get("diagnosis") or {}
    run_diag = (payload.get("runs") or [{}])[0].get("diagnosis") or {}
    diagnosis_for_actions = {
        "ok": True,
        "rule_version": diagnosis.get("rule_version") or run_diag.get("rule_version"),
        "score": diagnosis.get("score"),
        "final_url": diagnosis.get("final_url") or run_diag.get("final_url"),
        "requested_url": diagnosis.get("requested_url") or run_diag.get("requested_url"),
        "checks": run_diag.get("checks") or diagnosis.get("checks") or [],
        "evidence_ids": [],
    }
    scenarios = []
    proposed: list[dict[str, Any]] = []
    for run in payload.get("runs") or []:
        question = str(run.get("question_text") or "")
        qtype = str((run.get("intent") or {}).get("scene_kind") or run.get("question_type") or "")
        dual = match_question(question, site_docs, kb_docs, merchant_name=name, question_type="")
        judged = judge(
            question=question,
            crawl=crawl,
            dual=dual,
            retrieve_score=float((run.get("judge") or {}).get("scores", {}).get("retrieve") or 0),
            retrieve_ids=[],
            extra_retrieves_left=0,
            monitor_valid_n=int((((run.get("diagnosis") or {}).get("exposure") or {}).get("valid_n") or 0)),
            question_type="",
        )
        exposure = (run.get("diagnosis") or {}).get("exposure") or {}
        actions = instantiate(
            judge_out=judged,
            diagnosis=diagnosis_for_actions,
            exposure=exposure,
            crawl=crawl,
            dual=dual,
            question=question,
        )
        old_actions = [
            {"type": item.get("type"), "abc": item.get("abc"), "title": item.get("title"), "stream": item.get("stream")}
            for item in (run.get("actions") or [])
            if item.get("type") != "do_not_act"
        ]
        new_actions = [
            {
                "type": item.get("type"),
                "abc": item.get("abc"),
                "title": item.get("title"),
                "stream": item.get("stream"),
                "group": item.get("group"),
                "claim": item.get("claim"),
                "target_url": item.get("target_url"),
                "check_key": item.get("check_key"),
                "claim_class": item.get("claim_class") or dual.get("claim_class"),
                "origin": "replay_instantiate",
            }
            for item in actions
            if item.get("type") != "do_not_act"
        ]
        for item in new_actions:
            if item.get("group") == "technology" or item.get("stream") == "tech":
                check = str(item.get("check_key") or item.get("type") or "")
                fp = fingerprint("A", str(item.get("type") or ""), "__tech__", f"{check}|{item.get('target_url') or ''}")
            elif item.get("type") == "investigate":
                fp = fingerprint("C", "investigate", "__claim__", str(item.get("claim_class") or dual.get("claim_class") or judged.get("scene_kind") or ""))
            elif item.get("type") == "add_monitor_sample":
                fp = fingerprint("C", "add_monitor_sample", "__monitor__", str(item.get("monitor_scope") or "no_valid|all"))
            else:
                fp = fingerprint(str(item.get("abc") or "C"), str(item.get("type") or ""), str(judged.get("scene") or ""), str(judged.get("scene_kind") or ""))
            proposed.append({**item, "scene": judged.get("scene"), "question": question, "fingerprint": fp, "claim_class": dual.get("claim_class")})
        scenarios.append(
            {
                "question": question,
                "old": {
                    "scene": run.get("scene"),
                    "verdict": run.get("verdict"),
                    "label": (run.get("judge") or {}).get("label"),
                    "headline": run.get("merchant_headline"),
                    "match_site": (run.get("dual_evidence") or {}).get("match_site_score"),
                    "match_kb": (run.get("dual_evidence") or {}).get("match_kb_score"),
                    "fact_site": (run.get("dual_evidence") or {}).get("fact_site"),
                    "fact_kb": (run.get("dual_evidence") or {}).get("fact_kb"),
                    "site_kind": (run.get("dual_evidence") or {}).get("site_kind"),
                    "kb_kind": (run.get("dual_evidence") or {}).get("kb_kind"),
                    "actions": old_actions,
                },
                "replay": {
                    "scene": judged.get("scene"),
                    "scene_kind": judged.get("scene_kind"),
                    "region": dual.get("scene_region"),
                    "verdict": judged.get("verdict"),
                    "label": judged.get("label"),
                    "headline": judged.get("merchant_headline"),
                    "reason": (judged.get("uncertainty") or {}).get("reason"),
                    "next_action": judged.get("next_action"),
                    "sufficient": judged.get("sufficient"),
                    "evidence_layers": judged.get("evidence_layers"),
                    "match_site": dual.get("match_site_score"),
                    "match_kb": dual.get("match_kb_score"),
                    "site": _redact_doc(dual.get("site_doc")),
                    "kb": _redact_doc(dual.get("kb_doc")),
                    "actions": new_actions,
                },
                "mode": "offline_corpus_replay",
            }
        )
    dedup: dict[str, dict[str, Any]] = {}
    for item in proposed:
        key = str(item.get("fingerprint") or "")
        if key not in dedup:
            dedup[key] = item
    old_tasks = [
        {
            "id": task.get("id"),
            "abc": task.get("abc"),
            "action_type": task.get("action_type"),
            "scene": task.get("scene"),
            "title": task.get("title"),
            "fingerprint": task.get("fingerprint"),
            "priority": task.get("priority"),
            "status": task.get("status"),
            "reason": task.get("description"),
            "origin": "exported_persisted_task",
            "preserved": True,
        }
        for task in payload.get("tasks") or []
    ]
    monitor = payload.get("evidence_sources", {}).get("monitor_runs") or []
    return {
        "mode": "offline_corpus_replay",
        "not_a_full_rerun": True,
        "full_rerun_missing": ["live_merchant_db", "crawl_job", "embeddings", "paid_monitor_apis"],
        "corpus": {
            "exported_page_passages": len((payload.get("evidence_sources") or {}).get("page_passages") or []),
            "site_docs_loaded": len(site_docs),
            "knowledge_items": len((payload.get("evidence_sources") or {}).get("knowledge_items") or []),
            "monitor_runs": len(monitor),
            "valid_n_export": export_meta.get("valid_n"),
            "web_capable_succeeded_n": sum(1 for row in monitor if str(row.get("status") or "") == "succeeded"),
            "search_executed_n": sum(1 for row in monitor if row.get("search_executed")),
            "note": "site_docs_loaded may include official KB items also treated as site. web_capable succeeded ≠ search_executed. This is not the report's full-corpus passage/KB counts.",
        },
        "job": {
            "id": job.get("id"),
            "engine_version": job.get("engine_version"),
            "status": job.get("status"),
            "created_at": job.get("created_at"),
            "finished_at": job.get("finished_at"),
            "total": job.get("total"),
            "task_count_export": export_meta.get("task_count"),
            "snapshot": True,
            "rerun": False,
        },
        "scenarios": scenarios,
        "old_tasks_preserved": old_tasks,
        "proposed_tasks_replay": list(dedup.values()),
        "counts": {
            "old_scenarios": len(payload.get("runs") or []),
            "old_tasks": len(old_tasks),
            "proposed_after_dedup": len(dedup),
        },
    }

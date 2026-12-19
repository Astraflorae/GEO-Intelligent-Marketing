"""Offline replay of a persisted DE-GEO job export.

This is not a live crawl, not a paid-API rerun, and not a rewrite of the
saved job. It rebuilds dual-match from exported passages/items only.
"""

from __future__ import annotations

from typing import Any

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents as match_question
from app.degeo.judge import judge
from app.degeo.tasks import priority_summary, task_key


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
                extra={key: row.get(key) for key in ("page_id", "freshness_status")},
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
            extra={"item_kind": row.get("kind"), **{key: row.get(key) for key in (
                "page_id", "review_status", "trust_status", "freshness_status", "conflict_group_id"
            )}},
        )
        kb.append(doc)
    return site, kb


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
    coverage = (payload.get("report") or {}).get("sections", {}).get("site_coverage") or {}
    crawl = {"status": coverage.get("status") or ("completed" if site_docs else "never"),
             "pages_ok": coverage.get("pages_ok"), "bounded": True, "max_pages": coverage.get("max_pages")}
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
        qtype = str(run.get("question_type") or "")
        dual = match_question(question, site_docs, kb_docs, merchant_name=name, question_type=qtype)
        judged = judge(
            question=question,
            crawl=crawl,
            dual=dual,
            retrieve_score=float((run.get("judge") or {}).get("scores", {}).get("retrieve") or 0),
            retrieve_ids=[],
            extra_retrieves_left=0,
            monitor_valid_n=int((((run.get("diagnosis") or {}).get("exposure") or {}).get("valid_n") or 0)),
            question_type=qtype,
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
                "fingerprint": task_key({"scene": judged.get("scene"), "judge": judged, "dual_evidence": dual}, item)[0],
                "score": item.get("score"), "priority": item.get("priority"),
                "score_breakdown": item.get("score_breakdown"),
                "evidence_refs": item.get("evidence_refs"), "cost": item.get("cost"),
                "site_change": {"target_url": item.get("target_url")} if item.get("site_change") else None,
                "origin": "replay_instantiate",
            }
            for item in actions
            if item.get("type") != "do_not_act"
        ]
        for item in new_actions:
            proposed.append({**item, "scene": judged.get("scene"), "question": question, "run_id": run.get("id"),
                             "valid_n": exposure.get("valid_n"), "mention_n": exposure.get("mention_n"),
                             "conflict": dual.get("conflict")})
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
        dedup.setdefault(key, {"contributions": []})["contributions"].append(item)
    for task in dedup.values():
        rows = task["contributions"]
        best = max(rows, key=lambda row: row["priority"])
        task.update(best)
        task.update(priority_summary(rows, best["type"]))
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
            "web_capable_succeeded_n": sum(1 for row in monitor if row.get("status") == "succeeded" and row.get("web_search")),
            "search_executed_n": sum(1 for row in monitor if row.get("status") == "succeeded" and row.get("web_search") and row.get("search_executed")),
            "note": "Only exported passages count as site supply. No hybrid search was rerun; historical retrieval scores are not proof of a hit.",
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

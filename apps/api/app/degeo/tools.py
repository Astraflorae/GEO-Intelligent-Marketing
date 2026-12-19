"""Read-only tools wrapping stored diagnosis, retrieval, KB, and monitor stats.

No live DashScope/Ark/DeepSeek. Unconfigured adapters stay stub at the monitor
layer; this module only reads already-stored rows.
"""

from __future__ import annotations

from collections import defaultdict
from time import perf_counter
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.degeo.intent import label_intent
from app.degeo.traces import Tracer
from app.diagnosis.rules import DISCLAIMER, POINTS, RULE_VERSION
from app.knowledge.limits import MAX_PAGES
from app.models import (
    CrawlJob,
    DiagnosisReport,
    KnowledgeItem,
    KnowledgeLibrary,
    Merchant,
    MonitorBatch,
    MonitorQuestion,
    MonitorRun,
    PagePassage,
)
from app.monitor.evals import summarize_eval_kinds
from app.monitor.history_links import annotate_run_dicts, effective_question_ids
from app.monitor.metrics import paired_compare, summarize
from app.retrieval.hybrid import retrieve_adaptive, retrieve_hybrid

TOOL_NAMES = (
    "get_merchant",
    "get_diagnosis",
    "list_knowledge",
    "search_knowledge",
    "get_crawl_status",
    "list_questions",
    "list_monitor_batches",
    "summarize_visibility",
    "paired_compare",
    "get_run_excerpt",
)


def _ok(data: dict[str, Any], evidence_ids: list[str] | None = None) -> dict[str, Any]:
    payload = dict(data)
    payload["ok"] = True
    payload["evidence_ids"] = evidence_ids or []
    return payload


def _err(code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "detail": detail, "evidence_ids": []}


def get_merchant(db: Session, merchant_id: str, tracer: Tracer | None = None) -> dict[str, Any]:
    started = perf_counter()
    merchant = db.get(Merchant, merchant_id, options=(selectinload(Merchant.competitors), selectinload(Merchant.aliases)))
    if merchant is None:
        out = _err("not_found", "商家不存在。")
    else:
        out = _ok(
            {
                "id": merchant.id,
                "name": merchant.name,
                "site": merchant.site,
                "industry": merchant.industry,
                "city": merchant.city,
                "competitors": [item.name for item in merchant.competitors],
                "aliases": [item.alias for item in merchant.aliases],
            }
        )
    if tracer:
        tracer.tool("get_merchant", {"merchant_id": merchant_id}, out, started)
    return out


def get_diagnosis(db: Session, merchant_id: str, tracer: Tracer | None = None) -> dict[str, Any]:
    """Stored report only. Does not rerun diagnosis or change jianyin-geo-tech-v1 weights."""
    started = perf_counter()
    report = db.scalar(
        select(DiagnosisReport)
        .options(selectinload(DiagnosisReport.checks))
        .where(DiagnosisReport.merchant_id == merchant_id, DiagnosisReport.status == "completed")
        .order_by(DiagnosisReport.created_at.desc())
        .limit(1)
    )
    if report is None:
        out = _err("no_diagnosis", "没有已完成的技术诊断报告。诊断分不是推荐率。")
        if tracer:
            tracer.tool("get_diagnosis", {"merchant_id": merchant_id}, out, started)
        return out
    ids: list[str] = []
    checks = []
    for check in report.checks:
        eid = None
        if tracer:
            eid = tracer.add_evidence(
                kind="diagnosis_check",
                table="diagnosis_checks",
                row_id=check.id,
                field="status",
                excerpt=f"{check.check_key} {check.status} {check.score}/{check.max_score}",
                layer="tech",
                score=check.score / max(check.max_score, 1),
            )
        if eid:
            ids.append(eid)
        checks.append(
            {
                "id": check.id,
                "key": check.check_key,
                "title": check.title,
                "status": check.status,
                "score": check.score,
                "max_score": check.max_score,
                "points_catalog": POINTS.get(check.check_key),
                "summary": check.summary,
                "suggestion": check.suggestion,
                "evidence": check.evidence,
            }
        )
    out = _ok(
        {
            "report_id": report.id,
            "rule_version": report.rule_version or RULE_VERSION,
            "disclaimer": DISCLAIMER,
            "score": report.score,
            "band": report.band,
            "band_label": report.band_label,
            "extract_mode": report.extract_mode,
            "requested_url": report.requested_url,
            "final_url": report.final_url,
            "checks": checks,
            "weights_frozen": True,
        },
        ids,
    )
    if tracer:
        tracer.tool("get_diagnosis", {"merchant_id": merchant_id, "stored": True}, out, started)
    return out


def get_crawl_status(db: Session, merchant_id: str, tracer: Tracer | None = None) -> dict[str, Any]:
    started = perf_counter()
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant_id))
    if library is None:
        ids: list[str] = []
        if tracer:
            eid = tracer.add_evidence(
                kind="merchant",
                table="merchants",
                row_id=merchant_id,
                field="site",
                excerpt="尚未采集。有限页数上限不是整站缺失。",
                layer="site",
            )
            if eid:
                ids.append(eid)
        out = _ok(
            {
                "library_id": None,
                "job_id": None,
                "status": "never",
                "pages_ok": 0,
                "pages_fail": 0,
                "pages_found": 0,
                "max_pages": MAX_PAGES,
                "bounded": True,
                "note": "尚未采集。有限采集上限不是整站缺失。",
            },
            ids,
        )
        if tracer:
            tracer.tool("get_crawl_status", {"merchant_id": merchant_id}, out, started)
        return out
    job = db.scalar(select(CrawlJob).where(CrawlJob.library_id == library.id).order_by(CrawlJob.created_at.desc()).limit(1))
    ids: list[str] = []
    if job is not None and tracer:
        eid = tracer.add_evidence(
            kind="crawl_job",
            table="crawl_jobs",
            row_id=job.id,
            field="status",
            excerpt=f"{job.status} ok={job.pages_ok} fail={job.pages_fail} cap={MAX_PAGES}",
            layer="site",
        )
        if eid:
            ids.append(eid)
    out = _ok(
        {
            "library_id": library.id,
            "job_id": None if job is None else job.id,
            "status": "never" if job is None else job.status,
            "pages_ok": 0 if job is None else job.pages_ok,
            "pages_fail": 0 if job is None else job.pages_fail,
            "pages_found": 0 if job is None else job.pages_found,
            "pages_skipped": 0 if job is None else job.pages_skipped,
            "error_message": "" if job is None else job.error_message,
            "max_pages": MAX_PAGES,
            "bounded": True,
            "hit_page_cap": bool(job is not None and (job.pages_ok + job.pages_fail + job.pages_skipped) >= MAX_PAGES),
            "note": "采集最多 10 页、深度 1。未爬到的路径不得写成整站不存在。",
        },
        ids,
    )
    if tracer:
        tracer.tool("get_crawl_status", {"merchant_id": merchant_id}, out, started)
    return out


def list_knowledge(db: Session, merchant_id: str, tracer: Tracer | None = None) -> dict[str, Any]:
    started = perf_counter()
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant_id))
    if library is None:
        out = _ok({"library_id": None, "items": [], "passages": 0, "item_total": 0, "semantic_edges": 0})
        if tracer:
            tracer.tool("list_knowledge", {"merchant_id": merchant_id}, out, started)
        return out
    items = db.scalars(
        select(KnowledgeItem).where(KnowledgeItem.library_id == library.id, KnowledgeItem.review_status != "rejected")
    ).all()
    passage_count = db.scalar(select(sa_func.count()).select_from(PagePassage).where(PagePassage.library_id == library.id)) or 0
    rows = []
    ids: list[str] = []
    for item in items[:40]:
        eid = None
        if tracer:
            eid = tracer.add_evidence(
                kind="item",
                table="knowledge_items",
                row_id=item.id,
                field="content",
                excerpt=item.content,
                layer="kb" if item.source_class not in {"official_site", "same_brand_host"} else "site",
                score=(item.credibility_score or 0) / 100,
            )
        if eid:
            ids.append(eid)
        rows.append(
            {
                "id": item.id,
                "kind": item.kind,
                "entity_key": item.entity_key,
                "source_class": item.source_class,
                "credibility_score": item.credibility_score,
                "review_status": item.review_status,
                "source_url": item.source_url,
                "content": item.content[:240],
            }
        )
    out = _ok(
        {
            "library_id": library.id,
            "items": rows,
            "item_total": len(items),
            "passages": int(passage_count),
            "semantic_edges": 0,
        },
        ids[:8],
    )
    if tracer:
        tracer.tool("list_knowledge", {"merchant_id": merchant_id}, out, started)
    return out


def search_knowledge(
    db: Session,
    merchant_id: str,
    question: str,
    tracer: Tracer | None = None,
    layer: str = "fused",
    *,
    adaptive: bool = True,
) -> dict[str, Any]:
    started = perf_counter()
    # A graph-only fact cannot stand in for inspection of the original passages.
    routed = adaptive and layer != "site"
    retrieve = retrieve_adaptive if routed else retrieve_hybrid
    outcome = retrieve(db, question, merchant_id=merchant_id, limit=8)
    hits = []
    ids: list[str] = []
    diagnostics = dict(outcome.diagnostics or {})
    if not routed:
        diagnostics["route"] = {
            "channel": "hybrid", "attempts": ["hybrid"],
            "reason": "核查网页正文，保留原始段落。" if layer == "site" else "对照实验使用固定混合检索。",
            "elapsed_ms": round((perf_counter() - started) * 1000, 2),
        }
    for hit in outcome.hits:
        hit_layer = "kb" if hit.source_kind == "item" else "site"
        if layer == "site" and hit_layer != "site":
            continue
        if layer == "kb" and hit.source_kind != "item":
            continue
        eid = None
        if tracer:
            eid = tracer.add_evidence(
                kind=hit.source_kind,
                table="knowledge_items" if hit.source_kind == "item" else "page_passages",
                row_id=hit.item_id,
                field="content",
                excerpt=hit.snippet or hit.content,
                layer=hit_layer,
                score=hit.score,
            )
        if eid:
            ids.append(eid)
        hits.append(
            {
                "id": hit.item_id,
                "source_kind": hit.source_kind,
                "layer": hit_layer,
                "score": hit.score,
                "channel": hit.match_method,
                "content": (hit.snippet or hit.content)[:240],
                "source_url": hit.source_url,
                "source_class": hit.source_class,
                "review_status": hit.review_status,
                "trust_status": hit.trust_status,
                "freshness_status": hit.freshness_status,
                "evidence_id": eid,
            }
        )
    out = _ok(
        {
            "question": question,
            "layer": layer,
            "hits": hits,
            "message": outcome.message,
            "embed_status": diagnostics.get("embed_status") or diagnostics.get("channels", {}).get("embed_status"),
            "diagnostics": diagnostics,
        },
        ids,
    )
    if tracer:
        step = tracer.tool("search_knowledge", {"merchant_id": merchant_id, "layer": layer, "question": question[:80]}, out, started)
        step["route"] = diagnostics.get("route")
        step["external_calls"] = 0
        step["external_cost_cny"] = 0
    return out


def list_questions(
    db: Session,
    merchant_id: str,
    tracer: Tracer | None = None,
    *,
    include_drafts: bool = False,
    trial: bool = False,
) -> dict[str, Any]:
    started = perf_counter()
    rows = db.scalars(
        select(MonitorQuestion).where(MonitorQuestion.merchant_id == merchant_id).order_by(MonitorQuestion.sort_order)
    ).all()
    if not include_drafts and not trial:
        rows = [row for row in rows if (getattr(row, "bank_status", None) or "legacy") != "draft"]
    questions = []
    for row in rows:
        intent = label_intent(row.question_type, row.text, row.product, row.location, row.audience, row.include_brand_name)
        questions.append(
            {
                "id": row.id,
                "question_type": row.question_type,
                "category": getattr(row, "category", None),
                "text": row.text,
                "include_brand_name": row.include_brand_name,
                "audience": row.audience,
                "product": row.product,
                "location": row.location,
                "eval_kind": getattr(row, "eval_kind", None) or ("brand_fact" if row.question_type == "brand" or row.include_brand_name else "organic"),
                "bank_status": getattr(row, "bank_status", "") or "legacy",
                "bank_version_id": getattr(row, "bank_version_id", None),
                "family": "brand_direct" if row.question_type == "brand" or row.include_brand_name else "organic",
                "scene": intent.get("scene") or "",
                "scene_kind": intent.get("scene_kind") or "",
                **intent,
            }
        )
    out = _ok({"questions": questions, "total": len(questions)})
    if tracer:
        tracer.tool("list_questions", {"merchant_id": merchant_id}, out, started)
    return out


def _run_row(run: MonitorRun) -> dict[str, Any]:
    evidence = run.evidence if isinstance(run.evidence, dict) else {}
    snapshot = evidence.get("question_snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    family = snapshot.get("family") or evidence.get("family")
    include_brand = snapshot.get("include_brand_name")
    if family not in {"organic", "brand_direct"} and isinstance(include_brand, bool):
        family = "brand_direct" if include_brand or snapshot.get("question_type") == "brand" else "organic"
    return {
        "id": run.id,
        "merchant_id": run.merchant_id,
        "batch_id": run.batch_id,
        "question_snapshot": snapshot,
        "evidence": evidence,
        "question_type": snapshot.get("question_type") or evidence.get("question_type"),
        "category": snapshot.get("category") or evidence.get("category"),
        "include_brand_name": include_brand,
        "question_id": run.question_id,
        "prompt_text": run.prompt_text,
        "model": run.model,
        "answer": run.answer,
        "latency_ms": run.latency_ms,
        "cost_cny": run.cost_cny,
        "search_call_count": run.search_call_count,
        "platform": run.platform,
        "kind": run.kind,
        "web_search": run.web_search,
        "search_requested": run.search_requested,
        "search_sources": run.search_sources,
        "cited_urls": run.cited_urls,
        "search_executed": run.search_executed,
        "status": run.status,
        "mention": evidence.get("mention"),
        "positive": evidence.get("positive"),
        "first_recommend": evidence.get("first_recommend"),
        "first_place": evidence.get("first_place"),
        "cited": evidence.get("cited"),
        "official_cite": evidence.get("official_cite"),
        "competitor_mention": evidence.get("competitor_mention"),
        "competitor_recommend": evidence.get("competitor_recommend"),
        "rank": evidence.get("rank"),
        "eval_kind": snapshot.get("eval_kind") or evidence.get("eval_kind"),
        "official_question_id": run.question_id,
        "family": family if family in {"organic", "brand_direct"} else "unknown",
    }


def list_monitor_batches(
    db: Session,
    merchant_id: str,
    tracer: Tracer | None = None,
    batch_id: str = "",
) -> dict[str, Any]:
    started = perf_counter()
    statement = select(MonitorBatch).where(MonitorBatch.merchant_id == merchant_id).order_by(MonitorBatch.created_at.desc())
    if batch_id:
        statement = statement.where(MonitorBatch.id == batch_id)
    rows = list(db.scalars(statement.limit(20)).all())
    batches = []
    for row in rows:
        runs = db.scalars(select(MonitorRun).where(MonitorRun.batch_id == row.id, MonitorRun.merchant_id == merchant_id)).all()
        succeeded = [run for run in runs if run.status == "succeeded"]
        unconfigured = sum(1 for run in runs if run.status == "unconfigured")
        batches.append(
            {
                "id": row.id,
                "status": row.status,
                "total": row.total,
                "done": row.done,
                "created_at": row.created_at.isoformat() if row.created_at else "",
                "run_n": len(runs),
                "succeeded_n": len(succeeded),
                "unconfigured_n": unconfigured,
                "web_succeeded_n": sum(1 for run in succeeded if run.web_search),
            }
        )
    out = _ok({"batches": batches, "total": len(batches), "note": "只读已存批次。未配置不是未推荐。"})
    if tracer:
        tracer.tool("list_monitor_batches", {"merchant_id": merchant_id, "batch_id": batch_id}, out, started)
    return out


def _monitor_rows(db: Session, merchant_id: str, batch_id: str | None) -> list[MonitorRun]:
    statement = select(MonitorRun).where(MonitorRun.merchant_id == merchant_id)
    if batch_id:
        statement = statement.where(MonitorRun.batch_id == batch_id)
    return list(db.scalars(statement).all())


QUESTION_LABELS = {"brand": "品牌了解", "industry_rec": "行业推荐", "geo_rec": "区域推荐",
                   "product_rec": "产品推荐", "competitor": "竞品比较", "decision": "消费决策"}


def _segments(rows: list[dict], summary: dict) -> list[dict]:
    """Only use stored snapshot fields; never infer a past question from today's bank."""
    segments = []

    def add(label: str, values: dict) -> None:
        segments.append({"label": label, **{key: values.get(key) for key in (
            "valid_n", "mention_rate", "recommend_rate", "official_cite_rate",
        )}})

    web_rows = [r for r in rows if r["web_search"]]
    for family, label in (("organic", "自然问句"), ("brand_direct", "品牌直问"), ("unknown", "品牌口径未知")):
        key = family if family != "unknown" else "unknown_family"
        values = summary.get(key) or summarize([r for r in web_rows if r["family"] == family])["web"]
        add(label, values)
    grouped: dict[str, list] = defaultdict(list)
    for row in web_rows:
        label = QUESTION_LABELS.get(row.get("question_type"), "原题型未知")
        grouped[label].append(row)
    for label, subset in sorted(grouped.items()):
        add("题型 · " + label, summarize(subset)["web"])
    add("非联网对照", summary["offline"])
    return segments


def summarize_visibility(db: Session, merchant_id: str, tracer: Tracer | None = None, batch_id: str | None = None) -> dict[str, Any]:
    started = perf_counter()
    runs = _monitor_rows(db, merchant_id, batch_id)
    rows = [_run_row(run) for run in runs]
    annotate_run_dicts(db, rows)
    summary = summarize(rows)
    summary["eval_kinds"] = summarize_eval_kinds(rows)
    summary["segments"] = _segments(rows, summary)
    summary["batch_id"] = batch_id
    summary["platform_names"] = sorted({r.platform for r in runs if r.web_search})
    unconfigured = sum(1 for run in runs if run.status == "unconfigured")
    web_succeeded = [run for run in runs if run.status == "succeeded" and run.web_search]
    summary["unconfigured_n"] = unconfigured
    summary["web_capable_succeeded_n"] = len(web_succeeded)
    summary.setdefault("search_requested_n", sum(1 for run in runs if run.search_requested))
    summary["unlinked_n"] = sum(1 for run in web_succeeded if not run.question_id)
    summary["search_executed_n"] = sum(1 for run in web_succeeded if run.search_executed)
    summary["offline_succeeded_n"] = sum(1 for run in runs if run.status == "succeeded" and not run.web_search)
    summary["population_note"] = "web-capable succeeded 与 search_executed 分列。valid_n 不因补齐 search_executed 而改写。"
    summary["data_quality"] = {
        "unconfigured_n": unconfigured,
        "valid_n": summary.get("valid_n") or 0,
        "note": "unconfigured 不是「平台不推荐你」，只说明未配置或未获准调用。valid_n=0 也不是推荐率为 0。",
        "visibility_available": summary.get("visibility_score") is not None,
    }
    if summary.get("valid_n") == 0:
        summary["visibility_score"] = None
        summary["recommend_rate"] = None
        summary["merchant_note"] = "暂无有效监测样本，不能写成未被推荐。"
    ids: list[str] = []
    succeeded = web_succeeded
    if succeeded and tracer:
        eid = tracer.add_evidence(
            kind="monitor_run",
            table="monitor_runs",
            row_id=succeeded[0].id,
            field="status",
            excerpt=f"valid_n={summary.get('valid_n')} mention_rate={summary.get('mention_rate')}",
            layer="monitor",
        )
        if eid:
            ids.append(eid)
    out = _ok(summary, ids)
    if tracer:
        tracer.tool("summarize_visibility", {"merchant_id": merchant_id}, out, started)
    return out


def paired_compare_tool(db: Session, merchant_id: str, tracer: Tracer | None = None, batch_id: str | None = None) -> dict[str, Any]:
    started = perf_counter()
    runs = _monitor_rows(db, merchant_id, batch_id)
    official = effective_question_ids(db, runs)
    rows = []
    for run in runs:
        qid = official.get(run.id)
        if run.web_search and qid:
            rows.append({**_run_row(run), "official_question_id": qid, "question_id": qid})
    payload = paired_compare(rows)
    payload["note"] += "未关联题目不配对。"
    out = _ok(payload)
    if tracer:
        tracer.tool("paired_compare", {"merchant_id": merchant_id}, out, started)
    return out


def get_run_excerpt(db: Session, run_id: str, tracer: Tracer | None = None) -> dict[str, Any]:
    started = perf_counter()
    run = db.get(MonitorRun, run_id)
    if run is None:
        out = _err("not_found", "监测 run 不存在。")
        if tracer:
            tracer.tool("get_run_excerpt", {"run_id": run_id}, out, started)
        return out
    stub = bool((run.evidence or {}).get("stub")) if isinstance(run.evidence, dict) else False
    if run.status == "unconfigured":
        stub = True
    host = urlparse(run.cited_urls[0]).hostname if run.cited_urls else ""
    ids: list[str] = []
    if tracer:
        eid = tracer.add_evidence(
            kind="monitor_run",
            table="monitor_runs",
            row_id=run.id,
            field="answer",
            excerpt=run.answer,
            layer="monitor",
        )
        if eid:
            ids.append(eid)
    out = _ok(
        {
            "id": run.id,
            "status": run.status,
            "platform": run.platform,
            "kind": run.kind,
            "web_search": run.web_search,
            "answer_excerpt": (run.answer or "")[:400],
            "citations": run.citations or [],
            "cited_urls": run.cited_urls or [],
            "citation_host": host or "",
            "stub": stub,
            "note": "stub/unconfigured 不得当成搜索结果。",
        },
        ids,
    )
    if tracer:
        tracer.tool("get_run_excerpt", {"run_id": run_id}, out, started)
    return out


def invoke(db: Session, name: str, arguments: dict[str, Any], tracer: Tracer | None = None) -> dict[str, Any]:
    if name not in TOOL_NAMES:
        return _err("unknown_tool", "工具不在白名单。")
    merchant_id = str(arguments.get("merchant_id") or "")
    if name == "get_merchant":
        return get_merchant(db, merchant_id, tracer)
    if name == "get_diagnosis":
        return get_diagnosis(db, merchant_id, tracer)
    if name == "list_knowledge":
        return list_knowledge(db, merchant_id, tracer)
    if name == "search_knowledge":
        return search_knowledge(db, merchant_id, str(arguments.get("question") or ""), tracer, str(arguments.get("layer") or "fused"))
    if name == "get_crawl_status":
        return get_crawl_status(db, merchant_id, tracer)
    if name == "list_questions":
        return list_questions(db, merchant_id, tracer)
    if name == "list_monitor_batches":
        return list_monitor_batches(db, merchant_id, tracer, str(arguments.get("batch_id") or ""))
    if name == "summarize_visibility":
        return summarize_visibility(db, merchant_id, tracer, arguments.get("batch_id"))
    if name == "paired_compare":
        return paired_compare_tool(db, merchant_id, tracer, arguments.get("batch_id"))
    if name == "get_run_excerpt":
        return get_run_excerpt(db, str(arguments.get("run_id") or ""), tracer)
    return _err("unknown_tool", "工具不在白名单。")

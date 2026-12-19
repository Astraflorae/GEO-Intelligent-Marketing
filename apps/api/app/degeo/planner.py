"""Deterministic Diagnose-then-Repair planner. Single agent, external plan."""

from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.degeo import ENGINE_VERSION, PAPER_NOTE
from app.degeo.actions import instantiate
from app.degeo.diagnose import agentgeo_baseline, diagnose_exposure
from app.degeo.evidence import dual_match
from app.degeo.features import build_row
from app.degeo.intent import label_intent
from app.degeo.judge import judge
from app.monitor.questions import is_vague_question
from app.degeo.labels import MAX_GAP_RETRIEVE, MAX_QUESTIONS, MAX_TOOL_STEPS, METHOD_DEGEO, TAU_KB, TAU_SITE
from app.degeo.retrieve import gap_guided, retrieve_score
from app.degeo.tools import (
    get_crawl_status,
    get_diagnosis,
    get_merchant,
    list_knowledge,
    list_questions,
    search_knowledge,
    summarize_visibility,
)
from app.degeo.traces import Tracer
from app.models import DegeoRun


def _question_list(listed: dict[str, Any], question_id: str | None, question_text: str | None) -> list[dict[str, Any]]:
    rows = list(listed.get("questions") or [])
    if question_id:
        rows = [row for row in rows if row.get("id") == question_id]
    if question_text and not question_id:
        intent = label_intent("decision", question_text)
        rows = [{"id": None, "text": question_text, "question_type": "decision", **intent}]
    return rows[:MAX_QUESTIONS]


def plan_one(
    db: Session,
    merchant_id: str,
    question: dict[str, Any],
    *,
    merchant: dict[str, Any],
    diagnosis: dict[str, Any],
    crawl: dict[str, Any],
    knowledge: dict[str, Any],
    visibility: dict[str, Any],
    method: str = METHOD_DEGEO,
    tracer: Tracer | None = None,
    job_id: str | None = None,
    enable_search: bool | None = None,
    enable_exposure: bool | None = None,
    batch_id: str | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    started = perf_counter()
    tracer = tracer or Tracer()
    text = str(question.get("text") or "")
    qid = question.get("id")
    intent = label_intent(
        str(question.get("question_type") or ""),
        text,
        str(question.get("product") or ""),
        str(question.get("location") or ""),
        str(question.get("audience") or ""),
        bool(question.get("include_brand_name")),
    )
    tools_used: list[str] = []
    retrieve_calls = 0
    dual = dual_match(
        db,
        merchant_id,
        text,
        tracer,
        question_type=str(question.get("question_type") or ""),
        merchant_name=str(merchant.get("name") or ""),
    )
    has_supply = int(dual.get("site_n") or 0) > 0 or int(dual.get("kb_n") or 0) > 0
    should_search = has_supply if enable_search is None else enable_search
    fused = {"hits": [], "evidence_ids": []}
    r_score = 0.0
    if should_search:
        fused = search_knowledge(db, merchant_id, text, tracer, layer="fused", adaptive=method == METHOD_DEGEO)
        tools_used.append("search_knowledge")
        retrieve_calls += 1
        r_score = retrieve_score(text, fused)
        dual["retrieved_kb_ids"] = [h["id"] for h in fused["hits"] if h.get("layer") == "kb"]
    should_exposure = True if enable_exposure is None else enable_exposure
    exposure = {
        "valid_n": 0,
        "unconfigured_n": 0,
        "failed_n": 0,
        "mention_n": 0,
        "cite_n": 0,
        "recommend_n": 0,
        "observation": "no_succeeded_runs",
        "merchant_observation": "暂无有效监测样本，不能写成品牌未被推荐。",
        "cause": "",
        "invented_ge_cause": False,
        "data_quality": ["skipped_no_monitor"],
        "evidence_ids": [],
        "sample_insufficient": True,
    }
    if should_exposure:
        exposure = diagnose_exposure(db, merchant_id, str(qid) if qid else None, text, tracer, batch_id=batch_id)
        tools_used.append("diagnose_exposure")
    exposure["batch_id"] = batch_id or ""
    if not exposure.get("evidence_ids"):
        # Evidence numbers are run-local. No measurements: reference the actual
        # scope, never use a product passage as proof of a missing monitor run.
        exposure["evidence_ids"] = [f"monitor_questions:{qid}" if qid else f"merchants:{merchant_id}"]
    crawl = {**crawl, "evidence_ids": [f"crawl_jobs:{crawl['job_id']}" if crawl.get("job_id") else f"merchants:{merchant_id}"]}
    extra_left = MAX_GAP_RETRIEVE if should_search else 0
    judged = judge(
        question=text,
        crawl=crawl,
        dual=dual,
        retrieve_score=r_score,
        retrieve_ids=list(fused.get("evidence_ids") or []),
        extra_retrieves_left=extra_left,
        monitor_valid_n=exposure.get("valid_n"),
        question_type=str(question.get("question_type") or ""),
        product=str(question.get("product") or ""),
    )
    extra_hits, extra_used, extra_score = gap_guided(db, merchant_id, text, judged, tracer, extra_left,
                                                    supporting_ids=set(dual.get("supporting_kb_ids", [])),
                                                    adaptive=method == METHOD_DEGEO)
    retrieve_calls += extra_used
    if extra_used:
        tools_used.append("gap_guided_retrieve")
        r_score = max(r_score, extra_score)
        dual["retrieved_kb_ids"].extend(h["id"] for h in extra_hits["hits"] if h.get("layer") == "kb")
        judged = judge(
            question=text,
            crawl=crawl,
            dual=dual,
            retrieve_score=r_score,
            retrieve_ids=list(dict.fromkeys([*(fused.get("evidence_ids") or []), *(extra_hits.get("evidence_ids") or [])])),
            extra_retrieves_left=0,
            monitor_valid_n=exposure.get("valid_n"),
            question_type=str(question.get("question_type") or ""),
            product=str(question.get("product") or ""),
        )
    if is_vague_question(text, str(question.get("product") or "")):
        judged = {
            **judged,
            "sufficient": False,
            "label": "insufficient",
            "verdict": "insufficient",
            "next_action": "abstain",
            "question_incomplete": True,
            "merchant_headline": "请先完善问题对象与品类，再判断官网或知识库缺口。",
        }
        judged["uncertainty"] = {
            **(judged.get("uncertainty") or {}),
            "reason": "问句没有明确产品、服务或事实需求，不能据此生成改站或抽取任务。",
        }
    baseline = agentgeo_baseline(diagnosis if diagnosis.get("ok") else {}, dual, exposure, TAU_SITE, TAU_KB)
    actions = instantiate(
        judge_out=judged,
        diagnosis=diagnosis if diagnosis.get("ok") else {},
        exposure=exposure,
        crawl=crawl,
        dual=dual,
        question=text,
    )
    if method == "agentgeo_baseline":
        judged = {**judged, "baseline_stage": baseline.get("stage"), "note": baseline.get("note")}
    latency = int((perf_counter() - started) * 1000)
    vis_score = visibility.get("visibility_score") if visibility.get("ok") and visibility.get("valid_n") else None
    finished_at = datetime.now(timezone.utc)
    snapshot = {
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "visibility_before": vis_score,
        "visibility_after": None,
        "geo_uplift": None,
        "valid_n": visibility.get("valid_n"),
        "note": "只快照当前监测指标。禁止用同批 recompute 冒充 GEO 提升。valid_n=0 时可见性为空，不是 0 分。",
    }
    features = build_row(
        merchant_id=merchant_id,
        question=text,
        question_type=str(question.get("question_type") or ""),
        intent=intent,
        dual=dual,
        judge_out=judged,
        diagnosis=diagnosis if diagnosis.get("ok") else {},
        crawl=crawl,
        exposure=exposure,
        visibility=visibility if visibility.get("ok") else {},
        retrieve_calls=retrieve_calls,
        latency_ms=latency,
    )
    status = "insufficient" if not judged.get("sufficient") and judged.get("next_action") == "abstain" else "completed"
    traces = tracer.traces[:MAX_TOOL_STEPS]
    tech_actions = [item for item in actions if item.get("stream") == "tech"]
    knowledge_actions = [item for item in actions if item.get("stream") == "knowledge"]
    monitor_actions = [item for item in actions if item.get("stream") == "monitor"]
    payload = {
        "id": str(uuid4()),
        "created_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "merchant_id": merchant_id,
        "job_id": job_id,
        "merchant_name": merchant.get("name") or "",
        "question_id": qid,
        "question_text": text,
        "question_type": question.get("question_type"),
        "intent": {**intent, "question_type": question.get("question_type"), "family": question.get("family"),
                   "category": question.get("category")},
        "scene": judged.get("scene") or intent.get("scene"),
        "verdict": judged.get("verdict"),
        "merchant_headline": judged.get("merchant_headline"),
        "status": status,
        "method": method,
        "engine_version": ENGINE_VERSION,
        "paper_note": PAPER_NOTE,
        "judge": judged,
        "diagnosis": {
            "ok": bool(diagnosis.get("ok")),
            "rule_version": diagnosis.get("rule_version"),
            "disclaimer": diagnosis.get("disclaimer"),
            "score": None if not diagnosis.get("ok") else diagnosis.get("score"),
            "quality_available": bool(diagnosis.get("ok")) and not dual.get("no_supply"),
            "checks": diagnosis.get("checks") or [],
            "weights_frozen": True,
            "exposure": exposure,
            "agentgeo_baseline": baseline,
        },
        "dual_evidence": dual,
        "gaps": judged.get("gaps") or [],
        "actions": actions,
        "tech_actions": tech_actions,
        "knowledge_actions": knowledge_actions,
        "monitor_actions": monitor_actions,
        "tasks": [
            {
                "type": item.get("type"),
                "abc": item.get("abc"),
                "title": item.get("title"),
                "claim": item.get("claim"),
                "evidence_ids": item.get("evidence_ids"),
                "stream": item.get("stream"),
                "priority": item.get("priority"),
                "scene": item.get("scene"),
                "group": item.get("group"),
                "target_url": item.get("target_url"),
                "content_instructions": item.get("content_instructions"),
                "evidence_refs": item.get("evidence_refs"),
                "objective": item.get("objective"),
                "acceptance_criteria": item.get("acceptance_criteria"),
                "site_change": item.get("site_change"),
            }
            for item in actions
            if item.get("type") != "do_not_act"
        ],
        "traces": traces,
        "tools_used": tools_used,
        "evidence": tracer.evidence,
        "features": features,
        "snapshot": snapshot,
        "retrieve_calls": retrieve_calls,
        "latency_ms": latency,
        "knowledge_counts": {"items": knowledge.get("item_total"), "passages": knowledge.get("passages"), "semantic_edges": 0},
        "auto_publish": False,
        "live_api": False,
        "trial": not bool(job_id),
        "research_trial": not bool(job_id),
    }
    if payload.get("trial"):
        snapshot["trial"] = True
        snapshot["note"] = "研究试验。不计入正式监测表现，也不生成正式优化任务。"
    return payload


def persist(db: Session, payload: dict[str, Any]) -> DegeoRun:
    row = DegeoRun(
        id=payload["id"],
        created_at=datetime.fromisoformat(payload["created_at"]) if payload.get("created_at") else None,
        merchant_id=payload["merchant_id"],
        job_id=payload.get("job_id"),
        question_id=payload.get("question_id"),
        question_text=payload.get("question_text") or "",
        status=payload.get("status") or "completed",
        method=payload.get("method") or METHOD_DEGEO,
        engine_version=ENGINE_VERSION,
        scene=str(payload.get("scene") or ""),
        verdict=str(payload.get("verdict") or ""),
        dual=payload.get("dual_evidence") or {},
        intent=payload.get("intent") or {},
        judge=payload.get("judge") or {},
        diagnosis=payload.get("diagnosis") or {},
        actions=payload.get("actions") or [],
        traces=payload.get("traces") or [],
        gaps=payload.get("gaps") or [],
        evidence=payload.get("evidence") or [],
        features=payload.get("features") or {},
        snapshot=payload.get("snapshot") or {},
        retrieve_calls=int(payload.get("retrieve_calls") or 0),
        latency_ms=int(payload.get("latency_ms") or 0),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def run_merchant(
    db: Session,
    merchant_id: str,
    *,
    question_id: str | None = None,
    question_text: str | None = None,
    method: str = METHOD_DEGEO,
    persist_run: bool = True,
    job_id: str | None = None,
    questions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    tracer = Tracer()
    merchant = get_merchant(db, merchant_id, tracer)
    if not merchant.get("ok"):
        return {"ok": False, "error": merchant.get("detail") or "商家不存在。", "runs": []}
    diagnosis = get_diagnosis(db, merchant_id, tracer)
    crawl = get_crawl_status(db, merchant_id, tracer)
    has_library = bool(crawl.get("library_id"))
    knowledge = {"item_total": 0, "passages": 0, "ok": True}
    if has_library:
        knowledge = list_knowledge(db, merchant_id, tracer)
    listed = {"questions": [], "ok": True}
    if questions is None:
        listed = list_questions(db, merchant_id, tracer, include_drafts=not bool(job_id), trial=not bool(job_id))
        questions = _question_list(listed, question_id, question_text)
        if question_id and not questions:
            return {"ok": False, "error": "问题不存在或不属于该商家。", "runs": []}
    visibility = {"ok": False, "valid_n": 0, "visibility_score": None}
    if listed.get("questions") or questions:
        visibility = summarize_visibility(db, merchant_id, tracer)
    if not questions:
        questions = [{"id": None, "text": question_text or "该商家有哪些可引用的服务信息？", "question_type": "industry_rec", **label_intent("industry_rec")}]
    runs = []
    has_supply = int(knowledge.get("item_total") or 0) > 0 or int(knowledge.get("passages") or 0) > 0 or int(crawl.get("pages_ok") or 0) > 0
    has_monitor = bool(visibility.get("total"))
    for question in questions:
        q_tracer = Tracer()
        payload = plan_one(
            db,
            merchant_id,
            question,
            merchant=merchant,
            diagnosis=diagnosis,
            crawl=crawl,
            knowledge=knowledge,
            visibility=visibility,
            method=method,
            tracer=q_tracer,
            job_id=job_id,
            enable_search=has_supply,
            enable_exposure=has_monitor,
        )
        payload["session_traces"] = tracer.traces[:MAX_TOOL_STEPS]
        if persist_run:
            persist(db, payload)
        runs.append(payload)
    return {
        "ok": True,
        "engine_version": ENGINE_VERSION,
        "paper_note": PAPER_NOTE,
        "auto_publish": False,
        "live_api": False,
        "semantic_edges": 0,
        "merchant": {"id": merchant.get("id"), "name": merchant.get("name"), "site": merchant.get("site")},
        "runs": runs,
        "session_traces": tracer.traces[:MAX_TOOL_STEPS],
        "tools_conditional": True,
    }

"""Deterministic Diagnose-then-Repair planner. Single agent, external plan."""

from __future__ import annotations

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
    if question_text and not rows:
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
) -> dict[str, Any]:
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
    retrieve_calls = 0
    dual = dual_match(db, merchant_id, text, tracer)
    fused = search_knowledge(db, merchant_id, text, tracer, layer="fused")
    retrieve_calls += 1
    r_score = retrieve_score(text, fused)
    exposure = diagnose_exposure(db, merchant_id, str(qid) if qid else None, text, tracer)
    extra_left = MAX_GAP_RETRIEVE
    judged = judge(
        question=text,
        crawl=crawl,
        dual=dual,
        retrieve_score=r_score,
        retrieve_ids=list(fused.get("evidence_ids") or []),
        extra_retrieves_left=extra_left,
        monitor_valid_n=exposure.get("valid_n"),
    )
    extra_hits, extra_used, extra_score = gap_guided(db, merchant_id, text, judged, tracer, extra_left)
    retrieve_calls += extra_used
    if extra_used:
        r_score = max(r_score, extra_score)
        judged = judge(
            question=text,
            crawl=crawl,
            dual=dual,
            retrieve_score=r_score,
            retrieve_ids=list(dict.fromkeys([*(fused.get("evidence_ids") or []), *(extra_hits.get("evidence_ids") or [])])),
            extra_retrieves_left=extra_left - extra_used,
            monitor_valid_n=exposure.get("valid_n"),
        )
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
    snapshot = {
        "visibility_before": visibility.get("visibility_score"),
        "visibility_after": None,
        "geo_uplift": None,
        "valid_n": visibility.get("valid_n"),
        "note": "只快照当前监测指标。禁止用同批 recompute 冒充 GEO 提升。",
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
    payload = {
        "id": str(uuid4()),
        "merchant_id": merchant_id,
        "merchant_name": merchant.get("name") or "",
        "question_id": qid,
        "question_text": text,
        "question_type": question.get("question_type"),
        "intent": intent,
        "status": status,
        "method": method,
        "engine_version": ENGINE_VERSION,
        "paper_note": PAPER_NOTE,
        "judge": judged,
        "diagnosis": {
            "ok": bool(diagnosis.get("ok")),
            "rule_version": diagnosis.get("rule_version"),
            "disclaimer": diagnosis.get("disclaimer"),
            "score": diagnosis.get("score"),
            "checks": diagnosis.get("checks") or [],
            "weights_frozen": True,
            "exposure": exposure,
            "agentgeo_baseline": baseline,
        },
        "dual_evidence": dual,
        "gaps": judged.get("gaps") or [],
        "actions": actions,
        "tasks": [{"type": item.get("type"), "claim": item.get("claim"), "evidence_ids": item.get("evidence_ids")} for item in actions if item.get("type") != "do_not_act"],
        "traces": traces,
        "evidence": tracer.evidence,
        "features": features,
        "snapshot": snapshot,
        "retrieve_calls": retrieve_calls,
        "latency_ms": latency,
        "knowledge_counts": {"items": knowledge.get("item_total"), "passages": knowledge.get("passages"), "semantic_edges": 0},
        "auto_publish": False,
        "live_api": False,
    }
    return payload


def persist(db: Session, payload: dict[str, Any]) -> DegeoRun:
    row = DegeoRun(
        id=payload["id"],
        merchant_id=payload["merchant_id"],
        question_id=payload.get("question_id"),
        question_text=payload.get("question_text") or "",
        status=payload.get("status") or "completed",
        method=payload.get("method") or METHOD_DEGEO,
        engine_version=ENGINE_VERSION,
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
) -> dict[str, Any]:
    tracer = Tracer()
    merchant = get_merchant(db, merchant_id, tracer)
    if not merchant.get("ok"):
        return {"ok": False, "error": merchant.get("detail") or "商家不存在。", "runs": []}
    diagnosis = get_diagnosis(db, merchant_id, tracer)
    crawl = get_crawl_status(db, merchant_id, tracer)
    knowledge = list_knowledge(db, merchant_id, tracer)
    listed = list_questions(db, merchant_id, tracer)
    visibility = summarize_visibility(db, merchant_id, tracer)
    questions = _question_list(listed, question_id, question_text)
    if not questions:
        questions = [{"id": None, "text": question_text or "该商家有哪些可引用的服务信息？", "question_type": "industry_rec", **label_intent("industry_rec")}]
    runs = []
    for question in questions:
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
            tracer=tracer,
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
    }

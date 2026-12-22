"""Bounded gap-guided retrieval, retaining the original method for retries."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.degeo.labels import MAX_GAP_RETRIEVE, TAU_RETRIEVE
from app.degeo.similarity import coverage
from app.degeo.tools import search_knowledge
from app.degeo.traces import Tracer


def retrieve_score(question: str, search_out: dict[str, Any]) -> float:
    hits = search_out.get("hits") or []
    if not hits:
        return 0.0
    return round(max(coverage(question, str(hit.get("content") or "")) for hit in hits), 4)


def gap_query(question: str, gap: dict[str, Any]) -> str:
    parts = [question.strip()]
    slot = str(gap.get("slot") or "").strip()
    # A reservation line can be phrased as 专线 without any of the contact
    # route's other cues. Keep the purpose in the question and retry by relation.
    if slot == "contact":
        slot = "联系方式"
    target = str(gap.get("target") or "").strip()
    if slot and slot not in parts[0]:
        parts.append(slot)
    if target and len(target) <= 32:
        parts.append(target)
    return " ".join(parts)[:400]


def gap_guided(
    db: Session,
    merchant_id: str,
    question: str,
    judge_out: dict[str, Any],
    tracer: Tracer,
    budget: int = MAX_GAP_RETRIEVE,
    supporting_ids: set[str] | None = None,
    *,
    adaptive: bool = True,
) -> tuple[dict[str, Any], int, float]:
    used = 0
    best = {"hits": [], "evidence_ids": []}
    score = 0.0
    if judge_out.get("next_action") != "retrieve":
        return best, used, score
    for gap in judge_out.get("gaps") or []:
        if used >= budget:
            break
        query = gap_query(question, gap)
        result = search_knowledge(db, merchant_id, query, tracer, layer="fused", adaptive=adaptive)
        used += 1
        current = retrieve_score(question, result)
        supported = any(h.get("layer") == "kb" and h.get("id") in (supporting_ids or set())
                        for h in result.get("hits", []))
        if supported or current > score or used == 1:
            score = current
            best = result
        if supported or (not supporting_ids and score >= TAU_RETRIEVE):
            break
    return best, used, score

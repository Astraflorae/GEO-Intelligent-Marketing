"""Feature rows for a later MLP/LightGBM. V8.0 does not train."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.degeo import ENGINE_VERSION
from app.models import DegeoRun


FEATURE_FIELDS = (
    "engine_version",
    "merchant_id",
    "question",
    "question_type",
    "intent_p",
    "intent_q",
    "match_site",
    "match_kb",
    "match_fused",
    "retrieve",
    "tau_site",
    "tau_kb",
    "label",
    "sufficient",
    "diagnosis_score",
    "citability_score",
    "reachability_status",
    "pages_ok",
    "item_n",
    "passage_n",
    "mention_rate",
    "valid_n",
    "crawl_bounded",
    "embed_skipped",
    "retrieve_calls",
    "latency_ms",
    "visibility_before",
    "visibility_after",
    "geo_uplift",
)


def build_row(
    *,
    merchant_id: str,
    question: str,
    question_type: str,
    intent: dict[str, str],
    dual: dict[str, Any],
    judge_out: dict[str, Any],
    diagnosis: dict[str, Any],
    crawl: dict[str, Any],
    exposure: dict[str, Any],
    visibility: dict[str, Any],
    retrieve_calls: int,
    latency_ms: int,
) -> dict[str, Any]:
    checks = {item.get("key"): item for item in diagnosis.get("checks") or [] if isinstance(item, dict)}
    valid_n = exposure.get("valid_n")
    mention_n = exposure.get("mention_n")
    mention_rate = None if not valid_n else round(mention_n / valid_n, 4) if valid_n else None
    return {
        "engine_version": ENGINE_VERSION,
        "merchant_id": merchant_id,
        "question": question,
        "question_type": question_type,
        "intent_p": intent.get("intent_p") or "",
        "intent_q": intent.get("intent_q") or "",
        "scene": intent.get("scene") or "",
        "scene_kind": intent.get("scene_kind") or "",
        "verdict": judge_out.get("verdict") or "",
        "fact_site": bool(dual.get("fact_site")),
        "fact_kb": bool(dual.get("fact_kb")),
        "match_site": dual.get("match_site_score"),
        "match_kb": dual.get("match_kb_score"),
        "match_fused": dual.get("match_fused_score"),
        "retrieve": (judge_out.get("scores") or {}).get("retrieve"),
        "tau_site": dual.get("tau_site"),
        "tau_kb": dual.get("tau_kb"),
        "label": judge_out.get("label"),
        "sufficient": judge_out.get("sufficient"),
        "diagnosis_score": diagnosis.get("score"),
        "citability_score": (checks.get("citability") or {}).get("score"),
        "reachability_status": (checks.get("reachability") or {}).get("status"),
        "pages_ok": crawl.get("pages_ok"),
        "item_n": dual.get("kb_n"),
        "passage_n": dual.get("site_n"),
        "mention_rate": mention_rate,
        "valid_n": valid_n,
        "crawl_bounded": bool(crawl.get("bounded")),
        "embed_skipped": bool(dual.get("embed_skipped")),
        "retrieve_calls": retrieve_calls,
        "latency_ms": latency_ms,
        "visibility_before": visibility.get("visibility_score"),
        "visibility_after": None,
        "geo_uplift": None,
        "train": False,
        "note": "供后续轻量模型。本版本不训练。visibility_after/geo_uplift 留空，禁止用同批重算冒充提升。",
    }


def export_rows(db: Session, merchant_id: str | None = None) -> list[dict[str, Any]]:
    statement = select(DegeoRun).order_by(DegeoRun.created_at.desc()).limit(500)
    if merchant_id:
        statement = statement.where(DegeoRun.merchant_id == merchant_id)
    rows = []
    for run in db.scalars(statement).all():
        payload = dict(run.features or {})
        payload["run_id"] = run.id
        payload["method"] = run.method
        payload["created_at"] = run.created_at.isoformat() if run.created_at else ""
        rows.append(payload)
    return rows

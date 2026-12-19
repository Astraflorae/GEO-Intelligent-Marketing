from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.degeo.experiments.baselines import map_baseline
from app.degeo.experiments.fixtures import load_labeled
from app.degeo.experiments.metrics import summarize_runs
from app.degeo.experiments.synthetic import seed_case
from app.degeo.labels import METHOD_DEGEO
from app.merchants import _purge_merchant
from app.degeo.planner import run_merchant
from app.models import Merchant, MonitorQuestion


def _pred(payload: dict[str, Any]) -> dict[str, Any]:
    judge = payload.get("judge") or {}
    return {
        "pred_label": judge.get("label"),
        "pred_sufficient": judge.get("sufficient"),
        "next_action": judge.get("next_action"),
        "pred_actions": payload.get("actions") or [],
        "retrieve_calls": payload.get("retrieve_calls"),
        "latency_ms": payload.get("latency_ms"),
        "evidence_ids": [item.get("id") for item in payload.get("evidence") or []],
    }


def run_case(db: Session, case: dict[str, Any], method: str = METHOD_DEGEO) -> dict[str, Any]:
    merchant = seed_case(db, case)
    question = db.scalar(select(MonitorQuestion).where(MonitorQuestion.merchant_id == merchant.id).limit(1))
    bundle = run_merchant(db, merchant.id, question_id=question.id if question else None, method=method, persist_run=True)
    payload = (bundle.get("runs") or [{}])[0]
    row = {**case, **_pred(payload), "merchant_id": merchant.id, "run_id": payload.get("id")}
    if method != METHOD_DEGEO:
        dual = payload.get("dual_evidence") or {}
        row["pred_label"] = map_baseline(method, dual, float((payload.get("judge") or {}).get("scores", {}).get("retrieve") or 0), payload.get("judge", {}).get("label"))
    return row


def run_suite(db: Session, method: str = METHOD_DEGEO) -> dict[str, Any]:
    cases = load_labeled()
    rows = [run_case(db, case, method=method) for case in cases]
    metrics = summarize_runs(rows)
    return {
        "method": method,
        "metrics": metrics,
        "rows": rows,
        "baselines_note": "dk_gap / keyword / bge / single_layer / agentgeo_baseline 仍是对照；DE-GEO 才是双证据+门控。",
        "live_api": False,
        "trained": False,
    }


def cleanup_fixture_merchants(db: Session, merchant_ids: list[str]) -> None:
    for merchant_id in merchant_ids:
        merchant = db.get(Merchant, merchant_id)
        if merchant is not None:
            _purge_merchant(db, merchant)
    db.commit()

"""Persist A/B/C optimize tasks. Merge duplicates. Never claim GEO uplift."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.degeo.labels import ABC_LABEL, TASK_STATUS, TASK_STATUS_LABEL
from app.models import DegeoTask

VERIFY_LATER = "已处理只表示任务勾选完成，不是 GEO 曝光已被证明提升。V9 再留前后对照钩子。"


def fingerprint(abc: str, action_type: str, scene: str, slot: str = "") -> str:
    return f"{abc}|{action_type}|{scene}|{slot}"[:160]


def _row_out(row: DegeoTask) -> dict[str, Any]:
    return {
        "id": row.id,
        "merchant_id": row.merchant_id,
        "job_id": row.job_id,
        "run_id": row.run_id,
        "abc": row.abc,
        "abc_label": ABC_LABEL.get(row.abc, row.abc),
        "action_type": row.action_type,
        "scene": row.scene,
        "fingerprint": row.fingerprint,
        "title": row.title,
        "description": row.description,
        "consumer_need": row.consumer_need,
        "monitor_note": row.monitor_note,
        "suggested_fix": row.suggested_fix,
        "target": row.target,
        "priority": row.priority,
        "rationale": row.rationale,
        "verify_later": row.verify_later,
        "status": row.status,
        "status_label": TASK_STATUS_LABEL.get(row.status, row.status),
        "evidence": row.evidence or [],
        "extra": row.extra or {},
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        "geo_uplift": None,
        "effect_claimed": False,
    }


def upsert_from_run(db: Session, payload: dict[str, Any], job_id: str | None) -> list[DegeoTask]:
    saved: list[DegeoTask] = []
    merchant_id = payload.get("merchant_id")
    scene = str(payload.get("scene") or "")
    exposure = (payload.get("diagnosis") or {}).get("exposure") or {}
    monitor_note = str(exposure.get("merchant_observation") or "")
    consumer = str(payload.get("question_text") or "")
    for item in payload.get("actions") or []:
        if item.get("type") == "do_not_act":
            continue
        abc = str(item.get("abc") or "C")
        action_type = str(item.get("type") or "")
        slot = str((payload.get("judge") or {}).get("scene_kind") or "")
        key = fingerprint(abc, action_type, scene, slot)
        existing = db.scalar(select(DegeoTask).where(DegeoTask.merchant_id == merchant_id, DegeoTask.fingerprint == key))
        evidence = list(item.get("evidence_ids") or [])
        if existing:
            merged = list(dict.fromkeys([*(existing.evidence or []), *evidence]))
            existing.evidence = merged
            existing.job_id = job_id or existing.job_id
            existing.run_id = payload.get("id") or existing.run_id
            existing.priority = max(int(existing.priority or 0), int(item.get("priority") or 0))
            existing.updated_at = datetime.now(timezone.utc)
            if existing.status == "done":
                existing.extra = {**(existing.extra or {}), "merged_after_done": True}
            db.add(existing)
            db.commit()
            saved.append(existing)
            continue
        row = DegeoTask(
            merchant_id=merchant_id,
            job_id=job_id,
            run_id=payload.get("id"),
            abc=abc if abc in {"A", "B", "C"} else "C",
            action_type=action_type,
            scene=scene,
            fingerprint=key,
            title=str(item.get("title") or item.get("claim") or "")[:120],
            description=str(item.get("claim") or ""),
            consumer_need=consumer[:400],
            monitor_note=monitor_note,
            suggested_fix=str(item.get("claim") or ""),
            target=str(item.get("stream") or ""),
            priority=int(item.get("priority") or 0),
            rationale=f"优先级 {int(item.get('priority') or 0)}（已钳到 ≥0）。S={item.get('score')}。不是 GEO 提升预测。",
            verify_later=VERIFY_LATER,
            status="pending",
            evidence=evidence,
            extra={"stream": item.get("stream"), "auto_publish": False},
        )
        db.add(row)
        try:
            db.commit()
            saved.append(row)
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(DegeoTask).where(DegeoTask.merchant_id == merchant_id, DegeoTask.fingerprint == key))
            if existing:
                existing.evidence = list(dict.fromkeys([*(existing.evidence or []), *evidence]))
                existing.job_id = job_id or existing.job_id
                existing.updated_at = datetime.now(timezone.utc)
                db.add(existing)
                db.commit()
                saved.append(existing)
    return saved


def list_tasks(db: Session, merchant_id: str, job_id: str | None = None) -> list[dict[str, Any]]:
    statement = select(DegeoTask).where(DegeoTask.merchant_id == merchant_id).order_by(DegeoTask.priority.desc(), DegeoTask.created_at.desc())
    if job_id:
        statement = statement.where(DegeoTask.job_id == job_id)
    return [_row_out(row) for row in db.scalars(statement).all()]


def set_status(db: Session, task_id: str, status: str) -> dict[str, Any] | None:
    if status not in TASK_STATUS:
        return None
    row = db.get(DegeoTask, task_id)
    if row is None:
        return None
    row.status = status
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _row_out(row)

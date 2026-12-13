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
MONITOR_SCENE = "监测样本"


def fingerprint(abc: str, action_type: str, scene: str, slot: str = "") -> str:
    return f"{abc}|{action_type}|{scene}|{slot}"[:160]


def _union(left: list[Any] | None, right: list[Any] | None) -> list[Any]:
    out: list[Any] = []
    for item in [*(left or []), *(right or [])]:
        if item in out or item in (None, "", [], {}):
            continue
        out.append(item)
    return out


def _merge_extra(existing: DegeoTask, extra_fields: dict[str, Any], job_id: str | None, evidence: list[str], frozen: bool) -> dict[str, Any]:
    extra = dict(existing.extra or {})
    seen = list(extra.get("job_ids") or [])
    if job_id and job_id not in seen:
        seen.append(job_id)
    extra["job_ids"] = seen
    extra["fingerprint_seen"] = True
    extra["contributing_questions"] = _union(extra.get("contributing_questions"), extra_fields.get("contributing_questions"))
    extra["contributing_scenes"] = _union(extra.get("contributing_scenes"), extra_fields.get("contributing_scenes"))
    extra["contributing_run_ids"] = _union(extra.get("contributing_run_ids"), extra_fields.get("contributing_run_ids"))
    extra["unconfigured_platforms"] = _union(extra.get("unconfigured_platforms"), extra_fields.get("unconfigured_platforms"))
    if extra_fields.get("monitor_scope") and not extra.get("monitor_scope"):
        extra["monitor_scope"] = extra_fields["monitor_scope"]
    if frozen:
        extra["merged_after_done"] = True
        extra["later_job_ignored_fields"] = True
        return extra
    for key, value in extra_fields.items():
        if extra.get(key) in (None, "", [], {}):
            extra[key] = value
    existing.evidence = list(dict.fromkeys([*(existing.evidence or []), *evidence]))
    return extra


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
        "group": (row.extra or {}).get("group") or "",
        "group_label": (row.extra or {}).get("group_label") or "",
        "target_url": (row.extra or {}).get("target_url"),
        "content_instructions": (row.extra or {}).get("content_instructions") or "",
        "evidence_refs": (row.extra or {}).get("evidence_refs") or (row.evidence or []),
        "objective": (row.extra or {}).get("objective") or "",
        "acceptance_criteria": (row.extra or {}).get("acceptance_criteria") or "",
        "contributing_questions": (row.extra or {}).get("contributing_questions") or [],
        "contributing_scenes": (row.extra or {}).get("contributing_scenes") or [],
        "unconfigured_platforms": (row.extra or {}).get("unconfigured_platforms") or [],
        "monitor_scope": (row.extra or {}).get("monitor_scope") or "",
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
        if item.get("group") == "technology" or item.get("stream") == "tech":
            scene_key = "__tech__"
            slot = f"{item.get('check_key') or action_type}|{item.get('target_url') or ''}"
        elif action_type == "investigate":
            scene_key = "__claim__"
            slot = str(item.get("claim_class") or (payload.get("dual_evidence") or {}).get("claim_class") or (payload.get("judge") or {}).get("scene_kind") or "")
        elif action_type == "add_monitor_sample":
            scene_key = "__monitor__"
            slot = str(item.get("monitor_scope") or "no_valid|all")
        else:
            scene_key = scene
            slot = str((payload.get("judge") or {}).get("scene_kind") or "")
        key = fingerprint(abc, action_type, scene_key, slot)
        existing = db.scalar(select(DegeoTask).where(DegeoTask.merchant_id == merchant_id, DegeoTask.fingerprint == key))
        evidence = list(item.get("evidence_ids") or [])
        extra_fields = {
            "stream": item.get("stream"),
            "auto_publish": False,
            "group": item.get("group"),
            "group_label": item.get("group_label"),
            "target_url": item.get("target_url"),
            "content_instructions": item.get("content_instructions") or "",
            "evidence_refs": item.get("evidence_refs") or evidence,
            "objective": item.get("objective") or "",
            "acceptance_criteria": item.get("acceptance_criteria") or "",
            "check_key": item.get("check_key") or "",
            "claim_class": item.get("claim_class") or (payload.get("dual_evidence") or {}).get("claim_class") or "",
            "contributing_questions": [consumer] if consumer else [],
            "contributing_scenes": [scene] if scene else [],
            "contributing_run_ids": [str(payload.get("id"))] if payload.get("id") else [],
            "monitor_scope": item.get("monitor_scope") or "",
            "unconfigured_platforms": list(item.get("unconfigured_platforms") or []),
        }
        if existing:
            frozen = existing.status in {"done", "skipped"}
            extra = _merge_extra(existing, extra_fields, job_id, evidence, frozen)
            existing.extra = extra
            existing.updated_at = datetime.now(timezone.utc)
            db.add(existing)
            db.commit()
            saved.append(existing)
            continue
        display_scene = MONITOR_SCENE if action_type == "add_monitor_sample" else (scene_key if scene_key in {"__tech__", "__claim__"} else scene)
        row = DegeoTask(
            merchant_id=merchant_id,
            job_id=job_id,
            run_id=payload.get("id"),
            abc=abc if abc in {"A", "B", "C"} else "C",
            action_type=action_type,
            scene=display_scene,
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
            extra={**extra_fields, "job_ids": [job_id] if job_id else []},
        )
        db.add(row)
        try:
            db.commit()
            saved.append(row)
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(DegeoTask).where(DegeoTask.merchant_id == merchant_id, DegeoTask.fingerprint == key))
            if existing:
                frozen = existing.status in {"done", "skipped"}
                extra = _merge_extra(existing, extra_fields, job_id, evidence, frozen)
                existing.extra = extra
                existing.updated_at = datetime.now(timezone.utc)
                db.add(existing)
                db.commit()
                saved.append(existing)
    return saved


def list_tasks(db: Session, merchant_id: str, job_id: str | None = None) -> list[dict[str, Any]]:
    statement = select(DegeoTask).where(DegeoTask.merchant_id == merchant_id).order_by(DegeoTask.priority.desc(), DegeoTask.created_at.desc())
    rows = list(db.scalars(statement).all())
    if job_id:
        filtered = []
        for row in rows:
            extra = row.extra or {}
            seen = extra.get("job_ids") or []
            if row.job_id == job_id or job_id in seen:
                filtered.append(row)
        rows = filtered
    return [_row_out(row) for row in rows]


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

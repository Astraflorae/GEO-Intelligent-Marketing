"""Persist A/B/C optimize tasks. Merge duplicates. Never claim GEO uplift."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.degeo.labels import ABC_LABEL, N_MIN_MONITOR, TASK_STATUS, TASK_STATUS_LABEL
from app.models import DegeoTask

VERIFY_LATER = "已处理只记录工作进度，不代表 GEO 效果已提升。"
MONITOR_SCENE = "监测样本"


def fingerprint(abc: str, action_type: str, scene: str, slot: str = "") -> str:
    value = f"{abc}|{action_type}|{scene}|{slot}"
    return value if len(value) <= 160 else value[:95] + "|" + sha256(value.encode()).hexdigest()


def task_key(payload: dict, item: dict) -> tuple[str, str]:
    action = str(item.get("type") or "")
    scene = str(payload.get("scene") or "")
    slot = str((payload.get("judge") or {}).get("scene_kind") or "")
    if item.get("group") == "technology" or item.get("stream") == "tech":
        scene = "__tech__"
        slot = f"{item.get('check_key') or action}|{item.get('target_url') or ''}"
    elif action == "investigate":
        scene = "__claim__"
        slot = str(item.get("claim_class") or (payload.get("dual_evidence") or {}).get("claim_class") or slot)
    elif action == "add_monitor_sample":
        scene = "__monitor__"
        slot = str(item.get("monitor_scope") or item.get("kind") or "no_valid|all")
    elif item.get("target_ids"):
        slot += "|" + "|".join(sorted(item["target_ids"]))
    key = fingerprint(str(item.get("abc") or "C"), action, scene, slot)
    return key, MONITOR_SCENE if scene == "__monitor__" else scene


def _union(left: list[Any] | None, right: list[Any] | None) -> list[Any]:
    out: list[Any] = []
    for item in [*(left or []), *(right or [])]:
        if item in out or item in (None, "", [], {}):
            continue
        out.append(item)
    return out


def _contribution(payload: dict, item: dict, job_id: str | None) -> dict:
    dual = payload.get("dual_evidence") or {}
    exposure = (payload.get("diagnosis") or {}).get("exposure") or {}
    evidence = {r["id"]: r for r in payload.get("evidence") or []}
    refs = []
    for eid in _union(item.get("evidence_ids"), item.get("evidence_refs")):
        source = evidence.get(eid)
        if source:
            refs.append(f"{source['table']}:{source['row_id']}")
        elif ":" in eid:
            refs.append(eid)
        else:
            refs.append(f"{payload.get('id') or 'legacy'}:{eid}")
    if item.get("type") == "add_monitor_sample":
        refs = _union(refs, [f"monitor_runs:{run_id}" for run_id in exposure.get("run_ids", [])])
    sources = [dual[k] for k in ("site_doc", "kb_doc") if dual.get(k)]
    if item.get("stream") == "tech":
        sources = [{"layer": "tech", "excerpt": item.get("check_fact"), "url": item.get("target_url"),
                    "sufficient": True, "reject_reasons": []}]
    elif item.get("type") == "add_monitor_sample":
        sources = []
    return {
        "job_id": job_id, "run_id": payload.get("id"), "question_id": payload.get("question_id"),
        "question": payload.get("question_text"), "scene": payload.get("scene"), "question_type": payload.get("question_type"),
        "priority": int(item.get("priority") or 0), "score": item.get("score"), "score_breakdown": item.get("score_breakdown"),
        "evidence_refs": refs, "evidence_ids": item.get("evidence_ids", []), "sources": sources,
        "monitor_note": exposure.get("merchant_observation"), "valid_n": exposure.get("valid_n"),
        "mention_n": exposure.get("mention_n"), "monitor_run_ids": exposure.get("run_ids", []),
        "batch_id": exposure.get("batch_id"), "site_change": item.get("site_change"),
        "description": item.get("claim"), "title": item.get("title"), "cost": item.get("cost"),
        "reason": (item.get("claim") if item.get("type") == "add_monitor_sample" else
                   item.get("check_fact") or ((payload.get("judge") or {}).get("uncertainty") or {}).get("reason")),
        "claim_class": item.get("claim_class") or dual.get("claim_class"), "conflict": bool(dual.get("conflict")),
    }


def priority_summary(rows: list[dict], action: str) -> dict:
    """Do not sum identical reruns. Use readiness and impact bands, then the strongest single need."""
    peak = max(int(r.get("priority") or 0) for r in rows)
    breadth = len({r.get("question") for r in rows if r.get("question")})
    technology = any(r.get("claim_class") == "technology" for r in rows)
    observed = not technology and any((r.get("valid_n") or 0) >= N_MIN_MONITOR and r.get("mention_n") == 0 for r in rows)
    direct = any(r.get("claim_class") in {"contact", "address", "hours", "price", "products"} for r in rows)
    conflict = any(r.get("conflict") for r in rows)
    needs_location = any(r.get("site_change") and not r["site_change"].get("target_url") for r in rows)
    investigation = action in {"investigate", "add_monitor_sample"}
    costly = any((r.get("cost") or 0) >= 2 for r in rows)
    if conflict and investigation:
        level, why = "高", "同类事实冲突，先核实以免误用。"
    elif action == "fix_reachability" and not needs_location:
        level, why = "高", "官网可访问性是后续核验的前提。"
    elif technology:
        # A merchant-wide check is attached to every question by the planner.
        # This is attribution, not independent evidence of reach or causality.
        level = "低" if needs_location or not peak else "中"
        why = "历史技术检查只计一次，不从监测表现推断成因。" + ("需先定位页面。" if needs_location else "请先复核现状。")
    elif needs_location or investigation:
        level = "中" if breadth > 1 or observed or direct or needs_location else "低"
        why = "需先定位页面并取得授权。" if needs_location else "先补足监测或事实依据，不能直接改站。"
    elif observed or (direct and breadth > 1) or (not costly and breadth > 1):
        level, why = "高", "有可核对依据，涉及共性需求或品牌提及缺口。"
    else:
        level, why = "中", "有可核对依据，按实施条件安排复核。"
    note = ("关联" if technology else "涉及") + f" {breadth} 个不同问题。" + why
    if observed:
        note += "有问题达到最低样本量但未提及品牌；这不是因果判断。"
    if costly:
        note += "需协调采集、内容或技术资源。"
    return {"priority": peak, "priority_label": level, "priority_reason": note,
            "priority_detail": {"formula": "max(contributions.priority)", "peak": peak, "breadth": breadth,
                                "direct": direct, "observed": observed, "min_samples": N_MIN_MONITOR,
                                "conflict": conflict, "needs_location": needs_location, "costly": costly,
                                "investigation": investigation, "technology": technology, "policy": "readiness-impact-v1"}}


def _merge_extra(existing: DegeoTask, extra_fields: dict[str, Any], job_id: str | None, evidence: list[str], frozen: bool) -> dict[str, Any]:
    extra = dict(existing.extra or {})
    seen = _union(extra.get("job_ids"), [existing.job_id])
    if job_id and job_id not in seen:
        seen.append(job_id)
    extra["job_ids"] = seen
    extra["fingerprint_seen"] = True
    previous = extra.get("contributions") or [{
        "job_id": existing.job_id, "run_id": existing.run_id, "question": existing.consumer_need, "scene": existing.scene,
        "priority": existing.priority, "evidence_refs": extra.get("evidence_refs") or existing.evidence,
        "description": existing.description, "monitor_note": existing.monitor_note, "legacy": True,
    }]
    extra["contributions"] = _union(previous, extra_fields["contributions"])
    extra["evidence_refs"] = _union(extra.get("evidence_refs") or existing.evidence, evidence)
    extra["contributing_questions"] = _union(extra.get("contributing_questions") or [existing.consumer_need], extra_fields.get("contributing_questions"))
    extra["contributing_scenes"] = _union(extra.get("contributing_scenes"), extra_fields.get("contributing_scenes"))
    extra["contributing_run_ids"] = _union(extra.get("contributing_run_ids"), extra_fields.get("contributing_run_ids"))
    extra["unconfigured_platforms"] = _union(extra.get("unconfigured_platforms"), extra_fields.get("unconfigured_platforms"))
    if extra_fields.get("monitor_scope") and not extra.get("monitor_scope"):
        extra["monitor_scope"] = extra_fields["monitor_scope"]
    if frozen:
        extra["merged_after_done"] = True
        extra["later_job_ignored_fields"] = True
        return extra
    existing.priority = max(existing.priority, extra_fields["contributions"][0]["priority"])
    existing.rationale = priority_summary(extra["contributions"], existing.action_type)["priority_reason"]
    for key, value in extra_fields.items():
        if extra.get(key) in (None, "", [], {}):
            extra[key] = value
    existing.evidence = list(dict.fromkeys([*(existing.evidence or []), *evidence]))
    return extra


def _row_out(row: DegeoTask, job_id: str | None = None) -> dict[str, Any]:
    result = {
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
        "finished_at": (row.extra or {}).get("finished_at"),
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
        "site_change": (row.extra or {}).get("site_change"),
        "lifecycle": (row.extra or {}).get("lifecycle") or ("done" if row.status == "done" else "new"),
        "lifecycle_label": (row.extra or {}).get("lifecycle_label") or TASK_STATUS_LABEL.get(row.status, row.status),
        "data_scope_note": (row.extra or {}).get("data_scope_note") or "",
        "data_scope_anomaly": bool((row.extra or {}).get("data_scope_anomaly")),
    }
    rows = (row.extra or {}).get("contributions") or []
    if job_id:
        rows = [c for c in rows if c.get("job_id") == job_id]
    if rows:
        ranked = sorted(rows, key=lambda c: (-c["priority"], c.get("question") or "", c.get("run_id") or ""))
        best = ranked[0]
        result["contributions"] = ranked
        result["extra"] = {key: value for key, value in result["extra"].items() if key != "contributions"}
        if job_id or row.status not in {"done", "skipped"}:
            result.update(priority_summary(ranked, row.action_type))
            result.update(description=best.get("description") or row.description, suggested_fix=best.get("description") or row.suggested_fix,
                          monitor_note=best.get("monitor_note") or "", consumer_need=best.get("question") or "",
                          title=best.get("title") or row.title, site_change=best.get("site_change") or result["site_change"])
            result["rationale"] = result["priority_reason"]
        else:
            result.update(priority_summary([c for c in rows if c["priority"] == row.priority] or rows, row.action_type))
            result["priority"] = row.priority
        if job_id:
            # A report is a projection of this job, not a copy of other batches' annotations.
            refs = list(dict.fromkeys(ref for c in ranked for ref in c.get("evidence_refs") or []))
            result.update(job_id=job_id, run_id=best.get("run_id"), evidence_refs=refs, evidence=refs)
            extra = {**result["extra"], "job_ids": [job_id], "evidence_refs": refs,
                     "site_change": result["site_change"]}
            for field, key in (("contributing_questions", "question"), ("contributing_scenes", "scene"), ("contributing_run_ids", "run_id")):
                result[field] = extra[field] = list(dict.fromkeys(c[key] for c in ranked if c.get(key)))
            result["extra"] = extra
    return result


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
        key, display_scene = task_key(payload, item)
        lookup = select(DegeoTask).where(DegeoTask.merchant_id == merchant_id, DegeoTask.fingerprint == key).with_for_update().execution_options(populate_existing=True)
        existing = db.scalar(lookup)
        contribution = _contribution(payload, item, job_id)
        evidence = contribution["evidence_refs"]
        draft_mix = (payload.get("bank_status") == "draft") or bool(payload.get("draft_mixed"))
        extra_fields = {
            "stream": item.get("stream"),
            "auto_publish": False,
            "group": item.get("group"),
            "group_label": item.get("group_label"),
            "target_url": item.get("target_url"),
            "content_instructions": item.get("content_instructions") or "",
            "evidence_refs": evidence,
            "contributions": [contribution],
            "site_change": item.get("site_change"),
            "objective": item.get("objective") or "",
            "acceptance_criteria": item.get("acceptance_criteria") or "",
            "check_key": item.get("check_key") or "",
            "claim_class": item.get("claim_class") or (payload.get("dual_evidence") or {}).get("claim_class") or "",
            "contributing_questions": [consumer] if consumer else [],
            "contributing_scenes": [scene] if scene else [],
            "contributing_run_ids": [str(payload.get("id"))] if payload.get("id") else [],
            "monitor_scope": item.get("monitor_scope") or "",
            "unconfigured_platforms": list(item.get("unconfigured_platforms") or []),
            "data_scope_note": "本任务来源含未确认草稿问句，不能当作正式监测范围。未改写历史。" if draft_mix else "",
            "data_scope_anomaly": draft_mix,
        }
        if existing:
            frozen = existing.status in {"done", "skipped"}
            extra = _merge_extra(existing, extra_fields, job_id, evidence, frozen)
            if existing.status == "done":
                extra["lifecycle"] = "recurring"
                extra["lifecycle_label"] = "已处理后再出现，提示复发，未自动重开"
            elif existing.status == "skipped":
                extra["lifecycle"] = "invalid"
                extra["lifecycle_label"] = "已失效或需重新核查，未自动重开"
            else:
                extra["lifecycle"] = "existing"
                extra["lifecycle_label"] = "已存在待处理，本次复用未新增行"
            existing.extra = extra
            existing.updated_at = datetime.now(timezone.utc)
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
            scene=display_scene,
            fingerprint=key,
            title=str(item.get("title") or item.get("claim") or "")[:120],
            description=str(item.get("claim") or ""),
            consumer_need=consumer[:400],
            monitor_note=monitor_note,
            suggested_fix=str(item.get("claim") or ""),
            target=str(item.get("target") or ABC_LABEL.get(abc) or ""),
            priority=int(item.get("priority") or 0),
            rationale=priority_summary([contribution], action_type)["priority_reason"],
            verify_later=VERIFY_LATER,
            status="pending",
            evidence=evidence,
            extra={**extra_fields, "job_ids": [job_id] if job_id else [], "lifecycle": "investigate" if action_type == "investigate" else "new",
                   "lifecycle_label": "尚未具备执行条件的调查" if action_type == "investigate" else "本次分析新增",
                   "data_scope_note": extra_fields.get("data_scope_note") or "",
                   "data_scope_anomaly": bool(extra_fields.get("data_scope_anomaly"))},
        )
        db.add(row)
        try:
            db.commit()
            saved.append(row)
        except IntegrityError:
            db.rollback()
            existing = db.scalar(lookup)
            if not existing:
                raise
            frozen = existing.status in {"done", "skipped"}
            extra = _merge_extra(existing, extra_fields, job_id, evidence, frozen)
            if existing.status == "done":
                extra["lifecycle"] = "recurring"
                extra["lifecycle_label"] = "已处理后再出现，提示复发，未自动重开"
            elif existing.status == "skipped":
                extra["lifecycle"] = "invalid"
                extra["lifecycle_label"] = "已失效或需重新核查，未自动重开"
            else:
                extra["lifecycle"] = "existing"
                extra["lifecycle_label"] = "已存在待处理，本次复用未新增行"
            existing.extra = extra
            existing.updated_at = datetime.now(timezone.utc)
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
    return sorted((_row_out(row, job_id) for row in rows), key=lambda task: (
        {"高": 0, "中": 1, "低": 2}.get(task.get("priority_label"), 3), -task["priority"], task["fingerprint"],
    ))


def set_status(db: Session, task_id: str, status: str) -> dict[str, Any] | None:
    if status not in TASK_STATUS:
        return None
    row = db.get(DegeoTask, task_id, with_for_update=True, populate_existing=True)
    if row is None:
        return None
    row.status = status
    row.updated_at = datetime.now(timezone.utc)
    row.extra = {**(row.extra or {}), "finished_at": row.updated_at.isoformat() if status == "done" else None}
    db.commit()
    db.refresh(row)
    return _row_out(row)

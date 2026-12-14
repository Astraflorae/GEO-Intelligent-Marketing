"""Server-side scope for paid-monitor confirmations. Clients never forge quotes."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Merchant, MonitorBankVersion, MonitorBatch, MonitorQuestion, MonitorRun
from app.monitor.adapters import admit_platforms, describe_platforms, platform_by_id
from app.monitor.bank import confirmed_question_ids, load_confirmed_version
from app.monitor.cost import estimate_runs


def _question_snapshot(db: Session, merchant_id: str, question_ids: list[str]) -> tuple[list[MonitorQuestion], dict[str, int]]:
    if not question_ids:
        rows = list(db.scalars(select(MonitorQuestion).where(MonitorQuestion.merchant_id == merchant_id).order_by(MonitorQuestion.sort_order)))
    else:
        rows = list(db.scalars(select(MonitorQuestion).where(MonitorQuestion.id.in_(question_ids))))
    if question_ids and len(rows) != len(set(question_ids)):
        raise HTTPException(status_code=422, detail="部分问题不存在或不属于该商家。")
    for row in rows:
        if row.merchant_id != merchant_id:
            raise HTTPException(status_code=422, detail="问题与商家不匹配。")
    versions = {row.id: int(row.version) for row in rows}
    return rows, versions


def _bind_bank_version(db: Session, merchant_id: str, version_id: str | None, question_ids: list[str]) -> tuple[MonitorBankVersion | None, list[str]]:
    """Official 022 versions: version_id is monitor_bank_versions.id, not the old integer question.version."""
    if not version_id:
        return None, question_ids
    version = load_confirmed_version(db, merchant_id, version_id)
    if version is None:
        raise HTTPException(status_code=409, detail="只能使用已确认题库版本发起付费监测。")
    allowed = set(confirmed_question_ids(db, merchant_id, version.id))
    if not question_ids:
        question_ids = list(allowed)
    elif any(qid not in allowed for qid in question_ids):
        raise HTTPException(status_code=422, detail="问题不在该已确认题库版本中。")
    return version, question_ids


def _version_label(version: MonitorBankVersion | None, version_id: str | None, question_versions: dict[str, int]) -> str:
    if version is not None:
        return f"v{version.version_number}"
    if version_id:
        return version_id
    uniq = sorted(set(question_versions.values()))
    if len(uniq) == 1:
        return f"v{uniq[0]}"
    if uniq:
        return f"mixed:{','.join(str(item) for item in uniq)}"
    return ""


def cost_preview(platforms: list[str], question_count: int, repeats: int) -> dict:
    admitted = [item for item in platforms if platform_by_id(item)]
    estimate = estimate_runs(admitted, question_count)
    base_runs = estimate["runs"]
    total_runs = base_runs * max(1, repeats)
    unknown = any(platform_by_id(pid) and platform_by_id(pid).paid and estimate.get("estimated_cny") is None for pid in admitted)
    paid = any(platform_by_id(pid) and platform_by_id(pid).paid for pid in admitted)
    estimated = estimate["estimated_cny"]
    if repeats > 1 and estimated is not None:
        estimated = round(float(estimated) * repeats, 4)
    if settings.monitor_fake_adapters:
        return {
            "runs": total_runs,
            "repeats": max(1, repeats),
            "question_count": question_count,
            "estimated_cny": None,
            "cost_unknown": True,
            "cost_note": "隔离假适配器：费用未知，不虚构金额，也不会向外网发起付费请求。",
            "platforms_detail": [
                {
                    "id": spec.id,
                    "name": spec.name,
                    "web_search": spec.web_search,
                    "paid": spec.paid,
                }
                for spec in (platform_by_id(pid) for pid in admitted)
                if spec
            ],
        }
    return {
        "runs": total_runs,
        "repeats": max(1, repeats),
        "question_count": question_count,
        "estimated_cny": estimated,
        "cost_unknown": paid and (unknown or estimated is None),
        "cost_note": estimate.get("note", ""),
        "platforms_detail": [
            {
                "id": spec.id,
                "name": spec.name,
                "web_search": spec.web_search,
                "paid": spec.paid,
            }
            for spec in (platform_by_id(pid) for pid in admitted)
            if spec
        ],
    }


def trial_trim(questions: list[MonitorQuestion], live: list[str], trial: bool) -> tuple[list[MonitorQuestion], list[str]]:
    if not trial:
        return questions, live
    return questions[: min(2, len(questions))], live[:1]


def build_batch_scope(
    db: Session,
    *,
    action: str,
    merchant_id: str,
    question_ids: list[str] | None,
    platforms: list[str],
    version_id: str | None,
    repeats: int,
    trial: bool,
    include_offline_control: bool,
    batch_id: str | None = None,
) -> dict:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    ids = [str(item) for item in (question_ids or [])]
    version, ids = _bind_bank_version(db, merchant_id, version_id, ids)
    questions, question_versions = _question_snapshot(db, merchant_id, ids)
    live, control, error = admit_platforms(platforms, include_offline_control=include_offline_control)
    if error:
        raise HTTPException(status_code=422, detail=error)
    questions, live = trial_trim(questions, live, trial)
    admitted = live + control
    if not questions or not admitted:
        raise HTTPException(status_code=422, detail="请选择问题和已连接的平台。")
    preview = cost_preview(admitted, len(questions), repeats)
    bound_version_id = version.id if version is not None else (version_id or None)
    return {
        "action": action,
        "merchant_id": merchant_id,
        "merchant_name": merchant.name,
        "version_id": bound_version_id,
        "bank_version_id": version.id if version is not None else "",
        "question_ids": sorted(q.id for q in questions),
        "question_versions": question_versions,
        "platforms": sorted(admitted),
        "live_platforms": sorted(live),
        "repeats": max(1, repeats),
        "trial": bool(trial),
        "include_offline_control": include_offline_control,
        "batch_id": batch_id,
        "web_search_enabled": any(platform_by_id(p).web_search for p in live if platform_by_id(p)),
        "version_label": _version_label(version, bound_version_id, question_versions),
        **preview,
    }


def build_generate_scope(
    db: Session,
    *,
    merchant_id: str,
    source: str,
    family: str,
    product: str,
    location: str,
    audience: str,
    replace: bool,
) -> dict:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    version = load_confirmed_version(db, merchant_id)
    return {
        "action": "generate",
        "merchant_id": str(merchant_id),
        "merchant_name": merchant.name,
        "source": source,
        "model": settings.llm_model_name or "llm_organic",
        "web_search": False,
        "web_search_enabled": False,
        "bank_version_id": version.id if version is not None else "",
        "version_id": version.id if version is not None else None,
        "version_label": _version_label(version, version.id if version is not None else None, {}),
        "initial_build": version is None,
        "question_count": 0,
        "call_count": 1,
        "runs": 1,
        "repeats": 1,
        "params": {
            "family": family,
            "product": product,
            "location": location,
            "audience": audience,
            "replace": bool(replace),
        },
        "estimated_cny": None,
        "cost_unknown": True,
        "cost_note": "模型扩展费用无法可靠估算，未虚构金额。密钥不进入确认范围。",
        "cost_hint": "模型扩展费用无法可靠估算，未虚构金额。密钥不进入确认范围。",
    }


def build_run_scope(db: Session, batch_id: str) -> dict:
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    stored = (batch.cost or {}).get("confirmation_scope") or {}
    if stored and stored.get("action") in {"batch_start", "batch_run"}:
        run_scope = dict(stored)
        run_scope["action"] = "batch_run"
        run_scope["batch_id"] = batch_id
        pending = list(
            db.scalars(
                select(MonitorRun).where(MonitorRun.batch_id == batch_id, MonitorRun.status.in_(("queued", "failed", "cancelled")))
            )
        )
        preview = cost_preview(run_scope.get("live_platforms") or run_scope.get("platforms") or [], len({r.question_id for r in pending}), 1)
        preview["runs"] = len(pending)
        run_scope.update(preview)
        return run_scope
    runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
    pending = [run for run in runs if run.status in {"queued", "failed", "cancelled"}]
    platforms = sorted({run.platform for run in pending})
    question_ids = sorted({run.question_id for run in pending if run.question_id})
    versions = {}
    if question_ids:
        for row in db.scalars(select(MonitorQuestion).where(MonitorQuestion.id.in_(question_ids))).all():
            versions[row.id] = int(row.version)
    preview = cost_preview(platforms, len({run.question_id or run.prompt_text for run in pending}), 1)
    preview["runs"] = len(pending)
    return {
        "action": "batch_run",
        "merchant_id": batch.merchant_id,
        "merchant_name": _merchant_name(db, batch.merchant_id),
        "batch_id": batch_id,
        "question_ids": question_ids,
        "question_versions": versions,
        "platforms": platforms,
        "live_platforms": platforms,
        "repeats": 1,
        "trial": False,
        "include_offline_control": False,
        "web_search_enabled": any(run.web_search for run in pending),
        **preview,
    }


def build_retry_scope(db: Session, batch_id: str) -> dict:
    batch = db.get(MonitorBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在。")
    runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
    failed = [run for run in runs if run.status == "failed"]
    if not failed:
        raise HTTPException(status_code=409, detail="没有失败项可重试。成功结果不会重新调用。")
    platforms = sorted({run.platform for run in failed})
    question_ids = sorted({run.question_id for run in failed if run.question_id})
    versions = {}
    if question_ids:
        for row in db.scalars(select(MonitorQuestion).where(MonitorQuestion.id.in_(question_ids))).all():
            versions[row.id] = int(row.version)
    preview = cost_preview(platforms, len({run.question_id or run.prompt_text for run in failed}), 1)
    preview["runs"] = len(failed)
    stored = (batch.cost or {}).get("confirmation_scope") or {}
    return {
        "action": "batch_retry",
        "merchant_id": batch.merchant_id,
        "merchant_name": _merchant_name(db, batch.merchant_id),
        "batch_id": batch_id,
        "version_id": stored.get("version_id"),
        "version_label": stored.get("version_label", ""),
        "question_ids": question_ids,
        "question_versions": versions,
        "platforms": platforms,
        "live_platforms": platforms,
        "repeats": 1,
        "trial": False,
        "include_offline_control": bool((batch.cost or {}).get("offline_control")),
        "failed_run_ids": sorted(run.id for run in failed),
        "web_search_enabled": any(run.web_search for run in failed),
        **preview,
    }


def build_connection_scope(platform: str) -> dict:
    spec = platform_by_id(platform)
    if spec is None:
        raise HTTPException(status_code=422, detail="未知平台。")
    paid = spec.paid
    return {
        "action": "connection_test",
        "merchant_id": "",
        "platform": platform,
        "platform_name": spec.name,
        "live": True,
        "runs": 1,
        "repeats": 1,
        "question_count": 0,
        "estimated_cny": 0.003 if platform.startswith("qwen") and paid else (0.02 if platform.startswith("doubao") and paid else None),
        "cost_unknown": paid and not platform.startswith(("qwen", "doubao")),
        "cost_note": "连接测试为单次短请求，仍可能产生 token 与搜索费用。" if paid else "未配置付费平台。",
        "web_search_enabled": spec.web_search,
    }


def _merchant_name(db: Session, merchant_id: str) -> str:
    row = db.get(Merchant, merchant_id)
    return row.name if row else ""


def platform_labels(platform_ids: list[str]) -> list[dict]:
    by_id = {row["id"]: row for row in describe_platforms()}
    return [by_id.get(pid, {"id": pid, "name": pid}) for pid in platform_ids]

"""Batch execution, retry, cancel. Never writes mock answers as succeeded."""

from __future__ import annotations

import threading
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import SessionLocal
from app.models import Merchant, MonitorBatch, MonitorQuestion, MonitorRun, MonitoringTask
from app.monitor.adapters import AdapterResult, availability_of, build_adapter, platform_by_id
from app.monitor.cost import actual_cost
from app.monitor.errors import CODE_COPY, is_account_permission
from app.monitor.extract import evidence_dict, extract_answer

_cancel = set()
_lock = threading.Lock()


def request_cancel(batch_id: str) -> None:
    with _lock:
        _cancel.add(batch_id)


def _cancelled(batch_id: str) -> bool:
    with _lock:
        return batch_id in _cancel


def _clear_cancel(batch_id: str) -> None:
    with _lock:
        _cancel.discard(batch_id)


def catalog_for_merchant(db: Session, merchant: Merchant) -> tuple[list[str], list[str]]:
    aliases = [merchant.name] + [row.alias for row in merchant.aliases]
    competitors = [row.name for row in merchant.competitors]
    seen: list[str] = []
    for name in aliases:
        text = name.strip()
        if text and text not in seen:
            seen.append(text)
    return seen, competitors


def apply_extraction(run: MonitorRun, result: AdapterResult, brand_aliases: list[str], competitors: list[str], merchant_site: str = "") -> None:
    run.status = result.status
    run.answer = result.answer
    run.model = result.model
    run.model_version = result.model_version or result.model
    run.kind = result.kind
    run.web_search = result.web_search
    run.citations = result.citations
    run.search_sources = result.search_sources
    run.cited_urls = result.cited_urls
    run.search_requested = result.search_requested
    run.search_executed = result.search_executed
    run.request_params = result.request_params
    run.latency_ms = result.latency_ms
    run.prompt_tokens = result.prompt_tokens
    run.completion_tokens = result.completion_tokens
    run.cost_cny = result.cost_cny
    run.http_status = result.http_status
    run.error_code = result.error_code
    run.request_id = result.request_id
    run.error_message = result.error
    run.finished_at = datetime.now(timezone.utc)
    extracted = extract_answer(
        result.answer,
        brand_aliases=brand_aliases,
        competitor_names=competitors,
        citation_payload=result.citations,
        cited_urls=result.cited_urls,
        search_sources=result.search_sources,
        merchant_site=merchant_site,
    )
    evidence = evidence_dict(extracted)
    evidence["adapter"] = {
        "status": result.status,
        "raw": result.raw,
        "kind": result.kind,
        "web_search": result.web_search,
        "search_requested": result.search_requested,
        "search_executed": result.search_executed,
        "protocol": result.protocol,
    }
    evidence["search_sources"] = result.search_sources
    evidence["cited_urls"] = result.cited_urls
    run.evidence = evidence


def spawn_batch(batch_id: str) -> None:
    thread = threading.Thread(target=execute_batch, args=(batch_id,), daemon=True)
    thread.start()


def execute_batch(batch_id: str) -> None:
    db = SessionLocal()
    try:
        batch = db.get(MonitorBatch, batch_id)
        if batch is None:
            return
        merchant = db.scalar(
            select(Merchant).options(selectinload(Merchant.aliases), selectinload(Merchant.competitors)).where(Merchant.id == batch.merchant_id)
        )
        if merchant is None:
            batch.status = "failed"
            batch.error_message = "商家不存在。"
            db.commit()
            return
        brand_aliases, competitors = catalog_for_merchant(db, merchant)
        batch.status = "running"
        batch.started_at = datetime.now(timezone.utc)
        batch.current_step = "运行中"
        db.commit()
        runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id).order_by(MonitorRun.created_at, MonitorRun.id)))
        paused_platforms: set[str] = set()
        for run in runs:
            if _cancelled(batch_id):
                if run.status in {"queued", "running"}:
                    run.status = "cancelled"
                    run.error_message = "用户取消。"
                    run.finished_at = datetime.now(timezone.utc)
                batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
                db.commit()
                continue
            if run.status == "succeeded":
                continue
            if run.status not in {"queued", "failed", "unconfigured", "cancelled", "running"}:
                continue
            if run.platform in paused_platforms:
                run.status = "failed"
                run.answer = ""
                run.error_code = "PAUSED_ACCOUNT_PERMISSION"
                run.error_message = CODE_COPY["PAUSED_ACCOUNT_PERMISSION"]
                run.finished_at = datetime.now(timezone.utc)
                batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
                db.commit()
                continue
            spec = platform_by_id(run.platform)
            if spec is None or availability_of(spec) != "connected":
                run.status = "failed"
                run.error_message = "该平台尚未就绪，不能进入监测队列。"
                run.finished_at = datetime.now(timezone.utc)
                batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
                db.commit()
                continue
            run.status = "running"
            batch.current_step = f"运行中 · {run.prompt_text[:24]}"
            db.commit()
            adapter = build_adapter(run.platform)
            result = adapter.search(run.prompt_text)
            if result.raw.get("stub"):
                run.status = "failed"
                run.answer = ""
                run.error_message = "该平台尚未就绪，未写入监测结果。"
                run.finished_at = datetime.now(timezone.utc)
            else:
                apply_extraction(run, result, brand_aliases, competitors, merchant.site)
            if is_account_permission(result.error_code, result.http_status, result.error):
                paused_platforms.add(run.platform)
                batch.current_step = f"已暂停 · {run.platform}"
            batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
            db.commit()
        batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
        batch.finished_at = datetime.now(timezone.utc)
        cost_rows = [
            {
                "platform": item.platform,
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "cost_cny": item.cost_cny,
                "search_executed": item.search_executed,
            }
            for item in runs
        ]
        batch.cost = {**(batch.cost or {}), **actual_cost(cost_rows), "saved": True}
        if _cancelled(batch_id):
            batch.status = "cancelled"
            batch.current_step = "已取消"
        else:
            batch.status = "completed"
            batch.current_step = "已完成"
        db.commit()
    except Exception as exc:  # noqa: BLE001 — persist failure, do not invent runs
        db.rollback()
        batch = db.get(MonitorBatch, batch_id)
        if batch is not None:
            batch.status = "failed"
            batch.error_message = "监测中断，未写入假结果。"
            batch.current_step = "失败"
            batch.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise exc
    finally:
        _clear_cancel(batch_id)
        db.close()


def create_runs(
    db: Session,
    *,
    merchant_id: str,
    task: MonitoringTask | None,
    questions: list[MonitorQuestion],
    platforms: list[str],
    experiment_id: str | None,
) -> MonitorBatch:
    batch = MonitorBatch(
        merchant_id=merchant_id,
        task_id=task.id if task else None,
        experiment_id=experiment_id,
        status="queued",
        current_step="排队中",
        total=len(questions) * len(platforms),
    )
    db.add(batch)
    db.flush()
    for question in questions:
        for platform in platforms:
            spec = platform_by_id(platform)
            web = bool(spec.web_search) if spec else False
            db.add(
                MonitorRun(
                    batch_id=batch.id,
                    merchant_id=merchant_id,
                    question_id=question.id,
                    prompt_text=question.text,
                    platform=platform,
                    kind=spec.kind if spec else "plain_llm",
                    web_search=web,
                    search_requested=web,
                    status="queued",
                )
            )
    db.commit()
    return batch

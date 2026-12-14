"""Merchant auto-analysis jobs. Bounded question concurrency. Conditional tools."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.db import SessionLocal
from app.degeo import ENGINE_VERSION
from app.degeo.labels import JOB_STATUS_LABEL, MAX_CONCURRENT_QUESTIONS, MAX_JOB_QUESTIONS, METHOD_DEGEO
from app.degeo.planner import persist, plan_one
from app.degeo.report import PIPELINE, build_report
from app.degeo.tasks import list_tasks, upsert_from_run
from app.degeo.tools import (
    get_crawl_status,
    get_diagnosis,
    get_merchant,
    get_run_excerpt,
    list_knowledge,
    list_monitor_batches,
    list_questions,
    paired_compare_tool,
    summarize_visibility,
)
from app.degeo.traces import Tracer
from app.models import DegeoJob, Merchant, MonitorBatch, MonitorQuestion, MonitorRun

_lock = Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pipeline_init() -> list[dict[str, Any]]:
    return [{"index": i + 1, "name": name, "status": "pending", "detail": ""} for i, name in enumerate(PIPELINE)]


def _mark(pipeline: list[dict[str, Any]], index: int, status: str, detail: str = "") -> None:
    if 0 <= index < len(pipeline):
        pipeline[index]["status"] = status
        pipeline[index]["detail"] = detail


def _job_out(row: DegeoJob, db: Session | None = None) -> dict[str, Any]:
    report = row.report or {}
    merchant_name = ""
    range_label = "全部已存监测"
    if db is not None:
        merchant = db.get(Merchant, row.merchant_id)
        merchant_name = (merchant.name if merchant else "") or ""
        if row.batch_id:
            batch = db.get(MonitorBatch, row.batch_id)
            if batch is not None:
                created = batch.created_at
                if created:
                    range_label = f"监测批次 {created.astimezone(ZoneInfo('Asia/Shanghai')):%Y-%m-%d %H:%M}（上海时间）"
                else:
                    range_label = "选定监测批次"
    task_n = int((report.get("task_n") if isinstance(report, dict) else 0) or 0)
    if not task_n and isinstance(report, dict):
        view = report.get("merchant_view") or {}
        grouped = (view.get("recommended_fixes") or {}) if isinstance(view, dict) else {}
        if grouped:
            task_n = sum(len(grouped.get(key) or []) for key in ("technology", "site_content", "internal_kb", "investigate"))
        else:
            sections = report.get("sections") or {}
            exec_tasks = sections.get("executable_tasks") or {}
            if isinstance(exec_tasks, dict):
                task_n = sum(len(exec_tasks.get(key) or []) for key in ("A", "B", "C"))
    historic = row.status in {"completed", "failed", "cancelled"}
    data_scope_note = ""
    if db is not None and isinstance(report, dict):
        qids = [str(item.get("question_id") or "") for item in (report.get("runs") or []) if item.get("question_id")]
        if qids:
            drafts = set(db.scalars(select(MonitorQuestion.id).where(MonitorQuestion.id.in_(qids), MonitorQuestion.bank_status == "draft")).all())
            if drafts:
                data_scope_note = "本报告含未确认草稿问句，不能当作正式监测范围。未改写历史报告正文。"
    return {
        "id": row.id,
        "merchant_id": row.merchant_id,
        "merchant_name": merchant_name,
        "batch_id": row.batch_id,
        "range_label": range_label,
        "task_count": task_n,
        "status": row.status,
        "status_label": "部分成功" if row.status == "completed" and row.failed else JOB_STATUS_LABEL.get(row.status, row.status),
        "current_step": row.current_step,
        "pipeline": row.pipeline or [],
        "total": row.total,
        "done": row.done,
        "failed": row.failed,
        "progress": 0 if not row.total else round(row.done / row.total, 3),
        "report": report,
        "error_message": row.error_message,
        "engine_version": row.engine_version,
        "engine_current": ENGINE_VERSION,
        "stale_engine": bool(row.engine_version) and row.engine_version != ENGINE_VERSION,
        "snapshot": historic,
        "historic": historic,
        "rerun": False,
        "presentation_note": "这是当时保存的分析快照，不是重新跑的结果。" if historic else "",
        "legacy_report": historic and not (isinstance(report, dict) and report.get("merchant_view")),
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "started_at": row.started_at.isoformat() if row.started_at else "",
        "finished_at": row.finished_at.isoformat() if row.finished_at else "",
        "auto_publish": False,
        "live_api": False,
        "geo_uplift": None,
        "ok": True,
        "data_scope_anomaly": bool(data_scope_note),
        "data_scope_note": data_scope_note,
    }


def create_job(db: Session, merchant_id: str, batch_id: str | None = None) -> DegeoJob:
    row = DegeoJob(
        id=str(uuid4()),
        merchant_id=merchant_id,
        batch_id=batch_id or None,
        status="queued",
        current_step="queued",
        pipeline=_pipeline_init(),
        engine_version=ENGINE_VERSION,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def cancel_job(db: Session, job_id: str) -> DegeoJob | None:
    row = db.get(DegeoJob, job_id, with_for_update=True, populate_existing=True)
    if row is None:
        return None
    if row.status in {"completed", "failed", "cancelled", "cancelling"}:
        return row
    row.status = "cancelling" if row.status == "running" else "cancelled"
    if row.status == "cancelled":
        row.finished_at = _now()
        row.current_step = "cancelled"
    db.commit()
    db.refresh(row)
    return row


def _is_cancel(db: Session, job_id: str) -> bool:
    row = db.get(DegeoJob, job_id, populate_existing=True)
    return row is None or row.status in {"cancelling", "cancelled"}


def _questions_for_job(db: Session, merchant_id: str, batch_id: str | None) -> list[dict[str, Any]]:
    listed = list_questions(db, merchant_id, None)
    rows = list(listed.get("questions") or [])
    from app.monitor.history_links import effective_question_ids

    run_stmt = select(MonitorRun).where(MonitorRun.merchant_id == merchant_id)
    if batch_id:
        run_stmt = run_stmt.where(MonitorRun.batch_id == batch_id)
    pooled = list(db.scalars(run_stmt).all())
    official = effective_question_ids(db, pooled)
    allowed = {qid for qid in official.values() if qid}
    if allowed:
        rows = [row for row in rows if row.get("id") in allowed]
    elif pooled:
        # History exists but no official IDs: do not append unmonitored drafts.
        rows = []
    return rows[:MAX_JOB_QUESTIONS]


def _analyze_question(
    merchant_id: str,
    question: dict[str, Any],
    merchant: dict[str, Any],
    diagnosis: dict[str, Any],
    crawl: dict[str, Any],
    knowledge: dict[str, Any],
    visibility: dict[str, Any],
    job_id: str,
    has_supply: bool,
    has_monitor: bool,
    batch_id: str | None = None,
) -> dict[str, Any]:
    db = SessionLocal()
    try:
        if _is_cancel(db, job_id):
            return {"cancelled": True, "question_text": question.get("text")}
        tracer = Tracer()
        payload = plan_one(
            db,
            merchant_id,
            question,
            merchant=merchant,
            diagnosis=diagnosis,
            crawl=crawl,
            knowledge=knowledge,
            visibility=visibility,
            method=METHOD_DEGEO,
            tracer=tracer,
            job_id=job_id,
            enable_search=has_supply,
            enable_exposure=has_monitor,
            batch_id=batch_id,
        )
        if _is_cancel(db, job_id):
            return {"cancelled": True, "question_text": question.get("text")}
        persist(db, payload)
        if not payload.get("trial") and (question.get("bank_status") or "legacy") != "draft":
            upsert_from_run(db, payload, job_id)
        return payload
    except Exception as exc:  # noqa: BLE001 — per-question failure must not kill the job
        db.rollback()
        return {"failed": True, "question_text": question.get("text"), "error": str(exc)[:240]}
    finally:
        db.close()


def execute_job(job_id: str) -> dict[str, Any]:
    db = SessionLocal()
    try:
        job = db.get(DegeoJob, job_id, with_for_update=True)
        if job is None:
            return {"ok": False, "error": "任务不存在。"}
        if job.status != "queued":
            return _job_out(job, db)
        job.status = "running"
        job.started_at = _now()
        job.current_step = PIPELINE[0]
        pipeline = list(job.pipeline or _pipeline_init())
        db.commit()
        merchant_id = job.merchant_id
        batch_id = job.batch_id
        tools_used: list[str] = []
        tracer = Tracer()

        merchant = get_merchant(db, merchant_id, tracer)
        tools_used.append("get_merchant")
        _mark(pipeline, 0, "done", merchant.get("name") or "")
        if not merchant.get("ok"):
            job.status = "failed"
            job.error_message = merchant.get("detail") or "商家不存在。"
            job.pipeline = pipeline
            job.finished_at = _now()
            db.commit()
            return _job_out(job, db)

        diagnosis = get_diagnosis(db, merchant_id, tracer)
        tools_used.append("get_diagnosis")
        _mark(pipeline, 1, "done" if diagnosis.get("ok") else "skipped", diagnosis.get("detail") or "已读只读报告" if diagnosis.get("ok") else "没有已完成诊断，跳过。")

        crawl = get_crawl_status(db, merchant_id, tracer)
        tools_used.append("get_crawl_status")
        knowledge = {"ok": True, "item_total": 0, "passages": 0, "items": []}
        if crawl.get("library_id"):
            knowledge = list_knowledge(db, merchant_id, tracer)
            tools_used.append("list_knowledge")
        _mark(pipeline, 2, "done", crawl.get("note") or "")

        batches = list_monitor_batches(db, merchant_id, tracer, batch_id or "")
        tools_used.append("list_monitor_batches")
        questions = _questions_for_job(db, merchant_id, batch_id)
        visibility = summarize_visibility(db, merchant_id, tracer, batch_id) if questions or batches.get("total") else {"ok": True, "valid_n": 0, "visibility_score": None, "unconfigured_n": 0}
        if questions or batches.get("total"):
            tools_used.append("summarize_visibility")
        _mark(pipeline, 3, "done" if visibility.get("total") else "skipped", "无监测批次则跳过。" if not visibility.get("total") else f"有效联网样本 {visibility.get('valid_n')} 条")

        excerpts: list[dict[str, Any]] = []
        paired = {"ok": False, "paired_n": 0, "note": "未比较。"}
        web_runs = list(
            db.scalars(
                select(MonitorRun).where(
                    MonitorRun.merchant_id == merchant_id,
                    MonitorRun.status == "succeeded",
                    MonitorRun.web_search.is_(True),
                )
            ).all()
        )
        if batch_id:
            web_runs = [run for run in web_runs if run.batch_id == batch_id]
        if web_runs:
            for run in web_runs[:6]:
                excerpts.append(get_run_excerpt(db, run.id, tracer))
            tools_used.append("get_run_excerpt")
            paired = paired_compare_tool(db, merchant_id, tracer, batch_id)
            tools_used.append("paired_compare")
            _mark(pipeline, 4, "done", f"联网平台调用成功 {len(web_runs)} 条。")
        else:
            _mark(pipeline, 4, "skipped", "没有有效联网样本，跳过摘录与对照。")

        valid_n = int(visibility.get("valid_n") or 0)
        if valid_n:
            _mark(pipeline, 5, "done", "只根据成功样本计算提及、推荐、引用，未配置不计入。")
        else:
            _mark(pipeline, 5, "skipped", "没有有效监测，不能写成品牌未被推荐。")

        job.pipeline = list(pipeline)
        flag_modified(job, "pipeline")
        job.total = max(len(questions), 1) if questions else 0
        job.done = 0
        job.failed = 0
        job.current_step = PIPELINE[6]
        db.commit()

        has_supply = int(knowledge.get("item_total") or 0) > 0 or int(knowledge.get("passages") or 0) > 0 or int(crawl.get("pages_ok") or 0) > 0
        has_monitor = bool(visibility.get("total"))
        payloads: list[dict[str, Any]] = []

        if _is_cancel(db, job_id):
            job.status = "cancelled"
            job.finished_at = _now()
            job.current_step = "cancelled"
            db.commit()
            return _job_out(job, db)

        _mark(pipeline, 6, "running", f"{len(questions)} 条场景，并发≤{MAX_CONCURRENT_QUESTIONS}")
        job.pipeline = list(pipeline)
        flag_modified(job, "pipeline")
        db.commit()

        if questions:
            workers = min(MAX_CONCURRENT_QUESTIONS, len(questions))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        _analyze_question,
                        merchant_id,
                        question,
                        merchant,
                        diagnosis,
                        crawl,
                        knowledge,
                        visibility,
                        job_id,
                        has_supply,
                        has_monitor,
                        batch_id,
                    )
                    for question in questions
                ]
                for future in as_completed(futures):
                    if _is_cancel(db, job_id):
                        for pending in futures:
                            pending.cancel()
                        break
                    result = future.result()
                    with _lock:
                        job = db.get(DegeoJob, job_id)
                        if job is None:
                            break
                        if result.get("cancelled"):
                            continue
                        if result.get("failed"):
                            job.failed = int(job.failed or 0) + 1
                        else:
                            payloads.append(result)
                        job.done = int(job.done or 0) + 1
                        job.current_step = f"场景 {job.done}/{job.total}"
                        db.commit()

        job = db.get(DegeoJob, job_id, with_for_update=True, populate_existing=True)
        assert job is not None
        if job.status == "cancelling":
            _mark(pipeline, 6, "cancelled", "用户取消。")
            job.status = "cancelled"
            job.pipeline = list(pipeline)
            flag_modified(job, "pipeline")
            job.finished_at = _now()
            job.current_step = "cancelled"
            db.commit()
            return _job_out(job, db)

        _mark(pipeline, 6, "done", f"完成 {len(payloads)} 条")
        _mark(pipeline, 7, "done", "证据充分性、事实核对与摘录")
        _mark(pipeline, 8, "done", "条件工具，不是每次全量调用")
        tasks = list_tasks(db, merchant_id, job_id)
        lifecycle_n = {"new": 0, "existing": 0, "recurring": 0, "investigate": 0, "done": 0, "invalid": 0}
        for task in tasks:
            extra = task.get("extra") if isinstance(task.get("extra"), dict) else {}
            key = str(task.get("lifecycle") or extra.get("lifecycle") or "existing")
            lifecycle_n[key] = lifecycle_n.get(key, 0) + 1
        _mark(pipeline, 9, "done", f"合并后 {len(tasks)} 条任务（新增 {lifecycle_n['new']}，复用 {lifecycle_n['existing']}）")
        report = build_report(
            merchant=merchant,
            crawl=crawl,
            knowledge=knowledge,
            diagnosis=diagnosis,
            visibility=visibility,
            paired=paired,
            runs=payloads,
            tasks=tasks,
            excerpts=excerpts,
            pipeline=pipeline,
            tools_used=tools_used,
        )
        report["task_accounting"] = {
            "report_projected_n": len(tasks),
            "db_new_n": lifecycle_n["new"],
            "db_reused_n": lifecycle_n["existing"],
            "db_recurring_n": lifecycle_n["recurring"],
            "investigate_n": lifecycle_n["investigate"],
            "done_n": sum(1 for task in tasks if task.get("status") == "done"),
            "invalid_n": sum(1 for task in tasks if task.get("status") == "skipped"),
            "note": "报告列出本次分析看到的事项（含沿用已有待处理）。数据库只为新指纹插入行，所以报告 12 项可以对应库只增 5 条：差的是复用/合并/复发，不是漏写。",
        }
        job.report = dict(report)
        flag_modified(job, "report")
        job.pipeline = list(pipeline)
        flag_modified(job, "pipeline")
        job.status = "failed" if job.failed and not payloads else "completed"
        if job.failed:
            job.error_message = f"{job.failed} 个问题分析失败，请检查数据后重试。"
        job.current_step = job.status
        job.finished_at = _now()
        db.commit()
        return _job_out(job, db)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        job = db.get(DegeoJob, job_id)
        if job is not None:
            job.status = "failed"
            job.error_message = str(exc)[:400]
            job.finished_at = _now()
            db.commit()
            return _job_out(job, db)
        return {"ok": False, "error": str(exc)[:400]}
    finally:
        db.close()


def get_job(db: Session, job_id: str) -> dict[str, Any] | None:
    row = db.get(DegeoJob, job_id)
    if row is None:
        return None
    return _job_out(row, db)


def list_jobs(db: Session, merchant_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    statement = select(DegeoJob).order_by(DegeoJob.created_at.desc()).limit(limit)
    if merchant_id:
        statement = statement.where(DegeoJob.merchant_id == merchant_id)
    return [_job_out(row, db) for row in db.scalars(statement).all()]


def start_job(db: Session, merchant_id: str, batch_id: str | None = None, wait: bool = False) -> dict[str, Any]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        return {"ok": False, "error": "商家不存在。"}
    if batch_id:
        batch = db.get(MonitorBatch, batch_id)
        if batch is None or batch.merchant_id != merchant_id:
            return {"ok": False, "error": "监测批次不存在或不属于该商家。"}
    # Serialize submissions per merchant, including across API workers.
    db.scalar(select(Merchant).where(Merchant.id == merchant_id).with_for_update())
    active = db.scalar(select(DegeoJob).where(
        DegeoJob.merchant_id == merchant_id, DegeoJob.status.in_(("queued", "running", "cancelling"))
    ))
    if active:
        if active.batch_id != batch_id:
            return {"ok": False, "error": "该商家已有分析进行中，请先等待完成或取消。"}
        return _job_out(active, db)
    row = create_job(db, merchant_id, batch_id)
    if wait:
        return execute_job(row.id)
    import threading

    threading.Thread(target=execute_job, args=(row.id,), daemon=True).start()
    return {**_job_out(row, db), "ok": True}

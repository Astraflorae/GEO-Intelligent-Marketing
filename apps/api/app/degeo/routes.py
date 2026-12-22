"""DE-GEO HTTP API. Read stored data; never publishes sites; never calls paid search."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.degeo import ENGINE_VERSION, PAPER_NOTE
from app.degeo.actions import WEIGHTS
from app.degeo.features import export_rows
from app.degeo.intent import label_intent
from app.degeo.jobs import cancel_job, get_job, list_jobs, start_job
from app.degeo.labels import (
    ABC_LABEL,
    ACTION_TYPES,
    BASELINE_METHODS,
    GAP_HELP,
    GAP_LABELS,
    MERCHANT_VERDICT,
    MAX_GAP_RETRIEVE,
    MAX_JOB_QUESTIONS,
    METHOD_DEGEO,
    NEXT_ACTIONS,
    N_MIN_MONITOR,
    TASK_STATUS,
    TAU_KB,
    TAU_RETRIEVE,
    TAU_SITE,
)
from app.degeo.experiments.runner import cleanup_fixture_merchants, run_suite
from app.degeo.planner import run_merchant
from app.degeo.preview import PreviewIn, preview
from app.degeo.preview_sources import LinkedPreview, SourceQuery, choices, linked_preview
from app.degeo.report import PIPELINE
from app.degeo.scenes import SCENES
from app.degeo.tasks import list_tasks, set_status
from app.degeo.tools import TOOL_NAMES, invoke
from app.models import DegeoRun, Merchant

router = APIRouter(prefix="/degeo", tags=["degeo"])


class RunIn(BaseModel):
    merchant_id: UUID
    question_id: UUID | None = None
    question: str = Field(default="", max_length=400)
    method: str = METHOD_DEGEO
    persist: bool = True


class JobIn(BaseModel):
    merchant_id: UUID
    batch_id: UUID | None = None
    wait: bool = False


class TaskStatusIn(BaseModel):
    status: str


class ToolIn(BaseModel):
    merchant_id: UUID | None = None
    question: str = ""
    layer: str = "fused"
    run_id: str = ""
    batch_id: str = ""


class ExperimentIn(BaseModel):
    method: str = METHOD_DEGEO
    cleanup: bool = True


def _run_out(row: DegeoRun) -> dict:
    judge = row.judge or {}
    return {
        "id": row.id,
        "merchant_id": row.merchant_id,
        "job_id": row.job_id,
        "question_id": row.question_id,
        "question_text": row.question_text,
        "question_type": (row.intent or {}).get("question_type") or (row.features or {}).get("question_type"),
        "status": row.status,
        "method": row.method,
        "engine_version": row.engine_version,
        "scene": row.scene or judge.get("scene") or "",
        "verdict": row.verdict or judge.get("verdict") or "",
        "merchant_headline": judge.get("merchant_headline") or "",
        "intent": row.intent or {},
        "judge": judge,
        "diagnosis": row.diagnosis,
        "dual_evidence": row.dual or {},
        "actions": row.actions,
        "traces": row.traces,
        "gaps": row.gaps,
        "evidence": row.evidence,
        "features": row.features,
        "snapshot": row.snapshot,
        "retrieve_calls": row.retrieve_calls,
        "latency_ms": row.latency_ms,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "finished_at": (row.snapshot or {}).get("finished_at"),
        "auto_publish": False,
        "live_api": False,
        "semantic_edges": 0,
        "geo_uplift": None,
        "trial": bool((row.snapshot or {}).get("trial") or not row.job_id),
        "research_trial": bool((row.snapshot or {}).get("trial") or not row.job_id),
    }


@router.get("/meta")
def meta() -> dict:
    return {
        "engine_version": ENGINE_VERSION,
        "paper_note": PAPER_NOTE,
        "baseline_methods": BASELINE_METHODS,
        "parameters": {
            "judge": "jianyin-s2g-rules-v2", "tau_site": TAU_SITE, "tau_kb": TAU_KB,
            "tau_retrieve": TAU_RETRIEVE, "max_gap_retrieve": MAX_GAP_RETRIEVE,
            "max_job_questions": MAX_JOB_QUESTIONS, "n_min_monitor": N_MIN_MONITOR,
            "priority_weights": WEIGHTS, "merge": "readiness-impact-v1; max(contributions.priority)",
            "site_change": "site-change-v1",
        },
        "gap_labels": [{"id": key, "help": GAP_HELP[key]} for key in GAP_LABELS],
        "actions": ACTION_TYPES,
        "next_actions": NEXT_ACTIONS,
        "tools": TOOL_NAMES,
        "scenes": list(SCENES),
        "abc": ABC_LABEL,
        "verdicts": MERCHANT_VERDICT,
        "pipeline": list(PIPELINE),
        "task_status": TASK_STATUS,
        "auto_publish": False,
        "live_api": False,
        "weights_frozen": "jianyin-geo-tech-v1",
        "semantic_edges": 0,
        "training": False,
        "reproduction": False,
        "default_mode": "merchant",
    }


@router.post("/preview")
def preview_excerpts(body: PreviewIn, response: Response, db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    return preview(body, merchant.name)


@router.post("/preview/sources")
def preview_choices(body: SourceQuery, response: Response, db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return choices(db, body)


@router.post("/preview/linked")
def preview_linked(body: LinkedPreview, response: Response, db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return linked_preview(db, body)


@router.post("/run")
def create_run(body: RunIn, db: Session = Depends(get_db)) -> dict:
    if body.method not in {METHOD_DEGEO, "dk_gap", "keyword", "bge", "single_layer", "agentgeo_baseline"}:
        raise HTTPException(status_code=422, detail="未知方法。")
    merchant = db.get(Merchant, str(body.merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="商家不存在。")
    result = run_merchant(
        db,
        str(body.merchant_id),
        question_id=str(body.question_id) if body.question_id else None,
        question_text=body.question.strip() or None,
        method=body.method,
        persist_run=body.persist,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error") or "无法运行 DE-GEO。")
    return result


@router.post("/jobs")
def create_job(body: JobIn, db: Session = Depends(get_db)) -> dict:
    result = start_job(db, str(body.merchant_id), str(body.batch_id) if body.batch_id else None, wait=body.wait)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error") or "无法开始智能优化。")
    return result


@router.get("/jobs")
def jobs(merchant_id: UUID | None = None, limit: int = 20, db: Session = Depends(get_db)) -> list[dict]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多 50 条。")
    return list_jobs(db, str(merchant_id) if merchant_id else None, limit)


@router.get("/jobs/{job_id}")
def job_detail(job_id: UUID, db: Session = Depends(get_db)) -> dict:
    row = get_job(db, str(job_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有这条优化任务。")
    return row


@router.post("/jobs/{job_id}/cancel")
def job_cancel(job_id: UUID, db: Session = Depends(get_db)) -> dict:
    row = cancel_job(db, str(job_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有这条优化任务。")
    return get_job(db, str(job_id)) or {"ok": False}


@router.get("/tasks")
def tasks(merchant_id: UUID, job_id: UUID | None = None, db: Session = Depends(get_db)) -> list[dict]:
    return list_tasks(db, str(merchant_id), str(job_id) if job_id else None)


@router.patch("/tasks/{task_id}")
def task_status(task_id: UUID, body: TaskStatusIn, db: Session = Depends(get_db)) -> dict:
    if body.status not in TASK_STATUS:
        raise HTTPException(status_code=422, detail="未知任务状态。")
    row = set_status(db, str(task_id), body.status)
    if row is None:
        raise HTTPException(status_code=404, detail="没有这条优化事项。")
    return row


@router.get("/runs")
def list_runs(merchant_id: UUID | None = None, limit: int = 20, db: Session = Depends(get_db)) -> list[dict]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多 50 条。")
    statement = select(DegeoRun).order_by(DegeoRun.created_at.desc()).limit(limit)
    if merchant_id is not None:
        statement = statement.where(DegeoRun.merchant_id == str(merchant_id))
    return [_run_out(row) for row in db.scalars(statement).all()]


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, db: Session = Depends(get_db)) -> dict:
    row = db.get(DegeoRun, str(run_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有这条 DE-GEO 记录。")
    return _run_out(row)


@router.post("/tools/{name}")
def call_tool(name: str, body: ToolIn, db: Session = Depends(get_db)) -> dict:
    arguments = {
        "merchant_id": str(body.merchant_id) if body.merchant_id else "",
        "question": body.question,
        "layer": body.layer,
        "run_id": body.run_id,
        "batch_id": body.batch_id,
    }
    result = invoke(db, name, arguments)
    if result.get("error") == "unknown_tool":
        raise HTTPException(status_code=404, detail=result.get("detail") or "未知工具。")
    return result


@router.get("/features")
def features(merchant_id: UUID | None = None, db: Session = Depends(get_db)) -> dict:
    rows = export_rows(db, str(merchant_id) if merchant_id else None)
    return {"rows": rows, "trained": False, "note": "特征导出，本版本不训练。"}


@router.get("/intent")
def intent_preview(question_type: str, text: str = "", product: str = "", location: str = "", audience: str = "", include_brand_name: bool = False) -> dict:
    return label_intent(question_type, text, product, location, audience, include_brand_name)


@router.post("/experiments")
def experiments(body: ExperimentIn, db: Session = Depends(get_db)) -> dict:
    result = run_suite(db, method=body.method)
    ids = [str(row.get("merchant_id")) for row in result.get("rows") or [] if row.get("merchant_id")]
    if body.cleanup:
        cleanup_fixture_merchants(db, ids)
        result["cleaned"] = True
    else:
        result["cleaned"] = False
    return result

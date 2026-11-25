"""诊断接口。创建后立即返回，检测在后台继续并把真实进度写入数据库。"""

import threading
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.diagnosis.fetch import LookupFailed, UnsafeTarget, ensure_public
from app.diagnosis.rules import BANDS, CHECKS, DISCLAIMER, POINTS, RULE_VERSION, SOURCE_NOTE
from app.diagnosis.service import execute_report, load_report, new_report
from app.models import DiagnosisReport, Merchant
from app.schemas import CheckOut, CompareOut, DiagnosisIn, ReportOut

router = APIRouter(prefix="/diagnosis", tags=["diagnosis"])


def _to_out(report: DiagnosisReport) -> ReportOut:
    return ReportOut(
        id=report.id,
        merchant_id=report.merchant_id,
        merchant_name=report.merchant.name if report.merchant is not None else "",
        requested_url=report.requested_url,
        final_url=report.final_url,
        status=report.status,
        current_step=report.current_step,
        score=report.score,
        band=report.band,
        band_label=report.band_label,
        rule_version=report.rule_version,
        extract_mode=report.extract_mode,
        extract_evidence=report.extract_evidence or {},
        summary=report.summary,
        error_message=report.error_message,
        created_at=report.created_at,
        started_at=report.started_at,
        finished_at=report.finished_at,
        checks=[
            CheckOut(
                id=item.id,
                key=item.check_key,
                title=item.title,
                status=item.status,
                score=item.score,
                max_score=item.max_score,
                summary=item.summary,
                detail=item.detail,
                suggestion=item.suggestion,
                evidence=item.evidence,
                sort_order=item.sort_order,
            )
            for item in report.checks
        ],
    )


@router.get("/rules")
def rules() -> dict[str, object]:
    return {
        "version": RULE_VERSION,
        "disclaimer": DISCLAIMER,
        "source": SOURCE_NOTE,
        "checks": [{"key": key, "title": title, "max_score": POINTS[key]} for key, title in CHECKS],
        "bands": [{"name": name, "label": label, "low": low, "high": high} for low, high, name, label in BANDS],
    }


@router.get("/reports", response_model=list[ReportOut])
def list_reports(merchant_id: UUID | None = None, limit: int = 20, db: Session = Depends(get_db)) -> list[ReportOut]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多查看 50 份报告。")
    statement = select(DiagnosisReport).options(selectinload(DiagnosisReport.checks), selectinload(DiagnosisReport.merchant)).order_by(DiagnosisReport.created_at.desc()).limit(limit)
    if merchant_id is not None:
        statement = statement.where(DiagnosisReport.merchant_id == str(merchant_id))
    return [_to_out(item) for item in db.scalars(statement).all()]


@router.get("/reports/compare", response_model=CompareOut)
def compare_reports(left: UUID, right: UUID, db: Session = Depends(get_db)) -> CompareOut:
    first = load_report(db, str(left))
    second = load_report(db, str(right))
    if first is None or second is None:
        raise HTTPException(status_code=404, detail="诊断报告不存在。")
    if first.status != "completed" or second.status != "completed":
        raise HTTPException(status_code=409, detail="只能对比已经完成的诊断。")
    right_by_key = {item.check_key: item for item in second.checks}
    deltas: list[dict[str, object]] = []
    for item in first.checks:
        other = right_by_key.get(item.check_key)
        other_score = other.score if other is not None else None
        deltas.append(
            {
                "key": item.check_key,
                "title": item.title,
                "left_score": item.score,
                "right_score": other_score,
                "delta": None if other_score is None else other_score - item.score,
            }
        )
    return CompareOut(left=_to_out(first), right=_to_out(second), deltas=deltas)


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: UUID, db: Session = Depends(get_db)) -> ReportOut:
    report = load_report(db, str(report_id))
    if report is None:
        raise HTTPException(status_code=404, detail="诊断报告不存在。")
    return _to_out(report)


@router.post("/reports", response_model=ReportOut, status_code=201)
def create_report(payload: DiagnosisIn, db: Session = Depends(get_db)) -> ReportOut:
    merchant_id = str(payload.merchant_id) if payload.merchant_id is not None else None
    url = payload.url
    if merchant_id is not None:
        merchant = db.get(Merchant, merchant_id)
        if merchant is None:
            raise HTTPException(status_code=404, detail="商家不存在。")
        if not url:
            url = merchant.site
    if not url:
        raise HTTPException(status_code=422, detail="请选择商家或填写网址。")
    if len(url) > 500 or not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="网址需要以 http:// 或 https:// 开头。")
    try:
        ensure_public(url)
    except LookupFailed:
        pass
    except UnsafeTarget as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    report = new_report(db, merchant_id, url)
    threading.Thread(target=execute_report, args=(report.id,), daemon=True).start()
    loaded = load_report(db, report.id)
    return _to_out(loaded or report)

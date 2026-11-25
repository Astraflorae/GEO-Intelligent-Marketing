"""把一次诊断写入数据库。检测过程中逐项提交，供页面读取真实进度。"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import SessionLocal
from app.diagnosis.checks import CheckDraft
from app.diagnosis.evaluate import evaluate
from app.diagnosis.fetch import SafeFetcher
from app.diagnosis.rules import RULE_VERSION
from app.models import DiagnosisCheck, DiagnosisReport


def execute_report(report_id: str) -> None:
    db = SessionLocal()
    try:
        report = db.get(DiagnosisReport, report_id)
        if report is None or report.status != "running":
            return
        report.started_at = datetime.now(UTC)
        report.current_step = "正在请求网页"
        db.commit()

        def on_step(name: str, check: CheckDraft | None) -> None:
            current = db.get(DiagnosisReport, report_id)
            if current is None:
                return
            current.current_step = name[:80]
            if check is not None:
                db.add(
                    DiagnosisCheck(
                        report_id=report_id,
                        check_key=check.key,
                        title=check.title,
                        status=check.status,
                        score=check.score,
                        max_score=check.max_score,
                        summary=check.summary,
                        detail=check.detail,
                        suggestion=check.suggestion,
                        evidence=check.evidence,
                        sort_order=check.sort_order,
                    )
                )
            db.commit()

        result = evaluate(report.requested_url, SafeFetcher(), on_step)
        current = db.get(DiagnosisReport, report_id)
        if current is None:
            return
        current.final_url = (result.final_url or "")[:500]
        current.score = result.score
        current.band = result.band
        current.band_label = result.band_label
        current.summary = result.summary
        current.extract_mode = result.extract_mode
        current.extract_evidence = result.extract_evidence
        current.current_step = "诊断完成"
        current.status = "completed"
        current.finished_at = datetime.now(UTC)
        db.commit()
    except Exception as exc:
        db.rollback()
        current = db.get(DiagnosisReport, report_id)
        if current is not None and current.status == "running":
            current.status = "failed"
            current.error_message = "诊断过程中断。已保存中断前取回的证据。"
            current.current_step = "诊断中断"
            current.finished_at = datetime.now(UTC)
            current.summary = current.error_message
            db.commit()
    finally:
        db.close()


def load_report(db: Session, report_id: str) -> DiagnosisReport | None:
    statement = select(DiagnosisReport).options(selectinload(DiagnosisReport.checks), selectinload(DiagnosisReport.merchant)).where(DiagnosisReport.id == report_id)
    return db.scalars(statement).first()


def new_report(db: Session, merchant_id: str | None, url: str) -> DiagnosisReport:
    report = DiagnosisReport(
        merchant_id=merchant_id,
        requested_url=url,
        rule_version=RULE_VERSION,
        current_step="正在校验网址",
        status="running",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report

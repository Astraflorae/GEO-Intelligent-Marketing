"""Build isolated merchants with known faults. Never touches .local/pgdata."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import (
    CrawlJob,
    DiagnosisCheck,
    DiagnosisReport,
    KnowledgeItem,
    KnowledgeLibrary,
    Merchant,
    MonitorBatch,
    MonitorQuestion,
    MonitorRun,
    PagePassage,
)
from app.diagnosis.rules import CHECKS, POINTS, RULE_VERSION


def _report(db: Session, merchant: Merchant, citability: str = "warn", reach: str = "pass") -> None:
    report = DiagnosisReport(
        merchant_id=merchant.id,
        requested_url=merchant.site,
        final_url=merchant.site,
        status="completed",
        current_step="完成",
        score=70,
        band="good",
        band_label="良好",
        rule_version=RULE_VERSION,
        extract_mode="static",
        summary="实验夹具诊断。权重未改。",
    )
    db.add(report)
    db.flush()
    for index, (key, title) in enumerate(CHECKS):
        status = "pass"
        if key == "citability":
            status = citability
        if key == "reachability":
            status = reach
        got = POINTS[key] if status == "pass" else (POINTS[key] // 2 if status == "warn" else 0)
        db.add(
            DiagnosisCheck(
                report_id=report.id,
                check_key=key,
                title=title,
                status=status,
                score=got,
                max_score=POINTS[key],
                summary=status,
                suggestion="",
                evidence={"fixture": True},
                sort_order=index,
            )
        )


def seed_case(db: Session, case: dict[str, Any]) -> Merchant:
    suffix = uuid4().hex[:8]
    merchant = Merchant(
        name=f"DEGEO夹具{suffix}",
        site=f"https://fixture-{suffix}.example.test/",
        industry="医疗",
        city="杭州",
    )
    db.add(merchant)
    db.flush()
    fault = case.get("fault") or ""
    _report(db, merchant)
    question = MonitorQuestion(
        merchant_id=merchant.id,
        question_type=str(case.get("question_type") or "product_rec"),
        text=str(case["question"]),
        product="涂氟" if "涂氟" in case["question"] else "",
        location="杭州" if "杭州" in case["question"] else "",
    )
    db.add(question)
    db.flush()
    if case.get("monitor_status") == "unconfigured":
        batch = MonitorBatch(merchant_id=merchant.id, status="completed", total=1, done=1)
        db.add(batch)
        db.flush()
        db.add(
            MonitorRun(
                batch_id=batch.id,
                merchant_id=merchant.id,
                question_id=question.id,
                prompt_text=case["question"],
                platform="deepseek-chat",
                kind="plain_llm",
                web_search=False,
                status="unconfigured",
                error_message="未配置密钥，没有编造结果。",
                evidence={"stub": True},
            )
        )
    if fault == "no_crawl":
        db.commit()
        return merchant
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.flush()
    job_status = "failed" if fault == "crawl_fail" else "completed"
    distractor = fault == "drop_site"
    pages_ok = 0 if fault in {"crawl_fail", "no_crawl"} else (1 if case.get("site_text") or distractor else 0)
    job = CrawlJob(
        library_id=library.id,
        merchant_id=merchant.id,
        requested_url=merchant.site,
        status=job_status,
        pages_found=pages_ok,
        pages_done=pages_ok,
        pages_ok=pages_ok,
        pages_fail=1 if fault == "crawl_fail" else 0,
        error_message="夹具：采集失败。" if fault == "crawl_fail" else "",
    )
    db.add(job)
    db.flush()
    if distractor:
        db.add(
            PagePassage(
                library_id=library.id,
                merchant_id=merchant.id,
                source_url=merchant.site + "home",
                content="欢迎光临。本页仅有导航与品牌问候。",
                evidence="欢迎光临。本页仅有导航与品牌问候。",
                content_hash=uuid4().hex,
                source_class="official_site",
            )
        )
    if case.get("site_text") and fault not in {"drop_site", "crawl_fail"}:
        db.add(
            PagePassage(
                library_id=library.id,
                merchant_id=merchant.id,
                source_url=merchant.site + "price",
                content=case["site_text"],
                evidence=case["site_text"],
                content_hash=uuid4().hex,
                source_class="official_site",
            )
        )
    if case.get("kb_text") and fault != "drop_kb":
        db.add(
            KnowledgeItem(
                library_id=library.id,
                kind="products" if "价" in case["kb_text"] else "address" if "地址" in case["kb_text"] else "hours",
                content=case["kb_text"],
                evidence=case["kb_text"],
                source_url="",
                source_class="manual",
                review_status="confirmed",
                trust_status="manual",
            )
        )
    db.commit()
    db.refresh(merchant)
    merchant._degeo_fault = fault  # type: ignore[attr-defined]
    merchant._degeo_question_id = question.id  # type: ignore[attr-defined]
    return merchant

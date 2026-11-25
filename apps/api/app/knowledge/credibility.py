"""纯规则可信度打分。不写 review_status，不调用 LLM。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.knowledge.display import display_label as compute_display_label
from app.knowledge.freshness import freshness_of
from app.knowledge.limits import (
    CONFLICT_SCORE_CAP,
    OPERATING_KINDS,
    RETRIEVAL_SNIPPET_CHARS,
    STALE_OPERATING_CAP,
)
from app.knowledge.source_class import classify_source
from app.models import CrawledPage, KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage


def make_snippet(content: str, limit: int = RETRIEVAL_SNIPPET_CHARS) -> str:
    return " ".join((content or "").split())[:limit]


def _bigrams(value: str) -> set[str]:
    compact = "".join(value.split())
    if len(compact) < 2:
        return set()
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def _evidence_mismatch(content: str, evidence: str) -> bool:
    left = _bigrams(content)
    right = _bigrams(evidence)
    if not left or not right:
        return bool(content.strip()) and bool(evidence.strip()) and not (left & right)
    return not (left & right)


def _add(reasons: list[dict[str, Any]], seen: set[str], code: str, delta: int, cond: bool) -> None:
    if not cond or code in seen:
        return
    seen.add(code)
    reasons.append({"code": code, "delta": delta})


def score_item(
    item: KnowledgeItem,
    merchant_site: str,
    now: datetime,
    conflict_open: bool,
    extract_mode: str = "",
) -> tuple[int, list[dict[str, Any]], str, str, int]:
    source = classify_source(
        merchant_site=merchant_site,
        source_url=item.source_url or "",
        trust_status=item.trust_status,
        page_id=item.page_id,
    )
    status, days = freshness_of(kind=item.kind, basis=item.extracted_at, now=now)
    reasons: list[dict[str, Any]] = []
    seen: set[str] = set()
    evidence = item.evidence or ""
    _add(reasons, seen, "official_site", 25, source == "official_site")
    _add(reasons, seen, "same_brand_host", 15, source == "same_brand_host")
    _add(reasons, seen, "manual_with_evidence", 10, source == "manual" and len(evidence) >= 8)
    _add(reasons, seen, "manual_no_url", 5, source == "manual" and not (item.source_url or "").strip())
    _add(reasons, seen, "extracted_ok", 10, bool(item.page_id) and extract_mode in {"static", "rendered"})
    _add(reasons, seen, "has_evidence", 10, len(evidence) >= 8)
    _add(reasons, seen, "fresh", 15, status == "fresh")
    _add(reasons, seen, "aging", 5, status == "aging")
    _add(reasons, seen, "no_conflict", 10, not conflict_open)
    _add(reasons, seen, "human_confirmed", 15, item.review_status == "confirmed")
    _add(reasons, seen, "structured", 5, True)
    _add(reasons, seen, "off_site", -30, source == "off_site")
    _add(reasons, seen, "unknown_source", -15, source == "unknown")
    _add(reasons, seen, "conflict", -25, conflict_open)
    _add(reasons, seen, "stale", -20, status == "stale")
    _add(reasons, seen, "needs_review", -10, item.review_status == "needs_review")
    _add(reasons, seen, "evidence_mismatch", -10, _evidence_mismatch(item.content or "", evidence))
    raw = sum(int(row["delta"]) for row in reasons)
    score = max(0, min(100, raw))
    if item.review_status == "rejected":
        score = 0
    if conflict_open:
        score = min(score, CONFLICT_SCORE_CAP)
    if status == "stale" and item.kind in OPERATING_KINDS:
        score = min(score, STALE_OPERATING_CAP)
    return score, reasons, source, status, days


def score_passage(
    passage: PagePassage,
    merchant_site: str,
    now: datetime,
    extract_mode: str = "",
) -> tuple[int, list[dict[str, Any]], str, str]:
    source = classify_source(
        merchant_site=merchant_site,
        source_url=passage.source_url or "",
        trust_status="extracted",
        page_id=passage.page_id,
    )
    status, _days = freshness_of(kind="passage", basis=passage.crawled_at, now=now)
    reasons: list[dict[str, Any]] = []
    seen: set[str] = set()
    evidence = passage.evidence or passage.content or ""
    _add(reasons, seen, "official_site", 25, source == "official_site")
    _add(reasons, seen, "same_brand_host", 15, source == "same_brand_host")
    _add(reasons, seen, "extracted_ok", 10, bool(passage.page_id) and extract_mode in {"static", "rendered"})
    _add(reasons, seen, "has_evidence", 10, len(evidence) >= 8)
    _add(reasons, seen, "fresh", 15, status == "fresh")
    _add(reasons, seen, "aging", 5, status == "aging")
    _add(reasons, seen, "no_conflict", 10, True)
    _add(reasons, seen, "off_site", -30, source == "off_site")
    _add(reasons, seen, "unknown_source", -15, source == "unknown")
    _add(reasons, seen, "stale", -20, status == "stale")
    _add(reasons, seen, "unstructured", -10, True)
    _add(reasons, seen, "evidence_mismatch", -10, _evidence_mismatch(passage.content or "", evidence))
    state = passage.__dict__
    confidence = state.get("ocr_confidence") if "ocr_confidence" in state else None
    _add(reasons, seen, "ocr_text", -15, confidence is not None)
    _add(reasons, seen, "ocr_low_confidence", -20, confidence is not None and float(confidence) < 0.75)
    score = max(0, min(100, sum(int(row["delta"]) for row in reasons)))
    if confidence is not None:
        score = min(score, 40)
    return score, reasons, source, status


def apply_item_score(item: KnowledgeItem, merchant_site: str, now: datetime, conflict_open: bool, extract_mode: str = "") -> None:
    score, reasons, source, freshness, days = score_item(item, merchant_site, now, conflict_open, extract_mode)
    item.credibility_score = score
    item.credibility_reasons = reasons
    item.source_class = source
    item.freshness_status = freshness
    item.freshness_days = days


def apply_passage_score(passage: PagePassage, merchant_site: str, now: datetime, extract_mode: str = "") -> None:
    score, reasons, source, freshness = score_passage(passage, merchant_site, now, extract_mode)
    passage.credibility_score = score
    passage.credibility_reasons = reasons
    passage.source_class = source
    passage.freshness_status = freshness
    passage.snippet = make_snippet(passage.content)


def _extract_modes(db: Session, page_ids: set[str]) -> dict[str, str]:
    if not page_ids:
        return {}
    rows = db.execute(select(CrawledPage.id, CrawledPage.extract_mode).where(CrawledPage.id.in_(page_ids))).all()
    return {str(row[0]): str(row[1] or "") for row in rows}


def _merchant_site(db: Session, library_id: str) -> str:
    library = db.get(KnowledgeLibrary, library_id)
    if library is None:
        return ""
    merchant = db.get(Merchant, library.merchant_id)
    return merchant.site if merchant is not None else ""


def score_library(db: Session, library_id: str, now: datetime | None = None) -> None:
    clock = now or datetime.now(UTC)
    site = _merchant_site(db, library_id)
    items = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library_id)).all())
    passage_query = select(PagePassage).where(PagePassage.library_id == library_id)
    try:
        names = {c["name"] for c in sa_inspect(db.get_bind()).get_columns("page_passages")}
    except Exception:
        names = set()
    if "ocr_confidence" in names:
        passage_query = passage_query.options(undefer(PagePassage.image_url), undefer(PagePassage.ocr_confidence))
    passages = list(db.scalars(passage_query).all())
    modes = _extract_modes(db, {item.page_id for item in items if item.page_id} | {row.page_id for row in passages if row.page_id})
    for item in items:
        apply_item_score(item, site, clock, bool(item.conflict_group_id) or item.trust_status == "conflict", modes.get(item.page_id or "", ""))
    for passage in passages:
        apply_passage_score(passage, site, clock, modes.get(passage.page_id or "", ""))


def backfill_intelligence(db: Session, now: datetime | None = None) -> None:
    from app.knowledge.service import refresh_conflicts

    ids = list(db.scalars(select(KnowledgeLibrary.id)).all())
    for library_id in ids:
        refresh_conflicts(db, library_id)
        score_library(db, library_id, now=now)


def item_display_label(item: KnowledgeItem) -> str:
    return compute_display_label(
        review_status=item.review_status,
        trust_status=item.trust_status,
        conflict_group_id=item.conflict_group_id,
        freshness_status=item.freshness_status,
        source_class=item.source_class,
        credibility_score=int(item.credibility_score or 0),
    )


def reasons_json(reasons: list[dict[str, Any]]) -> str:
    return json.dumps(reasons, ensure_ascii=False, sort_keys=True)

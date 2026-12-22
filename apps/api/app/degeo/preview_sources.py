"""Read-only selection of currently usable merchant records for a single comparison."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session, defer, undefer

from app.degeo.evidence import SITE_CLASSES, Doc, item_doc, passage_doc
from app.degeo.preview import compare_documents
from app.knowledge.freshness import freshness_of
from app.knowledge.limits import KINDS
from app.knowledge.source_class import classify_source
from app.models import CrawledPage, CrawlJob, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage

Layer = Literal["knowledge", "site"]
PAGE_SIZE = 8


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceQuery(_Strict):
    merchant_id: UUID
    layer: Layer
    search: str = Field(default="", max_length=100)
    offset: int = Field(default=0, ge=0, strict=True)


class Selection(_Strict):
    id: UUID
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class LinkedPreview(_Strict):
    merchant_id: UUID
    question: str = Field(min_length=2, max_length=300)
    knowledge: Selection
    passage: Selection | None = None
    page: str = Field(min_length=1, max_length=1500)


def _merchant(db, mid: UUID):
    merchant = db.get(Merchant, str(mid))
    if merchant is None:
        raise HTTPException(404, "商家不存在。")
    return merchant


def _eligible(merchant: Merchant, layer: Layer):
    """Use the same eligibility query both to list choices and to recheck a selection."""
    knowledge = layer == "knowledge"
    model = KnowledgeItem if knowledge else PagePassage
    query = (select(model).join(KnowledgeLibrary, KnowledgeLibrary.id == model.library_id)
             .where(KnowledgeLibrary.merchant_id == merchant.id, model.freshness_status == "fresh",
                    func.length(model.content).between(1, 1500)))
    page = (select(CrawledPage.id).join(CrawlJob)
            .where(CrawledPage.id == model.page_id, CrawledPage.status == "ok",
                   CrawlJob.library_id == model.library_id, CrawlJob.merchant_id == merchant.id,
                   or_(CrawledPage.final_url == model.source_url,
                       and_(CrawledPage.final_url == "", CrawledPage.url == model.source_url))))
    if knowledge:
        disputed = exists().where(
            KnowledgeConflict.library_id == model.library_id, KnowledgeConflict.resolved_at.is_(None),
            KnowledgeConflict.item_ids.contains(func.jsonb_build_array(model.id)),
        )
        query = query.options(undefer(model.entity_key), undefer(model.section_title)).where(
            model.review_status == "confirmed", model.conflict_group_id.is_(None), ~disputed,
            or_(and_(model.trust_status == "manual", model.source_class == "manual", model.page_id.is_(None)),
                and_(model.trust_status == "extracted", model.source_class.in_(SITE_CLASSES),
                     page.where(or_(model.job_id.is_(None), model.job_id == CrawlJob.id)).exists())),
        )
        date = model.updated_at
    else:
        query = query.options(defer(model.embedding), undefer(model.section_title)).where(
            or_(model.merchant_id == merchant.id, model.merchant_id.is_(None)),
            model.source_class.in_(SITE_CLASSES), page.exists(),
        )
        date = model.crawled_at
    return model, query.order_by(date.desc(), model.id)


def _url(raw):
    try:
        parts = urlsplit(raw)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                or any(c.isspace() or ord(c) < 32 or c == "\\" for c in raw)):
            return ""
        return parts._replace(query="", fragment="").geturl()
    except ValueError:
        return ""


def _source(row, merchant, now):
    knowledge = isinstance(row, KnowledgeItem)
    instant = row.extracted_at if knowledge else row.crawled_at
    kind = row.kind if knowledge else "passage"
    if (not row.content.strip() or instant > now
            or freshness_of(kind=kind, basis=instant, now=now)[0] != "fresh"):
        return None
    display_url = _url(row.source_url)
    if row.source_class != "manual":
        if not display_url or not _url(merchant.site):
            return None
        current = classify_source(merchant_site=merchant.site, source_url=row.source_url,
                                  trust_status="extracted", page_id=row.page_id)
        if current != row.source_class:
            return None
    doc = item_doc(row, merchant.id) if knowledge else passage_doc(row, merchant.id, include_vector=False)
    public = dict(id=row.id, content=row.content, url=display_url, section=row.section_title,
                  kind=dict(KINDS)[kind] if knowledge else "网页段落", source_class=row.source_class,
                  collected_at=instant, version=row.version if knowledge else None,
                  updated_at=row.updated_at if knowledge else instant)
    # Identity covers the unabridged source, ownership, metadata and displayed text.
    # A caller cannot use a cached snapshot after a silent change to the underlying row.
    binding = [merchant.id, merchant.name, merchant.site, row.library_id, kind, row.source_url,
               row.evidence, row.job_id if knowledge else row.content_hash, doc.extra, public]
    revision = sha256(json.dumps(binding, ensure_ascii=False, default=str, sort_keys=True).encode()).hexdigest()
    return doc, dict(public, revision=revision)


def choices(db: Session, body: SourceQuery):
    merchant = _merchant(db, body.merchant_id)
    model, query = _eligible(merchant, body.layer)
    if body.search:
        query = query.where(model.content.icontains(body.search, autoescape=True))
    now = datetime.now(timezone.utc)
    items = []
    skip = body.offset
    rows = db.scalars(query.execution_options(yield_per=48))
    try:
        for row in rows:
            selected = _source(row, merchant, now)
            if selected is None:
                continue
            if skip:
                skip -= 1
                continue
            items.append(selected[1])
            if len(items) > PAGE_SIZE:
                break
    finally:
        rows.close()
    return dict(merchant_id=merchant.id, layer=body.layer, items=items[:PAGE_SIZE],
                next_offset=body.offset + PAGE_SIZE if len(items) > PAGE_SIZE else None)


def _resolve(db, merchant, layer, selection, now):
    model, query = _eligible(merchant, layer)
    row = db.scalar(query.where(model.id == str(selection.id)))
    selected = _source(row, merchant, now) if row else None
    if selected is None or selected[1]["revision"] != selection.revision:
        raise HTTPException(409, "所选资料已变化或不再可用。请重新选择当前商家已确认、有效且无冲突的资料。")
    return selected[0]


def linked_preview(db: Session, body: LinkedPreview):
    merchant = _merchant(db, body.merchant_id)
    now = datetime.now(timezone.utc)
    kb = _resolve(db, merchant, "knowledge", body.knowledge, now)
    if body.passage is not None:
        captured = _resolve(db, merchant, "site", body.passage, now)
        # Keep origin checks even when the operator is testing an edited local copy.
        edited = body.page != captured.content.strip()
        site = replace(captured, content=body.page, row_id="draft") if edited else captured
        origin = "draft" if edited else "captured"
    else:
        site = Doc("page", "page_passages", "passage", "site", body.page, "official_site", "",
                   extra={"freshness_status": "fresh"})
        origin = "manual"
    result = compare_documents(body.merchant_id, body.question, merchant.name, site, kb)
    return dict(result, knowledge_revision=body.knowledge.revision, page_origin=origin,
                passage_revision=body.passage.revision if body.passage else None, checked_at=now)

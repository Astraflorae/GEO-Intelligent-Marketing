"""Dual-layer evidence: site passages vs knowledge items. Scores stay separate."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.degeo.labels import TAU_KB, TAU_SITE
from app.degeo.similarity import sim, skip_embed
from app.degeo.traces import Tracer
from app.models import KnowledgeItem, KnowledgeLibrary, PagePassage
from app.retrieval.embedder import embed_query

SITE_CLASSES = frozenset({"official_site", "same_brand_host"})


@dataclass
class Doc:
    row_id: str
    table: str
    kind: str
    layer: str
    content: str
    source_class: str
    source_url: str
    vector: list[float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LayerMatch:
    score: float
    doc: Doc | None
    size: int
    covered: bool


def _library(db: Session, merchant_id: str) -> KnowledgeLibrary | None:
    return db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant_id))


def load_site_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    for passage in db.scalars(select(PagePassage).where(PagePassage.library_id == library.id)).all():
        docs.append(
            Doc(
                row_id=passage.id,
                table="page_passages",
                kind="passage",
                layer="site",
                content=passage.content or "",
                source_class=passage.source_class or "",
                source_url=passage.source_url or "",
                vector=passage.embedding if isinstance(passage.embedding, list) else None,
            )
        )
    items = db.scalars(
        select(KnowledgeItem).where(
            KnowledgeItem.library_id == library.id,
            KnowledgeItem.review_status != "rejected",
            KnowledgeItem.source_class.in_(tuple(SITE_CLASSES)),
        )
    ).all()
    for item in items:
        docs.append(
            Doc(
                row_id=item.id,
                table="knowledge_items",
                kind="item",
                layer="site",
                content=item.content or "",
                source_class=item.source_class or "",
                source_url=item.source_url or "",
                extra={"entity_key": item.entity_key, "item_kind": item.kind},
            )
        )
    return docs


def load_kb_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    items = db.scalars(
        select(KnowledgeItem).where(KnowledgeItem.library_id == library.id, KnowledgeItem.review_status != "rejected")
    ).all()
    for item in items:
        docs.append(
            Doc(
                row_id=item.id,
                table="knowledge_items",
                kind="item",
                layer="kb",
                content=item.content or "",
                source_class=item.source_class or "",
                source_url=item.source_url or "",
                extra={"entity_key": item.entity_key, "item_kind": item.kind, "credibility": item.credibility_score},
            )
        )
    return docs


def best_match(query: str, docs: list[Doc], query_vec: list[float] | None, tau: float) -> LayerMatch:
    best: Doc | None = None
    score = 0.0
    for doc in docs:
        value = sim(query, doc.content, query_vec, doc.vector)
        if value > score:
            score = value
            best = doc
    return LayerMatch(score=round(score, 4), doc=best, size=len(docs), covered=score >= tau)


def query_vector(question: str) -> list[float] | None:
    if skip_embed():
        return None
    return embed_query(question)


def dual_match(
    db: Session,
    merchant_id: str,
    question: str,
    tracer: Tracer | None = None,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
) -> dict[str, Any]:
    qv = query_vector(question)
    site_docs = load_site_docs(db, merchant_id)
    kb_docs = load_kb_docs(db, merchant_id)
    site = best_match(question, site_docs, qv, tau_site)
    kb = best_match(question, kb_docs, qv, tau_kb)
    fused_docs = site_docs + kb_docs
    fused = best_match(question, fused_docs, qv, min(tau_site, tau_kb))
    ids: list[str] = []
    if tracer and site.doc:
        eid = tracer.add_evidence(
            kind=site.doc.kind,
            table=site.doc.table,
            row_id=site.doc.row_id,
            field="content",
            excerpt=site.doc.content,
            layer="site",
            score=site.score,
        )
        if eid:
            ids.append(eid)
    if tracer and kb.doc:
        eid = tracer.add_evidence(
            kind=kb.doc.kind,
            table=kb.doc.table,
            row_id=kb.doc.row_id,
            field="content",
            excerpt=kb.doc.content,
            layer="kb",
            score=kb.score,
        )
        if eid:
            ids.append(eid)
    return {
        "match_site_score": site.score,
        "match_kb_score": kb.score,
        "match_fused_score": fused.score,
        "site_covered": site.covered,
        "kb_covered": kb.covered,
        "site_n": site.size,
        "kb_n": kb.size,
        "site_doc": None
        if site.doc is None
        else {"id": site.doc.row_id, "table": site.doc.table, "kind": site.doc.kind, "url": site.doc.source_url},
        "kb_doc": None
        if kb.doc is None
        else {"id": kb.doc.row_id, "table": kb.doc.table, "kind": kb.doc.kind, "url": kb.doc.source_url},
        "evidence_ids": ids,
        "embed_skipped": skip_embed(),
        "tau_site": tau_site,
        "tau_kb": tau_kb,
    }

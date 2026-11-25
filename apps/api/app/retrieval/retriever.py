"""从 PostgreSQL 取出候选知识。已拒绝的条目不进入候选。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
from app.retrieval.query_processor import ProcessedQuery


@dataclass
class Candidate:
    item: KnowledgeItem
    merchant_id: str
    merchant_name: str
    fuzzy: float
    merchant_site: str = ""


def retrieve(
    db: Session,
    processed: ProcessedQuery,
    merchant_id: str = "",
    kind: str = "",
    confirmed_only: bool = False,
    merchant_ids: list[str] | None = None,
) -> list[Candidate]:
    content_fuzzy = func.greatest(
        func.word_similarity(processed.normalized, KnowledgeItem.content),
        func.similarity(processed.normalized, KnowledgeItem.content),
    )
    evidence_fuzzy = func.greatest(
        func.word_similarity(processed.normalized, KnowledgeItem.evidence),
        func.similarity(processed.normalized, KnowledgeItem.evidence),
    )
    fuzzy = func.greatest(content_fuzzy, evidence_fuzzy)
    statement = (
        select(KnowledgeItem, Merchant.id, Merchant.name, Merchant.site, fuzzy.label("fuzzy"))
        .join(KnowledgeLibrary, KnowledgeItem.library_id == KnowledgeLibrary.id)
        .join(Merchant, KnowledgeLibrary.merchant_id == Merchant.id)
        .where(KnowledgeItem.review_status != "rejected")
    )
    if confirmed_only:
        statement = statement.where(KnowledgeItem.review_status == "confirmed")
    if merchant_ids is not None:
        statement = statement.where(Merchant.id.in_(merchant_ids))
    elif merchant_id:
        statement = statement.where(Merchant.id == merchant_id)
    elif processed.merchant_hint:
        statement = statement.where(Merchant.name == processed.merchant_hint)
    if kind:
        statement = statement.where(KnowledgeItem.kind == kind)
    lexical = []
    for term in processed.content_terms[:12]:
        pattern = _like(term)
        lexical.append(KnowledgeItem.content.ilike(pattern, escape="\\"))
        lexical.append(KnowledgeItem.evidence.ilike(pattern, escape="\\"))
    if lexical:
        statement = statement.where(or_(*lexical, fuzzy > 0.2))
    else:
        statement = statement.where(fuzzy > 0.2)
    statement = statement.order_by(fuzzy.desc()).limit(80)
    found: list[Candidate] = []
    for item, found_merchant_id, merchant_name, merchant_site, score in db.execute(statement).all():
        found.append(Candidate(item, found_merchant_id, merchant_name, float(score or 0), merchant_site or ""))
    return found


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"

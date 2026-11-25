"""编排一次检索：处理问题、取候选、排序、整理证据，并记下查询。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage, RetrievalQuery
from app.retrieval.evidence_builder import EvidenceHit, build
from app.retrieval.query_processor import ProcessedQuery, process_query
from app.retrieval.ranker import rank
from app.retrieval.retriever import retrieve


@dataclass
class RetrievalOutcome:
    processed: ProcessedQuery
    hits: list[EvidenceHit]
    message: str
    diagnostics: dict | None = None


def search(
    db: Session,
    question: str,
    merchant_id: str = "",
    kind: str = "",
    confirmed_only: bool = False,
    limit: int = 20,
    record: bool = True,
) -> RetrievalOutcome:
    names = list(db.scalars(select(Merchant.name)).all())
    processed = process_query(question, names)
    candidates = retrieve(db, processed, merchant_id, kind, confirmed_only)
    scoped = bool(merchant_id or processed.merchant_hint)
    hits = build(rank(processed, candidates, scoped), limit)
    message = _keyword_empty(db, merchant_id) if not hits else "这些结果来自知识库中的已有条目，不是生成的回答。"
    if record:
        db.add(
            RetrievalQuery(
                question=question.strip()[:500],
                merchant_id=merchant_id or None,
                kind=kind,
                confirmed_only=confirmed_only,
                result_count=len(hits),
                mode="keyword",
            )
        )
        db.commit()
    return RetrievalOutcome(processed, hits, message)


def _keyword_empty(db: Session, merchant_id: str) -> str:
    item_q = select(KnowledgeItem.id).join(KnowledgeLibrary, KnowledgeItem.library_id == KnowledgeLibrary.id).limit(1)
    passage_q = select(PagePassage.id).limit(1)
    if merchant_id:
        item_q = item_q.where(KnowledgeLibrary.merchant_id == merchant_id)
        passage_q = passage_q.where(PagePassage.merchant_id == merchant_id)
    if db.scalar(item_q) is None and db.scalar(passage_q) is None:
        return "当前知识库还没有收录可用知识。"
    return "没有与这个问题匹配的知识。"

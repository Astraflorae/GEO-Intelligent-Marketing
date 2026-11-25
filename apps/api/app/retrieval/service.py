"""编排一次检索：处理问题、取候选、排序、整理证据，并记下查询。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Merchant, RetrievalQuery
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
    message = "没有找到相关知识。没有生成答案。" if not hits else "这些结果来自知识库中的已有条目，不是生成的回答。"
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

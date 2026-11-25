"""知识检索接口。同步返回数据库中的真实条目。"""

import time
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.knowledge.limits import KIND_KEYS
from app.models import Merchant, RetrievalQuery
from app.retrieval.evidence_builder import EvidenceHit
from app.retrieval.hybrid import retrieve_hybrid, retrieve_vectors
from app.retrieval.service import search

router = APIRouter(prefix="/retrieval", tags=["retrieval"])


class SearchIn(BaseModel):
    question: str = Field(max_length=500)
    merchant_id: UUID | None = None
    kind: str = ""
    confirmed_only: bool = False
    limit: int = 20
    mode: str = "keyword"


class HitOut(BaseModel):
    rank: int
    item_id: str
    merchant_id: str
    merchant_name: str
    kind: str
    kind_label: str
    content: str
    review_status: str
    trust_status: str
    source_url: str
    evidence: str
    extracted_at: datetime
    updated_at: datetime
    score: float
    matched_terms: list[str]
    source_kind: str = "item"
    match_method: str = "keyword"


class SearchOut(BaseModel):
    question: str
    merchant_hint: str
    kind_hints: list[str]
    keywords: list[str]
    result_count: int
    message: str
    mode: str
    elapsed_ms: int
    hits: list[HitOut]


class HistoryOut(BaseModel):
    id: str
    question: str
    merchant_id: str | None
    kind: str
    confirmed_only: bool
    result_count: int
    created_at: datetime


def _hit(item: EvidenceHit) -> HitOut:
    return HitOut(
        rank=item.rank,
        item_id=item.item_id,
        merchant_id=item.merchant_id,
        merchant_name=item.merchant_name,
        kind=item.kind,
        kind_label=item.kind_label,
        content=item.content,
        review_status=item.review_status,
        trust_status=item.trust_status,
        source_url=item.source_url,
        evidence=item.evidence,
        extracted_at=item.extracted_at,
        updated_at=item.updated_at,
        score=item.score,
        matched_terms=item.matched_terms,
        source_kind=item.source_kind,
        match_method=item.match_method,
    )


@router.post("/search", response_model=SearchOut)
def run_search(payload: SearchIn, db: Session = Depends(get_db)) -> SearchOut:
    question = " ".join(payload.question.split())
    if not question:
        raise HTTPException(status_code=422, detail="请输入要检索的问题。")
    if payload.kind and payload.kind not in KIND_KEYS:
        raise HTTPException(status_code=422, detail="知识类型不在当前范围内。")
    if payload.limit < 1 or payload.limit > 50:
        raise HTTPException(status_code=422, detail="一次最多返回 50 条知识。")
    merchant_id = ""
    if payload.merchant_id is not None:
        merchant_id = str(payload.merchant_id)
        if db.get(Merchant, merchant_id) is None:
            raise HTTPException(status_code=404, detail="没有找到这个商家。")
    mode = payload.mode if payload.mode in {"keyword", "vector", "hybrid"} else "hybrid"
    started = time.perf_counter()
    if mode == "keyword":
        outcome = search(db, question, merchant_id, payload.kind, payload.confirmed_only, payload.limit)
    elif mode == "vector":
        outcome = retrieve_vectors(db, question, merchant_id, payload.limit)
        db.add(RetrievalQuery(question=question[:500], merchant_id=merchant_id or None, kind=payload.kind, confirmed_only=payload.confirmed_only, result_count=len(outcome.hits)))
        db.commit()
    else:
        outcome = retrieve_hybrid(db, question, merchant_id, payload.kind, payload.confirmed_only, payload.limit)
        db.add(RetrievalQuery(question=question[:500], merchant_id=merchant_id or None, kind=payload.kind, confirmed_only=payload.confirmed_only, result_count=len(outcome.hits)))
        db.commit()
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return SearchOut(
        question=question,
        merchant_hint=outcome.processed.merchant_hint,
        kind_hints=outcome.processed.kind_hints,
        keywords=outcome.processed.keywords,
        result_count=len(outcome.hits),
        message=outcome.message,
        mode=mode,
        elapsed_ms=elapsed_ms,
        hits=[_hit(item) for item in outcome.hits],
    )


@router.get("/history", response_model=list[HistoryOut])
def history(limit: int = 20, db: Session = Depends(get_db)) -> list[HistoryOut]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多查看 50 条检索记录。")
    rows = db.scalars(select(RetrievalQuery).order_by(RetrievalQuery.created_at.desc()).limit(limit)).all()
    return [
        HistoryOut(
            id=row.id,
            question=row.question,
            merchant_id=row.merchant_id,
            kind=row.kind,
            confirmed_only=row.confirmed_only,
            result_count=row.result_count,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.delete("/history/{query_id}", status_code=204)
def delete_history(query_id: UUID, db: Session = Depends(get_db)) -> Response:
    row = db.get(RetrievalQuery, str(query_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有找到这条检索记录。")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.post("/history/clear")
def clear_history(db: Session = Depends(get_db)) -> dict[str, int]:
    rows = list(db.scalars(select(RetrievalQuery)).all())
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted": len(rows)}

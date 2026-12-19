"""知识检索接口。同步返回数据库中的真实条目。"""

import time
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.knowledge.limits import KIND_KEYS, RETRIEVAL_SNIPPET_CHARS
from app.knowledge.credibility import make_snippet
from app.models import KnowledgeItem, Merchant, PagePassage, RetrievalQuery
from app.retrieval.evidence_builder import EvidenceHit
from app.retrieval.hybrid import retrieve_adaptive, retrieve_hybrid, retrieve_vectors
from app.retrieval.service import search

router = APIRouter(prefix="/retrieval", tags=["retrieval"])

CONFIRM_CLEAR = "确认清空"


class SearchIn(BaseModel):
    question: str = Field(max_length=500)
    merchant_id: UUID | None = None
    kind: str = ""
    confirmed_only: bool = False
    limit: int = 20
    mode: str = "hybrid"
    debug: bool = False
    min_credibility: int | None = None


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
    snippet: str = ""
    source_class: str = ""
    credibility_score: int = 0
    freshness_status: str = ""
    section_title: str = ""
    section_path: str = ""
    entity_key: str = ""
    has_conflict: bool = False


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
    route: dict | None = None
    diagnostics: dict | None = None


class HistoryOut(BaseModel):
    id: str
    question: str
    merchant_id: str | None
    kind: str
    confirmed_only: bool
    result_count: int
    created_at: datetime
    mode: str = "keyword"


class BatchHistoryIn(BaseModel):
    query_ids: list[UUID] = Field(min_length=1, max_length=200)


class ClearHistoryIn(BaseModel):
    merchant_id: UUID | None = None
    confirm: str = ""


class HitDetailOut(BaseModel):
    item_id: str
    source_kind: str
    content: str
    evidence: str
    source_url: str
    snippet: str
    credibility_score: int
    freshness_status: str
    source_class: str
    extracted_at: datetime | None = None
    updated_at: datetime | None = None


def _hit(item: EvidenceHit, debug: bool) -> HitOut:
    snippet = item.snippet or make_snippet(item.content, RETRIEVAL_SNIPPET_CHARS)
    return HitOut(
        rank=item.rank,
        item_id=item.item_id,
        merchant_id=item.merchant_id,
        merchant_name=item.merchant_name,
        kind=item.kind,
        kind_label=item.kind_label,
        content=item.content if debug else snippet,
        review_status=item.review_status,
        trust_status=item.trust_status,
        source_url=item.source_url,
        evidence=item.evidence if debug else make_snippet(item.evidence, 240),
        extracted_at=item.extracted_at,
        updated_at=item.updated_at,
        score=item.score,
        matched_terms=item.matched_terms,
        source_kind=item.source_kind,
        match_method=item.match_method,
        snippet=snippet,
        source_class=item.source_class,
        credibility_score=item.credibility_score,
        freshness_status=item.freshness_status,
        section_title=item.section_title,
        section_path=item.section_path,
        entity_key=item.entity_key,
        has_conflict=bool(item.conflict_group_id or item.trust_status == "conflict"),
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
    mode = payload.mode
    if mode not in {"keyword", "vector", "hybrid", "adaptive"}:
        raise HTTPException(status_code=422, detail="请选择自适应、混合、关键词或向量检索。")
    if mode == "vector" and (payload.confirmed_only or payload.kind):
        raise HTTPException(status_code=422, detail="向量通道只查网页正文。请切换检索方式或取消审核和类型筛选。")
    started = time.perf_counter()
    if mode == "keyword":
        outcome = search(db, question, merchant_id, payload.kind, payload.confirmed_only, payload.limit, record=False)
    elif mode == "vector":
        outcome = retrieve_vectors(db, question, merchant_id, payload.limit)
    else:
        method = retrieve_adaptive if mode == "adaptive" else retrieve_hybrid
        outcome = method(db, question, merchant_id, payload.kind, payload.confirmed_only, payload.limit)
    diagnostics = outcome.diagnostics or {}
    hits = outcome.hits
    message = outcome.message
    if payload.min_credibility is not None:
        hits = [hit for hit in hits if hit.credibility_score >= payload.min_credibility]
        for index, hit in enumerate(hits, 1):
            hit.rank = index
        if not hits and outcome.hits:
            message = "本次候选中没有达到最低可信度的证据。"
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    db.add(RetrievalQuery(question=question, merchant_id=merchant_id or None, kind=payload.kind,
                          confirmed_only=payload.confirmed_only, result_count=len(hits), mode=mode,
                          channel_stats={**diagnostics, "elapsed_ms": elapsed_ms, "min_credibility": payload.min_credibility}))
    db.commit()
    return SearchOut(
        question=question,
        merchant_hint=outcome.processed.merchant_hint,
        kind_hints=outcome.processed.kind_hints,
        keywords=outcome.processed.keywords,
        result_count=len(hits),
        message=message,
        mode=mode,
        elapsed_ms=elapsed_ms,
        hits=[_hit(item, payload.debug) for item in hits],
        route=diagnostics.get("route"),
        diagnostics=diagnostics if payload.debug else None,
    )


@router.get("/hits/{item_id}", response_model=HitDetailOut)
def hit_detail(item_id: UUID, source_kind: str = "item", db: Session = Depends(get_db)) -> HitDetailOut:
    key = str(item_id)
    if source_kind == "passage":
        row = db.get(PagePassage, key)
        if row is None:
            raise HTTPException(status_code=404, detail="没有找到这条正文。")
        return HitDetailOut(
            item_id=row.id,
            source_kind="passage",
            content=row.content,
            evidence=row.evidence,
            source_url=row.source_url,
            snippet=row.snippet or make_snippet(row.content),
            credibility_score=int(row.credibility_score or 0),
            freshness_status=row.freshness_status,
            source_class=row.source_class,
            extracted_at=row.crawled_at,
            updated_at=row.crawled_at,
        )
    row = db.get(KnowledgeItem, key)
    if row is None:
        raise HTTPException(status_code=404, detail="没有找到这条知识。")
    return HitDetailOut(
        item_id=row.id,
        source_kind="item",
        content=row.content,
        evidence=row.evidence,
        source_url=row.source_url,
        snippet=make_snippet(row.content),
        credibility_score=int(row.credibility_score or 0),
        freshness_status=row.freshness_status,
        source_class=row.source_class,
        extracted_at=row.extracted_at,
        updated_at=row.updated_at,
    )


@router.get("/history", response_model=list[HistoryOut])
def history(limit: int = 20, merchant_id: UUID | None = None, db: Session = Depends(get_db)) -> list[HistoryOut]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多查看 50 条检索记录。")
    statement = select(RetrievalQuery).order_by(RetrievalQuery.created_at.desc())
    if merchant_id is not None:
        statement = statement.where(RetrievalQuery.merchant_id == str(merchant_id))
    rows = db.scalars(statement.limit(limit)).all()
    return [
        HistoryOut(
            id=row.id,
            question=row.question,
            merchant_id=row.merchant_id,
            kind=row.kind,
            confirmed_only=row.confirmed_only,
            result_count=row.result_count,
            created_at=row.created_at,
            mode=row.mode,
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


@router.post("/history/batch-delete")
def batch_delete_history(payload: BatchHistoryIn, db: Session = Depends(get_db)) -> dict[str, int]:
    ids = [str(item) for item in payload.query_ids]
    rows = list(db.scalars(select(RetrievalQuery).where(RetrievalQuery.id.in_(ids))).all())
    if not rows:
        raise HTTPException(status_code=404, detail="没有找到要删除的检索记录。")
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted": len(rows)}


@router.post("/history/clear")
def clear_history(payload: ClearHistoryIn | None = None, db: Session = Depends(get_db)) -> dict[str, int]:
    body = payload or ClearHistoryIn()
    if body.confirm != CONFIRM_CLEAR:
        raise HTTPException(status_code=422, detail="请输入「确认清空」以确认。")
    statement = select(RetrievalQuery)
    if body.merchant_id is not None:
        statement = statement.where(RetrievalQuery.merchant_id == str(body.merchant_id))
    rows = list(db.scalars(statement).all())
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted": len(rows)}

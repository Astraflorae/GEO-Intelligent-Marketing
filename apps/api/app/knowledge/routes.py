"""知识库接口。采集在后台进行，页面读取数据库里的真实进度。"""

import threading
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, undefer

from app.db import get_db
from app.diagnosis.fetch import LookupFailed, UnsafeTarget, ensure_public
from app.knowledge.credibility import item_display_label, score_library
from app.knowledge.graph_org import aggregate_entities, page_display_label
from app.knowledge.limits import KIND_KEYS, KINDS, REVIEW_STATES, SOURCE_CLASSES, FRESHNESS_STATES
from app.knowledge.concurrency import DEFAULT_CONCURRENCY, clamp_crawl_concurrency
from app.knowledge.service import execute_job, load_job, refresh_conflicts, request_cancel
from app.models import CrawledPage, CrawlJob, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage
from app.monitor.admission import admission_label, admission_tier

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class JobIn(BaseModel):
    merchant_id: UUID
    concurrency_mode: str = "adaptive"
    concurrency_target: int = DEFAULT_CONCURRENCY


class ItemIn(BaseModel):
    merchant_id: UUID
    kind: str
    content: str = Field(max_length=4000)
    source_url: str = ""
    evidence: str = ""

    def cleaned(self) -> tuple[str, str, str, str]:
        kind = self.kind.strip()
        content = " ".join(self.content.split())
        source = self.source_url.strip()
        evidence = " ".join(self.evidence.split())
        if kind not in KIND_KEYS:
            raise HTTPException(status_code=422, detail="知识类型不在当前范围内。")
        if not content:
            raise HTTPException(status_code=422, detail="请填写知识内容。")
        if source:
            _public_url(source)
        return kind, content, source[:500], (evidence or "手工录入，没有网页摘录。")[:4000]


class ItemUpdate(BaseModel):
    content: str | None = Field(default=None, max_length=4000)
    review_status: str | None = None


class PageOut(BaseModel):
    id: str
    url: str
    final_url: str
    redirect_chain: str
    title: str
    summary: str
    status: str
    error_message: str
    extract_mode: str
    depth: int
    created_at: datetime


class JobOut(BaseModel):
    id: str
    library_id: str
    merchant_id: str
    requested_url: str
    status: str
    current_step: str
    pages_found: int
    pages_done: int
    pages_wait: int = 0
    pages_running: int = 0
    pages_ok: int = 0
    pages_fail: int = 0
    pages_skipped: int = 0
    current_url: str = ""
    current_stage: str = ""
    concurrency_mode: str = "adaptive"
    concurrency_limit: int = DEFAULT_CONCURRENCY
    elapsed_ms: int = 0
    eta_ms: int = 0
    items_written: int = 0
    timings: dict = Field(default_factory=dict)
    error_message: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    pages: list[PageOut]


class ItemOut(BaseModel):
    id: str
    library_id: str
    job_id: str | None
    page_id: str | None
    kind: str
    kind_label: str
    content: str
    source_url: str
    evidence: str
    review_status: str
    trust_status: str
    version: int
    extracted_at: datetime
    updated_at: datetime
    source_class: str
    credibility_score: int
    credibility_reasons: list
    freshness_status: str
    freshness_days: int
    conflict_group_id: str | None
    display_label: str
    section_title: str = ""
    section_path: str = ""
    entity_key: str = ""
    admission_tier: int = 3
    admission_label: str = "weak_or_conflict"


class ConflictOut(BaseModel):
    id: str
    library_id: str
    kind: str
    kind_label: str
    item_ids: list
    normalized_values: list
    created_at: datetime
    resolved_at: datetime | None


class KindCount(BaseModel):
    key: str
    title: str
    count: int
    absent: bool


class LibraryOut(BaseModel):
    merchant_id: str
    merchant_name: str
    site: str
    library_id: str | None
    updated_at: datetime | None
    counts: dict[str, int]
    kinds: list[KindCount]
    latest_job: JobOut | None
    passage_count: int = 0
    job_count: int = 0


def _labels() -> dict[str, str]:
    return {key: title for key, title in KINDS}


def _public_url(url: str) -> None:
    try:
        ensure_public(url)
    except UnsafeTarget as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except LookupFailed:
        return


def _merchant(db: Session, merchant_id: UUID) -> Merchant:
    merchant = db.get(Merchant, str(merchant_id))
    if merchant is None:
        raise HTTPException(status_code=404, detail="没有找到这个商家。")
    return merchant


def _library_for(db: Session, merchant: Merchant) -> KnowledgeLibrary:
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is None:
        library = KnowledgeLibrary(merchant_id=merchant.id)
        db.add(library)
        db.flush()
    return library


def _page_out(page: CrawledPage) -> PageOut:
    return PageOut(
        id=page.id,
        url=page.url,
        final_url=page.final_url,
        redirect_chain=page.redirect_chain,
        title=page.title,
        summary=page.summary,
        status=page.status,
        error_message=page.error_message,
        extract_mode=page.extract_mode,
        depth=page.depth,
        created_at=page.created_at,
    )


def _job_out(job: CrawlJob) -> JobOut:
    return JobOut(
        id=job.id,
        library_id=job.library_id,
        merchant_id=job.merchant_id,
        requested_url=job.requested_url,
        status=job.status,
        current_step=job.current_step,
        pages_found=job.pages_found,
        pages_done=job.pages_done,
        pages_wait=int(getattr(job, "pages_wait", 0) or 0),
        pages_running=int(getattr(job, "pages_running", 0) or 0),
        pages_ok=int(getattr(job, "pages_ok", 0) or 0),
        pages_fail=int(getattr(job, "pages_fail", 0) or 0),
        pages_skipped=int(getattr(job, "pages_skipped", 0) or 0),
        current_url=getattr(job, "current_url", "") or "",
        current_stage=getattr(job, "current_stage", "") or "",
        concurrency_mode=getattr(job, "concurrency_mode", None) or "adaptive",
        concurrency_limit=int(getattr(job, "concurrency_limit", None) or DEFAULT_CONCURRENCY),
        elapsed_ms=int(getattr(job, "elapsed_ms", 0) or 0),
        eta_ms=int(getattr(job, "eta_ms", 0) or 0),
        items_written=int(getattr(job, "items_written", 0) or 0),
        timings=dict(getattr(job, "timings", None) or {}),
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        pages=[_page_out(page) for page in job.pages],
    )


def _item_out(item: KnowledgeItem) -> ItemOut:
    return ItemOut(
        id=item.id,
        library_id=item.library_id,
        job_id=item.job_id,
        page_id=item.page_id,
        kind=item.kind,
        kind_label=_labels().get(item.kind, item.kind),
        content=item.content,
        source_url=item.source_url,
        evidence=item.evidence,
        review_status=item.review_status,
        trust_status=item.trust_status,
        version=item.version,
        extracted_at=item.extracted_at,
        updated_at=item.updated_at,
        source_class=item.source_class,
        credibility_score=int(item.credibility_score or 0),
        credibility_reasons=list(item.credibility_reasons or []),
        freshness_status=item.freshness_status,
        freshness_days=int(item.freshness_days or 0),
        conflict_group_id=item.conflict_group_id,
        display_label=item_display_label(item),
        section_title=getattr(item, "section_title", "") or "",
        section_path=getattr(item, "section_path", "") or "",
        entity_key=getattr(item, "entity_key", "") or "",
        admission_tier=admission_tier(item),
        admission_label=admission_label(admission_tier(item)),
    )


def _refresh_and_score(db: Session, library_id: str) -> None:
    refresh_conflicts(db, library_id)
    score_library(db, library_id)


@router.post("/jobs", response_model=JobOut, status_code=201)
def start_job(payload: JobIn, db: Session = Depends(get_db)) -> JobOut:
    merchant = _merchant(db, payload.merchant_id)
    _public_url(merchant.site)
    running = db.scalar(select(CrawlJob.id).where(CrawlJob.merchant_id == merchant.id, CrawlJob.status == "running"))
    if running is not None:
        raise HTTPException(status_code=409, detail="这个商家已有进行中的采集。")
    library = _library_for(db, merchant)
    mode = "serial" if payload.concurrency_mode == "serial" else "fixed" if payload.concurrency_mode == "fixed" else "adaptive"
    target = 1 if mode == "serial" else clamp_crawl_concurrency(payload.concurrency_target)
    job = CrawlJob(
        library_id=library.id,
        merchant_id=merchant.id,
        requested_url=merchant.site[:500],
        status="running",
        current_step="等待开始",
        concurrency_mode=mode,
        concurrency_limit=target,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    threading.Thread(target=execute_job, args=(job.id,), daemon=True).start()
    return _job_out(load_job(db, job.id) or job)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: UUID, db: Session = Depends(get_db)) -> JobOut:
    job = db.get(CrawlJob, str(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="没有找到这次采集。")
    if job.status != "running":
        return _job_out(load_job(db, job.id) or job)
    request_cancel(job.id)
    job.current_step = "正在停止"
    job.current_stage = "cancel"
    db.commit()
    return _job_out(load_job(db, job.id) or job)


@router.post("/jobs/{job_id}/retry-failed", response_model=JobOut, status_code=201)
def retry_failed_job(job_id: UUID, db: Session = Depends(get_db)) -> JobOut:
    job = load_job(db, str(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="没有找到这次采集。")
    if job.status == "running":
        raise HTTPException(status_code=409, detail="采集还在进行。")
    failed = [page.url for page in job.pages if page.status != "ok"]
    if not failed:
        raise HTTPException(status_code=422, detail="这次采集没有失败页面可重试。")
    running = db.scalar(select(CrawlJob.id).where(CrawlJob.merchant_id == job.merchant_id, CrawlJob.status == "running"))
    if running is not None:
        raise HTTPException(status_code=409, detail="这个商家已有进行中的采集。")
    retry = CrawlJob(
        library_id=job.library_id,
        merchant_id=job.merchant_id,
        requested_url=job.requested_url,
        status="running",
        current_step="重试失败页面",
        concurrency_mode=getattr(job, "concurrency_mode", None) or "adaptive",
        concurrency_limit=int(getattr(job, "concurrency_limit", None) or DEFAULT_CONCURRENCY),
    )
    db.add(retry)
    db.commit()
    db.refresh(retry)
    threading.Thread(target=execute_job, kwargs={"job_id": retry.id, "only_urls": failed}, daemon=True).start()
    return _job_out(load_job(db, retry.id) or retry)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(merchant_id: UUID, limit: int = 20, db: Session = Depends(get_db)) -> list[JobOut]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多查看 50 次采集。")
    statement = (
        select(CrawlJob)
        .options(selectinload(CrawlJob.pages))
        .where(CrawlJob.merchant_id == str(merchant_id))
        .order_by(CrawlJob.created_at.desc())
        .limit(limit)
    )
    return [_job_out(job) for job in db.scalars(statement).all()]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: UUID, db: Session = Depends(get_db)) -> JobOut:
    job = load_job(db, str(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="没有找到这次采集。")
    return _job_out(job)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: UUID, db: Session = Depends(get_db)) -> Response:
    job = db.get(CrawlJob, str(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="没有找到这次采集。")
    if job.status == "running":
        raise HTTPException(status_code=409, detail="采集还在进行，不能删除。")
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.job_id == job.id)).all()
    for item in items:
        item.job_id = None
        item.page_id = None
    db.flush()
    db.delete(job)
    db.commit()
    return Response(status_code=204)


@router.get("/library", response_model=LibraryOut)
def library_view(merchant_id: UUID, db: Session = Depends(get_db)) -> LibraryOut:
    merchant = _merchant(db, merchant_id)
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    counts = {key: 0 for key in ("pending", "confirmed", "rejected", "needs_review", "attention", "stale", "conflict", "low_credibility")}
    kind_counts = {key: 0 for key, _title in KINDS}
    latest: CrawlJob | None = None
    if library is not None:
        rows = db.execute(
            select(KnowledgeItem.review_status, func.count())
            .where(KnowledgeItem.library_id == library.id)
            .group_by(KnowledgeItem.review_status)
        ).all()
        for status, count in rows:
            counts[status] = int(count)
        stored = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id)).all())
        counts["stale"] = sum(item.freshness_status == "stale" for item in stored)
        counts["conflict"] = sum(item.trust_status == "conflict" or bool(item.conflict_group_id) for item in stored)
        counts["low_credibility"] = sum(int(item.credibility_score or 0) < 40 for item in stored if item.review_status != "rejected")
        counts["attention"] = sum(
            item.review_status != "rejected"
            and (
                item.trust_status == "conflict"
                or bool(item.conflict_group_id)
                or int(item.credibility_score or 0) < 40
                or item.freshness_status == "stale"
            )
            for item in stored
        )
        kinds = db.execute(
            select(KnowledgeItem.kind, func.count())
            .where(KnowledgeItem.library_id == library.id, KnowledgeItem.review_status != "rejected")
            .group_by(KnowledgeItem.kind)
        ).all()
        for kind, count in kinds:
            kind_counts[kind] = int(count)
        latest = db.scalars(
            select(CrawlJob).options(selectinload(CrawlJob.pages)).where(CrawlJob.library_id == library.id).order_by(CrawlJob.created_at.desc()).limit(1)
        ).first()
        passage_count = int(db.scalar(select(func.count()).select_from(PagePassage).where(PagePassage.library_id == library.id)) or 0)
        job_count = int(db.scalar(select(func.count()).select_from(CrawlJob).where(CrawlJob.library_id == library.id)) or 0)
    else:
        passage_count = 0
        job_count = 0
    return LibraryOut(
        merchant_id=merchant.id,
        merchant_name=merchant.name,
        site=merchant.site,
        library_id=library.id if library is not None else None,
        updated_at=library.updated_at if library is not None else None,
        counts=counts,
        kinds=[KindCount(key=key, title=title, count=kind_counts[key], absent=kind_counts[key] == 0) for key, title in KINDS],
        latest_job=_job_out(latest) if latest is not None else None,
        passage_count=passage_count,
        job_count=job_count,
    )


class GraphPageOut(BaseModel):
    id: str
    url: str
    final_url: str
    title: str
    display_title: str = ""
    summary: str
    status: str
    error_message: str
    extract_mode: str
    item_count: int
    kinds: dict[str, int]


class GraphCategoryOut(BaseModel):
    key: str
    title: str
    count: int
    kind: str = ""


class GraphEvidenceOut(BaseModel):
    item_id: str
    snippet: str
    source_url: str
    credibility: int
    section_title: str = ""
    content: str = ""


class GraphEntityOut(BaseModel):
    id: str
    category_key: str
    kind: str
    kind_label: str
    label: str
    entity_key: str
    count: int
    credibility: int
    evidence: list[GraphEvidenceOut]


class GraphOut(BaseModel):
    merchant_id: str
    merchant_name: str
    site: str
    library_id: str | None
    job_id: str | None
    job_status: str = ""
    job_step: str = ""
    requested_url: str = ""
    current_url: str = ""
    current_stage: str = ""
    pages_found: int = 0
    pages_done: int = 0
    pages_running: int = 0
    pages_ok: int = 0
    pages_fail: int = 0
    items_written: int = 0
    item_total: int = 0
    manual_count: int = 0
    orphan_count: int = 0
    pages: list[GraphPageOut]
    conflicts: list[ConflictOut]
    processing: bool = False
    semantic_edges: int = 0
    crawl_edges: int = 0
    category_edges: int = 0
    categories: list[GraphCategoryOut] = []
    entities: list[GraphEntityOut] = []


@router.get("/graph", response_model=GraphOut)
def knowledge_graph(merchant_id: UUID, job_id: UUID | None = None, db: Session = Depends(get_db)) -> GraphOut:
    merchant = _merchant(db, merchant_id)
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    empty = GraphOut(
        merchant_id=merchant.id,
        merchant_name=merchant.name,
        site=merchant.site,
        library_id=library.id if library is not None else None,
        job_id=None,
        pages=[],
        conflicts=[],
        categories=[],
        entities=[],
    )
    if library is None:
        return empty
    job: CrawlJob | None
    if job_id is not None:
        job = db.scalar(
            select(CrawlJob).options(selectinload(CrawlJob.pages)).where(CrawlJob.id == str(job_id), CrawlJob.library_id == library.id)
        )
    else:
        job = db.scalars(
            select(CrawlJob).options(selectinload(CrawlJob.pages)).where(CrawlJob.library_id == library.id).order_by(CrawlJob.created_at.desc()).limit(1)
        ).first()
    item_total = int(db.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.library_id == library.id)) or 0)
    manual_count = int(
        db.scalar(
            select(func.count()).select_from(KnowledgeItem).where(
                KnowledgeItem.library_id == library.id, KnowledgeItem.source_class == "manual"
            )
        )
        or 0
    )
    orphan_count = int(
        db.scalar(
            select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.library_id == library.id, KnowledgeItem.page_id.is_(None))
        )
        or 0
    )
    by_page: dict[str, dict[str, int]] = {}
    for page_id, kind, count in db.execute(
        select(KnowledgeItem.page_id, KnowledgeItem.kind, func.count())
        .where(KnowledgeItem.library_id == library.id, KnowledgeItem.page_id.is_not(None))
        .group_by(KnowledgeItem.page_id, KnowledgeItem.kind)
    ).all():
        bucket = by_page.setdefault(str(page_id), {})
        bucket[str(kind)] = int(count)
    pages_out: list[GraphPageOut] = []
    page_urls: set[str] = set()
    used_titles: dict[str, int] = {}
    if job is not None:
        for page in job.pages:
            kinds = by_page.get(page.id, {})
            label = page_display_label(page.final_url or page.url, page.title, merchant.name, used_titles)
            pages_out.append(
                GraphPageOut(
                    id=page.id,
                    url=page.url,
                    final_url=page.final_url,
                    title=page.title,
                    display_title=label,
                    summary=page.summary,
                    status=page.status,
                    error_message=page.error_message,
                    extract_mode=page.extract_mode,
                    item_count=sum(kinds.values()),
                    kinds=kinds,
                )
            )
            page_urls.add(page.url)
            if page.final_url:
                page_urls.add(page.final_url)
    conflicts = list_conflicts(merchant_id, db)
    processing = bool(job and job.status == "running" and (job.current_url or "") and job.current_url not in page_urls)
    crawl_edges = (1 if job is not None else 0) + len(pages_out) + (1 if processing else 0)
    stored_items = list(
        db.scalars(
            select(KnowledgeItem)
            .options(undefer(KnowledgeItem.section_title), undefer(KnowledgeItem.entity_key), undefer(KnowledgeItem.section_path))
            .where(KnowledgeItem.library_id == library.id)
            .limit(2500)
        ).all()
    )
    categories, entities = aggregate_entities(stored_items)
    category_edges = len(categories) + len(entities) + sum(len(item["evidence"]) for item in entities)
    return GraphOut(
        merchant_id=merchant.id,
        merchant_name=merchant.name,
        site=merchant.site,
        library_id=library.id,
        job_id=job.id if job is not None else None,
        job_status=job.status if job is not None else "",
        job_step=job.current_step if job is not None else "",
        requested_url=job.requested_url if job is not None else merchant.site,
        current_url=job.current_url if job is not None else "",
        current_stage=job.current_stage if job is not None else "",
        pages_found=int(job.pages_found) if job is not None else 0,
        pages_done=int(job.pages_done) if job is not None else 0,
        pages_running=int(getattr(job, "pages_running", 0) or 0) if job is not None else 0,
        pages_ok=int(getattr(job, "pages_ok", 0) or 0) if job is not None else 0,
        pages_fail=int(getattr(job, "pages_fail", 0) or 0) if job is not None else 0,
        items_written=int(getattr(job, "items_written", 0) or 0) if job is not None else 0,
        item_total=item_total,
        manual_count=manual_count,
        orphan_count=orphan_count,
        pages=pages_out,
        conflicts=conflicts,
        processing=processing,
        semantic_edges=0,
        crawl_edges=crawl_edges,
        category_edges=category_edges,
        categories=[GraphCategoryOut(**row) for row in categories],
        entities=[GraphEntityOut(**row) for row in entities],
    )


@router.get("/items", response_model=list[ItemOut])
def list_items(
    merchant_id: UUID,
    kind: str = "",
    status: str = "",
    q: str = "",
    min_credibility: int = 0,
    freshness: str = "",
    source_class: str = "",
    attention: bool = False,
    section: str = "",
    page_id: UUID | None = None,
    orphans: bool = False,
    tier: int | None = None,
    item_ids: list[UUID] | None = Query(default=None, min_length=1, max_length=200),
    db: Session = Depends(get_db),
) -> list[ItemOut]:
    merchant = _merchant(db, merchant_id)
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is None:
        return []
    statement = select(KnowledgeItem).where(KnowledgeItem.library_id == library.id).order_by(KnowledgeItem.extracted_at.desc())
    if kind:
        if kind not in KIND_KEYS:
            raise HTTPException(status_code=422, detail="知识类型不在当前范围内。")
        statement = statement.where(KnowledgeItem.kind == kind)
    if status:
        if status not in REVIEW_STATES:
            raise HTTPException(status_code=422, detail="审核状态不正确。")
        statement = statement.where(KnowledgeItem.review_status == status)
    if q.strip():
        statement = statement.where(KnowledgeItem.content.contains(q.strip()))
    if min_credibility:
        statement = statement.where(KnowledgeItem.credibility_score >= min_credibility)
    if freshness:
        if freshness not in FRESHNESS_STATES:
            raise HTTPException(status_code=422, detail="时效状态不正确。")
        statement = statement.where(KnowledgeItem.freshness_status == freshness)
    if source_class:
        if source_class not in SOURCE_CLASSES:
            raise HTTPException(status_code=422, detail="来源类型不正确。")
        statement = statement.where(KnowledgeItem.source_class == source_class)
    if section.strip():
        statement = statement.where(KnowledgeItem.section_title.contains(section.strip()))
    if page_id is not None:
        statement = statement.where(KnowledgeItem.page_id == str(page_id))
    if item_ids is not None:
        # Review a fixed group even when one disposition resolves the conflict.
        statement = statement.where(KnowledgeItem.id.in_([str(key) for key in item_ids]))
    if orphans:
        statement = statement.where(KnowledgeItem.page_id.is_(None))
    if attention:
        statement = statement.where(
            (KnowledgeItem.trust_status == "conflict")
            | (KnowledgeItem.conflict_group_id.is_not(None))
            | (KnowledgeItem.credibility_score < 40)
            | (KnowledgeItem.freshness_status == "stale")
        )
    cap = 400 if page_id is not None or orphans else 200
    rows = [_item_out(item) for item in db.scalars(statement.limit(cap)).all()]
    if tier is not None:
        rows = [row for row in rows if row.admission_tier == tier]
    return rows


@router.get("/conflicts", response_model=list[ConflictOut])
def list_conflicts(merchant_id: UUID, db: Session = Depends(get_db)) -> list[ConflictOut]:
    merchant = _merchant(db, merchant_id)
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is None:
        return []
    rows = db.scalars(
        select(KnowledgeConflict)
        .where(KnowledgeConflict.library_id == library.id, KnowledgeConflict.resolved_at.is_(None))
        .order_by(KnowledgeConflict.created_at.desc())
    ).all()
    labels = _labels()
    return [
        ConflictOut(
            id=row.id,
            library_id=row.library_id,
            kind="warranty" if row.kind.startswith("warranty:") else row.kind,
            kind_label="保修期" if row.kind.startswith("warranty:") else labels.get(row.kind, row.kind),
            item_ids=list(row.item_ids or []),
            normalized_values=list(row.normalized_values or []),
            created_at=row.created_at,
            resolved_at=row.resolved_at,
        )
        for row in rows
    ]


@router.post("/items", response_model=ItemOut, status_code=201)
def create_item(payload: ItemIn, db: Session = Depends(get_db)) -> ItemOut:
    merchant = _merchant(db, payload.merchant_id)
    kind, content, source, evidence = payload.cleaned()
    library = _library_for(db, merchant)
    item = KnowledgeItem(
        library_id=library.id,
        kind=kind,
        content=content,
        source_url=source,
        evidence=evidence,
        review_status="pending",
        trust_status="manual",
    )
    db.add(item)
    library.updated_at = datetime.now(UTC)
    db.flush()
    _refresh_and_score(db, library.id)
    db.commit()
    db.refresh(item)
    return _item_out(item)


@router.put("/items/{item_id}", response_model=ItemOut)
def update_item(item_id: UUID, payload: ItemUpdate, db: Session = Depends(get_db)) -> ItemOut:
    item = db.get(KnowledgeItem, str(item_id))
    if item is None:
        raise HTTPException(status_code=404, detail="没有找到这条知识。")
    changed = False
    if payload.content is not None:
        content = " ".join(payload.content.split())
        if not content:
            raise HTTPException(status_code=422, detail="知识内容不能为空。")
        if content != item.content:
            if payload.review_status == "confirmed":
                raise HTTPException(status_code=422, detail="请先保存修改，核对原始摘录后再确认。")
            if item.review_status == "confirmed":
                item.review_status = "needs_review"
            item.content = content
        changed = True
    if payload.review_status is not None:
        if payload.review_status not in REVIEW_STATES:
            raise HTTPException(status_code=422, detail="审核状态不正确。")
        item.review_status = payload.review_status
        changed = True
    if not changed:
        raise HTTPException(status_code=422, detail="没有要保存的修改。")
    item.version += 1
    item.updated_at = datetime.now(UTC)
    library = db.get(KnowledgeLibrary, item.library_id)
    if library is not None:
        library.updated_at = datetime.now(UTC)
    _refresh_and_score(db, item.library_id)
    db.commit()
    db.refresh(item)
    return _item_out(item)


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: UUID, db: Session = Depends(get_db)) -> Response:
    item = db.get(KnowledgeItem, str(item_id))
    if item is None:
        raise HTTPException(status_code=404, detail="没有找到这条知识。")
    library_id = item.library_id
    db.delete(item)
    db.flush()
    _refresh_and_score(db, library_id)
    library = db.get(KnowledgeLibrary, library_id)
    if library is not None:
        library.updated_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=204)


class BatchDeleteIn(BaseModel):
    item_ids: list[UUID] = Field(min_length=1, max_length=200)
    confirm: str = ""


class BatchReviewIn(BaseModel):
    item_ids: list[UUID] = Field(min_length=1, max_length=80)
    review_status: str
    confirm: str = ""


class ClearIn(BaseModel):
    merchant_id: UUID
    scope: str
    confirm: str = ""


class ClearOut(BaseModel):
    scope: str
    deleted_items: int
    deleted_passages: int
    deleted_jobs: int
    deleted_library: bool
    kept_confirmed_items: int
    note: str


@router.post("/items/batch-review")
def batch_review_items(payload: BatchReviewIn, db: Session = Depends(get_db)) -> dict:
    if payload.review_status not in REVIEW_STATES:
        raise HTTPException(status_code=422, detail="审核状态不正确。")
    if payload.review_status == "confirmed" and payload.confirm != "确认审核所选条目":
        raise HTTPException(status_code=422, detail="批量确认必须输入「确认审核所选条目」，且只作用于明确勾选的条目。不会把全部待审标为已确认。")
    ids = [str(item_id) for item_id in payload.item_ids]
    rows = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.id.in_(ids))).all())
    if not rows:
        raise HTTPException(status_code=404, detail="没有找到要审核的知识。")
    libraries = {item.library_id for item in rows}
    for item in rows:
        item.review_status = payload.review_status
        item.version += 1
        item.updated_at = datetime.now(UTC)
    db.flush()
    for library_id in libraries:
        _refresh_and_score(db, library_id)
    db.commit()
    return {"updated": len(rows), "review_status": payload.review_status, "all_pending_untouched": True}


@router.post("/items/batch-delete")
def batch_delete_items(payload: BatchDeleteIn, db: Session = Depends(get_db)) -> dict[str, int]:
    ids = [str(item_id) for item_id in payload.item_ids]
    rows = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.id.in_(ids))).all())
    if not rows:
        raise HTTPException(status_code=404, detail="没有找到要删除的知识。")
    confirmed = sum(item.review_status == "confirmed" for item in rows)
    if confirmed and payload.confirm != "确认清空":
        raise HTTPException(status_code=422, detail="所选包含已确认条目，请输入「确认清空」以确认。")
    libraries = {item.library_id for item in rows}
    for item in rows:
        db.delete(item)
    db.flush()
    for library_id in libraries:
        _refresh_and_score(db, library_id)
        library = db.get(KnowledgeLibrary, library_id)
        if library is not None:
            library.updated_at = datetime.now(UTC)
    db.commit()
    return {"deleted": len(rows), "confirmed": confirmed}


@router.post("/library/clear", response_model=ClearOut)
def clear_library(payload: ClearIn, db: Session = Depends(get_db)) -> ClearOut:
    if payload.scope not in {"items", "passages", "crawls", "all"}:
        raise HTTPException(status_code=422, detail="请选择要清空的范围：结构化知识、网页正文、采集记录，或整个知识库。")
    expected = "清空知识库" if payload.scope == "all" else "确认清空"
    if payload.confirm != expected:
        raise HTTPException(status_code=422, detail=f"请输入「{expected}」以确认。")
    merchant = _merchant(db, payload.merchant_id)
    library = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant.id))
    if library is None:
        return ClearOut(
            scope=payload.scope,
            deleted_items=0,
            deleted_passages=0,
            deleted_jobs=0,
            deleted_library=False,
            kept_confirmed_items=0,
            note="这个商家还没有知识库，没有删除任何资料。",
        )
    running = db.scalar(select(CrawlJob.id).where(CrawlJob.merchant_id == merchant.id, CrawlJob.status == "running"))
    if payload.scope in {"crawls", "all"} and running is not None:
        raise HTTPException(status_code=409, detail="采集还在进行，不能删除采集记录。")
    items = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library.id)).all())
    passages = list(db.scalars(select(PagePassage).where(PagePassage.library_id == library.id)).all())
    jobs = list(db.scalars(select(CrawlJob).where(CrawlJob.merchant_id == merchant.id)).all())
    confirmed_before = sum(item.review_status == "confirmed" for item in items)
    deleted_items = deleted_passages = deleted_jobs = 0
    deleted_library = False
    if payload.scope == "all":
        deleted_items = len(items)
        deleted_passages = len(passages)
        deleted_jobs = len(jobs)
        for passage in passages:
            db.delete(passage)
        for item in items:
            item.job_id = None
            item.page_id = None
        db.flush()
        for item in items:
            db.delete(item)
        db.flush()
        for job in jobs:
            db.delete(job)
        db.flush()
        db.delete(library)
        deleted_library = True
    else:
        if payload.scope == "items":
            deleted_items = len(items)
            for item in items:
                db.delete(item)
            db.flush()
            _refresh_and_score(db, library.id)
        if payload.scope == "passages":
            deleted_passages = len(passages)
            for passage in passages:
                db.delete(passage)
        if payload.scope == "crawls":
            deleted_jobs = len(jobs)
            for item in items:
                item.job_id = None
                item.page_id = None
            db.flush()
            for job in jobs:
                db.delete(job)
        library.updated_at = datetime.now(UTC)
    db.commit()
    kept = 0 if payload.scope in {"items", "all"} else confirmed_before
    notes = {
        "items": "已删除这个商家的结构化知识，其中包含已确认条目。网页正文和采集记录仍保留。",
        "passages": "已删除这个商家的网页正文。结构化知识（含已确认）和采集记录仍保留。",
        "crawls": "已删除采集记录和页面摘要。结构化知识（含已确认）仍保留。网页正文仍保留，只是不再指向这些采集。",
        "all": "已清空这个商家的知识库，包括结构化知识、网页正文和采集记录。商家本身仍保留。",
    }
    return ClearOut(
        scope=payload.scope,
        deleted_items=deleted_items,
        deleted_passages=deleted_passages,
        deleted_jobs=deleted_jobs,
        deleted_library=deleted_library,
        kept_confirmed_items=kept,
        note=notes[payload.scope],
    )

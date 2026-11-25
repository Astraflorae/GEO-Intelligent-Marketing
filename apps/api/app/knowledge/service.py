"""把一次官网采集写成知识库。条目保留摘录，没有依据的字段不入库。"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import SessionLocal
from app.diagnosis.fetch import Fetcher, SafeFetcher
from app.diagnosis.render import PlaywrightRenderer, Renderer
from app.knowledge.discover import PageDraft, crawl_site
from app.knowledge.passages import sync_ocr_passages, sync_passages
from app.knowledge.credibility import score_library
from app.knowledge.limits import CONFLICT_KINDS
from app.models import CrawledPage, CrawlJob, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary


def execute_job(job_id: str, fetcher: Fetcher | None = None, renderer: Renderer | None = None, use_browser: bool = True) -> None:
    db = SessionLocal()
    try:
        job = db.get(CrawlJob, job_id)
        if job is None or job.status != "running":
            return
        job.started_at = datetime.now(UTC)
        job.current_step = "正在读取首页"
        db.commit()
        active_fetcher = fetcher or SafeFetcher()
        active_renderer = renderer if renderer is not None or not use_browser else PlaywrightRenderer()

        def on_progress(step: str, found: int, done: int, page: PageDraft | None) -> None:
            current = db.get(CrawlJob, job_id)
            if current is None:
                return
            current.current_step = step[:80]
            current.pages_found = found
            current.pages_done = done
            if page is not None:
                _store_page(db, current, page)
            db.commit()

        outcome = crawl_site(job.requested_url, active_fetcher, active_renderer, on_progress)
        current = db.get(CrawlJob, job_id)
        if current is None:
            return
        refresh_conflicts(db, current.library_id)
        score_library(db, current.library_id)
        library = db.get(KnowledgeLibrary, current.library_id)
        if library is not None:
            library.updated_at = datetime.now(UTC)
        current.status = "completed"
        current.current_step = (outcome.note or "采集完成")[:80]
        current.finished_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        current = db.get(CrawlJob, job_id)
        if current is not None and current.status == "running":
            current.status = "failed"
            current.error_message = "采集过程中断。已保存中断前取回的页面，没有补写缺失内容。"
            current.current_step = "采集中断"
            current.finished_at = datetime.now(UTC)
            db.commit()
    finally:
        db.close()


def _redirect_chain(page: PageDraft) -> str:
    hops = [item.strip() for item in page.redirects if item.strip()]
    if len(hops) < 2:
        return ""
    return " → ".join(hops)[:2000]


def _store_page(db: Session, job: CrawlJob, page: PageDraft) -> None:
    url = page.url[:500]
    exists = db.scalar(select(CrawledPage.id).where(CrawledPage.job_id == job.id, CrawledPage.url == url))
    if exists is not None:
        return
    row = CrawledPage(
        job_id=job.id,
        url=url,
        final_url=page.final_url[:500],
        redirect_chain=_redirect_chain(page),
        title=page.title[:200],
        summary=page.summary,
        status=page.status,
        error_message=page.error,
        extract_mode=page.extract_mode[:20],
        depth=page.depth,
    )
    db.add(row)
    db.flush()
    if page.status == "ok" and page.text:
        sync_passages(db, job, row, page.text)
    if page.status == "ok" and page.html:
        sync_ocr_passages(db, job, row, page.html, page.final_url or page.url)
    if page.status != "ok":
        return
    known = db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == job.library_id)).all()
    seen = {(item.kind, _norm(item.content), item.source_url) for item in known}
    source = (page.final_url or page.url)[:500]
    for draft in page.items:
        content = " ".join(draft.content.split())[:4000]
        key = (draft.kind, _norm(content), source)
        if not content or key in seen:
            continue
        seen.add(key)
        db.add(
            KnowledgeItem(
                library_id=job.library_id,
                job_id=job.id,
                page_id=row.id,
                kind=draft.kind,
                content=content,
                source_url=source,
                evidence=draft.evidence[:4000] or content,
                review_status="pending",
                trust_status="extracted",
                section_title=(getattr(draft, "section_title", "") or "")[:120],
                section_path=(getattr(draft, "section_path", "") or row.title or "")[:240],
                entity_key=(getattr(draft, "entity_key", "") or "")[:120],
            )
        )


def refresh_conflicts(db: Session, library_id: str) -> None:
    items = db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library_id, KnowledgeItem.review_status != "rejected")).all()
    grouped: dict[str, list[KnowledgeItem]] = {}
    for item in items:
        grouped.setdefault(item.kind, []).append(item)
    for kind, group in grouped.items():
        norms = {_norm(item.content) for item in group}
        conflicted = kind in CONFLICT_KINDS and len(norms) > 1
        open_row = db.scalar(
            select(KnowledgeConflict).where(
                KnowledgeConflict.library_id == library_id,
                KnowledgeConflict.kind == kind,
                KnowledgeConflict.resolved_at.is_(None),
            )
        )
        if conflicted:
            member_ids = [item.id for item in group]
            values = sorted(norms)
            if open_row is None:
                open_row = KnowledgeConflict(library_id=library_id, kind=kind, item_ids=member_ids, normalized_values=values)
                db.add(open_row)
                db.flush()
            else:
                open_row.item_ids = member_ids
                open_row.normalized_values = values
            for item in group:
                item.conflict_group_id = open_row.id
                if item.trust_status != "manual":
                    item.trust_status = "conflict"
        else:
            if open_row is not None:
                open_row.resolved_at = datetime.now(UTC)
            for item in group:
                item.conflict_group_id = None
                if item.trust_status == "conflict":
                    item.trust_status = "extracted"


def load_job(db: Session, job_id: str) -> CrawlJob | None:
    statement = select(CrawlJob).options(selectinload(CrawlJob.pages)).where(CrawlJob.id == job_id)
    return db.scalars(statement).first()


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()

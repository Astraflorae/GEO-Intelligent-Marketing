"""把一次官网采集写成知识库。条目保留摘录，没有依据的字段不入库。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session, selectinload, undefer

from app.db import SessionLocal
from app.diagnosis.fetch import Fetcher, SafeFetcher
from app.diagnosis.render import PlaywrightRenderer, Renderer
from app.knowledge.concurrency import DEFAULT_CONCURRENCY, clamp_crawl_concurrency
from app.knowledge.discover import CrawlProgress, PageDraft, crawl_site
from app.knowledge.passages import sync_ocr_passages, sync_passages
from app.knowledge.credibility import score_library
from app.knowledge.conflicts import conflict_components
from app.knowledge import warranty
from app.models import CrawledPage, CrawlJob, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary
from app.retrieval.embedder import warmup as warmup_embedder

_cancel: dict[str, threading.Event] = {}
_cancel_lock = threading.Lock()


def request_cancel(job_id: str) -> None:
    with _cancel_lock:
        _cancel.setdefault(job_id, threading.Event()).set()


def cancel_event(job_id: str) -> threading.Event:
    with _cancel_lock:
        return _cancel.setdefault(job_id, threading.Event())


def clear_cancel(job_id: str) -> None:
    with _cancel_lock:
        _cancel.pop(job_id, None)


def execute_job(
    job_id: str,
    fetcher: Fetcher | None = None,
    renderer: Renderer | None = None,
    use_browser: bool = True,
    only_urls: list[str] | None = None,
) -> None:
    db = SessionLocal()
    owned_fetcher = fetcher is None
    owned_renderer = renderer is None and use_browser
    active_fetcher = fetcher or SafeFetcher()
    active_renderer: Renderer | None = renderer
    if active_renderer is None and use_browser:
        active_renderer = PlaywrightRenderer(reuse_browser=True, settle_ms=250)
    try:
        job = db.get(CrawlJob, job_id)
        if job is None or job.status != "running":
            return
        job.started_at = datetime.now(UTC)
        job.current_step = "正在读取首页"
        job.current_stage = "http"
        db.commit()
        started = time.perf_counter()
        embed_at = time.perf_counter()
        warmup_embedder()
        bge_init_ms = int((time.perf_counter() - embed_at) * 1000)
        fingerprints = _fingerprints(db, job.library_id)
        progress = CrawlProgress(concurrency=int(getattr(job, "concurrency_limit", None) or DEFAULT_CONCURRENCY))
        stop = cancel_event(job_id)

        def on_progress(step: str, found: int, done: int, page: PageDraft | None) -> None:
            current = db.get(CrawlJob, job_id)
            if current is None:
                return
            elapsed = int((time.perf_counter() - started) * 1000)
            remaining = max(0, found - done)
            eta = int(remaining * (elapsed / max(done, 1)))
            current.current_step = step[:80]
            current.pages_found = found
            current.pages_done = done
            current.pages_wait = progress.wait
            current.pages_running = progress.running
            current.pages_ok = max(0, done - progress.fail)
            current.pages_fail = progress.fail
            current.pages_skipped = progress.skipped
            current.current_url = (progress.current_url or "")[:500]
            current.current_stage = (progress.current_stage or "")[:40]
            current.concurrency_limit = progress.concurrency
            current.elapsed_ms = elapsed
            current.eta_ms = eta
            current.timings = {**progress.timings, "bge_init_ms": bge_init_ms, "ui_ms": 0}
            if page is not None:
                db_at = time.perf_counter()
                written = _store_page(db, current, page, active_fetcher if isinstance(active_fetcher, SafeFetcher) else None)
                db_ms = int((time.perf_counter() - db_at) * 1000)
                page.timings["db_ms"] = db_ms
                progress.add_timing("db_ms", db_ms)
                current.items_written = int(getattr(current, "items_written", 0) or 0) + written
            db.commit()

        mode = getattr(job, "concurrency_mode", None) or "adaptive"
        target = clamp_crawl_concurrency(getattr(job, "concurrency_limit", None) or DEFAULT_CONCURRENCY)
        start_url = job.requested_url
        outcome = crawl_site(
            start_url,
            active_fetcher,
            active_renderer,
            on_progress,
            mode=mode,
            concurrency=target,
            cancel=stop,
            fingerprints=fingerprints,
            progress_state=progress,
            force_urls=only_urls,
        )
        current = db.get(CrawlJob, job_id)
        if current is None:
            return
        cred_at = time.perf_counter()
        refresh_conflicts(db, current.library_id)
        conflict_ms = int((time.perf_counter() - cred_at) * 1000)
        score_at = time.perf_counter()
        score_library(db, current.library_id)
        credibility_ms = int((time.perf_counter() - score_at) * 1000)
        library = db.get(KnowledgeLibrary, current.library_id)
        if library is not None:
            library.updated_at = datetime.now(UTC)
        timings = {**progress.timings, **(outcome.timings or {}), "bge_init_ms": bge_init_ms, "conflict_ms": conflict_ms, "credibility_ms": credibility_ms}
        current.timings = timings
        current.elapsed_ms = int((time.perf_counter() - started) * 1000)
        current.eta_ms = 0
        current.pages_running = 0
        current.pages_wait = 0
        current.current_url = ""
        if stop.is_set():
            current.status = "cancelled"
            current.current_step = "采集已停止"
            current.current_stage = "cancelled"
            current.error_message = "采集已停止。已保存停止前取回的页面。"
        else:
            current.status = "completed"
            current.current_step = (outcome.note or "采集完成")[:80]
            current.current_stage = "done"
        current.finished_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        current = db.get(CrawlJob, job_id)
        if current is not None and current.status == "running":
            current.status = "failed"
            current.error_message = "采集过程中断。已保存中断前取回的页面，没有补写缺失内容。"
            current.current_step = "采集中断"
            current.current_stage = "failed"
            current.finished_at = datetime.now(UTC)
            db.commit()
    finally:
        clear_cancel(job_id)
        if owned_fetcher and hasattr(active_fetcher, "close"):
            active_fetcher.close()
        if owned_renderer and hasattr(active_renderer, "close"):
            active_renderer.close()
        db.close()


def _fingerprints(db: Session, library_id: str) -> dict[str, str]:
    rows = db.execute(
        select(CrawledPage.url, CrawledPage.final_url, CrawledPage.content_hash)
        .join(CrawlJob, CrawlJob.id == CrawledPage.job_id)
        .where(CrawlJob.library_id == library_id, CrawledPage.status == "ok", CrawledPage.content_hash != "")
    ).all()
    found: dict[str, str] = {}
    for url, final_url, digest in rows:
        if digest:
            found[str(url)] = str(digest)
            if final_url:
                found[str(final_url)] = str(digest)
    return found


def _redirect_chain(page: PageDraft) -> str:
    hops = [item.strip() for item in page.redirects if item.strip()]
    if len(hops) < 2:
        return ""
    return " → ".join(hops)[:2000]


def _store_page(db: Session, job: CrawlJob, page: PageDraft, fetcher: SafeFetcher | None = None) -> int:
    url = page.url[:500]
    exists = db.scalar(select(CrawledPage.id).where(CrawledPage.job_id == job.id, CrawledPage.url == url))
    if exists is not None:
        return 0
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
        content_hash=(page.content_hash or "")[:64],
        stage=(page.stage or "")[:40],
    )
    db.add(row)
    db.flush()
    if page.skipped or page.status != "ok":
        return 0
    written = 0
    embed_at = time.perf_counter()
    if page.text:
        sync_passages(db, job, row, page.text)
    page.timings["embed_ms"] = int((time.perf_counter() - embed_at) * 1000)
    ocr_at = time.perf_counter()
    if page.html:
        sync_ocr_passages(db, job, row, page.html, page.final_url or page.url, fetcher)
    page.timings["ocr_ms"] = int((time.perf_counter() - ocr_at) * 1000)
    known = db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == job.library_id)).all()
    seen = {(item.kind, _norm(item.content), item.source_url) for item in known}
    source = (page.final_url or page.url)[:500]
    batch: list[KnowledgeItem] = []
    for draft in page.items:
        content = " ".join(draft.content.split())[:4000]
        key = (draft.kind, _norm(content), source)
        if not content or key in seen:
            continue
        seen.add(key)
        batch.append(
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
    if batch:
        db.add_all(batch)
        written = len(batch)
    return written


def refresh_conflicts(db: Session, library_id: str) -> None:
    # SessionLocal has autoflush disabled. Include edits and rejected rows so
    # that obsolete memberships are cleared even after the last value disappears.
    db.flush()
    statement = select(KnowledgeItem).where(KnowledgeItem.library_id == library_id).order_by(KnowledgeItem.id)
    # Migration 0010 calls this backfill before 0012 creates the two optional columns.
    columns = {column["name"] for column in inspect(db.connection()).get_columns("knowledge_items")}
    if {"entity_key", "section_title", "section_path"} <= columns:
        statement = statement.options(undefer(KnowledgeItem.entity_key), undefer(KnowledgeItem.section_title),
                                      undefer(KnowledgeItem.section_path))
    items = db.scalars(statement).all()
    active = db.scalars(select(KnowledgeConflict).where(
        KnowledgeConflict.library_id == library_id, KnowledgeConflict.resolved_at.is_(None),
    )).all()
    # uq_knowledge_conflicts_open_kind permits one open record per kind.
    # Evaluate each role/time separately, then persist only the affected IDs.
    affected: dict[str, list[KnowledgeItem]] = {}
    for indices in conflict_components(items):
        first = items[indices[0]]
        policy = warranty.parse_policy(first.content) if first.kind in warranty.KINDS else None
        affected.setdefault(policy.group_kind if policy else first.kind, []).extend(items[i] for i in indices)
    existing = {row.kind: row for row in active}
    assignments = {}
    for kind, members in affected.items():
        ids = sorted(item.id for item in members)
        values = sorted({_norm(item.content) for item in members})
        group = existing.pop(kind, None)
        if group is None:
            group = KnowledgeConflict(library_id=library_id, kind=kind)
            db.add(group)
        group.item_ids = ids
        group.normalized_values = values
        assignments.update(dict.fromkeys(ids, group))
    for row in existing.values():
        row.resolved_at = datetime.now(UTC)
    db.flush()
    for item in items:
        group = assignments.get(item.id)
        item.conflict_group_id = group.id if group else None
        if item.trust_status != "manual":
            item.trust_status = "conflict" if group else "extracted"
    db.flush()


def load_job(db: Session, job_id: str) -> CrawlJob | None:
    statement = select(CrawlJob).options(selectinload(CrawlJob.pages)).where(CrawlJob.id == job_id)
    return db.scalars(statement).first()


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()

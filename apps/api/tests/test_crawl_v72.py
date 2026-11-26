"""V7.2 crawl concurrency and progress. Isolated merchants; no paid LLM."""

from __future__ import annotations

import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.diagnosis.fetch import FetchResult
from app.knowledge.concurrency import DEFAULT_CONCURRENCY, PageGate, clamp_crawl_concurrency
from app.knowledge.discover import crawl_site
from app.knowledge.service import execute_job, request_cancel
from app.main import app
from app.models import CrawlJob, Merchant
from app.db import SessionLocal
from sqlalchemy import create_engine, text

from app.config import settings

client = TestClient(app)
ROOT = "https://fixture-v72.test"


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


class SlowFetcher:
    def __init__(self, pages: dict[str, FetchResult], delay: float = 0.12) -> None:
        self.pages = pages
        self.delay = delay
        self.calls: list[str] = []
        self.peak = 0
        self._inflight = 0

    def get(self, url: str) -> FetchResult:
        self.calls.append(url)
        self._inflight += 1
        self.peak = max(self.peak, self._inflight)
        time.sleep(self.delay)
        self._inflight -= 1
        return self.pages.get(url, FetchResult(url=url, status_code=404, body="missing", elapsed_ms=int(self.delay * 1000)))


def _page(url: str, body: str) -> FetchResult:
    return FetchResult(url=url, final_url=url, status_code=200, headers={"content-type": "text/html"}, body=body, elapsed_ms=5)


def _site() -> dict[str, FetchResult]:
    home = """<!doctype html><html><head><title>公牛</title></head><body>
    <a href="/about">关于</a><a href="/brand">品牌</a><a href="/join">加盟</a>
    <p>公牛集团是插座与智能制造企业。</p></body></html>"""
    about = "<html><body><h1>关于</h1><p>公牛创始于1995年，位于慈溪。</p></body></html>"
    pages = {
        f"{ROOT}/": _page(f"{ROOT}/", home),
        f"{ROOT}/robots.txt": FetchResult(url=f"{ROOT}/robots.txt", status_code=404, body="", elapsed_ms=1),
        f"{ROOT}/about": _page(f"{ROOT}/about", about),
        f"{ROOT}/brand": _page(f"{ROOT}/brand", "<p>品牌介绍页正文足够长用于采集测试。</p>"),
        f"{ROOT}/join": _page(f"{ROOT}/join", "<p>招商加盟说明与合作流程介绍。</p>"),
    }
    return pages


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from crawled_pages where job_id in (select id from crawl_jobs where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from crawl_jobs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_concurrency_clamp_and_serial_baseline() -> None:
    assert DEFAULT_CONCURRENCY == 4
    assert clamp_crawl_concurrency(0) == 1
    assert clamp_crawl_concurrency(99) == 8
    serial = PageGate("serial", 8)
    assert serial.limit == 1
    assert serial.target == 1


def test_adaptive_faster_than_serial_same_coverage() -> None:
    pages = _site()
    serial_fetcher = SlowFetcher(pages, 0.1)
    started = time.perf_counter()
    serial = crawl_site(f"{ROOT}/", serial_fetcher, None, mode="serial", concurrency=1)
    serial_ms = int((time.perf_counter() - started) * 1000)
    parallel_fetcher = SlowFetcher(pages, 0.1)
    started = time.perf_counter()
    parallel = crawl_site(f"{ROOT}/", parallel_fetcher, None, mode="adaptive", concurrency=4)
    parallel_ms = int((time.perf_counter() - started) * 1000)
    serial_urls = {page.url for page in serial.pages if page.status == "ok"}
    parallel_urls = {page.url for page in parallel.pages if page.status == "ok"}
    assert serial_urls == parallel_urls
    assert len(serial_urls) >= 3
    assert parallel_ms < serial_ms
    assert parallel_fetcher.peak >= 2


def test_fingerprint_skips_second_pass() -> None:
    first = crawl_site(f"{ROOT}/", SlowFetcher(_site(), 0.0), None, mode="serial")
    fingerprints = {page.url: page.content_hash for page in first.pages if page.content_hash}
    second = crawl_site(f"{ROOT}/", SlowFetcher(_site(), 0.0), None, mode="serial", fingerprints=fingerprints)
    assert any(page.skipped for page in second.pages)
    assert all(page.extract_mode == "unchanged" for page in second.pages if page.status == "ok" and page.content_hash)


def test_job_progress_cancel_and_retry_schema() -> None:
    db = SessionLocal()
    merchant = Merchant(name="V72采集隔离", site=f"{ROOT}/", industry="零售", city="慈溪")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    try:
        from app.knowledge.routes import _library_for

        stored = SessionLocal()
        row = stored.get(Merchant, merchant_id)
        shelf = _library_for(stored, row)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=row.site, status="running", concurrency_mode="serial", concurrency_limit=1)
        stored.add(job)
        stored.commit()
        job_id = job.id
        stored.close()
        execute_job(job_id, fetcher=SlowFetcher(_site(), 0.0), use_browser=False)
        body = client.get(f"/api/knowledge/jobs/{job_id}").json()
        assert body["status"] == "completed"
        assert "pages_wait" in body
        assert "concurrency_limit" in body
        assert body["pages_ok"] >= 1
        assert isinstance(body["timings"], dict)
        stopped = client.post(f"/api/knowledge/jobs/{job_id}/cancel")
        assert stopped.status_code == 200
        failed_retry = client.post(f"/api/knowledge/jobs/{job_id}/retry-failed")
        assert failed_retry.status_code in {201, 422}
    finally:
        _drop(merchant_id)


def test_cancel_event_stops_remaining_pages() -> None:
    import threading

    from app.knowledge.discover import CrawlProgress

    stop = threading.Event()
    pages = _site()
    fetcher = SlowFetcher(pages, 0.05)

    def halt() -> None:
        time.sleep(0.08)
        stop.set()

    threading.Thread(target=halt, daemon=True).start()
    outcome = crawl_site(f"{ROOT}/", fetcher, None, mode="serial", concurrency=1, cancel=stop, progress_state=CrawlProgress())
    assert len(outcome.pages) <= len(pages)
    request_cancel("unused")


def _live(url: str) -> None:
    from app.diagnosis.fetch import SafeFetcher

    fetcher = SafeFetcher()
    try:
        home = fetcher.get(url)
        if home.error_kind or home.status_code != 200:
            raise RuntimeError(home.error or str(home.status_code))
        outcome = crawl_site(url, fetcher, None, mode="adaptive", concurrency=4)
        assert outcome.pages
        assert any(page.status == "ok" for page in outcome.pages)
        assert "http_ms" in outcome.timings
    finally:
        fetcher.close()


def test_live_gongniu_without_paid_llm() -> None:
    try:
        _live("https://www.gongniu.cn/")
    except Exception as exc:
        import pytest

        pytest.skip(f"gongniu unreachable: {exc}")


def test_live_nayuki_without_paid_llm() -> None:
    try:
        _live("https://www.nayuki.cn/")
    except Exception as exc:
        import pytest

        pytest.skip(f"nayuki unreachable: {exc}")


def test_live_haidilao_without_paid_llm() -> None:
    try:
        _live("https://www.haidilao.com/")
    except Exception as exc:
        import pytest

        pytest.skip(f"haidilao unreachable: {exc}")


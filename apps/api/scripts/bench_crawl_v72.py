"""Measure crawl stage timings. No paid LLM. Optional live HTTP to public sites."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

os.environ.setdefault("GEO_SKIP_EMBED", "1")
os.environ.setdefault("GEO_SKIP_OCR", "1")

from app.diagnosis.fetch import FetchResult, SafeFetcher
from app.knowledge.discover import crawl_site

ROOT = Path(__file__).resolve().parents[1]


class TimedMap:
    def __init__(self, pages: dict[str, FetchResult], delay: float = 0.08) -> None:
        self.pages = pages
        self.delay = delay
        self.http_ms = 0

    def get(self, url: str) -> FetchResult:
        time.sleep(self.delay)
        self.http_ms += int(self.delay * 1000)
        row = self.pages.get(url)
        if row is None:
            return FetchResult(url=url, status_code=404, body="", elapsed_ms=int(self.delay * 1000))
        return FetchResult(
            url=row.url,
            final_url=row.final_url or row.url,
            status_code=row.status_code,
            headers=row.headers,
            body=row.body,
            elapsed_ms=int(self.delay * 1000),
        )


def fixture_pages() -> dict[str, FetchResult]:
    host = "https://bench-v72.test"
    home = """<!doctype html><html><body><a href="/a">关于</a><a href="/b">品牌</a><a href="/c">加盟</a>
    <p>正文首页用于采集并发基线。</p></body></html>"""
    inner = "<html><body><p>内页正文用于采集并发基线测试足够长。</p></body></html>"
    return {
        f"{host}/": FetchResult(url=f"{host}/", final_url=f"{host}/", status_code=200, headers={"content-type": "text/html"}, body=home),
        f"{host}/robots.txt": FetchResult(url=f"{host}/robots.txt", status_code=404, body=""),
        f"{host}/a": FetchResult(url=f"{host}/a", final_url=f"{host}/a", status_code=200, headers={"content-type": "text/html"}, body=inner),
        f"{host}/b": FetchResult(url=f"{host}/b", final_url=f"{host}/b", status_code=200, headers={"content-type": "text/html"}, body=inner),
        f"{host}/c": FetchResult(url=f"{host}/c", final_url=f"{host}/c", status_code=200, headers={"content-type": "text/html"}, body=inner),
    }


def live_probe(url: str) -> dict:
    fetcher = SafeFetcher()
    started = time.perf_counter()
    try:
        outcome = crawl_site(url, fetcher, None, mode="adaptive", concurrency=4)
        elapsed = int((time.perf_counter() - started) * 1000)
        return {
            "url": url,
            "elapsed_ms": elapsed,
            "pages": len(outcome.pages),
            "ok": sum(page.status == "ok" for page in outcome.pages),
            "fail": sum(page.status != "ok" for page in outcome.pages),
            "timings": outcome.timings,
            "modes": [page.extract_mode for page in outcome.pages],
        }
    except Exception as exc:
        return {"url": url, "error": f"{type(exc).__name__}: {exc}", "elapsed_ms": int((time.perf_counter() - started) * 1000)}
    finally:
        fetcher.close()


def main() -> None:
    pages = fixture_pages()
    serial_fetcher = TimedMap(pages)
    t0 = time.perf_counter()
    serial = crawl_site("https://bench-v72.test/", serial_fetcher, None, mode="serial", concurrency=1)
    serial_ms = int((time.perf_counter() - t0) * 1000)
    parallel_fetcher = TimedMap(pages)
    t1 = time.perf_counter()
    parallel = crawl_site("https://bench-v72.test/", parallel_fetcher, None, mode="adaptive", concurrency=4)
    parallel_ms = int((time.perf_counter() - t1) * 1000)
    report = {
        "fixture_serial_ms": serial_ms,
        "fixture_adaptive_ms": parallel_ms,
        "serial_pages": len(serial.pages),
        "adaptive_pages": len(parallel.pages),
        "serial_timings": serial.timings,
        "adaptive_timings": parallel.timings,
        "live": [],
    }
    for url in ("https://www.gongniu.cn/", "https://www.nayuki.cn/", "https://www.haidilao.com/"):
        report["live"].append(live_probe(url))
    out = ROOT / "scripts" / "bench_crawl_v72_last.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

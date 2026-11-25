"""One-shot crawl probe. Usage: PYTHONPATH=. python scripts/probe_crawl.py URL [URL ...]"""

from __future__ import annotations

import sys
import time

from app.diagnosis.fetch import SafeFetcher
from app.diagnosis.render import PlaywrightRenderer
from app.knowledge.discover import crawl_site


def main() -> None:
    urls = sys.argv[1:] or ["https://www.nayuki.cn/"]
    fetcher = SafeFetcher()
    renderer = PlaywrightRenderer()
    for url in urls:
        started = time.perf_counter()
        print(f"\n===== {url} =====")
        try:
            outcome = crawl_site(url, fetcher, renderer)
        except Exception as exc:
            print(f"CRASH {type(exc).__name__}: {exc}")
            continue
        elapsed = int((time.perf_counter() - started) * 1000)
        print(f"note={outcome.note!r} elapsed_ms={elapsed} pages={len(outcome.pages)}")
        for page in outcome.pages:
            kinds = [item.kind for item in page.items]
            print(
                f"  {page.status:6} d={page.depth} mode={page.extract_mode:14} "
                f"text={len(page.text):5} items={len(page.items):2} {kinds} "
                f"url={page.url} final={page.final_url} err={page.error[:80]!r}"
            )
            if page.items:
                for item in page.items[:8]:
                    print(f"      {item.kind}: {item.content[:80]!r}")


if __name__ == "__main__":
    main()

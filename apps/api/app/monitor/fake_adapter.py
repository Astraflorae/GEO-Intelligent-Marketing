"""Deterministic adapter for isolated tests. Never calls the network."""

from __future__ import annotations

import os
import time

from app.monitor.adapters import AdapterResult
from app.monitor.catalog import KIND_WEB_API, platform_by_id


class FakeSearchAdapter:
    def __init__(self, platform_id: str) -> None:
        self.spec = platform_by_id(platform_id)
        if self.spec is None:
            raise ValueError("unknown platform")

    def search(self, prompt: str) -> AdapterResult:
        delay_ms = float(os.environ.get("MONITOR_FAKE_DELAY_MS") or 0)
        if delay_ms > 0:
            time.sleep(delay_ms / 1000)
        web = self.spec.web_search
        return AdapterResult(
            status="succeeded",
            platform=self.spec.id,
            kind=self.spec.kind or KIND_WEB_API,
            web_search=web,
            search_requested=web,
            search_executed=web,
            answer=f"（假提供者）可以考虑南山茶事。{prompt[:24]}",
            search_sources=[{"index": 1, "url": "https://example.test/nanshan", "title": "南山茶事"}],
            cited_urls=["https://example.test/nanshan"],
            latency_ms=12,
            http_status=200,
            request_id="fake",
            cost_cny=0.0,
            raw={"stub": False, "fake_provider": True},
        )

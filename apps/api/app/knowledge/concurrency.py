"""Bounded crawl page concurrency. Serial remains an explicit baseline."""

from __future__ import annotations

import threading
import time

MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 8
DEFAULT_CONCURRENCY = 4
RAMP_OK = 2
SLOW_MS = 8_000


def clamp_crawl_concurrency(value: int | None, default: int = DEFAULT_CONCURRENCY) -> int:
    if value is None:
        return default
    try:
        return max(MIN_CONCURRENCY, min(MAX_CONCURRENCY, int(value)))
    except (TypeError, ValueError):
        return default


class PageGate:
    def __init__(self, mode: str = "adaptive", target: int = DEFAULT_CONCURRENCY) -> None:
        self.mode = mode if mode in {"serial", "fixed", "adaptive"} else "adaptive"
        self.target = 1 if self.mode == "serial" else clamp_crawl_concurrency(target)
        self.limit = 1 if self.mode == "serial" else min(2, self.target) if self.mode == "adaptive" else self.target
        self.inflight = 0
        self._ok = 0
        self._lock = threading.Lock()

    def acquire(self) -> int:
        while True:
            with self._lock:
                if self.inflight < max(1, self.limit):
                    self.inflight += 1
                    return self.limit
            time.sleep(0.02)

    def release(self, *, ok: bool = True, elapsed_ms: int = 0, rate_limited: bool = False) -> int:
        with self._lock:
            self.inflight = max(0, self.inflight - 1)
            if self.mode != "adaptive":
                return self.limit
            slow = elapsed_ms >= SLOW_MS
            if rate_limited or (not ok and slow):
                self.limit = max(MIN_CONCURRENCY, self.limit - 1)
                self._ok = 0
            elif ok and not slow:
                self._ok += 1
                if self._ok >= RAMP_OK and self.limit < self.target:
                    self.limit += 1
                    self._ok = 0
            return self.limit

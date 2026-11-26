"""Global + per-platform dispatch. One in-flight claim per run id."""

from __future__ import annotations

import threading
from collections import defaultdict, deque

from app.monitor.limits import GLOBAL_MAX, TokenBucket, quota_of

_global = threading.BoundedSemaphore(GLOBAL_MAX)
_platform_sem: dict[str, threading.BoundedSemaphore] = {}
_buckets: dict[str, TokenBucket] = {}
_lock = threading.Lock()
_inflight_ids: set[str] = set()
_call_log: dict[str, int] = defaultdict(int)
_retry_log: dict[str, int] = defaultdict(int)
_rr = deque()


def reset_runtime_for_tests() -> None:
    global _global
    with _lock:
        _platform_sem.clear()
        _buckets.clear()
        _inflight_ids.clear()
        _call_log.clear()
        _retry_log.clear()
        _rr.clear()
        _global = threading.BoundedSemaphore(GLOBAL_MAX)


def _platform_sem_of(platform: str) -> threading.BoundedSemaphore:
    with _lock:
        if platform not in _platform_sem:
            cap = max(1, min(GLOBAL_MAX, quota_of(platform)["max_inflight"]))
            _platform_sem[platform] = threading.BoundedSemaphore(cap)
            _buckets[platform] = TokenBucket(quota_of(platform)["rpm"])
        return _platform_sem[platform]


def bucket_of(platform: str) -> TokenBucket:
    _platform_sem_of(platform)
    return _buckets[platform]


def try_enter(run_id: str, platform: str, timeout: float = 0.2) -> bool:
    if not _global.acquire(timeout=timeout):
        return False
    sem = _platform_sem_of(platform)
    if not sem.acquire(timeout=timeout):
        _global.release()
        return False
    if not bucket_of(platform).try_acquire():
        sem.release()
        _global.release()
        return False
    with _lock:
        if run_id in _inflight_ids:
            sem.release()
            _global.release()
            return False
        _inflight_ids.add(run_id)
    return True


def leave(run_id: str, platform: str) -> None:
    with _lock:
        _inflight_ids.discard(run_id)
    try:
        _platform_sem_of(platform).release()
    except ValueError:
        pass
    try:
        _global.release()
    except ValueError:
        pass


def note_call(run_id: str, *, retry: bool) -> None:
    with _lock:
        _call_log[run_id] += 1
        if retry:
            _retry_log[run_id] += 1


def call_stats() -> dict:
    with _lock:
        calls = dict(_call_log)
        retries = dict(_retry_log)
        dupes = sum(1 for count in calls.values() if count > 1) 
        extra = sum(max(0, count - 1) for count in calls.values())
        return {
            "api_calls": sum(calls.values()),
            "retries": sum(retries.values()),
            "duplicate_requests": extra,
            "inflight": len(_inflight_ids),
        }


def fair_pick(groups: dict[str, deque[str]]) -> tuple[str, str] | None:
    """Round-robin across platforms (and thereby merchants/batches feeding those queues)."""
    if not groups:
        return None
    keys = list(groups)
    with _lock:
        for key in keys:
            if key not in _rr:
                _rr.append(key)
        for _ in range(len(_rr)):
            platform = _rr[0]
            _rr.rotate(-1)
            queue = groups.get(platform)
            if queue:
                return platform, queue.popleft()
    return None

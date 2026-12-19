from __future__ import annotations

import time
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.adapters import AdapterResult
from app.monitor.catalog import KIND_WEB_API, platform_by_id
from app.monitor.limits import AdaptiveGate, BudgetGuard, clamp_target
from app.monitor.metrics import summarize
from app.monitor.scheduler import call_stats, reset_runtime_for_tests
from app.monitor.service import execute_batch, request_cancel

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _ok(prompt: str, delay: float = 0.05) -> AdapterResult:
    time.sleep(delay)
    return AdapterResult(
        status="succeeded",
        platform="qwen-web-search",
        kind=KIND_WEB_API,
        web_search=True,
        search_requested=True,
        search_executed=True,
        answer=f"可以考虑南山茶事。{prompt[:10]}",
        search_sources=[{"index": 1, "url": "https://nanshancha.com", "title": "南山茶事"}],
        cited_urls=["https://nanshancha.com"],
        latency_ms=int(delay * 1000),
        http_status=200,
        request_id="mock",
        cost_cny=0.0,
    )


def _batch(n: int, mode: str, target: int, monkeypatch) -> str:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    monkeypatch.setattr("app.monitor.adapters.key_present", lambda spec: spec.id in {"qwen-web-search", "qwen-chat", "deepseek-chat"})
    merchant_id = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    client.post("/api/monitoring/questions/clear", params={"merchant_id": merchant_id})
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "并发测试镇", "product": "冷萃", "include_brand": False},
    )
    ids = [row["id"] for row in generated.json()[:n]]
    created = client.post(
        "/api/monitoring/batches",
        json={
            "merchant_id": merchant_id,
            "question_ids": ids,
            "platforms": ["qwen-web-search"],
            "start": False,
            "concurrency_mode": mode,
            "concurrency_target": target,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_clamp_and_budget_and_visibility_explain() -> None:
    assert clamp_target(0) == 1
    assert clamp_target(99) == 16
    assert clamp_target(8) == 8
    gate = AdaptiveGate("adaptive", 8)
    assert gate.limit() == 1
    gate.on_success()
    gate.on_success()
    assert gate.limit() >= 2
    bag = BudgetGuard(0.01)
    assert bag.try_reserve(0.006) is True
    assert bag.try_reserve(0.006) is False
    bag.settle(0.006, 0.002)
    rows = [
        {
            "status": "succeeded",
            "web_search": True,
            "mention": True,
            "positive": True,
            "first_place": True,
            "cited": True,
            "official_cite": True,
            "rank": 1,
            "competitor_mention": False,
            "competitor_recommend": False,
            "family": "organic",
        },
        {"status": "cancelled", "web_search": True, "mention": False, "positive": False, "family": "organic"},
        {"status": "queued", "web_search": True, "mention": False, "positive": False},
    ]
    body = summarize(rows)
    assert body["valid_n"] == 1
    assert body["web"]["incomplete_n"] == 1
    assert body["web"]["failed_n"] == 1
    assert "valid_n=1" in (body["visibility_explain"] or "")
    assert body["organic_valid_n"] == 1


def test_fixed_concurrency_faster_than_serial_and_no_dupes(monkeypatch) -> None:
    reset_runtime_for_tests()
    calls: list[str] = []

    class Mock:
        spec = platform_by_id("qwen-web-search")

        def search(self, prompt: str):
            calls.append(prompt)
            return _ok(prompt, 0.08)

    serial_id = _batch(4, "fixed", 1, monkeypatch)
    with patch("app.monitor.service.build_adapter", lambda platform_id: Mock()):
        t0 = time.perf_counter()
        execute_batch(serial_id)
        serial_s = time.perf_counter() - t0
    serial_n = len(calls)
    calls.clear()
    reset_runtime_for_tests()
    par_id = _batch(4, "fixed", 4, monkeypatch)
    with patch("app.monitor.service.build_adapter", lambda platform_id: Mock()):
        t0 = time.perf_counter()
        execute_batch(par_id)
        par_s = time.perf_counter() - t0
    assert len(calls) == 4
    assert serial_n == 4
    assert par_s < serial_s * 0.85
    body = client.get(f"/api/monitoring/batches/{par_id}").json()
    assert all(row["status"] == "succeeded" for row in body["runs"])
    live = client.get(f"/api/monitoring/batches/{par_id}").json()
    assert live["metrics"]["web"]["valid_n"] == 4
    assert live["metrics"]["visibility_score"] == live["metrics"]["web"]["visibility_score"]
    stats = call_stats()
    assert stats["duplicate_requests"] == 0
    assert stats["api_calls"] == 4


def test_one_failure_does_not_freeze_and_retry_skips_success(monkeypatch) -> None:
    reset_runtime_for_tests()
    seen: list[str] = []

    class Flaky:
        spec = platform_by_id("qwen-web-search")

        def search(self, prompt: str):
            seen.append(prompt)
            if len(seen) == 1:
                return AdapterResult(
                    status="failed",
                    platform="qwen-web-search",
                    kind=KIND_WEB_API,
                    web_search=True,
                    search_requested=True,
                    http_status=500,
                    error_code="InternalError",
                    error="平台内部错误。请稍后重试失败项。",
                )
            return _ok(prompt, 0.02)

    batch_id = _batch(3, "fixed", 3, monkeypatch)
    with patch("app.monitor.service.build_adapter", lambda platform_id: Flaky()):
        execute_batch(batch_id)
    body = client.get(f"/api/monitoring/batches/{batch_id}").json()
    statuses = {row["status"] for row in body["runs"]}
    assert "succeeded" in statuses
    assert body["status"] == "completed"
    success_ids = [row["id"] for row in body["runs"] if row["status"] == "succeeded"]
    retried = client.post(f"/api/monitoring/batches/{batch_id}/retry")
    assert retried.status_code in {200, 409}
    if retried.status_code == 200:
        with patch("app.monitor.service.build_adapter", lambda platform_id: Flaky()):
            execute_batch(batch_id)
        again = client.get(f"/api/monitoring/batches/{batch_id}").json()
        still = [row["id"] for row in again["runs"] if row["status"] == "succeeded"]
        for item in success_ids:
            assert item in still


def test_cancel_stops_dispatch(monkeypatch) -> None:
    reset_runtime_for_tests()

    class Slow:
        spec = platform_by_id("qwen-web-search")

        def search(self, prompt: str):
            time.sleep(0.3)
            return _ok(prompt, 0.0)

    batch_id = _batch(6, "fixed", 2, monkeypatch)
    with patch("app.monitor.service.build_adapter", lambda platform_id: Slow()):
        import threading

        thread = threading.Thread(target=execute_batch, args=(batch_id,), daemon=True)
        thread.start()
        time.sleep(0.15)
        request_cancel(batch_id)
        thread.join(timeout=8)
    body = client.get(f"/api/monitoring/batches/{batch_id}").json()
    assert body["status"] in {"cancelled", "completed"}
    assert any(row["status"] == "cancelled" for row in body["runs"]) or body["status"] == "cancelled"
    assert all(row["status"] != "queued" for row in body["runs"])

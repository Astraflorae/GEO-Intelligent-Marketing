from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.main import app
from app.monitor.scheduler import reset_runtime_for_tests
from app.monitor.service import execute_batch

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _merchant_id() -> str:
    created = client.post(
        "/api/merchants",
        json={
            "name": f"确认夹具{uuid4().hex[:8]}",
            "site": "https://confirm-fixture.example.test/",
            "industry": "餐饮",
            "city": "杭州",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _question_ids(merchant_id: str) -> list[str]:
    client.post("/api/monitoring/questions/clear", params={"merchant_id": merchant_id})
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "冷萃", "include_brand": False},
    )
    assert generated.status_code == 200
    return [row["id"] for row in generated.json()[:2]]


def _preview_start(merchant_id: str, question_ids: list[str]) -> dict:
    preview = client.post(
        "/api/monitoring/batches/estimate",
        json={
            "merchant_id": merchant_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "preview": True,
            "trial": True,
        },
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body.get("confirmation_token")
    assert body.get("runs")
    return body


def test_paid_start_blocked_without_confirm(monkeypatch) -> None:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    monkeypatch.setenv("MONITOR_FAKE_ADAPTERS", "1")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    merchant_id = _merchant_id()
    question_ids = _question_ids(merchant_id)
    blocked = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": question_ids, "platforms": ["qwen-web-search"], "start": True},
    )
    assert blocked.status_code == 409


def test_confirm_flow_trial_batch_fake_executor(monkeypatch) -> None:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    monkeypatch.setenv("MONITOR_FAKE_ADAPTERS", "1")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    monkeypatch.setattr("app.monitor.service.settings.monitor_fake_adapters", True)
    monkeypatch.setattr("app.monitor.routes.spawn_batch", lambda *_args, **_kwargs: None)
    reset_runtime_for_tests()
    merchant_id = _merchant_id()
    question_ids = _question_ids(merchant_id)
    preview = _preview_start(merchant_id, question_ids)
    created = client.post(
        "/api/monitoring/batches",
        json={
            "merchant_id": merchant_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "start": True,
            "trial": True,
            "confirmed": True,
            "confirmation_token": preview["confirmation_token"],
        },
    )
    assert created.status_code == 201, created.text
    batch_id = created.json()["id"]
    with patch("app.monitor.service.settings.monitor_fake_adapters", True):
        execute_batch(batch_id)
    body = client.get(f"/api/monitoring/batches/{batch_id}").json()
    assert body["status"] == "completed"
    assert all(row["status"] == "succeeded" for row in body["runs"])
    reuse = client.get(f"/api/monitoring/batches/{batch_id}/reuse").json()
    assert reuse["counts_as_new_sample"] is False


def test_retry_requires_fresh_confirm(monkeypatch) -> None:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    monkeypatch.setenv("MONITOR_FAKE_ADAPTERS", "1")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    merchant_id = _merchant_id()
    question_ids = _question_ids(merchant_id)
    preview = _preview_start(merchant_id, question_ids)
    created = client.post(
        "/api/monitoring/batches",
        json={
            "merchant_id": merchant_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "start": False,
            "trial": True,
            "confirmed": True,
            "confirmation_token": preview["confirmation_token"],
        },
    )
    assert created.status_code == 201
    batch_id = created.json()["id"]
    runs = client.get(f"/api/monitoring/batches/{batch_id}").json()["runs"]
    run_id = runs[0]["id"]
    from app.db import SessionLocal
    from app.models import MonitorRun

    with SessionLocal() as db:
        run = db.get(MonitorRun, run_id)
        assert run is not None
        run.status = "failed"
        run.error_message = "模拟失败"
        db.commit()
    blocked = client.post(f"/api/monitoring/batches/{batch_id}/retry", json={})
    assert blocked.status_code == 409
    retry_preview = client.post(f"/api/monitoring/batches/{batch_id}/retry", json={"preview": True})
    assert retry_preview.status_code == 200
    token = retry_preview.json()["confirmation_token"]
    ok = client.post(
        f"/api/monitoring/batches/{batch_id}/retry",
        json={"confirmed": True, "confirmation_token": token},
    )
    assert ok.status_code == 200


def test_connection_live_preview_offline_default(monkeypatch) -> None:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    offline = client.post("/api/monitoring/connection-test", json={"platform": "qwen-web-search", "live": False})
    assert offline.status_code == 200
    assert offline.json()["called"] is False
    preview = client.post("/api/monitoring/connection-test", json={"platform": "qwen-web-search", "preview": True})
    assert preview.status_code == 200
    assert preview.json()["preview"]["confirmation_token"]
    live_blocked = client.post("/api/monitoring/connection-test", json={"platform": "qwen-web-search", "live": True})
    assert live_blocked.status_code == 409


def test_generate_llm_uses_issue_consume(monkeypatch) -> None:
    called = {"n": 0}

    def fake_llm(*_args, **_kwargs):
        called["n"] += 1
        return [{"question_type": "product_rec", "text": "杭州买冷萃该怎么挑？", "include_brand_name": False, "family": "organic"}]

    monkeypatch.setattr("app.monitor.routes.llm_organic", fake_llm)
    merchant_id = _merchant_id()
    blocked = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "冷萃", "source": "llm"},
    )
    assert blocked.status_code == 409
    assert called["n"] == 0
    preview = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "冷萃", "source": "llm", "preview": True},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["action"] == "generate"
    assert body["cost_unknown"] is True
    assert body.get("confirmation_token")
    executed = client.post(
        "/api/monitoring/questions/generate",
        json={
            "merchant_id": merchant_id,
            "location": "杭州",
            "product": "冷萃",
            "source": "llm",
            "confirmed": True,
            "confirmation_token": body["confirmation_token"],
        },
    )
    assert executed.status_code == 200, executed.text
    assert called["n"] == 1
    assert isinstance(executed.json(), list)


def test_estimate_binds_confirmed_bank_version(monkeypatch) -> None:
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    merchant_id = _merchant_id()
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "冷萃", "include_brand": False},
    )
    assert generated.status_code == 200, generated.text
    rows = generated.json()
    assert rows
    question_ids = [row["id"] for row in rows[:2]]
    version_id = rows[0]["bank_version_id"]
    assert version_id
    confirmed = client.post(f"/api/monitoring/bank-versions/{version_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    preview = client.post(
        "/api/monitoring/batches/estimate",
        json={
            "merchant_id": merchant_id,
            "version_id": version_id,
            "question_ids": question_ids,
            "platforms": ["qwen-web-search"],
            "preview": True,
            "trial": True,
        },
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["version_id"] == version_id
    assert body["bank_version_id"] == version_id
    assert body["version_label"].startswith("v")

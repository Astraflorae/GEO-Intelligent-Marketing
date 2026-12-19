"""Comparability: merchant, question bank, platform/model, scoring口径."""

from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal
from app.main import app
from app.models import MonitorBatch, MonitorRun
from app.monitor.comparability import align, report
from app.monitor.metrics import chart_payload

client = TestClient(app)
SCORE = "v7.1-explicit-recommend"


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _row(**kwargs):
    return {
        "status": "succeeded",
        "web_search": True,
        "merchant_id": kwargs.get("merchant_id", "m1"),
        "batch_id": kwargs.get("batch_id", "b1"),
        "prompt_text": kwargs.get("prompt_text", "附近有哪些茶饮值得考虑？"),
        "question_id": kwargs.get("question_id", "q1"),
        "platform": kwargs.get("platform", "qwen-web-search"),
        "model": kwargs.get("model", "qwen"),
        "scoring_version": kwargs.get("scoring_version", SCORE),
        "created_at": kwargs.get("created_at", "2026-12-01T04:00:00+00:00"),
        "mention": True,
        "positive": False,
        "first_recommend": False,
        "official_cite": False,
        "family": "organic",
    }


def test_align_rejects_different_question_banks() -> None:
    ok, reasons = align([_row(prompt_text="问句甲")], [_row(prompt_text="问句乙", question_id="q2")])
    assert ok is False
    assert any("题库" in item for item in reasons)


def test_align_rejects_different_platforms() -> None:
    ok, reasons = align([_row()], [_row(platform="ark-bot", model="doubao", batch_id="b2")])
    assert ok is False
    assert any("平台" in item for item in reasons)


def test_align_rejects_unverifiable_scoring() -> None:
    ok, reasons = align([_row(scoring_version="")], [_row(scoring_version="", batch_id="b2")])
    assert ok is False
    assert any("无法核对统计口径" in item for item in reasons)


def test_alignment_checks_each_question_platform_and_repeat_count():
    a = _row()
    b = _row(platform="ark-bot", model="doubao", question_id="q2", prompt_text="茶饮分店")
    swapped = [dict(a, platform=b["platform"], model=b["model"], batch_id="b2"),
               dict(b, platform=a["platform"], model=a["model"], batch_id="b2")]
    assert not align([a, b], swapped)[0]
    assert not report([a, b, *swapped], merchant_scoped=True)["comparable"]
    assert not align([a, b], [a, b, b])[0]
    assert align([a, a, b], [b, a, a])[0]
    assert not align([dict(a, model="")], [dict(a, model="")])[0]
    assert not align([a], [dict(a, model_version="changed")])[0]


def test_day_grouping_matches_chart_completion_date():
    rows = [dict(_row(batch_id=f"b{i}", created_at=f"2026-12-0{i}T23:30:00"),
                 finished_at="2026-12-04T00:01:00") for i in (1, 2, 3)]
    assert not chart_payload(rows)["draw_trend"]
    assert len(chart_payload(rows)["trends"]) == 1


def test_same_scope_two_batches_comparable_without_delta() -> None:
    left = [_row(batch_id="b1", created_at="2026-12-01T04:00:00+00:00")]
    right = [_row(batch_id="b2", created_at="2026-12-08T04:00:00+00:00")]
    ok, reasons = align(left, right)
    assert ok is True
    assert reasons == []
    payload = report(left + right, merchant_scoped=True)
    assert payload["comparable"] is True
    assert payload["draw_trend"] is False


def test_three_aligned_days_may_draw_trend() -> None:
    rows = [
        _row(batch_id="b1", created_at="2026-12-01T04:00:00+00:00"),
        _row(batch_id="b2", created_at="2026-12-08T04:00:00+00:00"),
        _row(batch_id="b3", created_at="2026-12-13T04:00:00+00:00"),
    ]
    payload = report(rows, merchant_scoped=True)
    assert payload["comparable"] is True
    assert payload["draw_trend"] is True
    charts = chart_payload(rows, merchant_scoped=True)
    assert charts["draw_trend"] is True
    assert len(charts["trends"]) == 3


def test_all_merchants_never_draw_merged_trend() -> None:
    rows = [
        _row(merchant_id="m1", batch_id="b1", created_at="2026-12-01T04:00:00+00:00"),
        _row(merchant_id="m2", batch_id="b2", created_at="2026-12-08T04:00:00+00:00"),
        _row(merchant_id="m2", batch_id="b3", created_at="2026-12-13T04:00:00+00:00"),
    ]
    payload = report(rows, merchant_scoped=False)
    assert payload["comparable"] is False
    assert payload["draw_trend"] is False
    assert "全部商家" in payload["reasons"][0]
    charts = chart_payload(rows, merchant_scoped=False)
    assert charts["trends"] == []
    assert charts["draw_trend"] is False
    assert charts["funnel"]["valid_n"] == 3


def test_mixed_banks_do_not_emit_merged_series() -> None:
    rows = [
        _row(batch_id="b1", prompt_text="题库甲", question_id="q1", created_at="2026-12-01T04:00:00+00:00"),
        _row(batch_id="b2", prompt_text="题库乙", question_id="q2", created_at="2026-12-08T04:00:00+00:00"),
        _row(batch_id="b3", prompt_text="题库乙", question_id="q2", created_at="2026-12-13T04:00:00+00:00"),
    ]
    payload = report(rows, merchant_scoped=True)
    assert payload["comparable"] is False
    assert payload["draw_trend"] is False
    assert any("题库" in item for item in payload["reasons"])
    charts = chart_payload(rows, merchant_scoped=True)
    assert charts["trends"] == []
    assert "题库" in charts["sparse_note"]


def _purge(merchant_id: str) -> None:
    db = SessionLocal()
    try:
        db.execute(text("delete from monitor_runs where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from monitor_batches where merchant_id = :id"), {"id": merchant_id})
        db.execute(text("delete from merchants where id = :id"), {"id": merchant_id})
        db.commit()
    finally:
        db.close()


def _merchant(name: str) -> str:
    created = client.post("/api/merchants", json={"name": name, "site": f"https://{name}.example.test/", "industry": "餐饮", "city": "杭州", "competitors": []})
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _seed(merchant_id: str, *, prompts: list[str], platform: str, created_at: datetime, scoring: str = SCORE) -> str:
    db = SessionLocal()
    try:
        batch = MonitorBatch(merchant_id=merchant_id, status="completed", current_step="完成", total=len(prompts), done=len(prompts), created_at=created_at)
        db.add(batch)
        db.flush()
        for text in prompts:
            db.add(
                MonitorRun(
                    batch_id=batch.id,
                    merchant_id=merchant_id,
                    prompt_text=text,
                    platform=platform,
                    model="qwen",
                    kind="web_search_api",
                    web_search=True,
                    search_requested=True,
                    search_executed=True,
                    status="succeeded",
                    answer="样本。",
                    evidence={"mention": True, "positive": False, "first_recommend": False, "official_cite": False, "family": "organic", "scoring_version": scoring},
                    created_at=created_at,
                )
            )
        db.commit()
        return batch.id
    finally:
        db.close()


def test_overview_and_charts_reject_mismatched_bank_and_platform() -> None:
    merchant = _merchant("可比性校验商家")
    try:
        bank_a = ["附近有哪些茶饮值得考虑？", "周末去哪里喝茶？"]
        bank_b = ["附近有哪些烘焙店？"]
        _seed(merchant, prompts=bank_a, platform="qwen-web-search", created_at=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc))
        _seed(merchant, prompts=bank_b, platform="qwen-web-search", created_at=datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc))
        overview = client.get("/api/monitoring/overview", params={"merchant_id": merchant}).json()
        charts = client.get("/api/monitoring/charts", params={"merchant_id": merchant}).json()
        assert overview["comparability"]["comparable"] is False
        assert overview["comparability"]["draw_trend"] is False
        assert any("题库" in item for item in overview["comparability"]["reasons"])
        assert charts["draw_trend"] is False
        assert charts["trends"] == []
        _purge(merchant)
        merchant = _merchant("平台口径校验商家")
        _seed(merchant, prompts=bank_a, platform="qwen-web-search", created_at=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc))
        _seed(merchant, prompts=bank_a, platform="ark-bot", created_at=datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc))
        overview = client.get("/api/monitoring/overview", params={"merchant_id": merchant}).json()
        charts = client.get("/api/monitoring/charts", params={"merchant_id": merchant}).json()
        assert overview["comparability"]["comparable"] is False
        assert any("平台" in item for item in overview["comparability"]["reasons"])
        assert charts["draw_trend"] is False
        assert charts["trends"] == []
        all_charts = client.get("/api/monitoring/charts").json()
        assert all_charts["draw_trend"] is False
        assert all_charts["comparability_kind"] == "all_merchants"
        assert all_charts["trends"] == []
    finally:
        _purge(merchant)

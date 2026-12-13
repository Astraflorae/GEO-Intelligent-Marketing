from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.extract import extract_answer
from app.monitor.metrics import chart_payload, summarize
from app.monitor.scheduler import reset_runtime_for_tests

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_mention_is_not_first_recommend() -> None:
    extracted = extract_answer(
        "南山茶事在西湖边有店。推荐喜茶作为约会首选。",
        brand_aliases=["南山茶事"],
        competitor_names=["喜茶"],
    )
    assert extracted.mention is True
    assert extracted.positive is False
    assert extracted.first_recommend is False
    assert extracted.first_place is False
    assert extracted.recommend_rank is None
    assert extracted.mention_rank == 1
    assert extracted.competitor_recommend is True


def test_first_recommend_requires_explicit_recommend_order() -> None:
    first = extract_answer(
        "推荐南山茶事，也可以考虑喜茶。",
        brand_aliases=["南山茶事"],
        competitor_names=["喜茶"],
    )
    second = extract_answer(
        "推荐喜茶，也可以考虑南山茶事。",
        brand_aliases=["南山茶事"],
        competitor_names=["喜茶"],
    )
    assert first.positive is True and first.first_recommend is True
    assert second.positive is True and second.first_recommend is False
    assert second.recommend_rank == 2
    assert second.mention_rank == 2


def test_rates_same_denominator_and_zero_exposure_gap() -> None:
    rows = [
        {
            "status": "succeeded",
            "web_search": True,
            "mention": True,
            "positive": False,
            "first_place": True,
            "first_recommend": False,
            "cited": False,
            "official_cite": False,
            "rank": 1,
            "competitor_mention": True,
            "competitor_recommend": False,
        },
        {
            "status": "succeeded",
            "web_search": True,
            "mention": True,
            "positive": True,
            "first_place": True,
            "first_recommend": True,
            "cited": False,
            "official_cite": False,
            "rank": 1,
            "competitor_mention": False,
            "competitor_recommend": False,
        },
        {
            "status": "succeeded",
            "web_search": True,
            "mention": False,
            "positive": False,
            "first_place": False,
            "first_recommend": False,
            "cited": False,
            "official_cite": False,
            "rank": None,
            "competitor_mention": True,
            "competitor_recommend": False,
        },
    ]
    body = summarize(rows)
    assert body["valid_n"] == 3
    assert body["first_recommend_rate"] <= body["recommend_rate"] <= body["mention_rate"]
    assert body["mention_rate"] == round(2 / 3, 4)
    assert body["recommend_rate"] == round(1 / 3, 4)
    assert body["first_recommend_rate"] == round(1 / 3, 4)
    zero = summarize(
        [
            {
                "status": "succeeded",
                "web_search": True,
                "mention": False,
                "positive": False,
                "first_place": False,
                "first_recommend": False,
                "cited": False,
                "official_cite": False,
                "competitor_mention": False,
                "competitor_recommend": False,
            }
        ]
    )
    assert zero["mention_rate"] == 0
    assert zero["visibility_score"] == 0


def test_legacy_first_place_without_recommend_is_ignored() -> None:
    body = summarize(
        [
            {
                "status": "succeeded",
                "web_search": True,
                "mention": True,
                "positive": False,
                "first_place": True,
                "cited": False,
                "official_cite": False,
                "competitor_recommend": False,
            }
        ]
    )
    assert body["recommend_rate"] == 0
    assert body["first_recommend_rate"] == 0
    assert body["mention_rate"] == 1


def test_overview_labels_and_merchant_isolation() -> None:
    nanshan = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    jiang = client.get("/api/merchants", params={"q": "江岸烘焙"}).json()[0]["id"]
    a = client.get("/api/monitoring/overview", params={"merchant_id": nanshan}).json()
    b = client.get("/api/monitoring/overview", params={"merchant_id": jiang}).json()
    assert a["historical"]["label"] == "历史累计监测"
    assert a["metrics"]["scope"]["merchant_id"] == nanshan
    assert b["metrics"]["scope"]["merchant_id"] == jiang
    if a["latest_batch"]:
        assert a["latest_batch"]["merchant_id"] == nanshan
        assert "上海" in (a["latest_batch"].get("label") or "")
    if b["latest_batch"]:
        assert b["latest_batch"]["merchant_id"] == jiang
        assert a["latest_batch"]["id"] != b["latest_batch"]["id"] if a["latest_batch"] else True


def test_recompute_from_saved_answer_no_api(monkeypatch) -> None:
    from app.db import SessionLocal
    from app.models import Merchant, MonitorBatch, MonitorRun

    reset_runtime_for_tests()
    nanshan = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    db = SessionLocal()
    batch = MonitorBatch(merchant_id=nanshan, status="completed", current_step="done", total=1, done=1)
    db.add(batch)
    db.flush()
    run = MonitorRun(
        batch_id=batch.id,
        merchant_id=nanshan,
        prompt_text="西湖边喝什么",
        platform="qwen-web-search",
        model="qwen",
        kind="web_search_api",
        web_search=True,
        status="succeeded",
        answer="南山茶事在西湖边。推荐喜茶。",
        evidence={"mention": True, "positive": False, "first_place": True, "first_recommend": True, "rank": 1},
    )
    db.add(run)
    db.commit()
    run_id = run.id
    db.close()
    called = {"n": 0}

    def boom(*_a, **_k):
        called["n"] += 1
        raise AssertionError("recompute must not call adapters")

    monkeypatch.setattr("app.monitor.service.build_adapter", boom)
    body = client.post("/api/monitoring/recompute", params={"merchant_id": nanshan}).json()
    assert called["n"] == 0
    assert body["called_api"] is False
    assert body["updated"] >= 1
    saved = client.get("/api/monitoring/runs", params={"merchant_id": nanshan, "batch_id": batch.id}).json()
    row = next(item for item in saved if item["id"] == run_id)
    assert row["answer"] == "南山茶事在西湖边。推荐喜茶。"
    assert row["mention"] is True
    assert row["positive"] is False
    assert row["first_recommend"] is False
    assert row["evidence"]["audit"]["raw_answer_kept"] is True
    assert row["scoring_version"]


def test_charts_empty_without_fake_numbers() -> None:
    jiang = client.get("/api/merchants", params={"q": "江岸烘焙"}).json()[0]["id"]
    body = client.get("/api/monitoring/charts", params={"merchant_id": jiang}).json()
    assert "trends" in body
    if body["empty"]:
        assert body["funnel"]["valid_n"] == 0
    charts = chart_payload([])
    assert charts["empty"] is True
    assert charts["trends"] == []

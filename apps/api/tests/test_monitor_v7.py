from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.adapters import StubAdapter, build_adapter
from app.monitor.catalog import KIND_CONSUMER, KIND_PLAIN, KIND_WEB_API, platform_by_id
from app.monitor.extract import extract_answer
from app.monitor.metrics import summarize
from app.monitor.questions import generate_questions

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_catalog_distinguishes_plain_web_and_consumer() -> None:
    assert platform_by_id("deepseek-chat").kind == KIND_PLAIN
    assert platform_by_id("deepseek-chat").web_search is False
    assert platform_by_id("openai-web-search").kind == KIND_WEB_API
    assert platform_by_id("perplexity-sonar").kind == KIND_CONSUMER
    paid = build_adapter("perplexity-sonar")
    result = paid.search("杭州有哪些茶饮值得去？")
    assert result.status == "unconfigured"
    assert result.answer == ""
    assert result.raw.get("stub") is True
    assert "编造" not in result.error or "没有编造" in result.error


def test_plain_llm_is_not_web_search() -> None:
    spec = platform_by_id("deepseek-chat")
    stub = StubAdapter(spec, "test")
    result = stub.search("附近茶饮")
    assert result.web_search is False
    assert result.kind == KIND_PLAIN


def test_generate_emphasis_omits_merchant_name() -> None:
    rows = generate_questions(
        industry="餐饮",
        location="杭州",
        audience="约会",
        product="果茶",
        brand="南山茶事",
        include_brand=False,
    )
    assert rows
    assert all("南山茶事" not in str(row["text"]) for row in rows)
    types = {row["question_type"] for row in rows}
    assert types == {"industry_rec", "geo_rec", "product_rec", "competitor", "decision"}


def test_alias_extraction_order_not_naive_substring() -> None:
    text = "可以考虑喜茶，其次是奈雪的茶。不建议去随便奶茶。"
    extracted = extract_answer(
        text,
        brand_aliases=["奈雪的茶", "奈雪", "Nayuki"],
        competitor_names=["喜茶", "茶"],
    )
    names = [item.name for item in extracted.brands]
    assert names[0] == "喜茶"
    assert "奈雪的茶" in names
    assert "茶" not in names
    assert extracted.mention is True
    assert extracted.first_place is False
    assert extracted.rank == 2
    assert extracted.competitor_mention is True
    assert extracted.competitor_recommend is True


def test_metrics_ignore_failed_as_not_recommended() -> None:
    rows = [
        {"status": "succeeded", "mention": True, "positive": True, "negative": False, "first_place": True, "cited": True, "rank": 1, "competitor_mention": False, "competitor_recommend": False},
        {"status": "failed", "mention": False, "positive": False, "negative": False, "first_place": False, "cited": False, "rank": None, "competitor_mention": False, "competitor_recommend": False},
        {"status": "unconfigured", "mention": False, "positive": False, "negative": False, "first_place": False, "cited": False, "rank": None, "competitor_mention": False, "competitor_recommend": False},
        {"status": "succeeded", "mention": True, "positive": False, "negative": True, "first_place": False, "cited": False, "rank": 3, "competitor_mention": True, "competitor_recommend": False},
    ]
    body = summarize(rows)
    assert body["valid_n"] == 2
    assert body["failed_n"] == 2
    assert body["recommend_n"] == 1
    assert body["recommend_rate"] == 0.5
    assert body["mention_rate"] == 1.0
    assert body["success_rate"] == 0.5
    assert body["visibility_score"] is not None


def _merchant() -> str:
    response = client.get("/api/merchants", params={"q": "南山茶事"})
    assert response.status_code == 200
    return response.json()[0]["id"]


def test_platforms_endpoint_and_unconfigured_batch() -> None:
    platforms = client.get("/api/monitoring/platforms")
    assert platforms.status_code == 200
    body = platforms.json()
    assert {item["id"] for item in body} >= {"deepseek-chat", "perplexity-sonar", "tavily-search"}
    assert all("kind" in item for item in body)
    merchant_id = _merchant()
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "audience": "家庭", "product": "茶点", "location": "杭州", "include_brand": False},
    )
    assert generated.status_code == 200
    questions = generated.json()
    assert all("南山茶事" not in item["text"] for item in questions)
    aliases = client.put("/api/monitoring/aliases", json={"merchant_id": merchant_id, "aliases": ["南山", "Nanshan Tea"]})
    assert aliases.status_code == 200
    assert "南山茶事" in aliases.json()
    experiment = client.post(
        "/api/monitoring/experiments",
        json={"merchant_id": merchant_id, "name": "v7-fixture", "question_version": "1", "model": "", "params": {"temp": 0}},
    )
    assert experiment.status_code == 201
    batch = client.post(
        "/api/monitoring/batches",
        json={
            "merchant_id": merchant_id,
            "question_ids": [questions[0]["id"]],
            "platforms": ["perplexity-sonar"],
            "experiment_id": experiment.json()["id"],
        },
    )
    assert batch.status_code == 201
    batch_id = batch.json()["id"]
    detail = client.get(f"/api/monitoring/batches/{batch_id}")
    assert detail.status_code == 200
    # stub adapter is sync in worker thread; poll a few times
    import time

    payload = detail.json()
    for _ in range(40):
        if payload["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)
        payload = client.get(f"/api/monitoring/batches/{batch_id}").json()
    runs = payload.get("runs") or client.get("/api/monitoring/runs", params={"batch_id": batch_id}).json()
    assert runs
    assert runs[0]["status"] == "unconfigured"
    assert runs[0]["answer"] == ""
    assert runs[0]["web_search"] is True
    metrics = payload["metrics"]
    assert metrics["valid_n"] == 0
    assert metrics["failed_n"] >= 1
    exported = client.get("/api/monitoring/export", params={"fmt": "json", "experiment_id": experiment.json()["id"]})
    assert exported.status_code == 200
    assert exported.json()["runs"]


def test_task_uses_real_platform_ids() -> None:
    merchant_id = _merchant()
    created = client.post(
        "/api/monitoring/tasks",
        json={
            "merchant_id": merchant_id,
            "task_name": "V7 题组",
            "description": "真实平台 id",
            "prompts": ["杭州有哪些茶饮值得去？"],
            "platforms": ["deepseek-chat", "tavily-search"],
        },
    )
    assert created.status_code == 201
    task_id = created.json()["id"]
    try:
        listed = client.get("/api/monitoring/questions", params={"task_id": task_id})
        assert listed.status_code == 200
        assert listed.json()
        rejected = client.post(
            "/api/monitoring/tasks",
            json={"merchant_id": merchant_id, "task_name": "坏平台", "prompts": ["问"], "platforms": ["示意模型 A"]},
        )
        assert rejected.status_code == 422
    finally:
        client.delete(f"/api/monitoring/tasks/{task_id}")

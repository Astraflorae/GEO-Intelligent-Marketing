from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.adapters import StubAdapter, build_adapter
from app.monitor.catalog import KIND_CONSUMER, KIND_PLAIN, KIND_WEB_API, platform_by_id
from app.monitor.extract import extract_answer
from app.monitor.metrics import summarize
from app.monitor.adapters import admit_platforms, describe_platforms
from app.monitor.questions import dedupe, generate_questions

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
    assert {"industry_rec", "geo_rec", "product_rec", "competitor", "decision"} <= types


def test_never_splices_placeholders_and_dedupes() -> None:
    rows = generate_questions(
        industry="餐饮",
        location="未填写",
        audience="普通消费者",
        product="主力产品",
        brand="南山茶事",
        include_brand=False,
    )
    blob = " ".join(str(row["text"]) for row in rows)
    assert "未填写" not in blob
    assert "主力产品" not in blob
    brand_rows = generate_questions(
        industry="餐饮",
        location="杭州",
        audience="",
        product="",
        brand="南山茶事",
        include_brand=True,
        family="brand_direct",
    )
    assert brand_rows
    assert all(row["question_type"] == "brand" for row in brand_rows)
    assert all("南山茶事" in str(row["text"]) for row in brand_rows)
    collapsed = dedupe(
        [{"text": "杭州有哪些茶饮值得考虑？", "question_type": "industry_rec"}, {"text": "杭州有哪些茶饮值得考虑", "question_type": "industry_rec"}],
        existing=["杭州有哪些茶饮值得考虑？"],
    )
    assert collapsed == []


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
        {"status": "succeeded", "web_search": True, "mention": True, "positive": True, "negative": False, "first_place": True, "cited": True, "official_cite": True, "rank": 1, "competitor_mention": False, "competitor_recommend": False},
        {"status": "failed", "web_search": True, "mention": False, "positive": False, "negative": False, "first_place": False, "cited": False, "official_cite": False, "rank": None, "competitor_mention": False, "competitor_recommend": False},
        {"status": "unconfigured", "web_search": True, "mention": False, "positive": False, "negative": False, "first_place": False, "cited": False, "official_cite": False, "rank": None, "competitor_mention": False, "competitor_recommend": False},
        {"status": "succeeded", "web_search": True, "mention": True, "positive": False, "negative": True, "first_place": False, "cited": False, "official_cite": False, "rank": 3, "competitor_mention": True, "competitor_recommend": False},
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
    by_id = {item["id"]: item for item in body}
    assert by_id["deepseek-chat"]["offline_control"] is True
    assert by_id["deepseek-chat"]["live_eligible"] is False
    assert by_id["chatgpt-search-ui"]["availability"] == "unimplemented"
    assert by_id["perplexity-sonar"]["availability"] in {"connected", "needs_config"}
    merchant_id = _merchant()
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "audience": "家庭", "product": "茶点", "location": "杭州", "include_brand": False},
    )
    assert generated.status_code == 200
    questions = generated.json()
    assert questions
    assert all("南山茶事" not in item["text"] for item in questions)
    types = {item["question_type"] for item in questions}
    assert "brand" not in types
    again = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "audience": "家庭", "product": "茶点", "location": "杭州", "include_brand": False},
    )
    assert again.status_code == 200
    assert again.json() == []
    brand = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "family": "brand_direct", "include_brand": True},
    )
    assert brand.status_code == 200
    assert brand.json()
    assert all(item["include_brand_name"] for item in brand.json())
    cleared = client.post("/api/monitoring/questions/clear", params={"merchant_id": merchant_id})
    assert cleared.status_code == 200
    aliases = client.put("/api/monitoring/aliases", json={"merchant_id": merchant_id, "aliases": ["南山", "Nanshan Tea"]})
    assert aliases.status_code == 200
    experiment = client.post(
        "/api/monitoring/experiments",
        json={"merchant_id": merchant_id, "name": "v7-fixture", "question_version": "1", "model": "", "params": {"temp": 0}},
    )
    assert experiment.status_code == 201
    organic = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "include_brand": False},
    )
    qid = organic.json()[0]["id"]
    stubbed = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": [qid], "platforms": ["perplexity-sonar"], "experiment_id": experiment.json()["id"]},
    )
    assert stubbed.status_code == 422
    deepseek = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": [qid], "platforms": ["deepseek-chat"]},
    )
    assert deepseek.status_code == 422
    unimplemented = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": [qid], "platforms": ["chatgpt-search-ui"]},
    )
    assert unimplemented.status_code == 422
    _, _, error = admit_platforms(["perplexity-sonar"], include_offline_control=False)
    assert error
    rows = describe_platforms()
    assert {item["availability_label"] for item in rows} <= {"已连接", "需配置", "未实现"}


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

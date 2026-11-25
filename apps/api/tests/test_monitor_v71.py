from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.adapters import DashScopeNativeAdapter, build_adapter
from app.monitor.catalog import KIND_PLAIN, KIND_WEB_API, platform_by_id
from app.monitor.dashscope import cited_from_answer, parse_search_info, search_executed
from app.monitor.extract import extract_answer
from app.monitor.metrics import summarize
from app.monitor.questions import generate_questions

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_qwen_uses_separate_env_from_deepseek() -> None:
    chat = platform_by_id("qwen-chat")
    web = platform_by_id("qwen-web-search")
    assert chat.kind == KIND_PLAIN
    assert web.kind == KIND_WEB_API
    assert chat.env_keys == ("DASHSCOPE_API_KEY",)
    assert web.env_keys == ("DASHSCOPE_API_KEY",)
    assert "API_KEY" not in chat.env_keys
    assert web.paid is True
    assert "消费端" in web.note or "App" in web.note


def test_organic_questions_are_consumer_only() -> None:
    rows = generate_questions(
        industry="餐饮",
        location="杭州",
        audience="约会",
        product="果茶",
        brand="南山茶事",
        include_brand=False,
        kb_products=["南山招牌奶茶知识库片段"],
    )
    blob = " ".join(str(row["text"]) for row in rows)
    assert "南山茶事" not in blob
    assert "知识库" not in blob
    assert "南山招牌" not in blob


def test_official_cite_uses_search_info_not_body_urls() -> None:
    extracted = extract_answer(
        "可以考虑南山茶事[1]。官网见 https://example.com/other",
        brand_aliases=["南山茶事"],
        competitor_names=["喜茶"],
        citation_payload=[],
        cited_urls=["https://nanshancha.com/menu"],
        search_sources=[{"index": 1, "url": "https://nanshancha.com/menu", "title": "南山茶事"}],
        merchant_site="https://nanshancha.com",
    )
    assert extracted.official_cite is True


def test_metrics_never_mix_web_and_offline() -> None:
    rows = [
        {"status": "succeeded", "web_search": True, "mention": True, "positive": True, "first_place": True, "cited": True, "official_cite": True, "rank": 1, "competitor_mention": False, "competitor_recommend": False},
        {"status": "succeeded", "web_search": False, "mention": False, "positive": False, "first_place": False, "cited": False, "official_cite": False, "rank": None, "competitor_mention": True, "competitor_recommend": True},
    ]
    body = summarize(rows)
    assert body["mixed"] is False
    assert body["web"]["valid_n"] == 1
    assert body["offline"]["valid_n"] == 1
    assert body["mention_rate"] == 1.0
    assert body["offline"]["mention_rate"] == 0.0
    assert body["visibility_score"] == body["web"]["visibility_score"]
    assert body["offline"]["competitor_recommend_rate"] == 1.0


def test_connection_test_does_not_call_paid_api() -> None:
    response = client.post("/api/monitoring/connection-test", json={"platform": "qwen-web-search", "live": False})
    assert response.status_code == 200
    body = response.json()
    assert body["called"] is False
    assert body["live"] is False
    assert body["not_consumer_qwen_app"] is True
    assert body["protocol"] == "dashscope-native"
    assert "DASHSCOPE" in body["note"] or "环境变量" in body["note"]


def test_unconfigured_qwen_web_cannot_enter_queue() -> None:
    merchant_id = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "include_brand": False},
    )
    assert generated.status_code == 200
    questions = generated.json() or client.get("/api/monitoring/questions", params={"merchant_id": merchant_id}).json()
    qid = questions[0]["id"]
    blocked = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": [qid], "platforms": ["qwen-web-search"]},
    )
    assert blocked.status_code == 422


def test_dashscope_native_payload_and_search_info(monkeypatch) -> None:
    spec = platform_by_id("qwen-web-search")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    monkeypatch.setenv("DASHSCOPE_MODEL", "qwen-plus")
    monkeypatch.setenv("DASHSCOPE_REGION", "cn-beijing")
    monkeypatch.setenv("DASHSCOPE_SEARCH_STRATEGY", "turbo")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    adapter = DashScopeNativeAdapter(spec, enable_search=True)

    captured = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "request_id": "req-1",
                "model": "qwen-plus",
                "output": {
                    "choices": [{"message": {"content": "杭州有茶饮可选，南山茶事值得去[1]。", "role": "assistant"}}],
                    "search_info": {
                        "search_results": [
                            {"index": 1, "title": "南山茶事", "url": "https://nanshancha.com/shop", "site_name": "官网"}
                        ]
                    },
                },
                "usage": {"input_tokens": 200, "output_tokens": 40, "plugins": {"search": {"count": 1}}},
            }

    def fake_post(url, headers=None, json=None, timeout=None, trust_env=None):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return FakeResp()

    with patch("app.monitor.adapters.httpx.post", fake_post):
        result = adapter.search("杭州有哪些茶饮值得去？")
    assert "compatible-mode" not in captured["url"]
    assert captured["url"].endswith("/services/aigc/text-generation/generation")
    params = captured["json"]["parameters"]
    assert params["enable_search"] is True
    assert params["search_options"]["enable_source"] is True
    assert params["search_options"]["enable_citation"] is True
    assert result.search_requested is True
    assert result.search_executed is True
    assert result.search_sources[0]["url"] == "https://nanshancha.com/shop"
    assert result.cited_urls == ["https://nanshancha.com/shop"]
    assert result.raw.get("not_consumer_qwen_app") is True
    intent_only = parse_search_info({"output": {"search_info": {"search_results": []}}})
    assert search_executed(intent_only, 1) is False
    assert cited_from_answer("见[1]", [{"index": 1, "url": "https://a.example"}]) == ["https://a.example"]


def test_same_model_offline_control_omits_search(monkeypatch) -> None:
    spec = platform_by_id("qwen-chat")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    adapter = DashScopeNativeAdapter(spec, enable_search=False)
    captured = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "model": "qwen-plus",
                "output": {"choices": [{"message": {"content": "根据训练数据。"}}]},
                "usage": {"input_tokens": 10, "output_tokens": 8},
            }

    def fake_post(url, headers=None, json=None, timeout=None, trust_env=None):
        captured["json"] = json
        return FakeResp()

    with patch("app.monitor.adapters.httpx.post", fake_post):
        result = adapter.search("杭州有哪些茶饮值得去？")
    assert "enable_search" not in captured["json"]["parameters"]
    assert result.search_requested is False
    assert result.search_executed is False
    assert result.search_sources == []
    assert result.web_search is False


def test_never_fakes_web_search_without_key() -> None:
    result = build_adapter("qwen-web-search").search("杭州天气")
    assert result.status == "unconfigured"
    assert result.answer == ""
    assert result.raw.get("stub") is True

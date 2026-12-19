"""V7.2 Doubao Ark Responses + official web_search. Labeled fixtures, no live paid calls."""

from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.adapters import ArkResponsesAdapter, build_adapter
from app.monitor.ark import parse_answer, parse_citations, parse_usage, parse_web_search_calls, search_executed
from app.monitor.catalog import KIND_PLAIN, KIND_WEB_API, platform_by_id
from app.monitor.metrics import paired_compare, summarize

client = TestClient(app)

# Labeled official Responses API shape (docs/ark/web-search). Not a live payload.
FIXTURE_RESPONSES_WEB = {
    "_label": "official-ark-responses-web-search",
    "id": "resp_fixture_v72",
    "object": "response",
    "model": "doubao-seed-2-1-lite-260915",
    "status": "completed",
    "output": [
        {"id": "rs_1", "type": "reasoning", "status": "completed", "summary": []},
        {
            "id": "ws_1",
            "type": "web_search_call",
            "status": "completed",
            "action": {"type": "search", "query": "杭州茶饮", "queries": ["杭州茶饮"]},
        },
        {
            "id": "msg_1",
            "type": "message",
            "status": "completed",
            "role": "assistant",
            "content": [
                {
                    "type": "output_text",
                    "text": "杭州可以考虑南山茶事。",
                    "annotations": [
                        {
                            "type": "url_citation",
                            "title": "南山茶事",
                            "url": "https://nanshancha.com/shop",
                            "site_name": "官网",
                        }
                    ],
                }
            ],
        },
    ],
    "usage": {
        "input_tokens": 800,
        "output_tokens": 40,
        "tool_usage": {"web_search": 1},
        "tool_usage_details": {"web_search": {"doubao": 1}},
    },
}

FIXTURE_RESPONSES_OFFLINE = {
    "_label": "official-ark-responses-offline",
    "id": "resp_fixture_offline",
    "model": "doubao-seed-2-1-lite-260915",
    "output": [
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "根据训练数据，杭州有多家茶饮。"}],
        }
    ],
    "usage": {"input_tokens": 20, "output_tokens": 12},
}


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_doubao_env_is_separate_from_deepseek_and_dashscope() -> None:
    chat = platform_by_id("doubao-chat")
    web = platform_by_id("doubao-web-search")
    assert chat.kind == KIND_PLAIN
    assert web.kind == KIND_WEB_API
    assert chat.env_keys == ("ARK_API_KEY",)
    assert web.env_keys == ("ARK_API_KEY",)
    assert "DASHSCOPE_API_KEY" not in web.env_keys
    assert "API_KEY" not in web.env_keys
    assert web.paid is True
    assert "App" in web.note


def test_connection_test_skips_paid_doubao() -> None:
    response = client.post("/api/monitoring/connection-test", json={"platform": "doubao-web-search", "live": False})
    assert response.status_code == 200
    body = response.json()
    assert body["called"] is False
    assert body["protocol"] == "ark-responses"
    assert body["not_consumer_doubao_app"] is True
    debug = client.post("/api/monitoring/connection-test", json={"platform": "doubao-web-search", "live": False, "debug": True})
    assert "ark" in debug.json()
    assert "ARK_API_KEY" not in str(debug.json()["ark"].get("key_masked") or "")


def test_unconfigured_doubao_cannot_queue() -> None:
    merchant_id = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "茶点", "include_brand": False},
    )
    qid = (generated.json() or client.get("/api/monitoring/questions", params={"merchant_id": merchant_id}).json())[0]["id"]
    blocked = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": [qid], "platforms": ["doubao-web-search"]},
    )
    assert blocked.status_code == 422


def test_responses_payload_and_citations(monkeypatch) -> None:
    spec = platform_by_id("doubao-web-search")
    monkeypatch.setenv("ARK_API_KEY", "ark-test-not-live")
    monkeypatch.setenv("ARK_MODEL", "doubao-seed-2-1-lite-260915")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.ark.settings", Settings())
    adapter = ArkResponsesAdapter(spec, enable_search=True)
    captured = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return FIXTURE_RESPONSES_WEB

    def fake_post(url, headers=None, json=None, timeout=None, trust_env=None):
        captured["url"] = url
        captured["json"] = json
        return FakeResp()

    with patch("app.monitor.adapters.httpx.post", fake_post):
        result = adapter.search("杭州有哪些茶饮值得去？")
    assert captured["url"].endswith("/responses")
    assert "chat/completions" not in captured["url"]
    tool = captured["json"]["tools"][0]
    assert tool == {"type": "web_search", "sources": ["doubao"]}
    assert result.search_requested is True
    assert result.search_executed is True
    assert result.search_call_count == 1
    assert result.cited_urls == ["https://nanshancha.com/shop"]
    assert result.protocol == "ark-responses"
    assert result.raw.get("not_consumer_doubao_app") is True
    assert parse_answer(FIXTURE_RESPONSES_WEB).startswith("杭州")
    assert parse_citations(FIXTURE_RESPONSES_WEB)[0]["url"] == "https://nanshancha.com/shop"
    prompt, completion, calls = parse_usage(FIXTURE_RESPONSES_WEB)
    assert (prompt, completion, calls) == (800, 40, 1)
    assert search_executed(calls=parse_web_search_calls(FIXTURE_RESPONSES_WEB), sources=[], search_call_count=1)


def test_offline_omits_web_search_tool(monkeypatch) -> None:
    spec = platform_by_id("doubao-chat")
    monkeypatch.setenv("ARK_API_KEY", "ark-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.ark.settings", Settings())
    adapter = ArkResponsesAdapter(spec, enable_search=False)
    captured = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return FIXTURE_RESPONSES_OFFLINE

    with patch("app.monitor.adapters.httpx.post", lambda *a, **k: captured.update(k) or FakeResp()):
        result = adapter.search("杭州有哪些茶饮值得去？")
    assert "tools" not in captured["json"]
    assert result.search_requested is False
    assert result.search_executed is False
    assert result.search_call_count == 0
    assert result.web_search is False


def test_never_fakes_doubao_without_key() -> None:
    result = build_adapter("doubao-web-search").search("杭州天气")
    assert result.status == "unconfigured"
    assert result.answer == ""
    assert result.raw.get("stub") is True


def test_paired_compare_requires_both_success() -> None:
    rows = [
        {"status": "succeeded", "platform": "qwen-web-search", "question_id": "q1", "prompt_text": "杭州茶饮", "mention": True, "web_search": True},
        {"status": "failed", "platform": "doubao-web-search", "question_id": "q1", "prompt_text": "杭州茶饮", "web_search": True},
        {"status": "succeeded", "platform": "qwen-web-search", "question_id": "q2", "prompt_text": "约会喝什么", "mention": True, "web_search": True},
        {"status": "succeeded", "platform": "doubao-web-search", "question_id": "q2", "prompt_text": "约会喝什么", "mention": False, "web_search": True},
    ]
    body = paired_compare(rows)
    assert body["paired_n"] == 1
    assert body["pairs"][0]["prompt_text"] == "约会喝什么"
    summary = summarize(rows)
    assert "qwen-web-search" in summary["platforms"]
    assert summary["platforms"]["qwen-web-search"]["valid_n"] == 2
    assert summary["platforms"]["doubao-web-search"]["failed_n"] == 1
    assert summary["platforms"]["doubao-web-search"]["valid_n"] == 1

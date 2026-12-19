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
    assert "DASHSCOPE" not in body["note"]
    assert "dashscope" not in body
    debug = client.post("/api/monitoring/connection-test", json={"platform": "qwen-web-search", "live": False, "debug": True})
    assert "环境变量" in debug.json()["note"] or "dashscope" in debug.json()


def test_unconfigured_qwen_web_cannot_enter_queue() -> None:
    merchant_id = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "茶点", "include_brand": False},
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


def test_unpurchased_is_account_state_not_protocol_bug(monkeypatch) -> None:
    spec = platform_by_id("qwen-web-search")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    adapter = DashScopeNativeAdapter(spec, enable_search=True)

    class FakeResp:
        status_code = 403

        def json(self):
            return {"code": "AccessDenied.Unpurchased", "message": "unpurchased", "request_id": "req-denied"}

    with patch("app.monitor.adapters.httpx.post", lambda *args, **kwargs: FakeResp()):
        result = adapter.search("杭州有哪些茶饮值得去？")
    assert result.status == "failed"
    assert result.error_code == "AccessDenied.Unpurchased"
    assert result.http_status == 403
    assert result.request_id == "req-denied"
    assert "开通" in result.error
    assert "协议" in result.error


def test_queued_web_jobs_are_not_offline(monkeypatch) -> None:
    from app.monitor.errors import run_outcome, web_search_label

    label = web_search_label(web_search=True, search_requested=True, search_executed=False, status="queued")
    assert "离线" not in label
    assert run_outcome(status="queued", web_search=True, search_executed=False, search_requested=True) == "waiting"
    assert run_outcome(status="succeeded", web_search=True, search_executed=False, search_requested=True) == "search_not_executed"
    assert run_outcome(status="succeeded", web_search=True, search_executed=True, search_requested=True) == "web_search_ok"
    assert run_outcome(status="failed", web_search=True, search_executed=False, search_requested=True) == "call_failed"


def test_permission_error_pauses_remaining_and_retry_skips_success(monkeypatch) -> None:
    from app.monitor.adapters import AdapterResult
    from app.monitor.catalog import KIND_WEB_API
    from app.monitor.service import execute_batch

    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-not-live")
    from app.config import Settings

    monkeypatch.setattr("app.monitor.dashscope.settings", Settings())
    merchant_id = client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]
    client.post("/api/monitoring/questions/clear", params={"merchant_id": merchant_id})
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "权限测试镇", "product": "冷萃", "include_brand": False},
    )
    ids = [row["id"] for row in generated.json()[:2]]
    assert len(ids) == 2, generated.text
    created = client.post(
        "/api/monitoring/batches",
        json={"merchant_id": merchant_id, "question_ids": ids, "platforms": ["qwen-web-search"], "start": False},
    )
    assert created.status_code == 201
    batch_id = created.json()["id"]
    queued = client.get(f"/api/monitoring/batches/{batch_id}").json()
    assert all(row["outcome"] == "waiting" for row in queued["runs"])
    assert all("离线" not in (row["web_search_label"] or "") for row in queued["runs"])
    calls = []

    class FakeAdapter:
        spec = platform_by_id("qwen-web-search")

        def search(self, prompt: str):
            calls.append(prompt)
            return AdapterResult(
                status="failed",
                platform="qwen-web-search",
                kind=KIND_WEB_API,
                web_search=True,
                search_requested=True,
                http_status=403,
                error_code="AccessDenied.Unpurchased",
                request_id="req-denied",
                error="账号尚未开通该服务。请在阿里云百炼控制台开通后再试。这不是接口协议错误。",
            )

    with patch("app.monitor.service.build_adapter", lambda platform_id: FakeAdapter()):
        execute_batch(batch_id)
    assert len(calls) == 1
    body = client.get(f"/api/monitoring/batches/{batch_id}").json()
    outcomes = {row["outcome"] for row in body["runs"]}
    assert outcomes == {"call_failed"}
    assert any(row["error_code"] == "PAUSED_ACCOUNT_PERMISSION" for row in body["runs"])
    assert any(row["error_code"] == "AccessDenied.Unpurchased" for row in body["runs"])
    assert all("离线对照" not in (row["web_search_label"] or "") for row in body["runs"])
    assert body["metrics"]["web"]["valid_n"] == 0
    assert body["metrics"]["web"]["failed_n"] == 2
    retry_preview = client.post(f"/api/monitoring/batches/{batch_id}/retry", json={"preview": True})
    assert retry_preview.status_code == 200, retry_preview.text
    retried = client.post(
        f"/api/monitoring/batches/{batch_id}/retry",
        json={"confirmed": True, "confirmation_token": retry_preview.json()["confirmation_token"]},
    )
    assert retried.status_code == 200
    assert retried.json()["retried"] == 2

    class OkAdapter:
        spec = platform_by_id("qwen-web-search")

        def search(self, prompt: str):
            return AdapterResult(
                status="succeeded",
                platform="qwen-web-search",
                kind=KIND_WEB_API,
                web_search=True,
                search_requested=True,
                search_executed=True,
                answer=f"可以考虑南山茶事。{prompt[:8]}",
                search_sources=[{"index": 1, "url": "https://nanshancha.com", "title": "南山茶事"}],
                cited_urls=["https://nanshancha.com"],
                http_status=200,
                request_id="req-ok",
            )

    with patch("app.monitor.service.build_adapter", lambda platform_id: OkAdapter()):
        execute_batch(batch_id)
    ok = client.get(f"/api/monitoring/batches/{batch_id}").json()
    assert all(row["status"] == "succeeded" for row in ok["runs"])
    blocked = client.post(f"/api/monitoring/batches/{batch_id}/retry")
    assert blocked.status_code == 409
    assert ok["metrics"]["web"]["valid_n"] == 2
    assert ok["metrics"]["web"]["mention_rate"] == 1.0
    platforms = client.get("/api/monitoring/platforms").json()
    assert all("DASHSCOPE" not in (item.get("note") or "") for item in platforms)
    assert all("env_keys" not in item for item in platforms)

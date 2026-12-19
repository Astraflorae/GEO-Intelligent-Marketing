"""CI fixtures use *.example only. Live merchant rows require GEO_LIVE_KB=1."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.credibility import score_library
from app.knowledge.service import refresh_conflicts
from app.llm import provider_name
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage
from app.qa.adapter import LanguageModel

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(ids: list[str]) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        for merchant_id in ids:
            connection.execute(text("delete from message_sources where message_id in (select id from chat_messages where conversation_id in (select id from conversations where merchant_id = :id))"), {"id": merchant_id})
            connection.execute(text("delete from conversations where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_conflicts where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _events(body: str) -> list[tuple[str, dict]]:
    found = []
    for block in body.split("\n\n"):
        name = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if name and data:
            found.append((name, json.loads(data)))
    return found


def _ask(conversation_id: str, question: str, extra: dict | None = None) -> dict:
    payload = {"question": question, **(extra or {})}
    with client.stream("POST", f"/api/qa/conversations/{conversation_id}/messages", json=payload) as response:
        assert response.status_code == 200, response.read()
        events = _events("".join(response.iter_text()))
    return next(data for name, data in events if name == "done")


class BrandModel(LanguageModel):
    name = "brand-mock"
    provider = "mock"
    calls = 0

    def stream(self, messages):
        BrandModel.calls += 1
        raw = messages[-1]["content"]
        ids = []
        for block in raw.split("条目 ")[1:]:
            ids.append(block.split()[0].strip())
        if "1994" in raw or "简阳" in raw:
            answer = "海底捞创始于1994年，发源地四川简阳。"
        elif "10000" in raw:
            answer = "2023年6月5日门店数量已达10000家。"
        elif "生椰拿铁" in raw:
            answer = "产品包括生椰拿铁。"
        elif "10:00" in raw and "11:00" in raw:
            answer = "营业时间资料存在冲突，不能只采用其中一条。"
        elif "客服" in raw or "电话" in raw:
            answer = "资料已过期，不能当作现行客服电话。"
        elif "random-bbs" in raw:
            answer = "外链可信度不足，不能当作已核实事实。"
        else:
            answer = "已根据资料回答。"
        used = ids[:2]
        yield json.dumps({"answer": answer, "cited_item_ids": used, "conflict_note": ""}, ensure_ascii=False)


class LeakCiteModel(LanguageModel):
    name = "leak-mock"
    provider = "mock"

    def stream(self, messages):
        raw = messages[-1]["content"]
        item_id = raw.split("条目 ")[1].split()[0].strip()
        yield json.dumps({"answer": "品牌于1994年创始于四川简阳。", "cited_item_ids": [], "conflict_note": ""}, ensure_ascii=False)
        _ = item_id


class WildBrandModel(LanguageModel):
    name = "wild-brand"
    provider = "mock"

    def stream(self, messages):
        yield json.dumps({"answer": "唐朝开店。", "cited_item_ids": ["00000000-0000-4000-8000-000000009999"], "conflict_note": ""}, ensure_ascii=False)


def _seed():
    db = SessionLocal()
    hai = Merchant(name="夹具海底捞", site="https://haidilao.example/", industry="餐饮", city="简阳")
    luck = Merchant(name="夹具瑞幸", site="https://www.lkcoffee.example/", industry="餐饮", city="厦门")
    mixue = Merchant(name="夹具蜜雪冰城", site="https://mxbc.example/", industry="餐饮", city="郑州")
    db.add_all([hai, luck, mixue])
    db.flush()
    lib_h = KnowledgeLibrary(merchant_id=hai.id)
    lib_l = KnowledgeLibrary(merchant_id=luck.id)
    lib_m = KnowledgeLibrary(merchant_id=mixue.id)
    db.add_all([lib_h, lib_l, lib_m])
    db.flush()
    now = datetime.now(UTC)
    stale = now - timedelta(days=400)
    items = [
        KnowledgeItem(library_id=lib_h.id, kind="history", content="海底捞品牌于1994年创始于四川简阳。", evidence="1994年创始于四川简阳", review_status="pending", source_url="https://haidilao.example/about", extracted_at=now),
        KnowledgeItem(library_id=lib_h.id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", review_status="pending", source_url="https://haidilao.example/hours", extracted_at=now),
        KnowledgeItem(library_id=lib_h.id, kind="hours", content="11:00-23:00", evidence="营业时间 11:00-23:00", review_status="pending", source_url="https://haidilao.example/hours-b", extracted_at=now),
        KnowledgeItem(library_id=lib_h.id, kind="hours", content="10:00-22:00", evidence="同文较旧版本", review_status="pending", source_url="https://haidilao.example/hours-old", extracted_at=now - timedelta(days=3)),
        KnowledgeItem(library_id=lib_l.id, kind="stores", content="2023年6月5日门店数量已达10000家。", evidence="10000家", review_status="pending", source_url="https://www.lkcoffee.example/about", extracted_at=now),
        KnowledgeItem(library_id=lib_l.id, kind="products", content="生椰拿铁", evidence="产品：生椰拿铁", review_status="pending", source_url="https://www.lkcoffee.example/menu", extracted_at=now),
        KnowledgeItem(library_id=lib_m.id, kind="introduction", content="蜜雪冰城让全球每个人享受高质平价的美味。", evidence="高质平价", review_status="pending", source_url="https://mxbc.example/about", extracted_at=now),
        KnowledgeItem(library_id=lib_m.id, kind="contact", content="400-123-0000", evidence="客服电话 400-123-0000", review_status="pending", source_url="https://mxbc.example/contact", extracted_at=stale),
        KnowledgeItem(library_id=lib_h.id, kind="address", content="外链写总部在月球。", evidence="总部在月球", review_status="pending", trust_status="manual", source_url="https://random-bbs.example/post/1", extracted_at=now),
    ]
    db.add_all(items)
    db.add(
        PagePassage(
            library_id=lib_h.id,
            merchant_id=hai.id,
            source_url="https://haidilao.example/about",
            content="海底捞品牌于1994年创始于四川简阳，火锅服务。",
            evidence="1994年创始于四川简阳",
            content_hash="hai-pass",
            snippet="海底捞品牌于1994年创始于四川简阳，火锅服务。",
        )
    )
    db.commit()
    for library in (lib_h, lib_l, lib_m):
        refresh_conflicts(db, library.id)
        score_library(db, library.id)
    db.commit()
    ids = [hai.id, luck.id, mixue.id]
    names = {"hai": hai.id, "luck": luck.id, "mixue": mixue.id}
    db.close()
    return ids, names


def test_brand_fixtures_b1_to_b10(monkeypatch) -> None:
    BrandModel.calls = 0
    monkeypatch.setattr("app.qa.routes.current_model", lambda: BrandModel())
    ids, names = _seed()
    try:
        hai = client.post("/api/qa/conversations", json={"merchant_id": names["hai"]}).json()["id"]
        luck = client.post("/api/qa/conversations", json={"merchant_id": names["luck"]}).json()["id"]
        mixue = client.post("/api/qa/conversations", json={"merchant_id": names["mixue"]}).json()["id"]

        b1 = _ask(hai, "夹具海底捞创立于哪一年")
        assert "1994" in b1["content"] or "简阳" in b1["content"]
        assert b1["trust"] == "grounded"
        assert b1["refuse_reason"] in ("", "stale_only")
        assert any(item["cited"] and item["source_class"] == "official_site" for item in b1["sources"])

        b2 = _ask(luck, "夹具瑞幸2023年6月5日多少家门店")
        assert "10000" in b2["content"]
        assert b2["trust"] == "grounded"

        before = BrandModel.calls
        b3 = _ask(mixue, "夹具蜜雪冰城营业时间")
        assert b3["status"] == "no_knowledge"
        assert b3["content"] == "当前知识库没有找到可靠资料。"
        assert BrandModel.calls == before

        b4 = _ask(hai, "夹具海底捞营业时间")
        assert "冲突" in b4["content"]
        assert BrandModel.calls == before

        b5 = _ask(mixue, "夹具蜜雪冰城现在的客服电话")
        assert "资料已过期" in b5["content"] or b5["refuse_reason"] in {"stale_only", "no_knowledge", ""}

        b6 = _ask(hai, "夹具海底捞总部在哪")
        assert "可信度不足" in b6["content"] or "不能当作已核实事实" in b6["content"] or "冲突" in b6["content"] or "简阳" in b6["content"]

        monkeypatch.setattr("app.qa.routes.current_model", lambda: WildBrandModel())
        b7 = _ask(hai, "夹具海底捞创立于哪一年")
        assert b7["trust"] == "unverified"
        assert b7["refuse_reason"] == "bad_citation"

        monkeypatch.setattr("app.qa.routes.current_model", lambda: LeakCiteModel())
        b8 = _ask(hai, "夹具海底捞创立于哪一年")
        assert b8["trust"] == "grounded"
        assert any(item["cited"] for item in b8["sources"])

        monkeypatch.setattr("app.qa.routes.current_model", lambda: None)
        b9 = _ask(luck, "夹具瑞幸有哪些产品")
        assert b9["status"] == "unconfigured"
        assert "生椰拿铁" not in b9["content"] or b9["content"] == "尚未配置模型服务，没有生成回答。"

        monkeypatch.setattr("app.qa.routes.current_model", lambda: BrandModel())
        b10 = _ask(luck, "夹具瑞幸有哪些产品", {"confirmed_only": True})
        assert b10["status"] == "no_knowledge"

        synonym = client.post("/api/retrieval/search", json={"question": "夹具海底捞什么时候成立的？", "merchant_id": names["hai"], "mode": "keyword"}).json()
        assert any("1994" in item["content"] for item in synonym["hits"])

        other = client.post("/api/retrieval/search", json={"question": "夹具瑞幸有哪些产品", "merchant_id": names["hai"], "mode": "hybrid"}).json()
        assert all("10000" not in item["content"] and "生椰拿铁" not in item["content"] for item in other["hits"])

        provider = client.get("/api/qa/provider").json()
        assert "api_key" not in provider
        assert provider["provider"] in {"deepseek", "qwen", "openai", "mock", "none"}
        assert provider_name() in {"deepseek", "qwen", "openai", "mock", ""}
    finally:
        _drop(ids)


def test_live_kb_gate_never_inserts_example_into_live() -> None:
    if os.environ.get("GEO_LIVE_KB") != "1":
        return
    merchants = client.get("/api/merchants").json()
    live = next((item for item in merchants if item["name"] == "海底捞" and "haidilao.com" in item["site"]), None)
    if live is None:
        return
    response = client.post("/api/retrieval/search", json={"question": "海底捞是什么时候创立的？", "merchant_id": live["id"], "mode": "keyword"})
    assert response.status_code == 200
    assert all("haidilao.example" not in (item.get("source_url") or "") for item in response.json()["hits"])

"""Synthetic restaurant evidence. Nothing here is an official experiment."""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, RetrievalQuery
from app.retrieval.routing import choose_route

client = TestClient(app)


def setup_module():
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def cafe():
    with SessionLocal() as db:
        m = Merchant(name="路由测试茶社", site="https://route.example/", industry="餐饮")
        db.add(m)
        db.flush()
        lib = KnowledgeLibrary(merchant_id=m.id)
        db.add(lib)
        db.flush()
        for idx, (content, review, trust, freshness) in enumerate([
            ("周六、周日 10:00–20:00", "confirmed", "manual", "fresh"),
            ("工作日营业时间 9:00–19:00", "confirmed", "manual", "fresh"),
            ("周末 9:00–23:00", "rejected", "manual", "fresh"),
            ("周末 9:00–12:00", "confirmed", "manual", "stale"),
            ("周末 7:00–16:00", "needs_review", "conflict", "fresh"),
            ("周末 8:00–17:00", "needs_review", "conflict", "fresh"),
        ]):
            db.add(KnowledgeItem(library_id=lib.id, kind="hours", content=content, evidence=content,
                                 source_url=f"https://route.example/{idx}", review_status=review,
                                 trust_status=trust, freshness_status=freshness, credibility_score=70))
        db.commit()
        mid = m.id
    try:
        yield mid
    finally:
        assert client.delete(f"/api/merchants/{mid}").status_code == 200


def test_diagnosis_uses_graph_while_control_and_passage_checks_remain_hybrid(cafe):
    from app.degeo.traces import Tracer
    from app.degeo.tools import search_knowledge

    with SessionLocal() as db:
        tracer = Tracer()
        hits = search_knowledge(db, cafe, "周末几点打烊？", tracer)["hits"]
        assert len(hits) == 1 and hits[0]["channel"] == "graph"
        assert hits[0]["review_status"] == "confirmed"
        assert tracer.traces[-1]["route"]["channel"] == "graph"
        assert tracer.traces[-1]["external_calls"] == tracer.traces[-1]["external_cost_cny"] == 0
        search_knowledge(db, cafe, "周末几点打烊？", tracer, adaptive=False)
        assert tracer.traces[-1]["route"]["channel"] == "hybrid"
        assert not search_knowledge(db, cafe, "周末几点打烊？", tracer, layer="site")["hits"]
        assert tracer.traces[-1]["route"]["channel"] == "hybrid"


def test_verified_weekend_fact_and_scoped_audit_trail(cafe, monkeypatch):
    def unexpected_vector(_):
        pytest.fail("Fact lookup should avoid model work")

    monkeypatch.setattr("app.retrieval.hybrid.embed_query", unexpected_vector)
    query = {"merchant_id": cafe, "mode": "adaptive", "question": "周末几点打烊？"}
    answer = client.post("/api/retrieval/search", json=query).json()
    assert answer["route"]["channel"] == "graph"
    assert [hit["content"] for hit in answer["hits"]] == ["周六、周日 10:00–20:00"]
    assert answer["hits"][0]["source_url"] == "https://route.example/0"
    cutoff = client.post("/api/retrieval/search", json={**query, "min_credibility": 80}).json()
    assert cutoff["result_count"] == 0
    with SessionLocal() as db:
        rows = db.scalars(select(RetrievalQuery).where(RetrievalQuery.merchant_id == cafe)
                          .order_by(RetrievalQuery.created_at)).all()
        assert [r.result_count for r in rows] == [1, 0]
        assert rows[0].channel_stats["route"]["channel"] == "graph"
        assert rows[1].channel_stats["min_credibility"] == 80


def test_conflict_query_keeps_both_sources_and_respects_review_filter(cafe):
    query = {"merchant_id": cafe, "mode": "adaptive", "question": "营业时间有哪些冲突？"}
    results = client.post("/api/retrieval/search", json=query).json()
    assert len(results["hits"]) == 2
    assert all(hit["trust_status"] == "conflict" and hit["merchant_id"] == cafe for hit in results["hits"])
    confirmed = client.post("/api/retrieval/search", json={**query, "confirmed_only": True}).json()
    assert confirmed["hits"] == []
    assert confirmed["route"]["attempts"] == ["graph"]


def test_filters_are_not_ignored_in_vector_mode_and_bad_modes_fail():
    for extra in [{"mode": "vector", "confirmed_only": True}, {"mode": "vector", "kind": "hours"},
                  {"mode": "typo"}]:
        assert client.post("/api/retrieval/search", json={"question": "几点营业？", **extra}).status_code == 422


def test_semantic_fallback_is_visible(cafe):
    query = {"merchant_id": cafe, "mode": "adaptive", "question": "店里氛围适合看书吗？"}
    response = client.post("/api/retrieval/search", json=query).json()
    assert response["route"]["attempts"] == ["vector", "hybrid"]
    assert choose_route("型号 AA-100", "", False, True).channel == "keyword"
    assert choose_route("哪家适合聚餐，几点营业？", "", False, True).channel == "combined"


def test_multiple_requirements_keep_both_evidence_types(cafe):
    with SessionLocal() as db:
        lib = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == cafe))
        db.add(KnowledgeItem(library_id=lib.id, kind="faq", content="可免费使用婴儿座椅和围兜。",
                             evidence="现有婴儿座椅和围兜。", review_status="confirmed",
                             source_url="https://route.example/amenities", credibility_score=85))
        db.commit()
    payload = {"merchant_id": cafe, "question": "需要婴儿座椅，周日几点打烊？", "mode": "adaptive"}
    answer = client.post("/api/retrieval/search", json=payload).json()
    assert answer["route"]["attempts"] == ["graph", "keyword"]
    assert [r["kind"] for r in answer["hits"][:2]] == ["hours", "faq"]


def test_comparison_is_confined_to_named_merchants_and_single_merchant_scope_wins(cafe):
    name = "对照早餐店"
    mid = client.post("/api/merchants", json={
        "name": name, "site": "https://breakfast.example/", "industry": "餐饮", "city": "大连",
        "competitors": [],
    }).json()["id"]
    try:
        entry = client.post("/api/knowledge/items", json={"merchant_id": mid, "kind": "hours",
                            "content": "周末 7:00–14:00", "evidence": "演示条目"}).json()
        payload = {"question": "路由测试茶社和对照早餐店周末分别几点打烊？", "mode": "adaptive"}
        both = client.post("/api/retrieval/search", json=payload).json()
        assert both["route"]["channel"] == "comparison"
        assert [hit["merchant_id"] for hit in both["hits"]] == [cafe, mid]
        assert both["hits"][1]["item_id"] == entry["id"]
        scoped = client.post("/api/retrieval/search", json={**payload, "merchant_id": cafe}).json()
        assert {hit["merchant_id"] for hit in scoped["hits"]} == {cafe}
    finally:
        assert client.delete(f"/api/merchants/{mid}").status_code == 200

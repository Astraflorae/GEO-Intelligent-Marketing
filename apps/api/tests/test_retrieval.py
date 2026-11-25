from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.reserved import KnowledgeWriter
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(merchant_ids: list[str]) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        for merchant_id in merchant_ids:
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _library(db, merchant: Merchant) -> KnowledgeLibrary:
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.flush()
    return library


def _item(db, library: KnowledgeLibrary, kind: str, content: str, evidence: str, review: str, url: str) -> KnowledgeItem:
    item = KnowledgeItem(
        library_id=library.id,
        kind=kind,
        content=content,
        evidence=evidence,
        review_status=review,
        trust_status="extracted",
        source_url=url,
    )
    db.add(item)
    db.flush()
    return item


def test_generation_boundary_stays_closed() -> None:
    try:
        KnowledgeWriter().draft("library", "品牌")
    except NotImplementedError as exc:
        assert "尚未实现" in str(exc)
        return
    raise AssertionError("generation returned text")


def test_fixed_questions_rank_real_rows_and_skip_rejected() -> None:
    db = SessionLocal()
    first = Merchant(name="见引诊所", site="https://retrieval-clinic.example/", industry="医疗", city="杭州")
    second = Merchant(name="另一茶社", site="https://retrieval-tea.example/", industry="餐饮", city="杭州")
    db.add_all([first, second])
    db.flush()
    first_library = _library(db, first)
    second_library = _library(db, second)
    history = _item(db, first_library, "history", "见引诊所创始于1998年，位于杭州。", "见引诊所创始于1998年，位于杭州。", "confirmed", "https://retrieval-clinic.example/about")
    history_pending = _item(db, first_library, "history", "见引诊所成立于1998年。", "见引诊所成立于1998年。", "pending", "https://retrieval-clinic.example/about")
    fluoride = _item(db, first_library, "products", "涂氟", "服务：涂氟", "pending", "https://retrieval-clinic.example/about")
    dental = _item(db, first_library, "products", "儿童齿科", "服务：儿童齿科", "pending", "https://retrieval-clinic.example/about")
    hours = _item(db, first_library, "hours", "09:00-18:00", "营业时间：09:00-18:00", "confirmed", "https://retrieval-clinic.example/about")
    address = _item(db, first_library, "address", "杭州市西湖区学院路18号", "地址：杭州市西湖区学院路18号", "needs_review", "https://retrieval-clinic.example/contact")
    rejected = _item(db, first_library, "contact", "0571-88881234", "电话：0571-88881234", "rejected", "https://retrieval-clinic.example/contact")
    other_history = _item(db, second_library, "history", "另一茶社创始于2001年。", "另一茶社创始于2001年。", "confirmed", "https://retrieval-tea.example/about")
    db.commit()
    ids = [first.id, second.id]
    db.close()
    questions = [
        ("见引诊所是什么时候创立的？", "", "", {history.id, history_pending.id}, {history.id}),
        ("见引诊所提供哪些服务？", "", "", {fluoride.id, dental.id}, {fluoride.id, dental.id}),
        ("什么时候创立的？", second.id, "", {other_history.id}, {other_history.id}),
        ("涂氟", first.id, "products", {fluoride.id}, {fluoride.id}),
        ("见引诊所的营业时间是什么？", "", "", {hours.id}, {hours.id}),
        ("见引诊所的星际航班时刻", "", "", set(), set()),
        ("0571-88881234", "", "", set(), set()),
        ("见引诊所的学院路18号在哪", "", "", {address.id}, {address.id}),
    ]
    relevant_hits = 0
    returned = 0
    relevant_total = 0
    try:
        for question, merchant_id, kind, relevant, top in questions:
            payload = {"question": question, "kind": kind, "mode": "keyword"}
            if merchant_id:
                payload["merchant_id"] = merchant_id
            response = client.post("/api/retrieval/search", json=payload)
            assert response.status_code == 200, response.text
            body = response.json()
            found = [item["item_id"] for item in body["hits"]]
            assert rejected.id not in found
            assert all(item["evidence"] and item["source_url"] and item["merchant_name"] for item in body["hits"])
            if not relevant:
                assert body["hits"] == []
                assert "没有与这个问题匹配的知识" in body["message"]
                assert body["message"].count("没有") < 4
                assert "没有生成答案" not in body["message"]
            else:
                assert set(found) >= relevant, (question, found, body["keywords"], body["hits"])
                assert found[0] in top, (question, found)
            if question == "见引诊所的学院路18号在哪":
                assert body["hits"][0]["review_status"] == "needs_review"
            relevant_hits += len(relevant & set(found))
            returned += len(found)
            relevant_total += len(relevant)
        again = client.post("/api/retrieval/search", json={"question": "见引诊所是什么时候创立的？", "mode": "keyword"}).json()
        first_pass = client.post("/api/retrieval/search", json={"question": "见引诊所是什么时候创立的？", "mode": "keyword"}).json()
        assert [item["item_id"] for item in again["hits"]] == [item["item_id"] for item in first_pass["hits"]]
        history_statuses = [item["review_status"] for item in again["hits"] if item["kind"] == "history"]
        assert history_statuses[0] == "confirmed"
        assert "pending" in history_statuses
        confirmed = client.post("/api/retrieval/search", json={"question": "见引诊所提供哪些服务？", "confirmed_only": True, "mode": "keyword"}).json()
        assert confirmed["hits"] == []
        precision = relevant_hits / returned
        recall = relevant_hits / relevant_total
        assert precision >= 0.8, precision
        assert recall == 1, recall
        history_rows = client.get("/api/retrieval/history").json()
        assert any(row["question"] == "见引诊所是什么时候创立的？" for row in history_rows)
    finally:
        _drop(ids)


def test_haidilao_history_comes_from_the_stored_library() -> None:
    import os

    if os.environ.get("GEO_LIVE_KB") != "1":
        return
    merchants = client.get("/api/merchants").json()
    merchant = next((item for item in merchants if item["name"] == "海底捞"), None)
    if merchant is None:
        return
    response = client.post("/api/retrieval/search", json={"question": "海底捞是什么时候创立的？", "merchant_id": merchant["id"]})
    assert response.status_code == 200
    body = response.json()
    history = [item for item in body["hits"] if item["kind"] == "history" and "1994" in item["content"]]
    assert history, body["hits"]
    assert history[0]["evidence"]
    assert history[0]["source_url"].startswith("https://www.haidilao.com")
    assert all(item["review_status"] != "rejected" for item in body["hits"])
    missing = client.post("/api/retrieval/search", json={"question": "海底捞的星际航班时刻表", "merchant_id": merchant["id"]})
    assert missing.json()["hits"] == []

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import CrawlJob, KnowledgeItem, KnowledgeLibrary, PagePassage

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from message_sources where item_id in (select id from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id))"), {"id": merchant_id})
        connection.execute(text("delete from conversations where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from crawl_jobs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_clearing_crawls_keeps_confirmed_knowledge_and_merchant_delete_respects_foreign_keys() -> None:
    created = client.post("/api/merchants", json={"name": "管理测试茶社", "site": "https://manage-tea.example/", "industry": "餐饮", "city": "杭州", "competitors": []})
    assert created.status_code == 201, created.text
    merchant_id = created.json()["id"]
    try:
        blocked = client.delete(f"/api/merchants/{merchant_id}")
        assert blocked.status_code == 204
        created = client.post("/api/merchants", json={"name": "管理测试茶社", "site": "https://manage-tea.example/", "industry": "餐饮", "city": "杭州", "competitors": []})
        merchant_id = created.json()["id"]
        db = SessionLocal()
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        item = KnowledgeItem(library_id=library.id, kind="history", content="管理测试茶社创立于2001年。", evidence="创立于2001年", review_status="confirmed", trust_status="extracted", source_url="https://manage-tea.example/about")
        job = CrawlJob(library_id=library.id, merchant_id=merchant_id, requested_url="https://manage-tea.example/", status="completed")
        db.add_all([item, job])
        db.flush()
        passage = PagePassage(library_id=library.id, merchant_id=merchant_id, source_url="https://manage-tea.example/about", content="管理测试茶社创立于2001年。", evidence="创立于2001年", content_hash="manage-tea-hash")
        db.add(passage)
        db.commit()
        item_id = item.id
        passage_id = passage.id
        job_id = job.id
        db.close()

        relations = client.get(f"/api/merchants/{merchant_id}/relations")
        assert relations.status_code == 200
        body = relations.json()
        assert body["confirmed_items"] == 1
        assert body["crawl_jobs"] == 1
        assert "知识库" in body["blockers"]
        denied = client.delete(f"/api/merchants/{merchant_id}")
        assert denied.status_code == 409
        assert "外键" in denied.json()["detail"] or "知识库" in denied.json()["detail"]

        denied_clear = client.post("/api/knowledge/library/clear", json={"merchant_id": merchant_id, "scope": "crawls"})
        assert denied_clear.status_code == 422
        cleared = client.post("/api/knowledge/library/clear", json={"merchant_id": merchant_id, "scope": "crawls", "confirm": "确认清空"})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["deleted_jobs"] == 1
        assert cleared.json()["kept_confirmed_items"] == 1
        db = SessionLocal()
        assert db.get(KnowledgeItem, item_id) is not None
        assert db.get(KnowledgeItem, item_id).review_status == "confirmed"
        assert db.get(PagePassage, passage_id) is not None
        assert db.get(CrawlJob, job_id) is None
        db.close()

        removed_items = client.post("/api/knowledge/library/clear", json={"merchant_id": merchant_id, "scope": "items", "confirm": "确认清空"})
        assert removed_items.status_code == 200
        assert removed_items.json()["deleted_items"] == 1
        db = SessionLocal()
        assert db.get(KnowledgeItem, item_id) is None
        assert db.get(PagePassage, passage_id) is not None
        db.close()

        removed_passages = client.post("/api/knowledge/library/clear", json={"merchant_id": merchant_id, "scope": "passages", "confirm": "确认清空"})
        assert removed_passages.status_code == 200
        assert removed_passages.json()["deleted_passages"] == 1

        still_blocked = client.delete(f"/api/merchants/{merchant_id}")
        assert still_blocked.status_code == 409
        emptied = client.post("/api/knowledge/library/clear", json={"merchant_id": merchant_id, "scope": "all", "confirm": "清空知识库"})
        assert emptied.status_code == 200
        assert emptied.json()["deleted_library"] is True
        deleted = client.delete(f"/api/merchants/{merchant_id}")
        assert deleted.status_code == 204
        missing = client.get(f"/api/merchants/{merchant_id}/relations")
        assert missing.status_code == 404
        merchant_id = ""
    finally:
        if merchant_id:
            _drop(merchant_id)


def test_message_delete_does_not_remove_knowledge() -> None:
    settings.llm_api_base_url = ""
    settings.llm_api_key = ""
    settings.llm_model_name = ""
    created = client.post("/api/merchants", json={"name": "消息测试茶社", "site": "https://message-tea.example/", "industry": "餐饮", "city": "杭州", "competitors": []})
    assert created.status_code == 201, created.text
    merchant_id = created.json()["id"]
    try:
        db = SessionLocal()
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        item = KnowledgeItem(library_id=library.id, kind="history", content="消息测试茶社创立于2002年。", evidence="创立于2002年", review_status="confirmed", trust_status="manual")
        db.add(item)
        db.commit()
        item_id = item.id
        before = db.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.id == item_id))
        db.close()
        conversation = client.post("/api/qa/conversations", json={"merchant_id": merchant_id})
        assert conversation.status_code == 201
        conversation_id = conversation.json()["id"]
        with client.stream("POST", f"/api/qa/conversations/{conversation_id}/messages", json={"question": "消息测试茶社什么时候创立的"}) as response:
            assert response.status_code == 200
            response.read()
        loaded = client.get(f"/api/qa/conversations/{conversation_id}")
        messages = loaded.json()["messages"]
        assert messages
        removed = client.delete(f"/api/qa/messages/{messages[0]['id']}")
        assert removed.status_code == 204
        again = client.get(f"/api/qa/conversations/{conversation_id}")
        assert len(again.json()["messages"]) == len(messages) - 1
        db = SessionLocal()
        assert db.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.id == item_id)) == before
        db.close()
        client.delete(f"/api/qa/conversations/{conversation_id}")
    finally:
        _drop(merchant_id)

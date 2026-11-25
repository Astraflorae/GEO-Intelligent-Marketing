from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Conversation, CrawledPage, CrawlJob, DiagnosisReport, KnowledgeItem, KnowledgeLibrary, Merchant, MonitoringTask, PagePassage, RetrievalQuery

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from conversations where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("update knowledge_items set conflict_group_id = null where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_conflicts where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_clear_confirm_and_isolation() -> None:
    a = client.post("/api/merchants", json={"name": "清空甲", "site": "https://clear-a.example/", "industry": "餐饮", "city": "杭州", "competitors": []}).json()
    b = client.post("/api/merchants", json={"name": "清空乙", "site": "https://clear-b.example/", "industry": "餐饮", "city": "杭州", "competitors": []}).json()
    ids = [a["id"], b["id"]]
    try:
        db = SessionLocal()
        lib_a = KnowledgeLibrary(merchant_id=a["id"])
        lib_b = KnowledgeLibrary(merchant_id=b["id"])
        db.add_all([lib_a, lib_b])
        db.flush()
        item_a = KnowledgeItem(library_id=lib_a.id, kind="history", content="甲创立于2001年。", evidence="2001", review_status="confirmed", source_url="https://clear-a.example/about")
        item_b = KnowledgeItem(library_id=lib_b.id, kind="history", content="乙创立于2002年。", evidence="2002", review_status="pending", source_url="https://clear-b.example/about")
        db.add_all([item_a, item_b])
        db.add(PagePassage(library_id=lib_a.id, merchant_id=a["id"], source_url="https://clear-a.example/", content="甲正文", evidence="甲正文", content_hash="a-hash"))
        db.add(RetrievalQuery(question="甲问题", merchant_id=a["id"], result_count=1, mode="hybrid"))
        db.add(RetrievalQuery(question="乙问题", merchant_id=b["id"], result_count=1, mode="keyword"))
        db.add(Conversation(merchant_id=a["id"], title="甲对话"))
        db.add(Conversation(merchant_id=b["id"], title="乙对话"))
        db.commit()
        item_b_id = item_b.id
        db.close()

        bad = client.post("/api/knowledge/library/clear", json={"merchant_id": a["id"], "scope": "all", "confirm": "错"})
        assert bad.status_code == 422
        db = SessionLocal()
        assert db.get(KnowledgeItem, item_b_id) is not None
        before_b = db.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.id == item_b_id))
        db.close()

        convs = client.get("/api/qa/conversations").json()
        a_convs = [row["id"] for row in convs if row["merchant_id"] == a["id"]]
        cleared_qa = client.post("/api/qa/conversations/clear", json={"merchant_id": a["id"], "confirm": "确认清空"})
        assert cleared_qa.status_code == 200
        assert cleared_qa.json()["deleted"] == 1
        db = SessionLocal()
        assert db.scalar(select(func.count()).select_from(Conversation).where(Conversation.merchant_id == b["id"])) == 1
        assert db.get(KnowledgeItem, item_b_id) is not None
        db.close()

        hist = client.post("/api/retrieval/history/clear", json={"merchant_id": a["id"], "confirm": "确认清空"})
        assert hist.status_code == 200
        remaining = client.get("/api/retrieval/history").json()
        assert any(row["question"] == "乙问题" for row in remaining)

        batch = client.post("/api/knowledge/items/batch-delete", json={"item_ids": [item_b_id]})
        assert batch.status_code == 200
        knowledge = client.post("/api/knowledge/library/clear", json={"merchant_id": a["id"], "scope": "items", "confirm": "确认清空"})
        assert knowledge.status_code == 200
        db = SessionLocal()
        assert before_b == 1
        assert db.get(KnowledgeItem, item_b_id) is None
        db.close()

        updated = client.put(f"/api/merchants/{b['id']}", json={"name": "清空乙改名", "site": "https://clear-b.example/", "industry": "餐饮", "city": "宁波", "competitors": ["对照"]})
        assert updated.status_code == 200
        assert updated.json()["city"] == "宁波"
        assert updated.json()["name"] == "清空乙改名"
    finally:
        for merchant_id in ids:
            _drop(merchant_id)


def test_merchant_impact_batch_delete_does_not_wipe_others() -> None:
    a = client.post("/api/merchants", json={"name": "批删甲", "site": "https://batch-a.example/", "industry": "餐饮", "city": "杭州", "competitors": []}).json()
    b = client.post("/api/merchants", json={"name": "批删乙", "site": "https://batch-b.example/", "industry": "餐饮", "city": "杭州", "competitors": []}).json()
    ids = [a["id"], b["id"]]
    try:
        db = SessionLocal()
        lib = KnowledgeLibrary(merchant_id=a["id"])
        db.add(lib)
        db.flush()
        item = KnowledgeItem(library_id=lib.id, kind="history", content="批删甲创立于2001年。", evidence="2001", review_status="pending", source_url="https://batch-a.example/about")
        job = CrawlJob(library_id=lib.id, merchant_id=a["id"], requested_url="https://batch-a.example/", status="completed")
        db.add_all([item, job])
        db.flush()
        db.add(CrawledPage(job_id=job.id, url="https://batch-a.example/about", status="ok"))
        db.add(PagePassage(library_id=lib.id, merchant_id=a["id"], source_url="https://batch-a.example/about", content="批删甲创立于2001年。", evidence="2001", content_hash="batch-a-hash"))
        db.add(Conversation(merchant_id=a["id"], title="甲对话"))
        db.add(MonitoringTask(merchant_id=a["id"], task_name="甲监测", description="配置"))
        db.add(DiagnosisReport(merchant_id=a["id"], requested_url="https://batch-a.example/", rule_version="v4-test", status="completed"))
        db.commit()
        item_id, job_id, lib_id = item.id, job.id, lib.id
        db.close()
        impact = client.post("/api/merchants/impact", json={"merchant_ids": [a["id"]]})
        assert impact.status_code == 200, impact.text
        body = impact.json()
        assert body["merchant_count"] == 1
        assert body["knowledge_items"] == 1
        assert body["conversations"] == 1
        assert body["crawl_jobs"] == 1
        assert body["monitoring_tasks"] == 1
        assert body["diagnosis_reports"] == 1
        assert any("结构化知识" in row for row in body["deleted"])
        assert any(".env" in row for row in body["kept"])
        denied = client.post("/api/merchants/batch-delete", json={"merchant_ids": [a["id"]], "confirm": "错"})
        assert denied.status_code == 422
        assert isinstance(denied.json()["detail"], str)
        still = client.get("/api/merchants").json()
        assert any(row["id"] == a["id"] for row in still)
        assert any(row["id"] == b["id"] for row in still)
        cascaded = client.delete(f"/api/merchants/{a['id']}")
        assert cascaded.status_code == 200, cascaded.text
        assert cascaded.json()["deleted"] == 1
        db = SessionLocal()
        assert db.get(Merchant, a["id"]) is None
        assert db.get(KnowledgeItem, item_id) is None
        assert db.get(CrawlJob, job_id) is None
        assert db.get(KnowledgeLibrary, lib_id) is None
        assert db.scalar(select(func.count()).select_from(MonitoringTask).where(MonitoringTask.merchant_id == a["id"])) == 0
        assert db.scalar(select(func.count()).select_from(DiagnosisReport).where(DiagnosisReport.merchant_id == a["id"])) == 0
        assert db.scalar(select(func.count()).select_from(Conversation).where(Conversation.merchant_id == a["id"])) == 0
        db.close()
        leftover = client.get("/api/merchants").json()
        assert all(row["id"] != a["id"] for row in leftover)
        assert any(row["id"] == b["id"] for row in leftover)
        gone = client.post("/api/merchants/batch-delete", json={"merchant_ids": [b["id"]], "confirm": "确认删除"})
        assert gone.status_code == 200, gone.text
        assert gone.json()["deleted"] == 1
        leftover = client.get("/api/merchants").json()
        assert all(row["id"] != b["id"] for row in leftover)
        before = client.get("/api/merchants/count").json()["total"]
        blocked_all = client.post("/api/merchants/clear", json={"confirm": "错"})
        assert blocked_all.status_code == 422
        after = client.get("/api/merchants/count").json()["total"]
        assert after == before
        assert client.get("/api/merchants/count").json()["total"] >= 1
    finally:
        for merchant_id in ids:
            _drop(merchant_id)


def test_provider_has_no_secret(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "sk-should-not-leak")
    monkeypatch.setattr(settings, "llm_api_base_url", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "llm_model_name", "deepseek-chat")
    monkeypatch.setattr(settings, "llm_provider", "deepseek")
    body = client.get("/api/qa/provider").json()
    assert "sk-should-not-leak" not in str(body)
    assert body["provider"] == "deepseek"

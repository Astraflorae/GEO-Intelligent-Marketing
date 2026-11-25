from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.passages import chunk_text, clean_text
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_cleaner_keeps_store_fact_and_drops_chrome() -> None:
    html = """
    <nav class="nav"><a>首页</a><a>关于我们</a></nav>
    <p>2023年6月5日，随着厦门中山路旗舰店的开业，瑞幸咖啡在中国市场的门店数量已达10000家。</p>
    <footer>Copyright 瑞幸咖啡 京ICP备12345678号</footer>
    """
    text_value = clean_text(html)
    assert "10000家" in text_value
    assert "京ICP" not in text_value
    assert "首页" not in text_value
    assert any("10000家" in part for part in chunk_text(text_value))


def test_keyword_baseline_misses_prefixed_merchant_and_hybrid_finds_it(monkeypatch) -> None:
    monkeypatch.setattr("app.retrieval.hybrid.embed_query", lambda question: None)
    db = SessionLocal()
    first = Merchant(name="对照瑞幸", site="https://m.lkcoffee.com/about", industry="餐饮")
    second = Merchant(name="对照瑞幸1", site="https://www.lkcoffee.com/", industry="餐饮")
    db.add_all([first, second])
    db.flush()
    library = KnowledgeLibrary(merchant_id=second.id)
    db.add(library)
    db.flush()
    fact = "2023年6月5日，随着厦门中山路旗舰店的开业，瑞幸咖啡在中国市场的门店数量已达10000家。"
    db.add(KnowledgeItem(library_id=library.id, kind="stores", content=fact, evidence=fact, review_status="pending", source_url="https://www.lkcoffee.com/about"))
    db.add(
        PagePassage(
            library_id=library.id,
            merchant_id=second.id,
            source_url="https://www.lkcoffee.com/about",
            content="海底捞品牌于1994年创始于四川简阳。",
            evidence="海底捞品牌于1994年创始于四川简阳。",
            content_hash="origin-hash-v63",
            embedding=[1.0, 0.0],
        )
    )
    db.commit()
    ids = [first.id, second.id]
    db.close()
    question = "对照瑞幸咖啡在2023年6月5日有多少家门店？"
    try:
        keyword = client.post("/api/retrieval/search", json={"question": question, "mode": "keyword"}).json()
        hybrid = client.post("/api/retrieval/search", json={"question": question, "mode": "hybrid"}).json()
        assert keyword["hits"] == []
        assert any("10000家" in item["content"] for item in hybrid["hits"])
        assert any(item["source_kind"] == "item" for item in hybrid["hits"])

        def vectors(text: str):
            return [1.0, 0.0] if "发源地" in text else None

        monkeypatch.setattr("app.retrieval.hybrid.embed_query", vectors)
        origin = client.post("/api/retrieval/search", json={"question": "对照瑞幸的发源地在哪里？", "mode": "hybrid"}).json()
        assert any("简阳" in item["content"] and item["source_kind"] == "passage" for item in origin["hits"])
        assert any(item["match_method"] == "vector" for item in origin["hits"] if "简阳" in item["content"])
        vector_only = client.post("/api/retrieval/search", json={"question": "对照瑞幸的发源地在哪里？", "mode": "vector"}).json()
        assert vector_only["hits"]
        assert vector_only["hits"][0]["match_method"] == "vector"
        missing = client.post("/api/retrieval/search", json={"question": "对照瑞幸的星际航班时刻表", "mode": "hybrid"}).json()
        assert missing["hits"] == []
    finally:
        engine = create_engine(settings.database_url)
        with engine.begin() as connection:
            connection.execute(text("delete from retrieval_queries where question like '%对照瑞幸%'"))
            for merchant_id in ids:
                connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
                connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
                connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})

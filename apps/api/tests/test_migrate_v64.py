from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.credibility import backfill_intelligence
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant


def _config() -> Config:
    return Config("alembic.ini")


def test_c4_upgrade_downgrade_upgrade_keeps_business_rows() -> None:
    command.upgrade(_config(), "head")
    db = SessionLocal()
    merchant = Merchant(name="迁移夹具", site="https://migrate.example/", industry="餐饮", city="成都")
    db.add(merchant)
    db.flush()
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.flush()
    item = KnowledgeItem(
        library_id=library.id,
        kind="history",
        content="迁移保留原文",
        evidence="迁移保留原文",
        source_url="https://migrate.example/about",
        review_status="confirmed",
        trust_status="extracted",
    )
    db.add(item)
    db.commit()
    merchant_id = merchant.id
    item_id = item.id
    library_id = library.id
    before_items = db.execute(text("select count(*) from knowledge_items")).scalar()
    before_passages = db.execute(text("select count(*) from page_passages")).scalar()
    before_messages = db.execute(text("select count(*) from chat_messages")).scalar()
    before_sources = db.execute(text("select count(*) from message_sources")).scalar()
    before_review = db.execute(text("select review_status from knowledge_items where id = :id"), {"id": item_id}).scalar()
    db.close()
    command.downgrade(_config(), "202611240009")
    command.upgrade(_config(), "head")
    db = SessionLocal()
    after_items = db.execute(text("select count(*) from knowledge_items")).scalar()
    after_passages = db.execute(text("select count(*) from page_passages")).scalar()
    after_messages = db.execute(text("select count(*) from chat_messages")).scalar()
    after_sources = db.execute(text("select count(*) from message_sources")).scalar()
    row = db.get(KnowledgeItem, item_id)
    assert row is not None
    assert row.content == "迁移保留原文"
    assert row.review_status == before_review
    assert int(after_items or 0) == int(before_items or 0)
    assert int(after_passages or 0) == int(before_passages or 0)
    assert int(after_messages or 0) == int(before_messages or 0)
    assert int(after_sources or 0) == int(before_sources or 0)
    histogram = dict(db.execute(text("select review_status, count(*) from knowledge_items group by review_status")).all())
    assert "confirmed" in histogram
    db.close()
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from knowledge_items where id = :id"), {"id": item_id})
        connection.execute(text("delete from knowledge_conflicts where library_id = :id"), {"id": library_id})
        connection.execute(text("delete from knowledge_libraries where id = :id"), {"id": library_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def test_backfill_skips_review_status_column() -> None:
    command.upgrade(_config(), "head")
    db = SessionLocal()
    before = dict(db.execute(text("select review_status, count(*) from knowledge_items group by review_status")).all())
    backfill_intelligence(db)
    db.commit()
    after = dict(db.execute(text("select review_status, count(*) from knowledge_items group by review_status")).all())
    db.close()
    assert before == after

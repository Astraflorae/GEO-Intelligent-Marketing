from datetime import UTC, datetime, timedelta
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.credibility import backfill_intelligence, reasons_json, score_item, score_library
from app.knowledge.display import display_label
from app.knowledge.freshness import freshness_of
from app.knowledge.service import refresh_conflicts
from app.knowledge.source_class import classify_source
from app.main import app
from app.models import KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_conflicts where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _shelf(name: str, site: str) -> tuple[str, str]:
    db = SessionLocal()
    merchant = Merchant(name=name, site=site, industry="餐饮", city="成都")
    db.add(merchant)
    db.flush()
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.commit()
    ids = merchant.id, library.id
    db.close()
    return ids


def test_source_freshness_and_display_rules() -> None:
    assert classify_source(merchant_site="https://haidilao.example/", source_url="https://haidilao.example/about", trust_status="extracted", page_id="x") == "official_site"
    assert classify_source(merchant_site="https://www.lkcoffee.example/", source_url="https://cdn.lkcoffee.example/app", trust_status="extracted", page_id="x") == "same_brand_host"
    assert classify_source(merchant_site="https://mxbc.example/", source_url="https://random-bbs.example/post/1", trust_status="extracted", page_id="x") == "off_site"
    assert classify_source(merchant_site="https://mxbc.example/", source_url="", trust_status="extracted", page_id=None) == "unknown"
    assert classify_source(merchant_site="https://mxbc.example/", source_url="", trust_status="manual", page_id=None) == "manual"
    now = datetime.now(UTC)
    assert freshness_of(kind="contact", basis=now - timedelta(days=400), now=now)[0] == "stale"
    assert freshness_of(kind="history", basis=now, now=now)[0] == "fresh"
    assert display_label(review_status="pending", trust_status="conflict", conflict_group_id=str(uuid4()), freshness_status="fresh", source_class="official_site", credibility_score=50) == "存在冲突"
    assert display_label(review_status="pending", trust_status="extracted", conflict_group_id=None, freshness_status="stale", source_class="official_site", credibility_score=40) == "可能过期"
    assert display_label(review_status="pending", trust_status="extracted", conflict_group_id=None, freshness_status="fresh", source_class="unknown", credibility_score=25) == "可信度未知"
    assert display_label(review_status="pending", trust_status="extracted", conflict_group_id=None, freshness_status="fresh", source_class="official_site", credibility_score=20) == "需核实"
    assert display_label(review_status="pending", trust_status="extracted", conflict_group_id=None, freshness_status="fresh", source_class="official_site", credibility_score=65) == "可信"


def test_c1_new_item_stays_pending_and_is_machine_trusted() -> None:
    merchant_id, library_id = _shelf("海底捞夹具", "https://haidilao.example/")
    try:
        confirmed_before = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        db = SessionLocal()
        db.add(
            KnowledgeItem(
                library_id=library_id,
                kind="history",
                content="1994 四川简阳",
                evidence="1994年起步于四川简阳",
                source_url="https://haidilao.example/about",
                review_status="pending",
                trust_status="extracted",
            )
        )
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        db.close()
        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        history = next(item for item in items if item["kind"] == "history")
        assert history["review_status"] == "pending"
        assert history["source_class"] == "official_site"
        assert history["credibility_score"] >= 40
        assert history["display_label"] == "可信"
        db = SessionLocal()
        confirmed = db.execute(text("select count(*) from knowledge_items where review_status = 'confirmed' and library_id = :id"), {"id": library_id}).scalar()
        db.close()
        assert int(confirmed or 0) == sum(1 for item in confirmed_before if item.get("review_status") == "confirmed")
    finally:
        _drop(merchant_id)


def test_c2_hours_conflict_caps_score_without_changing_review() -> None:
    merchant_id, library_id = _shelf("海底捞冲突", "https://haidilao.example/")
    try:
        db = SessionLocal()
        db.add_all(
            [
                KnowledgeItem(library_id=library_id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", source_url="https://haidilao.example/hours", review_status="pending", trust_status="extracted"),
                KnowledgeItem(library_id=library_id, kind="hours", content="11:00-23:00", evidence="营业时间 11:00-23:00", source_url="https://haidilao.example/hours", review_status="pending", trust_status="extracted"),
            ]
        )
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        db.close()
        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id, "kind": "hours"}).json()
        groups = {item["conflict_group_id"] for item in items}
        assert len(items) == 2
        assert len(groups) == 1 and all(groups)
        assert all(item["credibility_score"] <= 55 for item in items)
        assert all(any(row["code"] == "conflict" and row["delta"] == -25 for row in item["credibility_reasons"]) for item in items)
        assert all(item["review_status"] == "pending" for item in items)
        assert all(item["display_label"] == "存在冲突" for item in items)
        open_rows = client.get("/api/knowledge/conflicts", params={"merchant_id": merchant_id}).json()
        assert len(open_rows) == 1
        assert set(open_rows[0]["item_ids"]) == {item["id"] for item in items}
    finally:
        _drop(merchant_id)


def test_c3_backfill_is_idempotent_and_does_not_touch_review() -> None:
    merchant_id, library_id = _shelf("回填夹具", "https://haidilao.example/")
    try:
        db = SessionLocal()
        confirmed = KnowledgeItem(library_id=library_id, kind="history", content="1994 四川简阳", evidence="1994年起步于四川简阳", source_url="https://haidilao.example/about", review_status="confirmed", trust_status="extracted")
        pending = KnowledgeItem(library_id=library_id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", source_url="https://haidilao.example/hours", review_status="pending", trust_status="extracted")
        db.add_all([confirmed, pending])
        db.commit()
        mapping = {confirmed.id: confirmed.review_status, pending.id: pending.review_status}
        contents = {confirmed.id: confirmed.content, pending.id: pending.content}
        db.close()
        db = SessionLocal()
        backfill_intelligence(db)
        db.commit()
        first_open = db.execute(text("select count(*) from knowledge_conflicts where resolved_at is null and library_id = :id"), {"id": library_id}).scalar()
        db.close()
        db = SessionLocal()
        backfill_intelligence(db)
        db.commit()
        second_open = db.execute(text("select count(*) from knowledge_conflicts where resolved_at is null and library_id = :id"), {"id": library_id}).scalar()
        for item_id, status in mapping.items():
            row = db.get(KnowledgeItem, item_id)
            assert row is not None
            assert row.review_status == status
            assert row.content == contents[item_id]
        db.close()
        assert int(first_open or 0) == int(second_open or 0)
    finally:
        _drop(merchant_id)


def test_c5_unknown_source_label() -> None:
    merchant_id, library_id = _shelf("未知来源", "https://haidilao.example/")
    try:
        db = SessionLocal()
        db.add(KnowledgeItem(library_id=library_id, kind="faq", content="没有网址的说明", evidence="", source_url="", review_status="pending", trust_status="extracted"))
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        db.close()
        item = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()[0]
        assert item["source_class"] == "unknown"
        assert item["credibility_score"] < 40
        assert item["display_label"] == "可信度未知"
    finally:
        _drop(merchant_id)


def test_c6_stale_contact_is_capped() -> None:
    merchant_id, library_id = _shelf("过期电话", "https://mxbc.example/")
    try:
        db = SessionLocal()
        db.add(
            KnowledgeItem(
                library_id=library_id,
                kind="contact",
                content="400-123-4567",
                evidence="客服电话 400-123-4567",
                source_url="https://mxbc.example/contact",
                review_status="pending",
                trust_status="extracted",
                extracted_at=datetime.now(UTC) - timedelta(days=400),
            )
        )
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        db.close()
        item = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()[0]
        assert item["freshness_status"] == "stale"
        assert item["credibility_score"] <= 50
        assert item["display_label"] == "可能过期"
    finally:
        _drop(merchant_id)


def test_c7_time_versions_are_not_conflicts() -> None:
    merchant_id, library_id = _shelf("时间版本", "https://haidilao.example/")
    try:
        db = SessionLocal()
        now = datetime.now(UTC)
        db.add_all(
            [
                KnowledgeItem(library_id=library_id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", source_url="https://haidilao.example/old", review_status="pending", trust_status="extracted", extracted_at=now - timedelta(days=10)),
                KnowledgeItem(library_id=library_id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", source_url="https://haidilao.example/new", review_status="pending", trust_status="extracted", extracted_at=now),
            ]
        )
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        db.close()
        open_rows = client.get("/api/knowledge/conflicts", params={"merchant_id": merchant_id}).json()
        assert open_rows == []
        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        assert all(item["conflict_group_id"] is None for item in items)
        assert items[0]["extracted_at"] >= items[1]["extracted_at"]
    finally:
        _drop(merchant_id)


def test_c8_resolving_conflict_does_not_insert_new_open_group() -> None:
    merchant_id, library_id = _shelf("冲突更新", "https://haidilao.example/")
    try:
        db = SessionLocal()
        first = KnowledgeItem(library_id=library_id, kind="hours", content="10:00-22:00", evidence="营业时间 10:00-22:00", source_url="https://haidilao.example/a", review_status="pending", trust_status="extracted")
        second = KnowledgeItem(library_id=library_id, kind="hours", content="11:00-23:00", evidence="营业时间 11:00-23:00", source_url="https://haidilao.example/b", review_status="pending", trust_status="extracted")
        db.add_all([first, second])
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        conflict_id = db.execute(text("select id from knowledge_conflicts where library_id = :id and resolved_at is null"), {"id": library_id}).scalar()
        drop_id = second.id
        db.close()
        removed = client.delete(f"/api/knowledge/items/{drop_id}")
        assert removed.status_code == 204
        db = SessionLocal()
        row = db.get(KnowledgeConflict, str(conflict_id))
        assert row is not None
        assert row.resolved_at is not None
        open_count = db.execute(text("select count(*) from knowledge_conflicts where library_id = :id and resolved_at is null"), {"id": library_id}).scalar()
        total = db.execute(text("select count(*) from knowledge_conflicts where library_id = :id"), {"id": library_id}).scalar()
        db.close()
        assert int(open_count or 0) == 0
        assert int(total or 0) == 1
    finally:
        _drop(merchant_id)


def test_c9_score_library_is_stable() -> None:
    merchant_id, library_id = _shelf("重算夹具", "https://haidilao.example/")
    try:
        db = SessionLocal()
        db.add(KnowledgeItem(library_id=library_id, kind="history", content="1994 四川简阳", evidence="1994年起步于四川简阳", source_url="https://haidilao.example/about", review_status="pending", trust_status="extracted"))
        db.flush()
        refresh_conflicts(db, library_id)
        score_library(db, library_id)
        db.commit()
        rows = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library_id)))
        first = [(item.id, int(item.credibility_score), reasons_json(list(item.credibility_reasons or []))) for item in rows]
        score_library(db, library_id)
        db.commit()
        rows = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == library_id)))
        second = [(item.id, int(item.credibility_score), reasons_json(list(item.credibility_reasons or []))) for item in rows]
        db.close()
        assert first == second
    finally:
        _drop(merchant_id)


def test_score_item_does_not_map_high_score_to_confirmed() -> None:
    now = datetime.now(UTC)
    item = KnowledgeItem(kind="history", content="1994 四川简阳", evidence="1994年起步于四川简阳", source_url="https://haidilao.example/about", review_status="pending", trust_status="extracted")
    score, reasons, source, _status, _days = score_item(item, "https://haidilao.example/", now, False, "rendered")
    assert source == "official_site"
    assert score >= 40
    assert item.review_status == "pending"
    assert all(row["code"] != "human_confirmed" for row in reasons)

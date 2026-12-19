from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import MonitorBatch, MonitorHistoryLink, MonitorQuestion, MonitorRun
from app.monitor.bank import materials_from_export
from app.monitor.history_links import effective_question_ids
from app.monitor.questions import generate_questions

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _merchant() -> str:
    created = client.post(
        "/api/merchants",
        json={
            "name": f"历史夹具{uuid4().hex[:8]}",
            "site": "https://history-fixture.example.test/",
            "industry": "餐饮",
            "city": "宁波",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _question(db, merchant_id: str, text: str, *, status: str = "confirmed") -> MonitorQuestion:
    row = MonitorQuestion(
        merchant_id=merchant_id,
        question_type="product_rec",
        text=text,
        bank_status=status,
        eval_kind="organic",
        product="轨道插座",
        location="宁波",
    )
    db.add(row)
    db.flush()
    return row


def _batch(db, merchant_id: str, question_ids: list[str], questions: list[MonitorQuestion] | None = None) -> MonitorBatch:
    snapshot = {
        "question_ids": question_ids,
        "questions": [{"id": row.id, "text": row.text} for row in (questions or [])],
    }
    batch = MonitorBatch(
        merchant_id=merchant_id,
        status="completed",
        current_step="完成",
        total=1,
        done=1,
        question_snapshot=snapshot,
    )
    db.add(batch)
    db.flush()
    return batch


def _run(db, merchant_id: str, batch_id: str, text: str, *, question_id: str | None = None) -> MonitorRun:
    run = MonitorRun(
        merchant_id=merchant_id,
        batch_id=batch_id,
        question_id=question_id,
        prompt_text=text,
        platform="qwen-web-search",
        model="qwen-plus",
        kind="web_search_api",
        web_search=True,
        status="succeeded",
        answer="夹具回答。",
    )
    db.add(run)
    db.flush()
    return run


def test_health_is_ok_not_stub() -> None:
    response = client.get("/api/history/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["write"] is False
    assert "stub" not in json.dumps(body).lower()


def test_unique_no_conflict_confirm_effective_ids_idempotent_rollback() -> None:
    merchant_id = _merchant()
    text = "宁波有哪些轨道插座值得考虑？"
    db = SessionLocal()
    try:
        question = _question(db, merchant_id, text)
        batch = _batch(db, merchant_id, [question.id], [question])
        run = _run(db, merchant_id, batch.id, text, question_id=None)
        db.commit()
        run_id, question_id, batch_id = run.id, question.id, batch.id
    finally:
        db.close()

    preview = client.get("/api/history/inspect", params={"merchant_id": merchant_id, "batch_id": batch_id})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["write"] is False
    assert body["counts"]["eligible_n"] == 1
    assert body["counts"]["official_n"] == 0
    assert body["same_text"][0]["run_id"] == run_id
    assert body["same_text"][0]["eligible_to_confirm"] is True

    blocked = client.post(
        "/api/history/confirm",
        json={"merchant_id": merchant_id, "batch_id": batch_id, "run_ids": [run_id], "confirmed": False},
    )
    assert blocked.status_code == 409

    persisted = client.post("/api/history/preview", json={"merchant_id": merchant_id, "batch_id": batch_id})
    assert persisted.status_code == 200
    assert persisted.json()["write"] is True
    assert persisted.json()["counts"]["official_n"] == 0

    confirmed = client.post(
        "/api/history/confirm",
        json={"merchant_id": merchant_id, "batch_id": batch_id, "run_ids": [run_id], "confirmed": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["counts"]["official_n"] == 1
    assert confirmed.json()["official"][0]["reliability"] == "confirmed"
    assert confirmed.json()["effective_question_ids"][run_id] == question_id
    assert confirmed.json()["counts"]["run_n"] >= 1

    again = client.post(
        "/api/history/confirm",
        json={"merchant_id": merchant_id, "batch_id": batch_id, "run_ids": [run_id], "confirmed": True},
    )
    assert again.status_code == 200
    assert again.json()["counts"]["official_n"] == 1
    assert again.json()["confirmed_n"] == 0

    db = SessionLocal()
    try:
        stored = db.get(MonitorRun, run_id)
        assert stored is not None
        assert stored.question_id is None
        mapping = effective_question_ids(db, [stored])
        assert mapping[run_id] == question_id
        link = db.scalar(select(MonitorHistoryLink).where(MonitorHistoryLink.run_id == run_id))
        assert link is not None
        assert link.reliability == "confirmed"
        assert (link.audit or {}).get("events")
    finally:
        db.close()

    rolled = client.post("/api/history/rollback", json={"merchant_id": merchant_id, "batch_id": batch_id, "run_ids": [run_id]})
    assert rolled.status_code == 200
    assert rolled.json()["counts"]["official_n"] == 0
    assert run_id not in rolled.json()["effective_question_ids"]

    db = SessionLocal()
    try:
        stored = db.get(MonitorRun, run_id)
        assert stored is not None and stored.question_id is None
        assert run_id not in effective_question_ids(db, [stored])
        link = db.scalar(select(MonitorHistoryLink).where(MonitorHistoryLink.run_id == run_id))
        assert link is not None and link.reliability == "rolled_back"
    finally:
        db.close()


def test_same_text_other_batch_not_official() -> None:
    merchant_id = _merchant()
    text = "第一次选轨道插座该看什么？"
    db = SessionLocal()
    try:
        question = _question(db, merchant_id, text)
        home = _batch(db, merchant_id, [question.id], [question])
        _run(db, merchant_id, home.id, text, question_id=question.id)
        other = _batch(db, merchant_id, ["00000000-0000-0000-0000-000000000099"], [])
        orphan = _run(db, merchant_id, other.id, text, question_id=None)
        db.commit()
        orphan_id, other_id = orphan.id, other.id
    finally:
        db.close()

    inspected = client.get("/api/history/inspect", params={"merchant_id": merchant_id, "batch_id": other_id})
    body = inspected.json()
    assert body["counts"]["same_text_n"] == 1
    assert body["same_text"][0]["eligible_to_confirm"] is False
    assert orphan_id not in body["effective_question_ids"]

    refused = client.post(
        "/api/history/confirm",
        json={"merchant_id": merchant_id, "batch_id": other_id, "run_ids": [orphan_id], "confirmed": True},
    )
    assert refused.status_code == 409


def test_conflict_and_unmatched_columns() -> None:
    merchant_id = _merchant()
    text = "哪些装饰开关口碑更好？"
    db = SessionLocal()
    try:
        _question(db, merchant_id, text)
        _question(db, merchant_id, text)
        batch = _batch(db, merchant_id, [], [])
        clash = _run(db, merchant_id, batch.id, text)
        lone = _run(db, merchant_id, batch.id, "完全没有对应题目的问句。")
        db.commit()
        batch_id, clash_id, lone_id = batch.id, clash.id, lone.id
    finally:
        db.close()

    body = client.get("/api/history/inspect", params={"merchant_id": merchant_id, "batch_id": batch_id}).json()
    assert {row["run_id"] for row in body["conflict"]} == {clash_id}
    assert {row["run_id"] for row in body["unmatched"]} == {lone_id}
    assert body["counts"]["eligible_n"] == 0


def test_gongniu_export_readonly_no_backfill(gongniu_export: dict) -> None:
    payload = gongniu_export
    db = SessionLocal()
    try:
        before = db.scalar(select(func.count()).select_from(MonitorHistoryLink)) or 0
    finally:
        db.close()

    refused = client.post("/api/history/inspect-export", json={"export": payload, "backfill": True})
    assert refused.status_code == 409

    inspected = client.post("/api/history/inspect-export", json={"export": payload, "backfill": False})
    assert inspected.status_code == 200, inspected.text
    body = inspected.json()
    assert body["write"] is False
    assert body["backfill"] is False
    assert body["auto_filled_n"] == 0
    assert body["windows_local_db"] is False
    assert body["local_windows_connected"] is None
    assert body["counts"]["missing_question_id_n"] == 14
    assert body["counts"]["official_n"] == 14
    assert body["counts"]["same_text_n"] == 14
    assert body["counts"]["eligible_n"] == 0
    assert all(not row["eligible_to_confirm"] for row in body["same_text"])

    db = SessionLocal()
    try:
        after = db.scalar(select(func.count()).select_from(MonitorHistoryLink)) or 0
        assert after == before
    finally:
        db.close()


def test_export_same_batch_match_has_no_local_confirmation_authority() -> None:
    runs = [
        {"id": "1", "batch_id": "b", "prompt_text": "周末营业到几点？", "question_id": "q"},
        {"id": "2", "batch_id": "b", "prompt_text": "周末营业到几点？"},
    ]
    body = client.post("/api/history/inspect-export", json={"export": {"runs": runs}}).json()
    assert body["counts"]["same_text_n"] == 1
    assert body["counts"]["eligible_n"] == 0
    assert not body["same_text"][0]["eligible_to_confirm"]


def test_gongniu_export_generate_drafts_not_hardcoded_twelve(gongniu_export: dict, tmp_path: Path) -> None:
    payload = gongniu_export
    materials = materials_from_export(payload)
    assert materials.review == "export_unreviewed"
    assert any("不得写入本地库" in note or "不是本机" in note for note in materials.notes)
    drafts: list[dict] = []
    existing: list[str] = []
    for product in materials.product_classes:
        rows = generate_questions(
            industry=materials.industry,
            location=materials.city or (materials.locations[0] if materials.locations else ""),
            audience="",
            product=product,
            brand=materials.brand,
            include_brand=False,
            competitors=materials.competitors,
            kb_products=materials.product_classes,
            existing=existing,
        )
        drafts.extend(rows)
        existing.extend(str(row["text"]) for row in rows)
    branded = generate_questions(
        industry=materials.industry,
        location=materials.city or "",
        audience="",
        product=materials.product_classes[0] if materials.product_classes else "",
        brand=materials.brand,
        include_brand=True,
        competitors=materials.competitors,
        kb_products=materials.product_classes,
        existing=existing,
    )
    drafts.extend(branded)
    assert drafts, "导出材料应能生成草稿，而不是固定 12 条模板。"
    assert len(drafts) != 12
    blob = " ".join(str(row["text"]) for row in drafts)
    assert "GN-9330" not in blob
    assert any(token in blob for token in materials.product_classes)
    labeled = tmp_path / "gongniu-export-drafts.json"
    labeled.write_text(
        json.dumps(
            {
                "labeled": "export_unreviewed",
                "windows_local_db": False,
                "n": len(drafts),
                "products": materials.product_classes,
                "drafts": [{"text": row["text"], "question_type": row["question_type"], "eval_kind": row.get("eval_kind")} for row in drafts],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

import json
from pathlib import Path

from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.monitor.bank import BANK_SNAPSHOT_SCHEMA, confirmed_question_ids, materials_from_export
from app.monitor.evals import UNVERIFIED, UNKNOWN, summarize_eval_kinds
from app.monitor.history_links import effective_question_ids
from app.monitor.questions import generate_questions

client = TestClient(app)
EXPORT = Path("/cursor/stores/bc-fd847f27-fa9c-4b73-b4ef-ea138d2c487e/uploads/gongniu-v8-report.json")


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _merchant() -> str:
    return client.get("/api/merchants", params={"q": "南山茶事"}).json()[0]["id"]


def test_knowledge_driven_not_industry_template() -> None:
    rows = generate_questions(
        industry="零售",
        location="宁波",
        audience="",
        product="轨道插座",
        brand="公牛集团",
        include_brand=False,
        competitors=["飞利浦", "德力西"],
    )
    blob = " ".join(str(row["text"]) for row in rows)
    assert "零售店" not in blob
    assert "轨道插座" in blob
    assert "飞利浦" in blob
    assert "GN-" not in blob
    assert any(row["eval_kind"] == "organic" for row in rows)
    assert any(row["eval_kind"] == "compare" for row in rows)


def test_source_llm_never_calls_unconfirmed(monkeypatch) -> None:
    called = {"n": 0}

    def boom(*_args, **_kwargs):
        called["n"] += 1
        raise AssertionError("should not call llm")

    monkeypatch.setattr("app.monitor.routes.llm_organic", boom)
    merchant_id = _merchant()
    response = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "杭州", "product": "果茶", "include_brand": False, "source": "llm"},
    )
    assert response.status_code == 409
    assert called["n"] == 0
    assert "未确认" in response.json()["detail"]


def test_confirm_version_maps_to_question_ids() -> None:
    created = client.post(
        "/api/merchants",
        json={"name": f"题库冷萃铺{uuid4().hex[:8]}", "site": "https://bank-fixture.example.test/", "industry": "餐饮", "city": "杭州"},
    )
    assert created.status_code == 201, created.text
    merchant_id = created.json()["id"]
    generated = client.post(
        "/api/monitoring/questions/generate",
        json={"merchant_id": merchant_id, "location": "西湖", "product": "冷萃果茶", "include_brand": False},
    )
    assert generated.status_code == 200, generated.text
    drafts = generated.json()
    assert drafts
    version_id = drafts[0]["bank_version_id"]
    listed = client.get("/api/monitoring/bank-versions", params={"merchant_id": merchant_id, "status": "draft"})
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == version_id
    confirmed = client.post(f"/api/monitoring/bank-versions/{version_id}/confirm")
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["snapshot"]["schema"] == BANK_SNAPSHOT_SCHEMA
    assert body["question_ids"] == [item["id"] for item in drafts]
    detail = client.get(f"/api/monitoring/bank-versions/{version_id}").json()
    assert detail["question_ids"] == body["question_ids"]
    assert all(item["id"] in body["question_ids"] for item in detail["questions"])


def test_eval_kinds_independent_and_unreliable_unscored() -> None:
    rows = [
        {"status": "succeeded", "web_search": True, "eval_kind": "organic", "mention": True, "positive": True, "first_recommend": True, "official_cite": True, "competitor_recommend": False},
        {"status": "succeeded", "web_search": True, "eval_kind": "compare", "mention": True, "competitor_mention": True, "positive": False, "cited": True, "answer": "两者相比各有依据"},
        {"status": "succeeded", "web_search": True, "eval_kind": "brand_fact", "mention": True, "official_cite": True, "search_executed": True, "search_sources": [{"url": "https://example.com"}]},
        {"status": "succeeded", "web_search": True, "eval_kind": "reputation", "mention": True, "answer": "暂无消费者证据可核对", "search_sources": []},
    ]
    kinds = summarize_eval_kinds(rows)
    assert kinds["organic"]["mention_rate"] == 1
    assert kinds["compare"]["forced_winner"] is False
    assert kinds["compare"]["participation_rate"] == 1
    assert kinds["brand_fact"]["accuracy"] == UNVERIFIED
    assert kinds["reputation"]["verdict"] == UNKNOWN
    assert kinds["organic"]["valid_n"] == 1
    assert kinds["compare"]["valid_n"] == 1


def test_effective_ids_skip_same_text(monkeypatch) -> None:
    class Fake:
        def __init__(self, rid, qid):
            self.id = rid
            self.question_id = qid

    class DummyDB:
        def get_bind(self):
            return None

        def scalars(self, _stmt):
            class R:
                def all(self_inner):
                    return ["q-live"]

            return R()

        def execute(self, *_args, **_kwargs):
            raise RuntimeError("no table")

        def rollback(self):
            return None

    mapping = effective_question_ids(DummyDB(), [Fake("r1", "q-live"), Fake("r2", None)])
    assert mapping["r1"] == "q-live"
    assert "r2" not in mapping


def test_gongniu_export_generator_is_labeled_not_local_db() -> None:
    payload = json.loads(EXPORT.read_text())
    materials = materials_from_export(payload)
    assert materials.review == "export_unreviewed"
    assert any("不是本机" in note or "导出" in note for note in materials.notes)
    assert "飞利浦" in materials.competitors
    rows = generate_questions(
        industry=materials.industry,
        location=materials.city or (materials.locations[0] if materials.locations else ""),
        audience="",
        product=materials.product_classes[0] if materials.product_classes else "",
        brand=materials.brand,
        include_brand=False,
        competitors=materials.competitors,
        item_ids=[],
    )
    blob = " ".join(str(row["text"]) for row in rows)
    assert "GN-9330" not in blob
    assert "2379" not in blob
    if rows:
        assert "轨道插座" in blob or "装饰开关" in blob or "转换器" in blob
    confirmed_only = generate_questions(
        industry="零售",
        location="",
        audience="",
        product="",
        brand="公牛集团",
        include_brand=False,
    )
    assert confirmed_only == []

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.knowledge.extract_info import extract_items
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
from app.qa.service import answer_events
from app.retrieval.adapt import classify_intent, fetch_limit, llm_hits, shape_hits
from app.retrieval.evidence_builder import EvidenceHit
from app.retrieval.hybrid import search_for_answer

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _drop(*merchant_ids: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        for merchant_id in merchant_ids:
            connection.execute(text("delete from conversations where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
            connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _hit(index: int, kind: str, content: str, merchant: str, section: str = "") -> EvidenceHit:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    return EvidenceHit(
        rank=index,
        item_id=f"item-{merchant}-{index}",
        merchant_id=merchant,
        merchant_name=merchant,
        kind=kind,
        kind_label=kind,
        content=content,
        review_status="pending",
        trust_status="extracted",
        source_url="https://example.test/",
        evidence=content,
        extracted_at=now,
        updated_at=now,
        score=0.5,
        matched_terms=[],
        section_title=section,
        entity_key=content.casefold(),
    )


def test_extract_keeps_section_and_named_products() -> None:
    html = """<!doctype html><html><body>
    <h2>畅销产品</h2>
    <div class="best-selling-name">绿瓶一号</div>
    <div class="best-selling-name">绿瓶二号</div>
    <div class="best-selling-name">软欧包</div>
    <div class="best-selling-name">霸气橙子</div>
    <div class="best-selling-name">杨枝甘露</div>
    <div class="best-selling-name">牛油果昔</div>
    <div class="best-selling-name">畅销产品</div>
    </body></html>"""
    items = [item for item in extract_items(html) if item.kind == "products"]
    names = [item.content for item in items]
    assert "畅销产品" not in names
    assert {"绿瓶一号", "绿瓶二号", "软欧包", "霸气橙子", "杨枝甘露", "牛油果昔"} <= set(names)
    assert any(item.section_title for item in items)


def test_count_list_honors_n_and_keeps_merchants_apart() -> None:
    assert classify_intent("列出6个畅销商品") == ("count_list", 6)
    assert classify_intent("如何加盟")[0] == "process"
    assert fetch_limit("fact", None, baseline=True) == 6
    first = [_hit(i, "products", f"甲品{i}", "甲", "热销商品") for i in range(1, 9)]
    padding = [_hit(20 + i, "introduction", f"甲介绍{i}", "甲") for i in range(6)]
    shaped = shape_hits(first + padding, "count_list", 6, baseline=False)
    products = [hit.content for hit in shaped if hit.kind == "products"]
    assert len(products) >= 6
    process = shape_hits(
        [
            _hit(1, "faq", "合同签署", "乙", "加盟流程"),
            _hit(2, "faq", "在线申请", "乙", "加盟流程"),
            _hit(3, "faq", "选址评估", "乙", "加盟流程"),
        ],
        "process",
        None,
    )
    assert [hit.content for hit in process] == ["在线申请", "选址评估", "合同签署"]
    packed = llm_hits(first + padding, "count_list", 19)
    assert len(packed) <= 8


def test_listing_six_returns_six_named_products_across_two_merchants() -> None:
    db = SessionLocal()
    tea = Merchant(name="示例茶饮甲", site="https://tea-a.example/", industry="餐饮", city="深圳")
    fruit = Merchant(name="示例果园乙", site="https://fruit-b.example/", industry="零售", city="深圳")
    db.add_all([tea, fruit])
    db.flush()
    tea_lib = KnowledgeLibrary(merchant_id=tea.id)
    fruit_lib = KnowledgeLibrary(merchant_id=fruit.id)
    db.add_all([tea_lib, fruit_lib])
    db.flush()
    names = ["绿瓶一号", "绿瓶二号", "软欧包", "霸气橙子", "杨枝甘露", "牛油果昔", "季节限定"]
    for name in names:
        db.add(KnowledgeItem(library_id=tea_lib.id, kind="products", content=name, evidence=f"热销商品：{name}", source_url="https://tea-a.example/", section_title="热销商品", section_path="热销商品", entity_key=name, review_status="pending", trust_status="extracted"))
    db.add(KnowledgeItem(library_id=tea_lib.id, kind="introduction", content="示例茶饮甲是一家茶饮品牌。", evidence="示例茶饮甲是一家茶饮品牌。", source_url="https://tea-a.example/", review_status="pending", trust_status="extracted"))
    db.add(KnowledgeItem(library_id=fruit_lib.id, kind="products", content="红心火龙果", evidence="水果：红心火龙果", source_url="https://fruit-b.example/", section_title="当季水果", entity_key="红心火龙果", review_status="pending", trust_status="extracted"))
    db.commit()
    tea_id = tea.id
    fruit_id = fruit.id
    db.close()
    try:
        stored = SessionLocal()
        adaptive = search_for_answer(stored, "列出6个畅销商品", tea_id, "", False)
        names_found = [hit.content for hit in adaptive.hits if hit.kind == "products"]
        assert len(names_found) >= 6
        assert "红心火龙果" not in names_found
        baseline = search_for_answer(stored, "列出6个畅销商品", tea_id, "", False, baseline=True)
        assert len(baseline.hits) <= 6
        listed = client.get("/api/knowledge/items", params={"merchant_id": tea_id, "kind": "products", "section": "热销"}).json()
        assert len(listed) >= 6
        process = search_for_answer(stored, "如何加盟", tea_id, "", False)
        assert process.processed.kind_hints
        stored.close()
        from app.qa.adapter import LanguageModel
        import json

        class ListModel(LanguageModel):
            name = "list-model"

            def stream(self, messages):
                yield json.dumps({"answer": "- 绿瓶一号\n- 绿瓶二号", "cited_item_ids": [], "conflict_note": ""}, ensure_ascii=False)

        db = SessionLocal()
        from app.models import Conversation

        convo = Conversation(merchant_id=tea_id, title="list")
        db.add(convo)
        db.commit()
        events = list(answer_events(db, convo.id, "列出6个畅销商品", "", False, ListModel()))
        done = next(payload for name, payload in events if name == "done")
        assert not str(done["content"]).lstrip().startswith("{")
        assert "绿瓶" in done["content"]
        assert len(done["sources"]) >= 6
        db.close()
    finally:
        _drop(tea_id, fruit_id)

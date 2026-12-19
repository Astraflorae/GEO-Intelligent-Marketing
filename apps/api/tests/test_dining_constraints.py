"""Synthetic evidence in an isolated PostgreSQL instance only."""
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select
import pytest

from app.db import SessionLocal
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
from app.retrieval.dietary import flag_partial, strict_diet
from app.retrieval.routing import _scope_days


client = TestClient(app)


@pytest.fixture()
def diner():
    with SessionLocal() as db:
        m = Merchant(name="天天演示面铺", site="https://scope.example/", industry="餐饮")
        db.add(m)
        db.flush()
        lib = KnowledgeLibrary(merchant_id=m.id)
        db.add(lib)
        db.commit()
        mid = m.id
    try:
        yield mid
    finally:
        assert client.delete(f"/api/merchants/{mid}").status_code == 200


def add(mid, kind, text, *, status="confirmed", trust="manual", freshness="fresh", title=""):
    with SessionLocal() as db:
        lib = db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == mid))
        db.add(KnowledgeItem(library_id=lib.id, kind=kind, content=text, evidence=text,
                             source_url="https://scope.example/fact", review_status=status, section_title=title,
                             trust_status=trust, freshness_status=freshness, credibility_score=80))
        db.commit()


def search(mid, question, **kwargs):
    data = dict(merchant_id=mid, mode="adaptive", question=question, debug=True, **kwargs)
    response = client.post("/api/retrieval/search", json=data)
    assert response.status_code == 200
    return response.json()


def test_schedule_ranges_exceptions_and_merchant_names(diner):
    assert _scope_days("星期五至星期一") == {4, 5, 6, 0}
    assert _scope_days("礼拜六、日") == {5, 6}
    assert _scope_days("明天天气不错，周六几点打烊？") == {5}
    assert _scope_days("除了周日以外，每日") == set(range(6))
    assert _scope_days("周一～周五（节假日除外）") == set(range(5))
    assert _scope_days("周末除外，全天营业") == set(range(5))
    for text in ("天天演示面铺周日营业到 20:00。", "周一～周五（节假日除外）09:00–18:00。"):
        add(diner, "hours", text)
    add(diner, "hours", "营业到 22:00。", title="周六")
    assert [h["content"] for h in search(diner, "天天演示面铺周六几点关门？")["hits"]] == ["营业到 22:00。"]
    assert search(diner, "节假日几点打烊？")["hits"] == []
    assert len(search(diner, "周三几点关门？")["hits"]) == 1
    assert len(search(diner, "周末几点关门？")["hits"]) == 2


def test_meal_and_generic_seats_cannot_substitute_for_child_seat(diner):
    add(diner, "hours", "周末 11:00–21:30。")
    add(diner, "products", "儿童套餐包括蒸蛋。")
    add(diner, "faq", "大厅有普通座椅 20 把。")
    q = "需要儿童座椅，周六几点打烊？"
    result = search(diner, q)
    assert [h["kind"] for h in result["hits"]] == ["hours"]
    assert "部分" in result["message"]
    add(diner, "faq", "可提供儿童椅。")
    assert [h["content"] for h in search(diner, q)["hits"]] == ["周末 11:00–21:30。", "可提供儿童椅。"]


@pytest.mark.parametrize("options", [{}, {"kind": "products"}, {"confirmed_only": True}])
def test_dietary_lead_fallback_respects_scope_and_filters(diner, options):
    text = "菌菇素面不用肉类、鸡蛋和乳制品。"
    add(diner, "products", text)
    add(diner, "products", "无肉拌面。", status="rejected")
    add(diner, "products", "素面不含肉。", freshness="stale")
    add(diner, "products", "植物基拌面。", trust="conflict")
    add(diner, "products", "纯素蛋糕不含任何动物性成分。")
    out = search(diner, "不吃任何动物性食材，适合点什么面？", **options)
    assert [h["content"] for h in out["hits"]] == [text]
    assert out["hits"][0]["match_method"] == "dietary_lead"
    assert "不能确认" in out["message"]
    assert out["route"]["attempts"][-1] == "keyword"


def test_qualified_claims_and_other_dishes_are_never_explicit_proof():
    def partial(text, question="纯素拉面不含任何动物性成分吗？", **overrides):
        fields = dict(source_kind="item", kind="products", review_status="confirmed", trust_status="manual",
                      freshness_status="fresh", conflict_group_id=None, content=text, snippet=text[:160],
                      merchant_name="示例店", match_method="keyword")
        return flag_partial([SimpleNamespace(**{**fields, **overrides})], question)

    assert strict_diet("有不添加动物来源原料的菜吗？")
    assert strict_diet("有不吃动物性配料的纯素菜品吗？")
    assert not strict_diet("有没有纯素洗发水？")
    assert not strict_diet("不喜欢动物园，哪家面馆近？")
    assert partial("纯素沙拉不含任何动物性成分，面条使用猪油。")
    assert partial("纯素沙拉不含任何动物性成分。", "能推荐一款纯素面吗？")
    assert partial("纯素沙拉不含任何动物性成分，面向所有顾客。")
    assert partial("本店未保证不含任何动物性成分。")
    direct = "纯素拉面不含任何动物性成分。"
    assert not partial(direct)
    assert partial(direct + " " * 160 + "例外情况需核实。")
    assert partial(direct, review_status="needs_review")
    assert partial(direct, source_kind="passage")
    assert partial(direct, question="SM-99 纯素拉面不含任何动物性成分吗？")
    assert partial(direct, question="巧克力蛋糕完全不含任何动物性成分吗？")
    assert partial("素面不放蛋和牛奶。")
    assert partial("A12A草莓派不含任何动物性成分。", "纯素版A12B蓝莓派吗？")
    assert partial("番茄面不含任何动物性成分。", "番茄面加牛肉的版本也是纯素吗？")


def test_multiple_merchants_keep_ingredient_warning(diner):
    with SessionLocal() as db:
        other = Merchant(name="示例早餐铺", site="https://group.example/", industry="餐饮")
        db.add(other)
        db.flush()
        db.add(KnowledgeLibrary(merchant_id=other.id))
        db.commit()
        second = other.id
    try:
        for mid in (diner, second):
            add(mid, "products", "纯素面需预订，配料请联系工作人员。")
        out = search(None, "天天演示面铺和示例早餐铺哪家有纯素面？")
        assert out["route"]["channel"] == "comparison"
        assert {row["merchant_id"] for row in out["hits"]} == {diner, second}
        assert all(row["match_method"] == "dietary_lead" for row in out["hits"])
        assert "配料线索" in out["message"]
    finally:
        assert client.delete(f"/api/merchants/{second}").status_code == 200

"""A rejected subject match must not suppress relevant, explicitly unreviewed leads."""
import hashlib
from unittest.mock import patch

import pytest

from app.db import SessionLocal
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage
from app.retrieval import hybrid


@pytest.fixture
def shop():
    with SessionLocal() as db:
        def make(name, industry):
            merchant = Merchant(name=name, site="https://scope.test/", industry=industry)
            db.add(merchant)
            db.flush()
            lib = KnowledgeLibrary(merchant_id=merchant.id)
            db.add(lib)
            db.flush()
            return merchant.id, lib.id

        def record(owner, kind, text, *, stale=False, conflict=False):
            mid, lid = owner
            common = dict(library_id=lid, content=text, evidence=text, source_url=f"https://scope.test/{kind}",
                          credibility_score=90, source_class="official_site", freshness_status="stale" if stale else "fresh")
            if kind == "passage":
                row = PagePassage(**common, merchant_id=mid, content_hash=hashlib.sha256(text.encode()).hexdigest())
            else:
                row = KnowledgeItem(**common, kind=kind, trust_status="conflict" if conflict else "extracted",
                                    review_status="confirmed")
            db.add(row)
            db.flush()
            return row.id

        yield db, make, record
        db.rollback()


@pytest.mark.parametrize("label,industry,kind,query,wrong,answer", [
    ("花河小厨", "餐饮", "address", "花河小厨柳林店的地址在哪里？",
     "花河小厨春风店的地址是彩虹街31号。", "花河小厨柳林店的地址是月季路72号。"),
    ("方石数码", "零售", "products", "方石数码的 KP85 无线鼠标支持哪些连接方式？",
     "方石数码 KP86 无线鼠标仅支持蓝牙连接。", "方石数码 KP85 无线鼠标支持蓝牙和接收器连接。"),
    ("石篱居", "餐饮", "products", "石篱居的「荷塘」四人套餐一共多少钱？",
     "石篱居的「荷塘」双人套餐售价158元。", "石篱居的「荷塘」四人套餐每套售价298元。"),
])
def test_wrong_entity_can_trigger_one_unreviewed_page_lookup(shop, label, industry, kind, query, wrong, answer):
    db, make, record = shop
    owner = make(label, industry)
    wrong_id = record(owner, kind, wrong)
    record(make("另一个商家", industry), "passage", answer)
    expected_id = record(owner, "passage", answer)
    result = hybrid.retrieve_adaptive(db, query, owner[0])
    assert result.hits and result.hits[0].item_id == expected_id
    assert all(hit.merchant_id == owner[0] and hit.item_id != wrong_id for hit in result.hits)
    assert result.hits[0].review_status == "pending" and result.hits[0].source_kind == "passage"
    assert result.diagnostics["route"]["attempts"].count("hybrid") == 1
    assert result.diagnostics["scope_check"]["matched"] + result.diagnostics["scope_check"]["added_passages"] >= 1
    assert "未经审核" in result.message
    for restriction in (dict(kind=kind), dict(confirmed_only=True)):
        limited = hybrid.retrieve_adaptive(db, query, owner[0], **restriction)
        assert limited.hits == []
        assert not limited.diagnostics["scope_check"]["retried"]


def test_stale_or_foreign_page_cannot_replace_address(shop):
    db, make, record = shop
    owner = make("秋荷食堂", "餐饮")
    query = "秋荷食堂柳林店的地址在哪里？"
    record(owner, "address", "秋荷食堂春风店位于彩虹街31号。")
    record(owner, "passage", "秋荷食堂柳林店的地址在月季路72号。", stale=True)
    record(make("春亭小厨", "餐饮"), "passage", "秋荷食堂柳林店的地址在月季路72号。")
    result = hybrid.retrieve_adaptive(db, query, owner[0])
    assert result.hits == [] and result.diagnostics["scope_check"]["excluded"] == 1
    assert result.diagnostics["scope_check"]["retried"]
    assert "未找到" in result.message


@pytest.mark.parametrize("conflict", [False, True])
def test_exact_or_disputed_graph_result_is_not_replaced(shop, conflict):
    db, make, record = shop
    owner = make("秋荷食堂", "餐饮")
    text = "秋荷食堂柳林店位于月季路71号。"
    expected = record(owner, "address", text, conflict=conflict)
    record(owner, "passage", "秋荷食堂柳林店的地址在月季路72号。")
    with patch.object(hybrid, "_keyword_passages", side_effect=AssertionError("unexpected retry")):
        result = hybrid.retrieve_adaptive(db, "秋荷食堂柳林店的地址在哪里？", owner[0])
    assert [h.item_id for h in result.hits] == [expected]
    assert ("冲突" in result.message) == conflict

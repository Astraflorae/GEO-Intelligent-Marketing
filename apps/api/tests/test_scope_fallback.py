"""A rejected subject match must not suppress relevant, explicitly unreviewed leads."""
import hashlib
from unittest.mock import patch

import pytest

from app.db import SessionLocal
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage
from app.retrieval import hybrid
from app.knowledge import warranty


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
    ("杏花小馆", "餐饮", "contact", "去杏花小馆堂食，提前订位打哪个电话？",
     "杏花小馆外卖专线为0000-3456789。", "杏花小馆堂食订位专线为0000-7654321。"),
    ("梅里小厨", "餐饮", "hours", "梅里小厨星期四几点开门，几点打烊？",
     "梅里小厨周三营业时间为10:00至18:00。", "梅里小厨周四营业时间为11:00至20:00。"),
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


def test_bound_seller_before_model_does_not_hide_conditions(shop):
    db, make, record = shop
    shop_name = "椿岭数码"
    owner = make(shop_name, "零售")
    q = "在椿岭数码买 TC-91 无线鼠标，整机能保修多久？"
    claim = "椿岭数码销售的 TC-91 无线鼠标整机保修两年。"
    expected = record(owner, "products", claim)
    hit, = hybrid.retrieve_adaptive(db, q, owner[0]).hits
    assert hit.item_id == expected
    assert not warranty.eligible(claim, q)
    assert not warranty.eligible(claim, q, merchant="其他商家")
    assert not warranty.eligible(claim.replace(shop_name, ""), q, merchant=shop_name)
    for condition in ("电池", "2024年购买的整机", "海外版整机", "翻新整机", "官网购买的整机"):
        assert not warranty.eligible(claim, q.replace("整机", condition), merchant=shop_name)
    assert not warranty.eligible(claim, q.replace(" TC", " 星光系列 TC"), merchant=shop_name)


@pytest.mark.parametrize("label,query,wrong", [
    ("笋灯私房菜", "笋灯私房菜的“溪畔宴”四人套餐一整套多少钱？", "笋灯私房菜一套六人份“溪畔宴”的总价是398元。"),
    ("梨湾炭坊", "我们四个准备在梨湾炭坊点一份「秋汀烤鱼宴」四人套餐，这一整套卖多少钱？",
     "梨湾炭坊的秋汀烤鱼宴若选六人份，整份餐费为 368 元。"),
])
def test_other_portion_only_is_not_a_menu_price(shop, label, query, wrong):
    db, make, record = shop
    owner = make(label, "餐饮")
    record(owner, "products", wrong)
    record(owner, "passage", wrong)
    result = hybrid.retrieve_adaptive(db, query, owner[0])
    assert not result.hits
    assert result.diagnostics["scope_check"]["excluded"] >= 1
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

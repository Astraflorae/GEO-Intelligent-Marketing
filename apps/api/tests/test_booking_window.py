"""Weekday and quantity changes must affect the applicable policy."""
from datetime import UTC, datetime
from dataclasses import replace

import pytest

from app.qa.booking_window import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit

SHOP = "风铃餐厅"
TABLE = "周末订桌请至少提前一天打电话预约。"
HOURS = "周二至周日早上7点营业到下午3点，周一休息。"
STOP = "营业日的外卖订单只接到下午2点。"
BULK = "十碗及以上的团体餐需要前一天通过微信预订。"
BOOK = "周日订位最迟哪天打电话？"
TIME = "周三下午两点半还能点外卖吗？"
ORDER = "订12碗团餐怎么预约？"


def test_unrelated_fee_is_not_a_time_condition():
    assert not related("本店外送餐费满20元起送，配送费每单3元。", TIME)


def hit(text, key):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name=SHOP, kind="faq", kind_label="问答",
        content=text, review_status="confirmed", trust_status="manual", source_url="https://shop.example/",
        evidence=text, extracted_at=now, updated_at=now, score=.91, matched_terms=[],
        credibility_score=80, freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("q,rows,expected", [
    (BOOK, [TABLE], "最迟周六"),
    ("想订这周日的桌子，我到周六再打电话还来得及吗？", [TABLE], "符合提前天数"),
    ("想订这周日的桌子，我到周六再打电话还来得及吗？", [TABLE.replace("一天", "两天")], "已晚于"),
    ("星期一订桌最晚周几微信？", ["每天订位需至少提前3天通过微信预订。"], "前一周周五"),
    (TIME, [HOURS, STOP], "已过截止"),
    ("我周三要到下午两点半才有空，那时候你们还接外卖单吗？", [HOURS, STOP], "14:00"),
    ("周三14:00还接外卖吗？", [HOURS, STOP], "正好"),
    ("周日13:45还能点外卖吗？", [HOURS, STOP], "尚未"),
    (ORDER, [BULK], "微信"),
    ("订十碗团餐如何预订？", [BULK], "10 碗达到"),
    ("明天同事们想一起吃馄饨，一共十二碗，我得什么时候联系你们，怎么订呀？", [BULK], "今天预订"),
    (ORDER, [BULK.replace("前一天通过微信", "提前两天打电话")], "提前 2 天通过电话"),
])
def test_conditions(q, rows, expected):
    assert request(q) and all(related(r, q) for r in rows)
    hits = [hit(r, str(i)) for i, r in enumerate(rows)]
    answer, refs, reason = reply(q, SHOP, hits)
    assert not reason and expected in answer and all(r in answer for r in rows)
    assert refs == [h.item_id for h in hits]


@pytest.mark.parametrize("q,rows", [
    (TIME, [STOP]), (TIME, [HOURS]), (TIME, [HOURS, STOP.replace("外卖", "外送")]),
    (TIME, [HOURS, STOP.replace("2点", "4点")]), (TIME, [HOURS, STOP, "周三暂停营业。"]),
    (TIME.replace("周三", "周一"), [HOURS, STOP]), (TIME, [HOURS, STOP, "外卖订单节假日延后。"]),
    (BOOK.replace("周日", "周五"), [TABLE]), (BOOK, [TABLE + "节假日除外。"]),
    (BOOK, [TABLE.replace("电话", "微信")]), (BOOK, [TABLE, "暂停预约。"]),
    (ORDER.replace("12", "九"), [BULK]), (ORDER, [BULK.replace("十碗", "十份")]),
    (ORDER, [BULK, "最多接八碗团体餐。"]), (ORDER, [BULK.replace("十碗", "20碗")]),
])
def test_insufficient(q, rows):
    _, refs, reason = reply(q, SHOP, [hit(r, str(i)) for i, r in enumerate(rows)])
    assert not refs and reason


@pytest.mark.parametrize("changes", [
    {"merchant_id": "foreign"}, {"merchant_name": "别家"}, {"section_title": "分店"},
    {"section_path": "店铺/旧店"}, {"review_status": "pending"}, {"freshness_status": "stale"},
    {"evidence": "已变更"}, {"entity_key": "branch:2"}, {"item_id": "a"},
])
def test_unsafe_source(changes):
    _, refs, reason = reply(TIME, SHOP, [hit(HOURS, "a"), replace(hit(STOP, "b"), **changes)])
    assert not refs and reason


@pytest.mark.parametrize("q,rows", [
    (BOOK, [TABLE, TABLE.replace("一天", "两天")]),
    (TIME, [HOURS, STOP, STOP.replace("2点", "1点")]),
    (ORDER, [BULK, BULK.replace("微信", "电话")]),
])
def test_conflict(q, rows):
    _, refs, reason = reply(q, SHOP, [hit(r, str(i)) for i, r in enumerate(rows)])
    assert not refs and reason == "conflicting_scoped_evidence"

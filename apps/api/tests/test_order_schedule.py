"""Cutoff rules require complete same-day evidence for the requested service."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.order_schedule import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit

SHOP = "本地小馆"
HOURS = "周六和周日的晚市从下午五点开始，晚上九点半打烊。"
EARLY = "周末晚市的蒸菜在打烊前四十分钟停止接单。"
DELIVERY = "午餐外送每天上午十点半开放下单，下午一点四十五分停止接单。"
DINNER = "周六晚市几点停止接蒸菜订单？"
LUNCH = "午餐外送最晚几点下单？"


def hit(text, key="hours", **changes):
    now = datetime.now(UTC)
    row = EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name=SHOP, kind="hours", kind_label="营业时间",
        content=text, review_status="confirmed", trust_status="manual", source_url="https://shop.example/",
        evidence=text, extracted_at=now, updated_at=now, score=.91, matched_terms=[],
        credibility_score=80, freshness_status="fresh", snippet=text,
    )
    return replace(row, **changes)


@pytest.mark.parametrize("q,hours,rule,expected", [
    (DINNER, HOURS, EARLY, "20:50"),
    ("礼拜六晚上想赶着吃口蒸菜，最迟得几点把菜点好呀？", HOURS, EARLY, "20:50"),
    ("星期天晚餐蒸菜最晚几点点单？", HOURS, EARLY, "20:50"),
    ("周三午市几点停止接面食订单？", "周三午餐营业时间为10:30至14:05。",
     "每天午市的面食在关门前半小时停止接单。", "13:35"),
    ("周一晚餐堂食烤鱼最晚几点点菜？", "星期一晚市从17:15开始，22:00闭店。",
     "周一晚市堂食的烤鱼在闭店前15分钟停止点餐。", "21:45"),
    ("周四早餐包子几点停止接单？", "周四早市从上午六点开始，上午九点十分关门。",
     "周四早餐包子在打烊前一小时停止接单。", "08:10"),
    ("周一晚市堂食最晚能点菜到几点？", "周一晚餐21:00打烊。",
     "周一晚餐堂食在打烊前半小时停止接单。", "20:30"),
])
def test_relative_cutoff_quotes_opening_hours_and_policy(q, hours, rule, expected):
    assert request(q) and related(rule, q) and related(hours, q)
    distracting = hit("周二午餐外送12:00停止接单。", "other")
    answer, ids, reason = reply(q, SHOP, [hit(rule, "rule", kind="faq"), distracting, hit(hours)])
    assert ids == ["hours", "rule"] and not reason
    assert expected in answer and hours in answer and rule in answer and distracting.content not in answer


@pytest.mark.parametrize("q,rule,expected", [
    (LUNCH, DELIVERY, "13:45"),
    ("中午想让你们送饭，我拖到几点就来不及点了呀？", DELIVERY, "13:45"),
    ("星期二午餐外送下单截止时间是几点？", DELIVERY, "13:45"),
    ("周三晚市外带最迟几点下单？", "每周三晚餐外带20:18停止接单。", "20:18"),
    ("每天早餐堂食到几点就来不及点了？", "早餐堂食每天上午九点半停止接单。", "09:30"),
])
def test_explicit_cutoff_needs_one_original(q, rule, expected):
    assert request(q) and related(rule, q)
    answer, ids, reason = reply(q, SHOP, [hit("外送订单每单收取六元配送费。", "price"), hit(rule)])
    assert ids == ["hours"] and not reason and expected in answer and rule in answer


@pytest.mark.parametrize("q", [
    "周五20:40还能堂食点单吗？", "周五晚上八点四十分还能外带点餐吗？", "营业到几点？",
    "周六几点打烊，有儿童餐椅吗？", "本店周日的最后接单时间是下午两点。", "周五几点停止接单？",
    "能否确认“本店周日的最后接单时间是下午两点”？", "午餐外送几点开始下单？",
    "晚餐包间如何预订，最晚何时联系？", "晚上吃饭想要个单间，最迟啥时候说一声还来得及？",
])
def test_unrelated_question_belongs_to_existing_routes(q):
    assert not request(q)


@pytest.mark.parametrize("hours,policy", [
    (None, EARLY), (HOURS, None),
    (HOURS.replace("周六和周日", "周日"), EARLY),
    (HOURS.replace("晚市", "午市"), EARLY),
    (HOURS.replace("晚上九点半", "次日凌晨一点"), EARLY),
    (HOURS.replace("晚上九点半", "01:00"), EARLY),
    (HOURS.replace("晚上九点半", "21:60"), EARLY),
    (HOURS.replace("晚上九点半", "九点半"), EARLY),
    (HOURS.replace("下午五点", "晚上九点"), EARLY),
    (HOURS, EARLY.replace("周末", "周日")),
    (HOURS, EARLY.replace("蒸菜", "凉菜")),
    (HOURS, EARLY.replace("晚市", "午市")),
    (HOURS, EARLY.replace("晚市", "晚市外卖")),
    (HOURS, EARLY.replace("四十", "0")),
    (HOURS, EARLY + "节假日提前。"),
    (HOURS + "周六临时延迟关门。", EARLY),
])
def test_missing_different_or_ambiguous_scope_blocks_arithmetic(hours, policy):
    rows = [hit(s, str(i)) for i, s in enumerate((hours, policy)) if s]
    assert reply(DINNER, SHOP, rows)[1:] == ([], "insufficient_scoped_evidence")


@pytest.mark.parametrize("fact", [
    DELIVERY.replace("外送", "堂食"), DELIVERY.replace("午餐", "晚餐"), DELIVERY.replace("每天", "周三"),
    DELIVERY.replace("外送", "外带"), DELIVERY.replace("下午一点四十五分", "上午九点"),
    DELIVERY.replace("停止接单", "打烊"), DELIVERY + "节假日暂停外送。",
])
def test_no_generalization_from_restricted_lunch(fact):
    assert reply(LUNCH, SHOP, [hit(fact)])[1:] == ([], "insufficient_scoped_evidence")


def test_conflicting_or_unverified_sources_veto_both_quotes():
    rows = [hit(HOURS), hit(EARLY, "rule")]
    for other in (HOURS.replace("九点半", "九点"), EARLY.replace("四十", "三十")):
        assert reply(DINNER, SHOP, rows + [hit(other, "extra")])[1:] == ([], "conflicting_scoped_evidence")
    for changes in (dict(snippet=EARLY[:10]), dict(evidence=EARLY + "仅限周日。"), dict(section_title="外带"),
                    dict(credibility_score=0), dict(review_status="pending"), dict(freshness_status="stale"),
                    dict(source_kind="passage"), dict(conflict_group_id="pending"), dict(merchant_name="另一家")):
        hidden = hit(EARLY, "other", **changes)
        assert reply(DINNER, SHOP, rows + [hidden])[1:] == ([], "insufficient_scoped_evidence")


def test_unqualified_order_request_cannot_hide_a_channel_or_holiday_exception():
    rows = [hit(HOURS), hit(EARLY, "rule")]
    for exception in ("每天晚餐外送20:00停止接单。", "周末晚市蒸菜节假日在打烊前三十分钟停止接单。"):
        assert reply(DINNER, SHOP, rows + [hit(exception, "other")])[1:] == ([], "insufficient_scoped_evidence")

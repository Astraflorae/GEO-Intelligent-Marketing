"""Only quote complete, compatible in-store service and weekly hours records."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.scoped_facts import related_clause, scoped_reply, supplementary_kinds
from app.retrieval.evidence_builder import EvidenceHit


SCHEDULE = "每周二全天休息，其余六天均从11点营业至20点半。"
HOURS = "周三几点开门，几点打烊？"
LOAN = "大厅备有儿童餐椅，入座时可以向店员免费借用。"
SEAT = "能免费借用儿童餐椅吗？"


def fact(text, key="row", kind="faq"):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name="小桥食堂", kind=kind, kind_label="资料",
        content=text, evidence=text, snippet=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh",
    )


def answered(question, text, kind="faq"):
    hit = fact(text, kind=kind)
    assert kind in supplementary_kinds(question, "")
    assert related_clause(text, "", question, hit.merchant_name)
    body, ids, reason = scoped_reply(question, [hit], "shop")
    assert not reason and ids == [hit.item_id] and body.count(text) == 1
    return body


def rejected(question, *hits):
    body, ids, reason = scoped_reply(question, hits, "shop")
    assert not ids and reason in {"insufficient_scoped_evidence", "conflicting_scoped_evidence"}
    return body


@pytest.mark.parametrize("question", [
    HOURS, "我打算礼拜三过去，想问下那天从几点开始营业，晚上开到几点？",
    "星期三的营业时间？", "请问，周三从几点营业到几点？", "小桥食堂周三几点开门？",
])
def test_weekly_exception_and_hours(question):
    body = answered(question, SCHEDULE, "hours")
    assert "周三 11:00 开门，营业至 20:30" in body
    assert "不代表最后接单时间" in body and "餐椅" not in body


def test_rest_day_scope_and_opening_change_follow_the_evidence():
    alternate = "每周日店休；其他6天都从上午九点半营业到下午五点。"
    body = answered("周末几点开门，几点关门？", alternate)
    assert "周六 09:30 开门，营业至 17:00" in body and "周日全天歇业" in body
    assert "周二全天歇业" in answered("星期二几点开门？", SCHEDULE)
    assert "周二全天歇业" in answered("星期二休息吗？", SCHEDULE)
    assert "周二 09:30 开门" in answered("星期二几点开门？", alternate)
    assert "周三 10:00 开门" in answered(HOURS, "周三营业时间为10:00至20:30。")


@pytest.mark.parametrize("text", [
    "其余六天均从11点营业至20点半。", "周末休息，其余六天11:00至20:30。",
    "周一休息，其余五天11:00至20:30。", "周一上午休息，其余六天11:00至20:30。",
    "周三8点至20点半。", "周三21:00-06:30。", "周三10:70-21:00。", "周三11点营业至8点半。",
    "周三11点半停止接单。", "周三午餐供应时间为11:00至14:00。", "周三外送11:00至20:30。",
    "南门店" + SCHEDULE, SCHEDULE + "节假日除外。", SCHEDULE + "周三提前闭店。",
])
def test_ambiguous_times_and_incomplete_or_conditional_weeks(text):
    assert "餐椅" not in rejected(HOURS, fact(text))


def test_conflicting_openings_and_hidden_exceptions_are_not_discarded():
    for other in ("周三10:00-20:30。", "周三11:00-18:00。", "周三11点至18点。", "周三休息。", "周三临时提前开门。"):
        assert related_clause(other, "", HOURS)
        assert "餐椅" not in rejected(HOURS, fact(SCHEDULE), fact(other, "b"))
    assert "stores" in supplementary_kinds(HOURS, "")
    assert "餐椅" not in rejected("周三节假日几点开门，几点打烊？", fact(SCHEDULE))
    assert "餐椅" not in rejected("周三几点开门，几点停止接单？", fact(SCHEDULE))


@pytest.mark.parametrize("question", [
    SEAT, "带小朋友来吃饭，店里有没有不用花钱就能借的宝宝餐椅呀？", "在大厅可以免费借儿童座椅吗？",
    "借用儿童餐椅收费吗？",
])
def test_seat_loan_explains_venue_step_and_availability(question):
    body = answered(question, LOAN)
    assert "在大厅用餐" in body and "入座时可向店员免费借用" in body and "余量请另行确认" in body
    assert "营业时间" not in body


def test_venue_must_match_in_both_directions():
    other = "包间提供儿童座椅，用餐时可找服务员免费借用。"
    assert "在包间用餐" in answered(SEAT, other)
    rejected("大厅能免费借用儿童餐椅吗？", fact(other))
    rejected("在包间能免费借用儿童餐椅吗？", fact(LOAN))
    rejected(SEAT, fact(LOAN), fact("借用儿童餐椅需付费。", "b"))
    rejected(SEAT, fact(LOAN), fact("会员可免费借用儿童餐椅。", "b"))
    rejected(SEAT, fact(LOAN), fact(other, "b"))
    for rule in ("周六餐椅不外借。", "节假日暂停借用。", "借用限一把。"):
        assert related_clause(rule, "", SEAT)
        rejected(SEAT, fact(LOAN), fact(rule, "b"))


@pytest.mark.parametrize("question", [
    "能免费借用两把儿童餐椅吗？", "现在肯定能免费借到儿童餐椅吗？",
    "中午能免费借用儿童餐椅吗？", "周三几点打烊，能免费借用儿童餐椅吗？",
])
def test_missing_loan_conditions(question):
    rejected(question, fact(LOAN))


@pytest.mark.parametrize("text", [
    "大厅备有儿童餐椅。", "周三" + LOAN, "北门分店" + LOAN, "大厅有儿童餐椅，会员免费借用。",
    LOAN + "限一把。", LOAN + "仅午餐时段。", "大厅备有儿童餐椅，入座时不可向店员免费借用。",
])
def test_seating_and_qualified_terms_do_not_prove_free_use(text):
    rejected(SEAT, fact(text))


@pytest.mark.parametrize("change", [
    {"merchant_id": "other"}, {"section_title": "开业首周"}, {"entity_key": "branch:north"},
    {"section_path": "首页/北门店"}, {"evidence": "其他原文"}, {"snippet": "原文被截断"},
    {"review_status": "pending"}, {"freshness_status": "stale"}, {"conflict_group_id": "unresolved"},
    {"kind": "stores"},
])
def test_no_cross_store_or_uncertain_evidence(change):
    for question, text in ((HOURS, SCHEDULE), (SEAT, LOAN)):
        rejected(question, replace(fact(text), **change))

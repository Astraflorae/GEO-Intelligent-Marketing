"""Synthetic dinner reservations through evidence selection, diagnosis and proposal creation."""
import pytest

from tests.test_detail_evidence import decide


START = "下午几点起能打 0000-4627138 订晚餐？"
MENU = "晚餐订位请拨 0000-4627138。晚市每天 17:30 开餐。"
HOURS = "晚餐订位专线 0000-4627138 每天 15:00 起接听。"
NEXT_WEEK = "周五晚上八点打 0000-4627138 订下周的位子，还接电话吗？"
RANGE = "订位电话 0000-4627138 每天 10:00 至 21:00 接听"
BOOKABLE = "可预约本周和下周的餐位"
FULL = f"{RANGE}，{BOOKABLE}。"


def test_dinner_service_start_does_not_fill_a_gap_in_call_hours():
    dual, result, edits = decide(START, [MENU], HOURS)
    assert not dual["fact_site"] and dual["supporting_kb_ids"] == ["k"]
    assert result["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"]

    posted = "晚餐订位专线 0000-4627138 每天下午三点起接听。"
    dual, result, edits = decide(START, [MENU, posted], HOURS)
    assert dual["site_doc"]["id"] == "s1" and dual["fact_site"] and dual["fact_kb"]
    assert result["verdict"] == "covered" and not edits


@pytest.mark.parametrize("question,knowledge", [
    (START, "晚餐订位专线 0000-4627183 每天 15:00 起接听。"),
    (START, "外卖点餐专线 0000-4627138 每天 15:00 起接听。"),
    (START, "午餐订位专线 0000-4627138 每天 15:00 起接听。"),
    (START, "晚餐订位请拨 0000-4627138。餐厅每天 15:00 开门营业。"),
    (START, "晚餐订位专线 0000-4627138 每天 15:00 起接听，具体时间待确认。"),
    (START, "晚餐订位专线 0000-4627138 原来每天 15:00 起接听，该号码已停用。"),
    ("雾湾店下午几点起能打 0000-4627138 订晚餐？", "月浦店晚餐订位专线 0000-4627138 每天 15:00 起接听。"),
    ("周五下午几点起能打 0000-4627138 订晚餐？", "晚餐订位专线 0000-4627138 周四 15:00 起接听。"),
])
def test_wrong_or_unverified_subject_cannot_authorize_a_site_edit(question, knowledge):
    dual, result, edits = decide(question, [MENU], knowledge)
    assert not dual["supporting_kb_ids"]
    assert result["verdict"] != "covered" and not edits


@pytest.mark.parametrize("metadata", [{"review_status": "pending"}, {"freshness_status": "stale"}])
def test_call_start_still_needs_current_reviewed_knowledge(metadata):
    dual, _, edits = decide(START, [MENU], HOURS, **metadata)
    assert not dual["supporting_kb_ids"] and not edits


def test_same_phone_different_start_times_require_review():
    dual, result, edits = decide(START, [HOURS], HOURS.replace("15:00", "16:00"))
    assert dual["conflict"] and not dual["supporting_kb_ids"]
    assert result["verdict"] != "covered" and not edits


@pytest.mark.parametrize("notice", [FULL, FULL.replace("每天", "周五")])
def test_friday_call_and_next_week_reservation_are_separate_conditions(notice):
    dual, result, edits = decide(NEXT_WEEK, [notice], FULL)
    assert dual["fact_site"] and dual["fact_kb"]
    assert result["verdict"] == "covered" and not edits


@pytest.mark.parametrize("notice", [
    RANGE + "。",
    f"订位电话 0000-4627138，{BOOKABLE}。",
    f"订位电话 0000-4627138 每天 10:00 起接听，{BOOKABLE}。",
    FULL.replace("每天", "周四"),
    FULL.replace("本周和下周", "本周"),
    RANGE + "。订位电话 0000-4627183 可预约本周和下周的餐位。",
])
def test_partial_evidence_is_not_full_coverage(notice):
    dual, result, edits = decide(NEXT_WEEK, [notice], notice)
    assert not dual["fact_site"] and not dual["fact_kb"]
    assert result["verdict"] != "covered" and not edits


def test_never_borrow_next_week_from_another_phone_or_layer():
    other = "订位电话 0000-4627183 可预约本周和下周的餐位。"
    booking_only = "订位电话 0000-4627138 可预约本周和下周的餐位。"
    dual, result, edits = decide(NEXT_WEEK, [RANGE + "。", other], booking_only)
    assert not dual["fact_site"] and not dual["fact_kb"]
    assert result["verdict"] != "covered" and not edits

"""A call date never comes from an opening time or another event."""
import pytest

from app.degeo import call_window
from app.degeo.dining_details import conflict, values
from tests.test_detail_evidence import decide


Q = "想订2028年2月29日的堂食午餐，最早哪天能打0000-8162401订位？"
MENU = "2028年2月29日午餐11:30开餐。订位电话0000-8162401。"
OPEN = "从2028年2月22日起通过0000-8162401接受2月29日堂食午餐的订位。"
BATCH = "我在2027年12月29日打0000-8162401订堂食，能选几号到几号？"
DATES = "2027年12月29日通过0000-8162401开放2028年1月3日至9日整周的堂食订位。"


def test_complete_and_incomplete_calendar_pairs():
    assert call_window.request(Q).supported
    inspected = call_window.assess(call_window.request(Q), OPEN)
    assert [c["value"] for c in inspected.checks[1:]] == ["2028-02-22", "2028-02-29"]
    _, verdict, edits = decide(Q, [MENU], OPEN)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1
    _, verdict, edits = decide(Q, [OPEN], OPEN)
    assert verdict["verdict"] == "covered" and not edits
    dual, verdict, edits = decide(Q, [OPEN], OPEN.replace("22日", "21日"))
    assert dual["conflict"] and not edits


@pytest.mark.parametrize("change", [
    OPEN.replace("2028", "2027"), OPEN.replace("2028年", ""), OPEN.replace("29日", "28日"),
    OPEN.replace("午餐", "晚餐"), OPEN.replace("8162401", "8162402"),
    OPEN + "该批次暂未确定。",
    OPEN.replace("午餐", "午餐，仅限会员"), OPEN.replace("午餐", "午餐，需预付订金"),
    OPEN.replace("起通过", "重新开业，通过"),
    "2月22日08:00开门。2028年2月29日堂食午餐订位电话0000-8162401。",
    "从2028年2月22日起通过0000-8162401接受2月29日午餐外送的预订。",
    "2028年2月22日开放午餐展示区，2月29日开始接受电话订位，专线0000-8162401。",
    "2028年2月22日开始接受电话订位，专线0000-8162401。2月29日举办午餐品鉴会。",
])
def test_do_not_borrow_a_date_or_drop_restrictions(change):
    assert not values(Q, change)
    _, result, edits = decide(Q, [MENU], change)
    assert result["verdict"] != "covered" and not edits


def test_batch_is_an_interval_with_explicit_year_coverage():
    parsed = call_window.assess(call_window.request(BATCH), DATES)
    assert parsed.value and parsed.checks[2]["value"] == "2028-01-03 至 2028-01-09"
    assert not values(BATCH, DATES.replace("2028年", ""))
    assert not values(BATCH, DATES.replace("3日至9日", "9日至3日"))
    assert not values(BATCH, DATES.replace("3日", "3日周二"))
    assert conflict(BATCH, [DATES, DATES.replace("9日整周", "8日整周")])


def test_two_disjoint_shifts_keep_the_lunch_break():
    q = "订堂食座位打0000-8162401每天哪两个时段有人接？"
    shifts = "堂食订位电话0000-8162401每日09:00至11:00、14:00至16:30接听。"
    spoken = "每天分两班接听堂食订位电话0000-8162401，上午九点到十一点，下午两点到四点半。"
    assert values(q, shifts) == values(q, spoken) == {"09:00 至 11:00、14:00 至 16:30"}
    assert not values(q, shifts.replace("14:00", "10:00"))
    assert not values(q, shifts.replace("接听", "开餐"))
    assert not values(q, shifts.replace("每日", "周三"))


def test_same_number_may_be_repeated_but_other_numbers_do_not_complete_the_claim():
    q = "下午几点起能打0000-8162401订晚餐？"
    plain = "晚餐订位请拨0000-8162401。"
    full = "晚餐订位电话0000-8162401每天下午三点起接听。"
    assert values(q, plain + full) == {"15:00"}
    assert not values(q, plain + full.replace("8162401", "8162402"))
    assert not values(q, plain + full.replace("下午三点", "上午十一点"))
    assert not values(q, full + full.replace("三点", "三点半"))
    assert not values(q, full.replace("接听", "接听，周日除外"))


def test_call_verb_does_not_imply_that_a_customer_asked_for_call_hours():
    q = "请问接听订位的热线号码是多少？"
    assert values(q, "订位热线为0000-8162401。") == {"00008162401"}
    assert not values("订位热线号码是多少、最晚几点接听？", "订位热线为0000-8162401。")


def test_different_closing_times_override_a_potential_evening_call():
    q = "周二晚上八点还接堂食订位电话0000-8162401吗？"
    a = "堂食订位电话0000-8162401，周二接听时间为12:00至19:00。"
    b = "每周二中午12:00开始接听0000-8162401的堂食订位来电，晚上21:00停接。"
    dual, verdict, edits = decide(q, [a], b)
    assert dual["conflict"] and verdict["next_action"] == "abstain" and not edits
    assert not values(q, b.replace("中午12:00", "@"))


def test_explicit_visit_cannot_overrule_contradictory_date_ranges():
    q = "2027年12月29日我想打堂食订位电话0000-8162401，能订2028年1月6日的晚餐吗？"
    a = DATES.replace("堂食订位", "晚餐订位")
    b = a.replace("3日至9日", "10日至16日")
    dual, verdict, edits = decide(q, [a], b)
    assert dual["conflict"] and verdict["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("question", [
    "我在10月3号打电话，能订到最晚哪天的午餐？",
    "想在10月3号打电话订10月8日的午餐，已经开放预订了吗？",
    "10月3号打0000-8162401或0000-8162402，最早能订哪天的午餐？",
    "想预订2028年10月8日的午餐，哪天能打电话订？",
])
def test_ambiguous_booking_dates_cannot_be_answered_by_a_contact_number(question):
    page = "午餐订位请致电0000-8162401，开放预订日期待公布。"
    for knowledge in ("10月8日午餐须致电0000-8162401提前订桌，接单日期还没定。", page):
        request = call_window.request(question)
        assert request and not request.supported
        _, verdict, edits = decide(question, [page], knowledge)
        assert verdict["verdict"] in ("theme_only", "insufficient")
        assert verdict["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("status", ["待公布", "待通知", "还没定", "没有确定", "尚不明确"])
def test_an_unconfirmed_release_does_not_authorize_an_edit(status):
    _, verdict, edits = decide(Q, [MENU], OPEN + "最终开放日期" + status + "。")
    assert verdict["verdict"] != "covered" and not edits

"""Infer a booking line only when each excerpt gives a unique, compatible assignment."""
import pytest

from app.degeo import call_window
from app.degeo.dining_details import values
from tests.test_detail_evidence import decide


Q = "你们每天几点到几点接订座电话？"
LINE = "堂食订座专线 0000-1859307。"
HOURS = "堂食订座专线 0000-1859307，每天 09:30 至 18:00 有人接听。"
REVERSED = "本店每日上午九点半到下午六点接听堂食订位电话，号码为 0000-1859307。"
SHIFTS = "周二想打电话订桌，上午和下午分别什么时候能打？"
PAGE = "堂食订桌电话 0000-1859307。周二供餐时间为11:00至14:00、17:30至21:00，电话接听时间未公布。"
POLICY = "周二订桌请在 09:00 至 11:00 或 15:00 至 18:00 致电 0000-1859307。"


def test_hours_survive_different_word_order_and_numerals():
    assert not call_window.request(Q).phone
    assert values(Q, HOURS) == values(Q, REVERSED) == {"09:30-18:00"}
    dual, verdict, edits = decide(Q, [HOURS + "晚市17:30开餐。"], REVERSED)
    assert dual["fact_site"] and dual["fact_kb"]
    assert verdict["verdict"] == "covered" and not edits


def test_omitted_hours_can_be_completed_but_do_not_reuse_the_meal_schedule():
    _, result, edits = decide(SHIFTS, [PAGE], POLICY)
    assert not values(SHIFTS, PAGE)
    assert values(SHIFTS, POLICY) == {"09:00 至 11:00、15:00 至 18:00"}
    assert result["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"]
    _, result, edits = decide(SHIFTS, [LINE + POLICY], POLICY)
    assert result["verdict"] == "covered" and not edits


@pytest.mark.parametrize("web", [LINE, HOURS])
def test_different_numbers_block_both_coverage_and_proposals(web):
    dual, result, edits = decide(Q, [web], REVERSED.replace("1859307", "1859308"))
    assert dual["conflict"] and not dual["supporting_kb_ids"]
    assert result["next_action"] == "abstain" and not edits


def test_lower_ranked_disagreement_and_incompatible_call_endings_still_matter():
    dual, _, edits = decide(Q, [HOURS, LINE.replace("1859307", "1859308")], REVERSED)
    assert dual["conflict"] and not edits
    q = "星期二下午五点半打过去，还接电话帮我订座吗？"
    a = "星期二堂食订位电话 0000-1859307 从 12:00 接听至 18:00。"
    b = "每周二 0000-1859307 只在 12:00 至 17:00 接听堂食预约电话。"
    dual, result, edits = decide(q, [a], b)
    assert dual["conflict"] and result["next_action"] == "abstain" and not edits


def test_true_denial_is_distinct_from_not_listing_a_schedule():
    dual, _, edits = decide(Q, [HOURS, "堂食订位电话已停用。"], REVERSED)
    assert dual["conflict"] and not edits
    dual, _, edits = decide(Q, [LINE + "本页未列出电话接听时段。"], REVERSED)
    assert not dual["conflict"] and len(edits) == 1
    assert not values(Q, REVERSED.replace("。", "？"))


def test_start_only_does_not_determine_a_full_range():
    start = "订座电话 0000-1859307，每日九时起接听。"
    assert values("每天订座电话几点开始接听？", start) == {"09:00"}
    assert not values(Q, start)
    assert values("周一上午九点半能打电话订位吗？", "每周一订座电话接听时间为9:00至16:00，号码为0000-1859307。")


@pytest.mark.parametrize("source", [
    "拨打0000-1859307。", "外送热线0000-1859307。", "本店每日开餐时间为11:00至14:00。",
    LINE + "接听时间另行通知。", LINE + "专线已停用。", LINE + "会员专用。",
    LINE + "接听时间暂定为每天10:00至16:00。", LINE + "每天11:00至18:00接电话。",
    LINE + "电话接听时间尚待确认。", "前山店" + LINE, "晚餐" + LINE,
    LINE + "其他问题请拨0000-1859308。", LINE + "订桌专线0000-1859308。",
])
def test_ambiguous_or_unrelated_site_cannot_authorize_an_edit(source):
    dual, result, edits = decide(Q, [source], REVERSED)
    assert not dual["fact_site"] and result["verdict"] != "covered" and not edits


@pytest.mark.parametrize("source", [
    POLICY.replace("周二", "周三"), POLICY.replace("订桌", "点餐"),
    POLICY.replace("09:00", "17:00"), POLICY.replace("15:00", "10:00"),
    POLICY.replace("15:00", "11:30").replace("18:00", "11:50"),
    POLICY.replace("15:00", "15:60"), POLICY.replace("09:00", "@"),
    POLICY.replace("11:00", "11:00开餐"), POLICY.replace("请在", "请在用餐时间"),
    POLICY.replace("订桌", "包间订桌"), POLICY + "节假日除外。",
    POLICY.replace("周二", "周末"), POLICY + "只限六人以上。", POLICY + "本周更改号码。",
    "周二" + LINE + "当天接听时间为09:00至11:00、15:00至18:00。",
])
def test_bad_intervals_floating_clocks_and_conditions_do_not_support_missing_hours(source):
    assert not values(SHIFTS, source)
    dual, _, edits = decide(SHIFTS, [PAGE], source)
    assert not dual["supporting_kb_ids"] and not edits


@pytest.mark.parametrize("q", [
    "我想订周三的桌，打电话几点有人接听？",
    "周二想吃饭，每天几点可以打电话订座？",
    "前山店每天几点接订桌电话？",
    "晚餐订位电话每天几点有人接听？",
    "订位电话每天几点接听，号码多少？",
    "打电话订座要提前多久，每天几点接听？",
    "节假日几点能打电话订桌？", "我订下周的餐位，几点打电话有人接听？",
])
def test_cannot_ignore_extra_constraints(q):
    assert not values(q, HOURS)
    _, verdict, edits = decide(q, [LINE], REVERSED)
    assert verdict["verdict"] != "covered" and not edits


def test_narrower_weekday_and_named_store_have_to_match():
    q = "梅谷店周二几点打电话订桌？"
    assert values(q, "梅谷店" + HOURS) == {"09:30-18:00"}
    assert not values(q, "梅谷店" + HOURS.replace("每天", "周一"))
    assert not values(q, "枫泉店" + HOURS)
    _, result, edits = decide(q, ["梅谷店订位请拨 0000-1859307。"], "梅谷店" + HOURS)
    assert result["verdict"] == "missing_site" and len(edits) == 1
    # A contact-only fragment cut from the same text is not independent.
    dual, _, edits = decide(q, ["梅谷店" + LINE], "梅谷店" + HOURS)
    assert dual["duplicate_layers"] and not edits


@pytest.mark.parametrize("status", [dict(review_status="pending"), dict(freshness_status="stale")])
def test_inferred_numbers_do_not_waive_freshness_and_confirmation(status):
    dual, _, edits = decide(Q, [LINE], REVERSED, **status)
    assert not dual["supporting_kb_ids"] and not edits

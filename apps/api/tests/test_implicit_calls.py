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


@pytest.mark.parametrize("q,policy,wrong", [
    (Q, HOURS, "堂食订位电话0000-1859307每天上午九点半开始接听，下午五点停止接听。"),
    ("我周二有空给海泉食府打电话订位，什么时间有人接？",
     "每周二，海泉食府堂食订位专线0000-1859307只在12:00至18:00由前台接听。",
     "食府前台周二下午一点才开始接听堂食订座专线0000-1859307，接到下午六点。"),
    ("工作日想打电话订桌，最晚接到几点？",
     "工作日堂食订桌专线0000-1859307于19:00停止接听。",
     "堂食订座请致电0000-1859307，工作日晚间接听这部专线的截止时间为八点。"),
    ("堂食订位电话每天上午和下午分别几点接听？",
     "堂食订座专线0000-1859307每日分两班接听，09:00至11:00，下午14:00至17:00，其余时间无人接听。",
     "每日09:00至11:00、下午14:00至16:00有人接听堂食订位电话0000-1859307，其他时间请勿拨打。"),
])
def test_adding_a_correct_sentence_cannot_mask_an_existing_conflict(q, policy, wrong):
    assert values(q, policy) and values(q, wrong)
    for page in (wrong, wrong + policy, policy + wrong):
        dual, result, edits = decide(q, [page], policy)
        assert dual["conflict"] and result["next_action"] == "abstain" and not edits


def test_only_an_explicit_reference_can_carry_the_booking_line_across_a_sentence():
    q = "每天上午和下午分别几点打订位电话？"
    continuation = "每天分两班接听这部订桌专线，上午九点至十一点，午后两点至五点。"
    assert values(q, LINE + continuation) == {"09:00 至 11:00、14:00 至 17:00"}
    for changed in (continuation.replace("这部", "另一部"), continuation.replace("订桌", "送餐"),
                    continuation.replace("这部订桌专线", ""), "午市营业。" + continuation):
        assert not values(q, LINE + changed)


def test_instruction_to_give_a_name_is_not_a_time_or_an_eligibility_rule():
    q = "去沐川小馆用餐，每天几点能打电话订桌？"
    gap = "沐川小馆堂食订桌请打0000-1859307，请告知姓名和人数。"
    _, verdict, edits = decide(q, [gap], HOURS)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1
    for condition in ("六人起订", "先转订金", "仅限会员", "晚餐停订", "预计下月恢复"):
        _, verdict, edits = decide(q, [gap.replace("请告知姓名和人数", condition)], HOURS)
        assert not edits and verdict["verdict"] != "covered"


def test_preposed_call_interval_must_govern_the_booking_line():
    q = "周四可以打电话订位的时段？"
    instruction = "每周四请在上午九点至下午三点之间拨打订位电话0000-1859307。"
    assert values(q, instruction) == {"09:00-15:00"}
    assert not values(q, instruction.replace("订位", "外送"))
    assert not values(q, instruction.replace("之间", "开餐后"))
    assert not values(q, instruction.replace("。", "，这段时间暂停接听。"))


INVITE = "到店就餐可拨打0000-1859307预订餐位。"
STAFFED = "每日上午九点半至下午六点有前台接电话，双休日也相同。"


@pytest.mark.parametrize("notice", [
    INVITE + STAFFED,
    "请打0000-1859307预订桌子，每天上午九点半到下午六点接听。",
    "请致电0000-1859307留座。每天09:30-18:00都有专人接听。",
    LINE + "该号码每日09:30至18:00接听。",
    LINE + "这条订座专线每天上午九点半到下午六点接电话。",
])
def test_close_booking_context_or_direct_reference_carries_only_its_own_hours(notice):
    assert values(Q, notice) == {"09:30-18:00"}
    dual, verdict, edits = decide(Q, [notice], REVERSED)
    assert dual["fact_site"] and verdict["verdict"] == "covered" and not edits
    other = REVERSED.replace("六点", "五点")
    for page in (notice, notice + other):
        dual, verdict, edits = decide(Q, [page], other)
        assert dual["conflict"] and verdict["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("page", [
    "周二请打0000-1859307预订座位。如需靠窗的座位，订桌时一并说明即可。",
    "大堂与包厢均可拨打订位电话0000-1859307预订。需要儿童餐椅，来电时告知即可。",
    "周二到店就餐，可先拨订座电话0000-1859307留桌。已预订餐位的客人也可以拨打该电话调整用餐人数。",
    "打0000-1859307预约餐桌。",
])
def test_only_a_complete_ordinary_table_assignment_can_establish_an_omission(page):
    dual, verdict, edits = decide(SHIFTS, [page], POLICY)
    assert not dual["fact_site"] and verdict["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"]
    _, verdict, edits = decide(SHIFTS, [page + POLICY], POLICY)
    assert verdict["verdict"] == "covered" and not edits
    dual, verdict, edits = decide(SHIFTS, [page], POLICY.replace("1859307", "1859308"))
    assert dual["conflict"] and verdict["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("source", [
    INVITE + "另一条专线每天09:30至18:00接听。",
    INVITE + "该电话每天转接到分机后接听。",
    INVITE + "每日09:30至18:00接电话。", LINE + STAFFED,
    INVITE + "每天供餐时间09:30至18:00。" + STAFFED,
    INVITE + "每日09:30至18:00有专人接听，周末除外。",
    INVITE + STAFFED.replace("每日", "周二"), INVITE + STAFFED.replace("每日", "12月31日"),
    INVITE + STAFFED.replace("六点", "六点左右"), INVITE + "节假日仅接听会员电话。",
    INVITE + "只需预约包厢，致电时一并说明。",
    INVITE + "如需儿童餐椅，须在中午之前来电告知。",
    INVITE + "已预订餐位的客人也可以拨打该电话调整用餐人数，仅限午市。",
    INVITE + "请改拨0000-1859308。" + STAFFED, "石桥店" + INVITE + STAFFED,
    "拨打晚餐订位电话0000-1859307留桌。", "来店可拨打0000-1859307咨询餐位。",
    "仅包间可通过订位电话0000-1859307预约。", "团购请拨0000-1859307预订堂食座位。",
    "散座和包间都能通过晚餐订座专线0000-1859307预约。",
    "致电0000-1859307预约周二餐桌。", "周二请拨0000-1859307预订餐位。",
    "请拨0000-1859307预订餐位？", "转接0000-1859307预订餐位。",
    "拨打0000-1859307预约餐位。北楼店每日09:30至18:00有专人接听。",
    LINE + "该电话每日09:30至18:00由外卖部接听。",
])
def test_ambiguous_or_conditional_invitations_do_not_license_suggestions(source):
    assert not values(Q, source)
    dual, verdict, edits = decide(Q, [source], REVERSED)
    assert not dual["fact_site"] and verdict["verdict"] != "covered" and not edits


@pytest.mark.parametrize("notice", [
    "周二来店用餐可拨0000-1859307订座，09:30至18:00接听。",
    "周二到店就餐，可拨打0000-1859307预订餐位。该号码09:30至18:00接听。",
    "请打0000-1859307预订餐桌，周二09:30至18:00供餐。",
    "请打0000-1859307预订餐桌，周二09:30至18:00接听，限四人以上。",
])
def test_never_transfer_the_visit_day_to_the_call_or_drop_a_condition(notice):
    q = "周二想打电话订桌，什么时候能打？"
    assert not values(q, notice)
    _, verdict, edits = decide(q, [notice], HOURS)
    assert verdict["verdict"] != "covered" and not edits

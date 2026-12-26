"""Reservation shifts require a call assignment, a day and two ordered intervals."""
import pytest

from app.degeo.preview import PreviewIn, preview
from app.degeo import call_window

OWNER = "金杏茶座"
NUMBER = "0000-1570243"
LINE = f"堂食订位热线{NUMBER}"
GAP = f"{OWNER}支持电话预订堂食餐位，订桌请致电{NUMBER}。带孩子的客人可预留宝宝椅。"
Q = "每天订位电话有哪两个时段有人接听？"
BY_NAME = "每天接订位电话的早班与晚班各是几点到几点？"
HOURS = "上午班09:20到11:50，下午班14:10至17:30。"
SPLIT = f"{OWNER}每日分两班接听{LINE}。" + HOURS
KEEP = LINE + "。该号码每天早班从上午九点二十分接到上午十一点五十分，晚班从下午两点十分接到下午五点半。"


def run(page, knowledge, question=Q):
    return preview(PreviewIn(merchant_id="ceec928c-6bee-498a-896e-98232666a798",
                             question=question, page=page, knowledge=knowledge), OWNER)


def test_shift_pair_roundtrip_and_wrong_end():
    r = run(GAP, SPLIT)
    assert r["proposes_change"] and "09:20 至 11:50、14:10 至 17:30" in r["explanation"]
    assert run(GAP + SPLIT, SPLIT)["verdict"] == "covered"
    assert run(KEEP, SPLIT)["verdict"] == "covered"
    for changed in (SPLIT.replace("09:20", "09:25"), SPLIT.replace("17:30", "17:40"),
                    SPLIT.replace("14:10", "14:20"), SPLIT.replace("11:50", "11:55")):
        r = run(KEEP, changed)
        assert r["conflict"] and not r["proposes_change"]


def test_named_evening_shift_cannot_be_inferred_from_an_afternoon_label():
    assert not run(GAP, SPLIT, BY_NAME)["proposes_change"]
    assert run(GAP, KEEP, BY_NAME)["proposes_change"]
    labelled = SPLIT.replace("上午班", "早班").replace("下午班", "晚班")
    assert run(KEEP, labelled, BY_NAME)["verdict"] == "covered"
    assert run(KEEP, labelled.replace("17:30", "19:10"), BY_NAME)["conflict"]


@pytest.mark.parametrize("query,notice", [
    (BY_NAME, LINE + "每天分两班接听。上午班08:20至11:00，下午班13:00至14:30。"),
    (BY_NAME, LINE + "每天08:20至11:00、18:00至20:30接听。"),
    ("周五打电话订座，早班和晚班分别几点接听？", LINE + "分两班接听，早班08:20至11:00，周五晚班18:00至20:30。"),
    ("请问青岚火锅每天打电话订座，哪两个时段有人接听？", OWNER + LINE + "，每天08:20至11:00、18:00至20:30接听。"),
    (Q, LINE + "每天08:20至11:00、下午两点到05:00接听。"),
])
def test_no_inferred_venue_period_or_day(query, notice):
    result = run(GAP, notice, query)
    assert not result["knowledge"]["sufficient"] and not result["proposes_change"]


@pytest.mark.parametrize("extra", ["周末除外。", "请拨分机。", "会员可预留宝宝椅。", "仅限两人。", "需提前三天。"])
def test_seating_note_does_not_hide_rules(extra):
    r = run(GAP + extra, SPLIT)
    assert not r["proposes_change"] and not r["site"]["sufficient"]


@pytest.mark.parametrize("bad", [
    SPLIT.replace("上午班", "早班"), SPLIT.replace("11:50", "14:10"), SPLIT.replace("09:20", "14:00"),
    SPLIT.replace("11:50", "@"), SPLIT.replace("14:10", "14:65"), SPLIT.replace("下午班", "迎客时间"),
    SPLIT.replace("每日", "星期五"), SPLIT.replace("接听", "接待"), SPLIT.replace("堂食", "外卖"),
    SPLIT.replace("上午班", "厨房上午班"), SPLIT.replace("。上午", "。营业时间。上午"),
    SPLIT.replace("分两班接听", ""), SPLIT.replace("上午班", "周三上午班"),
    KEEP.replace("晚班", "晚餐"), KEEP.replace("该号码", "其他号码"), KEEP.replace("接到", "到", 1),
    KEEP.replace("该号码", "该分机"), KEEP.replace("到下午", "到上午"), KEEP.replace("到下午五点半", "到下午两点十分"),
])
def test_two_unbound_or_incompatible_shifts_cannot_fill_a_gap(bad):
    r = run(GAP, bad)
    assert not r["proposes_change"] and not r["knowledge"]["sufficient"]
    r = run(bad, SPLIT)
    assert not r["proposes_change"] and not r["site"]["sufficient"]


@pytest.mark.parametrize("notice", [
    OWNER + "的唯一" + LINE + "，每日09:20至17:30由接线员接听。",
    OWNER + "仅设一条" + LINE + "，全年每日09:20开始接听，17:30结束接听。",
    "来" + OWNER + "吃饭，提前留桌请拨" + LINE + "。这条热线每天从09:20接听到17:30。",
    OWNER + "工作日安排店员于09:20至17:30接听堂食订位热线，号码为" + NUMBER + "。",
])
def test_personnel_are_not_a_new_service(notice):
    query = call_window.request("工作日想打电话订位，几点到几点有人接？", merchant_name=OWNER)
    assert call_window.assess(query, notice).value == "09:20-17:30"
    for bad in (notice.replace("09:20", "09:70"), notice + "限本周。", notice.replace(OWNER, "南门" + OWNER)):
        assert not call_window.assess(query, bad).value

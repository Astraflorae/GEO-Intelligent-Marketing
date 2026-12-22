"""Distinguish reservations from delivery and check the day before promoting a page."""
import pytest

from app.retrieval.dining_scope import dining_match


@pytest.mark.parametrize("question", [
    "提前订位打哪个电话？",
    "想打电话留张大桌，拨哪个号码？",
    "手头只有外送电话。堂食订座的号码是多少？",
])
@pytest.mark.parametrize("body, grade", [
    ("订座电话为0000-1234567。", 1),
    ("可致电0000-1234567提前订座。", 1),
    ("如需预留店内座位，可致电 0000-1234567 办理预约。", 1),
    ("堂食咨询热线为0000-1234567。", 0),
    ("外卖订单电话为0000-1234567。", -1),
    ("请拨打0000-1234567下单外送。", -1),
    ("订座专线为0000-1234567，外送电话为0000-7654321。", 0),
    ("预订座位请到店。外送电话为0000-7654321。", 0),
    ("订桌电话0000-1234567已暂停使用。", 0),
    ("可线上订座，停车请拨打0000-1234567。", 0),
    ("订座专线可能是0000-1234567。", 0),
    ("周末订座专线为0000-1234567。", 0),
    ("西街店订座专线为0000-1234567。", 0),
])
def test_booking_service(question, body, grade):
    assert dining_match(question, body) == grade


@pytest.mark.parametrize("question", [
    "订位电话和外送专线一样吗？", "堂食订桌和外卖的电话分别是什么？", "订位电话和地址？",
    "听说订座电话换了，两个号码有冲突吗？", "西街店订座电话是多少？", "东街店周四几点开门？",
    "电话订座最晚到几点？", "周一和周二几点关门？", "周五几点停止外送？", "周末几点关门？",
])
def test_multiple_or_variable_requests_are_out_of_scope(question):
    assert dining_match(question, "") is None


@pytest.mark.parametrize("body, grade", [
    ("周四11:00至20:00。", 1), ("星期三营业时间为10:00至18:00。", -1),
    ("周三至周五营业时间为10:00至18:00。", 1), ("周四外卖时间10:00至18:00。", 0),
    ("周四10:00开门。周三18:00关门。", 0), ("周四10:00至18:00。周四11:00至20:00。", 0),
    ("周四10:00至18:00。周四休息。", 0), ("除周三外每天开放。", 0),
    ("周四起预计营业。", 0), ("西街店周四营业时间为11:00至20:00。", 0),
])
def test_day_hours(body, grade):
    assert dining_match("周四几点开门，几点打烊？", body) == grade


def test_branch_meeting_location():
    q = "约在晴海面馆风车店见面，详细地址是哪里，几号？"
    assert dining_match(q, "星月街八十六号就是晴海面馆的风车店。", "晴海面馆") == 1
    assert dining_match(q, "星月街九十六号是晴海面馆新风车店。", "晴海面馆") == -1


@pytest.mark.parametrize("body, grade", [
    ("一套六人份“花间宴”的总价是398元。", -1),
    ("花间宴若选六人份，整份餐费为 368 元。", -1),
    ("花间宴若选四人份，整份餐费为 368 元。", 0),
    ("花间宴四至六人份，每套398元。", 0),
    ("花间宴含六人份甜点，售价398元。", 0),
    ("花间宴四人份和六人份均售398元。", 0),
    ("花间宴原价为六人份398元。", 0),
    ("花间宴六人份价格待定。其他菜品398元。", 0),
])
def test_menus_with_no_explicit_package_marker(body, grade):
    assert dining_match("“花间宴”四人套餐整套多少钱？", body) == grade

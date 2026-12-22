"""Keep dining scopes bound to the actual number, not the nearest matching keyword."""
import pytest

from app.degeo.dining_details import conflict, kind, may_answer, values

BOOK = "想在白梧西店堂食，订座专线是多少？"
MEAL = "白梧西店的暖锅套餐，两人份一套多少钱？"
PHONE = "白梧西店订位热线为0000-0000001。"
PRICE = "白梧西店暖锅双人套餐每份一百二十九元。"


def test_normalize_equivalent_phrasing_and_exclude_foil_when_comparing():
    booking = "预订白梧西店的堂食座位，请拨专线００００ ００００００１。"
    menu = "在白梧西店，点一套两人份的暖锅套餐要￥129.00。"
    assert kind(BOOK) == "contact"
    assert kind(MEAL) == "price"
    assert values(BOOK, PHONE) == values(BOOK, booking) == {"00000000001"}
    assert values(MEAL, PRICE) == values(MEAL, menu) == {"129"}
    assert not conflict(BOOK, [PHONE, booking, "白梧西店外卖专线0000-0000002。"])
    assert not conflict(MEAL, [PRICE, menu, "白梧西店暖锅四人套餐售价229元。"])


@pytest.mark.parametrize("text", [
    "订座热线 0000-0000001，加盟热线 0000-0000002。",
    "如需订座，请拨打电话 0000-0000001。",
    "订位请致电0000-0000001。",
    "请打0000-0000001预订座位。",
    "0000-0000001是堂食订桌专线。",
])
def test_use_only_the_booking_number(text):
    assert values("订座打哪个号码？", text) == {"00000000001"}


@pytest.mark.parametrize("text", [
    "订座另见网站，招商电话0000-0000002。",
    "订座详情请见网站，专线0000-0000002。",
    "订座请联系门店。外卖电话0000-0000002。",
    "电话0000-0000002，网上订位。",
    "订位请加微信，电话0000-0000002。",
    "订座电话0000-00000023，已作废。",
    "不接受电话订桌，电话0000-0000001。",
    "订座电话0000-0000001转201。",
    "订位电话0000-000000100。",
    "订座电话0000-0000001，仅供包间。",
    "据闻订座专线是0000-0000001。",
    "曾用订桌电话0000-0000001。",
    "周末订座电话0000-0000001。",
    "听说订座专线是0000-0000001？",
])
def test_unclear_or_unrelated_phone_is_not_a_booking_fact(text):
    assert not values("订座电话呢？", text)


@pytest.mark.parametrize("text,expected", [
    ("三人套餐总价208元。", "208"),
    ("３人份套餐每份两百零八元。", "208"),
    ("套餐三人份，每套售价一百三十元。", "130"),
    ("三人套餐：￥96.50。", "96.5"),
    ("三人套餐每套九十元。", "90"),
    ("三人套餐一份十七块钱。", "17"),
    ("三人套餐三百元。", "300"),
])
def test_size_and_currency_normalization(text, expected):
    assert values("三人套餐卖多少钱？", text) == {expected}


@pytest.mark.parametrize("text", [
    "双人套餐人均90元。", "双人套餐优惠价90元。", "双人套餐一百八元。",
    "多人套餐两百元。", "双人套餐每套120元起。", "双人套餐90元至130元。",
    "双人套餐的饮料单价9元。", "双人套餐需另付5元。", "双人套餐订金10元。",
    "双人套餐券售价109元。", "双人套餐售价120.123元。", "1到2人套餐109元。",
    "双人套餐价格是￥0。", "双人套餐原价120元，现价99元。", "双人套餐98美元。",
    "双人套餐售罄。单人套餐90元。", "双人套餐每套120元，限量。",
    "三人套餐价格为120元，适合两人。", "双人套餐售价128。", "双人套餐三套119元。",
    "双人套餐售价1 29元。",
])
def test_do_not_substitute_a_different_or_partial_price(text):
    assert not values("双人套餐价格多少？", text)


@pytest.mark.parametrize("question,text", [
    ("订座和外卖电话是多少？", PHONE),
    ("白梧西店订座热线和地址？", PHONE),
    ("白梧西店能否电话订座？", PHONE),
    ("白梧西店的暖锅双人套餐多少钱，含饮料吗？", PRICE),
    ("暖锅双人和四人套餐各多少钱？", PRICE),
    ("暖锅双人套餐的会员价是多少钱？", PRICE),
    ("暖锅双人套餐A多少钱？", PRICE),
])
def test_unsupported_question_constraints_are_not_dropped(question, text):
    assert kind(question)
    assert not values(question, text)


@pytest.mark.parametrize("question,unrelated", [
    (BOOK, "白梧西店外卖下单专线0000-0000002。"),
    (BOOK, "白梧南店堂食订位电话0000-0000002。"),
    (MEAL, "白梧西店的暖锅四人套餐每套260元。"),
    (MEAL, "白梧西店的冰果双人套餐每套120元。"),
    (MEAL, "白梧西店的海鲜暖锅双人套餐每套100元。"),
    (MEAL, "白梧东店的暖锅双人套餐每套130元。"),
])
def test_different_scope_is_not_an_ambiguous_answer(question, unrelated):
    assert not values(question, unrelated)
    assert not may_answer(question, unrelated)


@pytest.mark.parametrize("question,unclear", [
    (BOOK, "白梧西店的订座热线暂未开通。"),
    (BOOK, "订位电话尚未确认。"),
    (MEAL, "白梧西店的暖锅双人套餐只在周末优惠，每人39元。"),
    (MEAL, "双人份暖锅套餐的售价待定。"),
])
def test_uncertainty_must_not_be_mistaken_for_absence(question, unclear):
    assert not values(question, unclear)
    assert may_answer(question, unclear)


@pytest.mark.parametrize("question,positive,alternative,denial", [
    (BOOK, PHONE, "白梧西店订桌专线：0000-0000002。", "白梧西店已暂停订位。"),
    (MEAL, PRICE, "白梧西店暖锅两人套餐每套130元。", "白梧西店暖锅双人套餐已下架。"),
])
def test_disagreement_within_or_across_rows(question, positive, alternative, denial):
    assert len(values(question, positive + alternative)) == 2
    assert conflict(question, [positive, alternative])
    assert not values(question, positive + denial)
    assert conflict(question, [positive, denial])
    assert not conflict(question, [denial])


def test_not_generic_price_or_telephone():
    assert not kind("加盟电话是多少？")
    assert not kind("鲜虾套餐价格多少？")
    assert not kind("无线鼠标多少钱？")

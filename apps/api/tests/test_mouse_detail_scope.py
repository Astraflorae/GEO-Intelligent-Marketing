"""Scoped product facts on invented SKUs, without the database or a model."""
import pytest

from app.degeo.product_scope import detail_conflict, detail_may_answer, detail_request, detail_values, measurement


MODES = "北桥 P-17 无线鼠标有哪几种连接方式？"
STORE = "北桥 P-17 无线鼠标的 USB 接收器平时放在哪里？"
TERM = "北桥 P-17 无线鼠标的整机质保是多久？"
PRODUCT = "北桥 P-17 无线鼠标"
DUAL = PRODUCT + "支持蓝牙和 2.4GHz USB 接收器两种连接方式。"
SLOT = PRODUCT + "的接收器收纳槽在电池仓内。"
PERIOD = PRODUCT + "整机保修期为18个月。"


@pytest.mark.parametrize("q,a,b", [
    (MODES, DUAL, "无线鼠标p-17既能通过蓝牙配对，也能插入 2.4 G 接收器连接。"),
    (MODES, DUAL, "北桥P-17无线鼠标支持 USB 2.4 GHz 接收器与蓝牙 5.1 双模连接。"),
    (STORE, SLOT, "打开北桥P-17无线鼠标的电池舱，就能在里面的卡槽中找到接收器。"),
    (STORE, PRODUCT + "接收器放在机身底部的磁吸槽内。", PRODUCT + "底面的收纳槽中可以找到接收器。"),
    (STORE, PRODUCT + "的接收器收在鼠标尾部的小抽屉里。", "拉开" + PRODUCT + "尾端的抽屉，就能取出接收器。"),
    (TERM, PERIOD, PRODUCT + "提供一年半的整机质保服务。"),
    (TERM, PERIOD, PRODUCT + "的整机保修期限是十八个月。"),
    (TERM, PERIOD, PRODUCT + "的整机保修期为 1.5 年。"),
    (TERM, PRODUCT + "享有两年整机质保。", PRODUCT + "整机保修 24 个月。"),
    (TERM, PRODUCT + "本体保修半年。", PRODUCT + "提供 6 个月的整机保修。"),
])
def test_equal_facts(q, a, b):
    assert detail_request(q)
    assert len(detail_values(q, a)) == 1
    assert detail_values(q, a) == detail_values(q, b)
    assert detail_may_answer(q, a) and detail_may_answer(q, b)
    assert not detail_conflict(q, [a, b])


def test_generic_mouse_question_still_binds_to_one_specific_mouse():
    assert detail_values("P-17鼠标接收器收在什么位置？", SLOT) == detail_values(STORE, SLOT)
    assert detail_values("P-17鼠标整机质保多久？", PERIOD) == {"18mo"}
    assert not detail_values("P-17有线鼠标整机质保多久？", PERIOD)


@pytest.mark.parametrize("q,answer,other", [
    (MODES, DUAL, PRODUCT + "仅支持蓝牙连接。"),
    (MODES, DUAL, PRODUCT + "不支持使用接收器连接。"),
    (STORE, SLOT, PRODUCT + "的接收器存放在鼠标尾部的收纳槽里。"),
    (STORE, SLOT, PRODUCT + "的接收器不在电池仓内。"),
    (TERM, PERIOD, PRODUCT + "享有两年整机保修。"),
    (TERM, PERIOD, PRODUCT + "没有整机保修。"),
])
def test_disagreement_or_denial_must_survive_ranking(q, answer, other):
    assert detail_conflict(q, [answer, other])
    assert detail_conflict(q, [other + answer])
    assert not detail_conflict(q, [answer, other.replace("P-17", "P-71")])


@pytest.mark.parametrize("q,claim", [
    (MODES, "支持蓝牙 5.1 连接。"),
    (MODES, "支持蓝牙。北桥 P-17 无线鼠标可连接 2.4G 接收器。"),
    (MODES, "包装中有蓝牙适配器和 2.4G 接收器。"),
    (MODES, "的键盘支持蓝牙与 2.4G 接收器连接。"),
    (MODES, "的同系列产品支持蓝牙与 2.4G 接收器连接。"),
    (MODES, "的合作厂商支持蓝牙或 2.4G 接收器连接。"),
    (MODES, "支持蓝牙和 12.4G 接收器连接。"),
    (MODES, "支持蓝牙和 2.4G 接收器连接吗？"),
    (MODES, "可能支持蓝牙和 2.4G 接收器连接。"),
    (MODES, "不支持蓝牙和 2.4G 接收器连接。"),
    (MODES, "附赠支持蓝牙和 2.4G 接收器连接的键盘。"),
    (STORE, "没有接收器收纳槽。"),
    (STORE, "的接收器不在电池仓内。"),
    (STORE, "接收器应插入电脑，电池仓里有一节电池。"),
    (STORE, "的备用接收器放在底部。"),
    (STORE, "的接收器在电池仓外侧。"),
    (STORE, "的接收器在电池仓下方。"),
    (STORE, "的接收器收纳槽可能在尾部。"),
    (TERM, "整机保修期限为一年或两年。"),
    (TERM, "的接收器质保两年。"),
    (TERM, "赠品享受一年整机保修。"),
    (TERM, "整机保修期最长 3 年。"),
    (TERM, "整机保修 1 至 2 年。"),
    (TERM, "整机保修期为 999 个月。"),
    (TERM, "整机保修 3 年，另有 1 年延保。"),
    (TERM, "整机保修两年仅限会员。"),
    (TERM, "不提供一年整机保修。"),
])
def test_partial_qualified_conditional_or_unsupported(q, claim):
    assert not detail_values(q, PRODUCT + claim)


@pytest.mark.parametrize("q,claim", [(MODES, DUAL), (STORE, SLOT), (TERM, PERIOD)])
def test_cannot_switch_sku_or_supply_a_composite_answer(q, claim):
    for new in ("P-17 Pro", "P-17X", "P-71", "P-17 和 P-10", "P-17海外版"):
        assert not detail_values(q, claim.replace("P-17", new))
    assert not detail_values(q.replace("P-17", "P-17 Pro"), claim)
    assert not detail_values(q + "售价多少？", claim)
    assert not detail_values(q + "以及整机保修多久和连接方式？", claim)
    assert not detail_values(q, claim.replace("鼠标", "鼠标垫"))
    assert not detail_values(q, claim.replace("无线鼠标", "键盘"))


@pytest.mark.parametrize("q", [
    "北桥无线鼠标有几种连接方式？", "北桥 P-17 无线鼠标装几节电池？",
    "北桥 P-17 和 P-18 无线鼠标分别享受多久保修？", "北桥 P-17 鼠标垫质保几年？",
])
def test_generic_or_distinct_product_question(q):
    assert not detail_request(q)


@pytest.mark.parametrize("q,partial,unrelated", [
    (MODES, "仅提及蓝牙。", SLOT),
    (MODES, "不支持蓝牙。", PERIOD),
    (MODES, "的连接方式有待确认。", PRODUCT + "的2.4G接收器收纳在电池仓。"),
    (TERM, "整机保修期一年或两年。", PRODUCT + "的接收器保修6个月。"),
    (TERM, "不提供整机质保。", DUAL),
    (STORE, "的接收器不在箱内。", DUAL),
    (STORE, "接收器位于掌托下方。", PERIOD),
])
def test_review_hint_is_scoped_and_never_promotes_a_partial_fact(q, partial, unrelated):
    ambiguous = PRODUCT + partial
    assert detail_may_answer(q, ambiguous)
    assert not detail_values(q, ambiguous)
    assert not detail_may_answer(q, unrelated)
    assert not detail_may_answer(q, ambiguous.replace("P-17", "P-71"))
    assert not detail_may_answer(q, ambiguous.replace("P-17", "P-17 Pro"))
    assert not detail_may_answer(q, PRODUCT + "。\n" + ambiguous.replace("P-17", "P-71"))


@pytest.mark.parametrize("ask", ["连上笔记本的办法有哪些？", "有几种连法？", "连接台式机的方法都是什么？"])
def test_colloquial_connect_question_does_not_accept_identity(ask):
    q = PRODUCT + ask
    assert detail_request(q)
    assert not detail_values(q, PRODUCT + "是人体工学产品。")
    assert not detail_values(q, PERIOD)
    assert not detail_values(q, SLOT)
    assert detail_values(q, PRODUCT + "仅支持蓝牙与2.4G无线接收器两种方式。") == detail_values(q, DUAL)
    assert detail_values(q, PRODUCT + "可以插上配套的2.4G接收器，也能用蓝牙连接。") == detail_values(q, DUAL)
    assert detail_conflict(q, [DUAL, PRODUCT + "只能使用蓝牙连接。"])
    assert detail_conflict(q, [DUAL, PRODUCT + "只有2.4GHz接收器连接一种方式。"])


@pytest.mark.parametrize("suffix", [
    "仅支持蓝牙，随箱附有2.4GHz接收器。",
    "支持蓝牙和2.4GHz接收器，属于单模鼠标。",
    "支持蓝牙和2.4GHz接收器，也可使用Wi-Fi连接。",
    "有两种连接方法，只能用蓝牙。",
    "可以采用蓝牙连接，另有扩展坞和2.4GHz接收器。",
    "支持蓝牙与配套的2.4GHz接收器，可能另有有线连接。",
])
def test_only_complete_consistent_mode_lists(suffix):
    assert not detail_values(MODES, PRODUCT + suffix)


@pytest.mark.parametrize("a,b", [
    ("在底侧电源开关旁边有USB接收器专用卡槽。", "的接收器放在机身底面紧靠电源开关的收纳槽里。"),
    ("的接收器在鼠标背面的磁吸式盖板下方的收纳槽里。", "取下鼠背的磁吸盖，接收器就在盖下的卡槽里。"),
])
def test_storage_landmark_and_slot_must_describe_same_location(a, b):
    assert detail_values(STORE, PRODUCT + a)
    assert detail_values(STORE, PRODUCT + a) == detail_values(STORE, PRODUCT + b)
    assert detail_conflict(STORE, [SLOT, PRODUCT + a])


@pytest.mark.parametrize("claim", [
    "底面设有电源开关，包装盒里有USB接收器。",
    "打开磁吸盖，接收器在盖下的卡槽里。",
    "的电源开关旁也可能有接收器专用收纳槽。",
    "揭开背部磁吸盖，随附的接收器在充电器的盖下的收纳槽中。",
])
def test_do_not_guess_unresolved_locations(claim):
    assert not detail_values(STORE, PRODUCT + claim)


CELL_Q = PRODUCT + "换电池要选什么规格，每次使用几节？"


@pytest.mark.parametrize("claim", [
    "需装二节七号（AAA）电池。",
    "的电池型号是 AAA（七号），每次使用2节。",
    "使用7号(aaa)干电池，每台需安装两节。",
])
def test_equivalent_formats_in_both_orders(claim):
    text = PRODUCT + claim
    assert detail_request(CELL_Q)
    assert measurement(CELL_Q, text) == {"cells": {"2"}, "cell_size": {"7"}}
    assert detail_values(CELL_Q, text) == {"2x7"}
    assert detail_may_answer(CELL_Q, text)
    assert detail_conflict(CELL_Q, [text, PRODUCT + "用两节5号电池。"])
    assert not detail_values(CELL_Q + "还支持哪些连接方式？", text)
    assert not detail_values(CELL_Q + "鼠标尺寸多大？", text)


@pytest.mark.parametrize("claim", [
    "使用2节五号(AAA)电池。",
    "采用AA（七号）电池供电，每台装两节。",
    "电池规格为AAA，键盘每台装两节。",
    "的电池尺寸是7号。每次使用两节。",
    "的电池尺寸是7号，每只鼠标装一节或两节。",
    "可选用AAA或AA电池，每台需安装两节。",
    "赠送AAA电池，每次装两节。",
    "需要电池，电池盒使用2节7号电池。",
    "使用2节七号电池，每台需装3节。",
    "海外版使用2节七号电池。",
    "包装有一节七号电池，随附的遥控器每次使用一节。",
])
def test_unbound_or_inconsistent_cell_format_cannot_answer(claim):
    assert not detail_values(CELL_Q, PRODUCT + claim)
    assert detail_may_answer(CELL_Q, PRODUCT + claim)


def test_reverse_whole_term_scope():
    assert detail_values(TERM, PRODUCT + "本体享受两年半的质保服务。") == {"30mo"}
    assert not detail_values(TERM, PRODUCT + "本体的按键享受两年半的质保服务。")
    assert not detail_values(TERM, PRODUCT + "整机提供最多十个月的保修。")

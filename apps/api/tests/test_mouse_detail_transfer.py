"""Separate customer phrasing from the evidence needed for the exact device."""
import pytest

from app.degeo.product_scope import detail_checks, detail_conflict, detail_may_answer, detail_values
from tests.test_detail_evidence import decide


MOUSE = "云溪 A-315 无线鼠标"
MODES = f"{MOUSE}支持哪几种连接方式？"
PLACE = f"{MOUSE}不用时把 USB 接收器放在哪里？"
PURCHASE = f"{MOUSE}整机从购买当天起能保修多久？"
POWER = f"我已经下单了{MOUSE}，要准备几节几号电池？"
PAIR = MOUSE + "支持蓝牙和 2.4 GHz 接收器双模连接。"
RADIO = MOUSE + "只有一种连接方式，需插入2.4 GHz 的 USB 无线接收器。"
POWER_INFO = MOUSE + "装电池时，需放入两节 AAA 规格的七号电池。"
BOTTOM = MOUSE + "底面外露的凹槽中可以找到接收器。"
EXPOSED = MOUSE + "底面外侧设有 USB 接收器磁吸收纳槽。"
TAIL = MOUSE + "的 USB 接收器收纳槽位于鼠标底部靠近尾端的外侧。"
WARRANTY = MOUSE + "自购买之日起享受两年整机保修。"


@pytest.mark.parametrize("question,site,kb", [
    (MODES, MOUSE + "仅支持通过 USB 接收器进行 2.4 GHz 无线连接。", RADIO),
    (MODES, RADIO, MOUSE + "仅有一种连接方式，须使用 2.4GHz 的 USB 接收器。"),
    (MODES, PAIR, "云溪 A-315 鼠标既可直接与电脑蓝牙配对，也可插入配套的 USB 接收器走 2.4 GHz 无线连接。"),
    (POWER, MOUSE + "由2节七号（AAA）电池供电。", POWER_INFO),
    (PLACE, EXPOSED, MOUSE + "用完后，可将接收器吸附在鼠标底面外露的凹槽中。"),
    (PLACE, BOTTOM, EXPOSED),
    (PLACE, TAIL, "将" + MOUSE + "翻过来，底侧后部有个外露卡槽，可直接卡入 USB 接收器。"),
    (PURCHASE, WARRANTY, "从购入当天算起，" + MOUSE + "整机保修期为24个月。"),
    (PURCHASE, WARRANTY, MOUSE + "整机保修期从购机当日算起，合计 24 个月。"),
    (PURCHASE, WARRANTY, MOUSE + "整机质保两年，自购买之日起算。"),
    (PURCHASE, WARRANTY, MOUSE + "享有自购入当日起两年整机保修。"),
])
def test_same_claim_two_forms_and_independent_controls(question, site, kb):
    assert detail_values(question, site)
    assert detail_values(question, site) == detail_values(question, kb)
    assert detail_may_answer(question, kb)
    assert not detail_conflict(question, [site, kb])
    for suffix in ("S", " Pro", "海外版"):
        assert not detail_values(question, kb.replace("A-315", "A-315" + suffix))
    assert not detail_values(question, kb.replace("鼠标", "鼠标垫"))
    assert not detail_values(question, kb.replace("云溪", "可能是云溪"))
    assert not detail_values(question + "价格如何？", kb)
    other = site.replace("A-315", "A-316")
    dual, verdict, edits = decide(question, [other, site], kb)
    assert dual["fact_site"] and dual["fact_kb"] and dual["site_doc"]["id"] == "s1"
    assert verdict["verdict"] == "covered" and not edits
    dual, verdict, edits = decide(question, [other], kb)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"] and not edits[0]["auto_publish"]
    assert not decide(question, [other], kb, review_status="pending")[-1]


@pytest.mark.parametrize("question,claim,conflicting", [
    (MODES, PAIR, RADIO),
    (MODES, RADIO, MOUSE + "不支持 USB 接收器进行 2.4 GHz 无线连接。"),
    (POWER, POWER_INFO, MOUSE + "只需要一节七号电池。"),
    (POWER, POWER_INFO, MOUSE + "无需使用电池。"),
    (PLACE, EXPOSED, MOUSE + "接收器收在电池仓内。"),
    (PLACE, TAIL, MOUSE + "的接收器不在底部。"),
    (PURCHASE, WARRANTY, MOUSE + "整机保修期自购入当天算起，共18个月。"),
    (PURCHASE, WARRANTY, MOUSE + "整机质保已取消。"),
])
def test_conflict_prevents_web_edits(question, claim, conflicting):
    assert detail_conflict(question, [claim, conflicting])
    assert not detail_conflict(question, [claim, conflicting.replace("A-315", "A-316")])
    dual, result, edits = decide(question, [conflicting], claim)
    assert dual["conflict"] and not result["sufficient"] and not edits


@pytest.mark.parametrize("q,body", [
    (POWER, "使用两节 AAA 型五号电池。"),
    (POWER, "使用两节 AA 规格的七号电池。"),
    (POWER, "包装中附带两节 AAA 规格的七号电池。"),
    (POWER, "使用两节 AAA 规格的七号电池或一节五号电池。"),
    (POWER, "需放入两节电池。七号电池另售。"),
    (MODES, "仅支持通过 USB 接收器进行 12.4 GHz 无线连接。"),
    (MODES, "随附 USB 接收器进行 2.4 GHz 无线连接。"),
    (MODES, "通过 USB 接收器进行 2.4 GHz 无线连接。"),
    (MODES, "支持蓝牙和 2.4 GHz 无线接收器，也能用有线方式连接。"),
    (PLACE, "底面有个凹槽。充电器的外露卡槽可直接卡入 USB 接收器。"),
    (PLACE, "底座底部外侧有接收器收纳槽。"),
    (PLACE, "也许底部外侧有接收器收纳槽。"),
    (PLACE, "的接收器在电池仓外侧。"),
    (PLACE, "的另购接收器可吸附在鼠标底面外露的卡槽里。"),
    (PURCHASE, "整机保修两年。"),
    (PURCHASE, "自签收之日起提供两年整机保修。"),
    (PURCHASE, "自购买之日起享有两年接收器质保。"),
    (PURCHASE, "自购买之日起享有两年整机保修，仅限会员。"),
    (PURCHASE, "购买日起整机保修可选1至2年。"),
    (PURCHASE, "整机保修期为 1 自购机当天起 8 个月。"),
    (PURCHASE, "自购买之日起享有两年整机质保，支持延保。"),
    (PURCHASE, "自购买之日起售后的接收器质保为两年。"),
])
def test_condition_scope_and_accessories(q, body):
    text = MOUSE + body
    assert not detail_values(q, text)
    assert not decide(q, ["商家介绍。"], text)[-1]


def test_purchase_event_and_duration_cannot_be_taken_from_different_clauses():
    assert not detail_values(PURCHASE, "从购买之日起退换期七天，" + MOUSE + "整机保修两年。")
    assert not detail_values(PURCHASE, "自购买之日起算。" + MOUSE + "整机保修期为两年。")
    assert not detail_values(PURCHASE.replace("购买", "签收"), WARRANTY)
    assert not detail_values(PURCHASE, "2026年3月售出的" + WARRANTY)


FAMILY = "云溪 A-315"
TERM = MOUSE + "整机保修期是多久？"
THREE = "提供 USB 有线、蓝牙及 2.4G 接收器三种连接模式，随盒数据线支持有线操作。"


@pytest.mark.parametrize("question,statement,part", [
    (POWER, "的电池仓采用两节 AAA 干电池。", "2 节 7 号"),
    (MOUSE + "要买几颗电池、什么规格的？", "需要同时装入 1 颗 AA（五号）电池。", "1 节 5 号"),
    (MODES, "支持两种连接方式，分别是蓝牙和通过随附的 USB-C 接收器进行的 2.4 GHz 无线连接。", "蓝牙和"),
    (MODES, THREE, "USB 有线"),
    (PLACE, "随机附带的 USB 接收器预放在底面电池盖内，收纳槽紧挨电池正极。", "电池仓"),
    (PLACE, "的接收器收纳口设在鼠标尾部，打开尾部软胶盖即可把接收器插入卡槽。", "尾部"),
    (TERM, "的整机保修期为一年，从订单签收日开始计算。", "自签收日起 12 个月"),
])
def test_short_product_notes_need_the_same_family_code_and_property(question, statement, part):
    assert detail_values(question, FAMILY + statement)
    check = detail_checks(question, FAMILY + statement)[1]
    assert check["ok"] and part in check["value"]
    for wrong in ("A-315", "云端 A-315", "新云溪 A-315", "云溪 A-315S", "云溪 A-315 Pro",
                  "云溪 A-315 键盘", "云溪 A-315 充电器", "云溪 A-315 鼠标垫", "云溪 A-315 海外版"):
        assert not detail_values(question, wrong + statement), wrong
        assert not decide(question, ["店铺介绍。"], wrong + statement)[-1]
    assert not detail_values(question, FAMILY + "或许" + statement)
    assert not detail_values(question.replace("云溪 ", ""), FAMILY + statement)


def test_reused_designation_in_another_explicit_family():
    foreign = "新云溪 A-315 无线鼠标的整机保修期为18个月。"
    assert not detail_values(TERM, foreign)
    assert not detail_checks(TERM, foreign)[0]["ok"]
    assert not detail_values(POWER, "云溪 A-315 的鼠标脚垫使用 2 节 AAA 电池。")


def test_neutral_inventory_may_introduce_one_complete_battery_instruction():
    header = MOUSE + "｜包装内有鼠标、迷你接收器和说明书。"
    clause = "电池请自备，装入两节七号电池后即可开机。"
    assert detail_values(POWER, header + clause) == {"2x7"}
    for mixed in (header + "键盘" + clause, header.replace("鼠标、", "键盘、") + clause,
                  header + "A-390 " + clause, header + "\n" + clause, MOUSE + "使用两节电池。七号电池。"):
        assert not detail_values(POWER, mixed)
    empty = MOUSE + "包装不含干电池，请提前准备。"
    assert not detail_may_answer(POWER, empty)
    assert detail_may_answer(POWER, empty + "使用两节5号电池。")
    assert not decide(POWER, [empty + "使用两节5号电池。"], POWER_INFO)[-1]


def test_three_modes_require_explicit_wired_data_mode():
    ask = MODES + "插线能用吗？"
    list_ = "支持三种连接。办公可用蓝牙，游戏时可选 2.4 GHz 无线接收器，也能插上随附的 USB 数据线切到有线模式。"
    assert detail_values(ask, MOUSE + list_) == detail_values(ask, FAMILY + THREE)
    assert detail_conflict(MODES, [FAMILY + THREE, PAIR])
    for wrong in (PAIR, FAMILY + THREE.replace("USB 有线", "USB 充电"),
                  MOUSE + list_.replace("有线模式", "充电模式"), MOUSE + list_.replace("游戏时", "其他款式"),
                  MOUSE + list_.replace("2.4", "12.4"), MOUSE + list_.replace("蓝牙", "耳机蓝牙")):
        assert not detail_values(ask, wrong)


def test_exchange_period_is_not_a_warranty_and_the_start_event_is_required():
    q = MOUSE + "提到七天退货，整机保修多久，从哪天算？"
    assert not detail_values(q, MOUSE + "整机保修两年。")
    ask = MOUSE + "写着 7 天换货，整机保修多久，从哪天算？"
    signed = FAMILY + "在本店的整机保修总期为自签收日起 36 个月，前 7 天的换货期包含在内。"
    assert detail_checks(ask, signed)[1]["value"] == "自签收日起 36 个月（含前 7 天换货期）"
    assert not detail_values(ask, signed.replace("前 7 天", "前 3 天"))
    assert not detail_values(ask, signed.replace("包含在内", "另行计算"))
    assert not detail_values(PURCHASE, MOUSE + "自签收日起整机保修两年。")
    assert detail_conflict(TERM, [WARRANTY, MOUSE + "自签收日起整机保修两年。"])

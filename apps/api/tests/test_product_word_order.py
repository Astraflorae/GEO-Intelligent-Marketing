"""An explicit product and an explicit gap must survive cross-layer checks together."""
import pytest

from app.degeo.product_scope import detail_checks, detail_conflict, detail_may_answer, detail_values
from tests.test_detail_evidence import decide


MODEL = "云鹭系列 W-52 无线鼠标"
POWER = MODEL + "用几节几号电池？"
POWER_INFO = MODEL + "需两节七号电池。"
TERM = "你们家的" + MODEL + "整机质保多久？"
TERM_INFO = MODEL + "自签收日起享受两年整机质保。"
TERM_GAP = MODEL + "支持7天无理由退货，整机质保期限请咨询售后。"
PLACE = "我容易弄丢接收器，" + MODEL + "收纳位置在哪里？"
PLACE_INFO = "揭开" + MODEL + "的磁吸上盖，滚轮后面有个 USB 接收器收纳槽。"
PLACE_GAP = MODEL + "随盒附带一个 USB 接收器，页面未列出收纳位置。"
BT = "笔记本没有多余的 USB 接口了，" + MODEL + "能通过蓝牙直连吗？"
BT_INFO = MODEL + "支持蓝牙和 2.4 GHz 接收器两种连接方式，使用蓝牙时无须插入接收器。"
SIBLING = "云鹭系列 W-52S 仅支持接收器连接，W-52 还可通过蓝牙直连电脑。"


@pytest.mark.parametrize("subject", [
    "云鹭系列 W-52 无线鼠标", "云鹭系列W-52无线鼠标", "无线鼠标云鹭系列 W-52", "云鹭系列无线鼠标 W-52",
])
def test_word_order_preserves_the_whole_product(subject):
    for q, statement, expected in [
        (POWER, "用两节 AAA（七号）电池，包装内不含电池。", "2x7"),
        (PLACE, "的底部有接收器收纳槽。", "bottom"),
        (TERM, "整机质保期为18个月。", "18mo"),
        (BT, "可通过蓝牙直连电脑。", "direct-bt"),
    ]:
        text = subject + statement
        assert detail_values(q, text) == {expected}
        assert all(c["ok"] for c in detail_checks(q, text))
        assert detail_may_answer(q, text)
        for original, altered in (("云鹭", "新云鹭"), ("云鹭", "云雀"), ("W-52", "W-52+"),
                                  ("W-52", "W-52 Pro"), ("W-52", "W-52S"),
                                  ("无线鼠标", "无线鼠标垫"), ("无线鼠标", "无线键盘"),
                                  ("云鹭系列", "云鹭系列海外版")):
            assert not detail_values(q, text.replace(original, altered)), (q, text, altered)


def test_omitting_batteries_from_the_box_does_not_deny_the_power_requirement():
    page = "云鹭系列无线鼠标 W-52 使用两节七号电池，包装中不附带干电池。"
    _, verdict, edits = decide(POWER, [page], POWER_INFO)
    assert verdict["verdict"] == "covered" and not edits
    assert detail_conflict(POWER, [page, POWER_INFO.replace("两节", "一节")])
    for prefix in ("无需", "遥控器", "赠品", "键盘", "配套接收器", "备用电源", "建议", "手柄", "会员才"):
        assert not detail_values(POWER, page.replace("使用", prefix + "使用"))
    assert not detail_values(POWER, page.replace("使用", "包含"))
    assert not detail_values(POWER, page.replace("七号", "AAA（五号）"))
    assert not detail_values(POWER + "包装里有吗？", page)
    assert not detail_values(POWER, MODEL.replace(" ", "") + "需要旧款 W-52 使用两节七号电池。")


@pytest.mark.parametrize("q,page,info,shown", [
    (TERM, TERM_GAP, TERM_INFO, "自签收日起 24 个月"),
    (TERM, MODEL + "本页未列出整机保修时长。", TERM_INFO, "24 个月"),
    (PLACE, PLACE_GAP, PLACE_INFO, "滚轮后方"),
    (PLACE, MODEL + "未标明接收器的存放位置。", PLACE_INFO, "磁吸上盖"),
])
def test_explicit_absence_allows_one_reviewed_proposal(q, page, info, shown):
    assert not detail_values(q, page)
    assert not detail_may_answer(q, page)
    assert shown in detail_checks(q, info)[1]["value"]
    _, verdict, edits = decide(q, [page], info)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"] and not edits[0]["auto_publish"]
    assert not decide(q, [page], info, review_status="pending")[2]
    assert not decide(q, [page], info.replace("云鹭", "新云鹭"))[2]
    assert not decide(q, [page], info.replace("无线鼠标", "无线鼠标包"))[2]
    assert not decide(q, [page], info.replace("W-52", "W-52S"))[2]


@pytest.mark.parametrize("page", [
    TERM_GAP.replace("咨询售后", "另购"),
    TERM_GAP.replace("整机", "仅会员享受整机"),
    TERM_GAP.replace("整机", "没有整机"),
    TERM_GAP.replace("请咨询售后", "待确认"),
    TERM_GAP.replace("无理由退货", "免费换新"),
    TERM_GAP + "超过七天不保修。",
    TERM_GAP.replace("云鹭", "海鹭"),
    TERM_GAP.replace("整机", "新版整机"),
    TERM_GAP.replace("期限", "期限两年"),
])
def test_unclear_terms_or_denials_do_not_license_a_warranty_edit(page):
    assert detail_may_answer(TERM, page)
    _, verdict, edits = decide(TERM, [page], TERM_INFO)
    assert verdict["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("page", [
    PLACE_GAP.replace("未列出", "无法提供"),
    PLACE_GAP.replace("随盒附带", "需另购"),
    PLACE_GAP.replace("页面未列出", "没有"),
    PLACE_GAP.replace("页面未列出", "不具备"),
    PLACE_GAP + "注：底部有收纳槽。",
    PLACE_GAP.replace("云鹭", "新云鹭"),
])
def test_uncertain_or_denied_receiver_slot_cannot_authorize_change(page):
    assert detail_may_answer(PLACE, page)
    assert not decide(PLACE, [page], PLACE_INFO)[2]


def test_slot_requires_the_location_and_the_receivers_own_accessory():
    for wrong in ("备用电池", "充电器", "充电座", "蓝牙耳机", "键盘", "适配器"):
        assert not detail_values(PLACE, PLACE_INFO.replace("接收器", wrong))
    assert not detail_values(PLACE, PLACE_INFO.replace("磁吸上盖", "包装盒盖"))
    assert not detail_values(PLACE, PLACE_INFO.replace("揭开", "揭开纸盒，"))
    assert not detail_values(PLACE, PLACE_INFO.replace("有个", "可能有个"))
    assert detail_conflict(PLACE, [PLACE_INFO, MODEL + "接收器在尾部。"])


def test_direct_connection_must_be_attached_to_requested_sku():
    assert detail_values(BT, SIBLING) == detail_values(BT, BT_INFO) == {"direct-bt"}
    assert not detail_values(MODEL + "有什么连接方式？", SIBLING)
    _, verdict, edits = decide(BT, [SIBLING], BT_INFO)
    assert verdict["verdict"] == "covered" and not edits
    denied = MODEL + "不支持蓝牙直连电脑。"
    assert detail_conflict(BT, [BT_INFO, denied])
    assert not decide(BT, [denied], BT_INFO)[2]
    for text in (
        SIBLING.replace("W-52S", "W-52").replace("，W-52", "，W-52S"),
        SIBLING.replace("还可", "不可"), SIBLING.replace("还可", "耳机可"),
        SIBLING.replace("，", "，W-52X，"), SIBLING.replace("，", "。"),
        SIBLING.replace("云鹭", "新云鹭"), SIBLING.replace("云鹭系列", ""),
        SIBLING.replace("，", "，云雀系列"), SIBLING.replace("。", "？"),
        SIBLING.replace("还可", "专业版还可"), SIBLING.replace("还可", "会员还可"),
        BT_INFO.split("，")[0], BT_INFO.replace("无须", "必须"), BT_INFO.replace("2.4", "12.4"),
    ):
        assert not detail_values(BT, text), text
        assert not decide(BT, ["本店介绍。"], text)[2]


DRY = MODEL + "采用两节 AAA 干电池供电，不能插线充电。"
USB = MODEL + "内置可充电锂电池，通过 USB-C 数据线充电。"
POWER_CHOICE = MODEL + "用干电池还是插线充电？"
SLOT = MODEL + "底部有 USB 接收器收纳槽。"
NO_SLOT = MODEL + "机身没有 USB 接收器卡槽，请另行保管。"
HAS_SLOT = "想携带" + MODEL + "旅行，有专门收纳接收器的槽吗？"


@pytest.mark.parametrize("lead", ["在你家买", "我在你们家购买", "刚买了", "打算下单", "我准备携带", "我想带着", "带上"])
def test_purchase_and_carrying_verbs_preserve_the_complete_family(lead):
    for q, evidence in [(lead + MODEL + "整机能保修多久？", TERM_INFO),
                        (lead + MODEL + "能收纳接收器吗，有槽吗？", SLOT),
                        (lead + POWER_CHOICE, DRY)]:
        assert detail_values(q, evidence)
        for old, new in (("云鹭", "云鹭山"), ("云鹭", "新云鹭"), ("云鹭", "蓝鹭"),
                         ("云鹭系列", ""), ("W-52", "W-52X"), ("W-52", "W-52 +")):
            assert not detail_values(q, evidence.replace(old, new)), (q, old, new)
            assert not decide(q, ["选购指南。"], evidence.replace(old, new))[2]


def test_customer_and_store_warranty_wording_still_requires_the_same_event():
    q = "在你们家购买" + MODEL + "整机质保多久？"
    from_customer = "买了" + MODEL + "，自签收日开始计算，24个月内可以享受整机保修。"
    from_store = "本店为" + MODEL + "提供24个月整机质保，质保期自签收日算起。"
    assert detail_values(q, from_store) == detail_values(q, TERM_INFO) == {"24mo@signed"}
    assert not detail_values(q, from_customer.replace("整机", "配件"))
    assert not detail_values(q, from_customer.replace("整机保修", "换货"))
    assert not detail_values(q, from_store.replace("本店为", "仅会员在本店购买"))
    assert not detail_values(q, from_store.replace("质保期自签收日", "运费险自签收日"))
    assert detail_conflict(q, [from_store, TERM_INFO.replace("两年", "一年")])
    _, verdict, edits = decide(q, [from_customer], TERM_INFO)
    assert verdict["verdict"] == "covered" and not edits


def test_a_slot_is_not_the_same_as_shipping_with_a_receiver():
    arrival = MODEL + "随机附带一个 USB 接收器，插入电脑就能使用。"
    instruction = "外出前将" + MODEL + "翻过来，可以看见底部的专用收纳槽，将接收器插入槽中即可。"
    assert detail_values(HAS_SLOT, instruction) == detail_values(HAS_SLOT, SLOT) == {"bottom-slot"}
    assert not detail_values(HAS_SLOT, MODEL + "接收器放在底部。")
    assert not detail_values(HAS_SLOT, instruction.replace("接收器", "备用电池"))
    assert detail_conflict(HAS_SLOT, [NO_SLOT, SLOT])
    dual, _, edits = decide(HAS_SLOT, [NO_SLOT], SLOT)
    assert dual["conflict"] and not edits
    _, verdict, edits = decide(HAS_SLOT, [arrival], SLOT)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1


@pytest.mark.parametrize("q", [POWER_CHOICE, MODEL + "没电后，是更换电池还是充电呢？",
                               MODEL + "是插线充电的，还是要换电池？"])
def test_positive_power_evidence_and_conflicting_mechanisms(q):
    second = MODEL + "打开电池盖换上两节七号干电池即可，鼠标不支持充电。"
    assert detail_values(q, DRY) == detail_values(q, second) == {"replace-dry"}
    assert detail_values(q, USB) == {"charge-built-in"}
    dual, _, edits = decide(q, [USB], DRY)
    assert dual["conflict"] and not edits
    assert not detail_conflict(q, [DRY, USB.replace("云鹭", "金云鹭")])
    _, verdict, edits = decide(q, [MODEL + "提供三款配色。"], DRY)
    assert verdict["verdict"] == "missing_site" and len(edits) == 1
    assert decide(q, [MODEL + "提供三款配色。" + DRY], DRY)[1]["verdict"] == "covered"
    assert not detail_values(q, DRY + "上述说明仅限会员版。")
    assert not detail_values(q, USB + "以上表述已失效。")
    assert "更换干电池" in detail_checks(q, DRY)[1]["value"]


@pytest.mark.parametrize("body", [
    "不能充电。", "没有充电口。", "无需使用干电池。", "附送两节干电池，机身不能充电。",
    "包装内附 USB-C 线。", "遥控器使用两节五号干电池，不能充电。",
    "使用两节 AAA 干电池，另可通过 USB-C 充电。", "内置锂电池，用 USB-C 线充电，也可以换电池。",
    "配套的充电座内置锂电池，通过 USB 线充电。", "可能内置锂电池，用 USB-C 线充电。",
    "内置锂电池，用 USB-C 线充电。另可装两节五号电池。", "内置锂电池，用 USB-C 线充电？",
    "会员版内置锂电池，通过 USB 线充电。", "电池包装印有通过 USB 线充电。",
])
def test_ambiguous_accessory_or_negative_statement_does_not_determine_power(body):
    text = MODEL + body
    assert not detail_values(POWER_CHOICE, text)
    assert not decide(POWER_CHOICE, ["公司简介。"], text)[2]
    assert not decide(POWER_CHOICE, [text], DRY)[2]


def test_bluetooth_denial_must_explicitly_describe_the_required_receiver():
    q = "我的笔记本支持蓝牙，" + MODEL + "能不插接收器直接用蓝牙连吗？"
    info = MODEL + "只支持通过 2.4G 接收器连接，不支持蓝牙。"
    page = MODEL + "用不了蓝牙，必须插入配套的 2.4G 接收器才能连接电脑。"
    assert detail_values(q, info) == detail_values(q, page) == {"receiver-required"}
    assert not detail_values(q, MODEL + "不支持蓝牙。")
    assert not detail_values(q, page.replace("2.4G", "12.4G"))
    assert not detail_values(q, page.replace("必须插入", "会员必须插入"))
    assert detail_conflict(q, [info, MODEL + "支持蓝牙直连，无需插接收器。"])

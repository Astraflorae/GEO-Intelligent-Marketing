import pytest

from app.retrieval.device_scope import device_match, device_request


@pytest.mark.parametrize("question", [
    "无线鼠标要装几节电池？",
    "X38 和 X39 两款无线鼠标都能用蓝牙连接吗？",
    "比较 X38 与上一代鼠标的连接方式。",
    "X38 鼠标支持什么连接方式，电池要装几节？",
    "X38 无线鼠标要多少钱？",
    "X38 无线鼠标保修客服电话是多少？",
    "X38 无线鼠标保修期有冲突吗？",
    "店员 Alan 打算在 A4 桌订套餐，餐椅有几把？",
    "A4 鼠标垫重量是多少？",
    "Windows11 上如何连接鼠标？",
    "USB3.0 的鼠标能连蓝牙吗？",
    "DPI1600 的鼠标能用几节电池？",
    "CR2032 电池可以装进无线鼠标吗？",
])
def test_unrelated_or_ambiguous_requests_keep_the_existing_order(question):
    assert not device_request(question)
    assert device_match(question, "X38 无线鼠标支持蓝牙。") is None


@pytest.mark.parametrize("other", ["X3", "X380", "X38S", "X38-Pro", "X38 Pro", "X38 MINI", "X38+", "MX38"])
def test_related_skus_do_not_share_evidence(other):
    question = "Ｘ３８ 无线鼠标支持蓝牙吗？"
    assert device_request(question)
    assert device_match(question, f"{other} 鼠标仅支持蓝牙。") == -1
    assert device_match(question, "x38 鼠标不支持蓝牙。") == 1
    assert device_match(question, f"{other} 和 X38 分别支持蓝牙和接收器连接。") == 0


@pytest.mark.parametrize(("request_text", "positive", "other"), [
    ("接收器放在哪儿", "USB 接收头藏在磁吸盖下", "支持蓝牙和 2.4GHz 接收器连接"),
    ("怎么连电脑", "可通过 USB 接收器连接", "接收器放在电池仓里"),
    ("用几节什么规格的电池", "每只需两节 AAA 电池", "接收器藏在电池仓里"),
    ("电池能用多久", "续航可达半年", "需要一节 AA 电池"),
    ("整机保修几个月", "主机提供 12 个月质保", "随附充电线享有两年保修"),
    ("电池有没有保修", "电池不提供保修", "整机质保一年"),
    ("滚轮是否静音", "滚轮微动不静音", "侧键为静音按键"),
    ("分辨率多少", "最高支持 DPI1600", "轮询率为 125 Hz"),
    ("最多记住几台蓝牙设备", "可保存三台蓝牙设备的配对记录", "同时连接一台蓝牙设备"),
    ("装入电池后多重", "装上电池后重 88 克", "由一节电池供电"),
])
def test_a_shared_model_does_not_mean_the_same_attribute(request_text, positive, other):
    subject = "白杉 Q-72 无线鼠标"
    question = subject + request_text + "？"
    assert device_match(question, subject + positive + "。") == 1
    assert device_match(question, subject + other + "。") == -1


def test_no_model_or_uncertain_attachment_is_only_a_lead():
    question = "X38 无线鼠标的整机保修期是几年？"
    assert device_match(question, "无线鼠标整机保修一年。") == 0
    assert device_match(question, "X38 鼠标保修两年。") == 0
    assert device_match(question, "X38 鼠标价格 99 元。其他商品整机保修一年。") == 0
    assert device_match(question, "X38 键盘整机保修一年。") == -1
    assert device_match(question, "X38 鼠标。") == 0
    assert device_match(question, "X38 鼠标电池保修一年。其他产品整机保修两年。") == 0


def test_host_versions_and_editions_remain_scoped():
    question = "国行 X38 鼠标支持在 Windows 11 上用蓝牙连接吗？"
    assert device_match(question, "国行 X38 鼠标在 Win11 上不支持蓝牙连接。") == 1
    assert device_match(question, "国行 X38 鼠标仅支持 macOS14 上的蓝牙连接。") == 0
    assert device_match(question, "海外版 X38 鼠标在 Windows11 支持蓝牙连接。") == 0
    assert device_match(question, "X38 鼠标支持蓝牙连接。") == 0
    assert device_match("X38 鼠标支持 USB-A 接收器连接吗？", "X38 鼠标支持 USB-C 接收器连接。") == 0


def test_one_statement_can_be_relevant_for_different_reasons():
    text = "X38 无线鼠标不支持蓝牙，接收器存放在电池仓。"
    assert device_match("X38 鼠标能用蓝牙吗？", text) == 1
    assert device_match("X38 鼠标的接收器在哪里？", text) == 1

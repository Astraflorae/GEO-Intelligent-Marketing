"""Rank leads for a named peripheral. Matching the topic never confirms a claim."""
import re

from app.knowledge import warranty


# Keep the same SKU and suffix boundaries as the warranty checker, but do not
# turn a host platform, protocol version or battery format into a second SKU.
_PLATFORM = re.compile(r"(?<![a-z0-9])(?:win(?:dows)?|macos|ios|android|linux)(?:\s*\d+(?:\.\d+)*)?(?![a-z0-9])")
_SPEC = re.compile(
    r"(?<![a-z0-9])(?:(?:usb|dpi|bluetooth|hz|ghz)\s*\d+(?:\.\d+)*|lr0?[36]|cr20\d\d)(?![a-z0-9])"
)
_DEVICE = re.compile(r"鼠标(?!垫|包|脚贴)|键盘(?!膜|垫|套)|轨迹球")
_EDITION = re.compile(r"国行|港版|海外版|国内版|中国版|标准版|升级版|工程样机|零售版|翻新|全新|20\d\d版")
_CONNECTOR = re.compile(r"usb[- ]?[ac](?![a-z])")
_UNSCOPED = re.compile(
    r"鼠标垫|鼠标包|键盘膜|套餐|菜品|比较|对比|区别|推荐|冲突|矛盾|不一致|"
    r"电话|地址|营业时间|客服|多少钱|价格|售价|运费|退货|换货"
)
_PART = re.compile(r"整机|主机|本体|配件|充电线|数据线|电池|接收器|按键|滚轮|外壳")
_BUTTON = re.compile(r"侧键|左键|右键|中键|滚轮|主键|前键|后键")
_RECEIVER = re.compile(r"接收器|接收头|接收端|接收棒|dongle")
_LOCATION = re.compile(r"收纳|放回|存放|放在|收在|藏|位置|放哪|在哪|哪儿|哪里|何处|什么地方|卡槽|凹槽|盖下|电池仓")
_RADIO = re.compile(r"蓝牙|bluetooth|2\.4\s*g|接收器|连接|配对")
_WIRE = re.compile(r"充电线|数据线|有线模式|有线鼠标|操作信号")
_POWER = re.compile(r"电池(?!仓|盖|盒)|几节|几号|供电|[一二两三四五六七八九\d]\s*节|(?<![a-z0-9])aaa?(?![a-z0-9])")
_TOPICS = {
    "mass": r"多重|重量|重约|净重|称重|多少克|几克|重\s*\d+\s*(?:克|g)",
    "dpi": r"dpi|分辨率|灵敏度",
    "polling": r"回报率|轮询率|报告率",
    "battery_life": r"续航|用多久|使用时长|用多长时间",
    "buttons": r"侧键|主键|中键|左键|右键|前键|后键|滚轮|按键|静音|微动",
    "charging": r"充电口|充电接口|充电时间|充电多久|充满|充电方式",
}


def _models(text: str) -> set[str]:
    # A trailing '+' is often printed instead of the suffix 'Plus'.
    sku_text = re.sub(r"(?<=[a-z0-9])\+(?![a-z0-9])", "plus", text)
    return warranty.models(_SPEC.sub(" ", _PLATFORM.sub(" ", sku_text)))


def _clause(text: str) -> set[str]:
    if re.search(r"保修|质保|包修|保多久|保几年|保多少个月", text):
        return {"warranty"}
    if _RECEIVER.search(text) and _LOCATION.search(text):
        return {"storage"}
    topics = {key for key, pattern in _TOPICS.items() if re.search(pattern, text)}
    if _RADIO.search(text):
        if re.search(r"记住|记忆|保留|保存|配对记录|配对槽位", text):
            topics.add("memory")
        if re.search(r"同时(?:与|连接|直连)", text):
            topics.add("simultaneous")
        if re.search(r"切换|切到|换到|换设备", text) and "dpi" not in topics:
            topics.add("switching")
    if _WIRE.search(text):
        topics.add("wire")
    # "装入电池后多重" concerns mass, not the battery format. Likewise a
    # Bluetooth mouse's polling rate is not a list of connection modes.
    if not topics and _POWER.search(text):
        topics.add("battery")
    if not topics and re.search(
        r"连接|连法|连电脑|连上|双模|三模|配对|蓝牙(?!鼠标|键盘)|bluetooth|2\.4\s*g|支持.{0,8}接收器", text
    ):
        topics.add("modes")
    return topics


def _topics(text: str) -> set[str]:
    # A source may cover more than one topic. Preserve explicit counterevidence
    # such as "不支持蓝牙，接收器存放在电池仓" for either kind of search.
    topics = _clause(text)
    for clause in re.split(r"[。;,!?]", text):
        if clause and clause != text:
            topics.update(_clause(clause))
    return topics


def _request(text: str) -> tuple[set[str], set[str], set[str]] | None:
    devices = set(_DEVICE.findall(text))
    if len(devices) != 1 or _UNSCOPED.search(text):
        return None
    models, topics = _models(text), _topics(text)
    if len(models) != 1 or len(topics) != 1:
        return None
    return models, devices, topics


def device_request(question: str) -> bool:
    """Only single-model, single-topic peripheral questions opt into ranking."""
    return _request(warranty.normal(question)) is not None


def _parts(text: str, part: re.Pattern) -> set[str]:
    return set(part.findall(text.replace("本体", "整机").replace("主机", "整机")))


def _conditions(text: str, pattern: re.Pattern) -> set[str]:
    return {"".join(m.split()).replace("windows", "win") for m in pattern.findall(text)}


def device_match(question: str, text: str) -> int | None:
    """Return None for out of scope, -1 for mismatch, 0 for a lead, 1 for topic agreement.

    Both positive and negative evidence should reach the reviewer. Never use
    this rank to clear a conflict, approve a source, or authorize a quotation.
    """
    q, body = warranty.normal(question), warranty.normal(text)
    request = _request(q)
    if request is None:
        return None
    models, devices, wanted = request
    found = _models(body)
    if found and found.isdisjoint(models):
        return -1
    if not found or len(found) > 1:
        return 0
    named = set(_DEVICE.findall(body))
    if named and named.isdisjoint(devices):
        return -1
    if len(named) > 1 or re.search(r"鼠标垫|鼠标包|键盘膜", body):
        return 0
    topics = _topics(body)
    if not topics:
        return 0
    if wanted.isdisjoint(topics):
        return -1
    attached = [line for line in re.split(r"[。;!?]", body)
                if _models(line) == models and wanted & _topics(line)]
    if not attached:
        return 0
    if "warranty" in wanted or "buttons" in wanted:
        part = _PART if "warranty" in wanted else _BUTTON
        asked, offered = _parts(q, part), _parts("。".join(attached), part)
        if asked and offered and asked.isdisjoint(offered):
            return 0 if asked & _parts(body, part) else -1
        if not asked <= offered or ("warranty" in wanted and not asked and offered - {"整机"}):
            return 0
    for pattern in (_EDITION, _PLATFORM):
        if _conditions(q, pattern) != _conditions(body, pattern):
            return 0
    if _CONNECTOR.search(q) and _conditions(q, _CONNECTOR) != _conditions(body, _CONNECTOR):
        return 0
    return 1

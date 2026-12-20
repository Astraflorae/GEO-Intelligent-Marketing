"""Check a single model's Bluetooth limits and supplied cable functions."""

import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _CONDITIONAL, _PRODUCT_TOPICS, _codes, _compact, _neutral_context,
    _number, _product, _quote, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_MEMORY = re.compile(r"记住|记忆|保留|保存|存储|配对(?:记录|信息|上限)")
_ACTIVE = re.compile(r"同时(?:连接|直连)|同时与.+连接")
_WIRE = re.compile(r"充电线|有线鼠标|有线模式|鼠标操作信号")
_TOPICS = _PRODUCT_TOPICS | {"蓝牙配对", "配对记录", "充电线", "有线模式"}


def request(q: str) -> bool:
    text = _compact(q)
    return bool(_WIRE.search(text) or (
        ("蓝牙" in text or "bluetooth" in text or "配对" in text)
        and (_MEMORY.search(text) or _ACTIVE.search(text))
    ))


def related(text: str, code: str, question: str) -> bool:
    if code not in _codes(text):
        return False
    q, body = _compact(question), _compact(text)
    return any(cue.search(q) and cue.search(body) for cue in (_MEMORY, _ACTIVE, _WIRE))


_COUNT = r"(?:[1-9][0-9]?|[一二两三四五六七八九]|[一二三四五]?十[一二三四五六七八九]?)"
_SAVE = r"(?:同时)?(?:记住|记忆|保留|保存|存储)"
_RECORD = r"台(?:蓝牙设备(?:的配对记录)?|设备的蓝牙配对记录)"
_ASK = r"(?:是否|能否|可否|能不能|可不可以)?(?:能|可以|可|不能|无法|支持)?"
_ASK_LIMIT = re.compile(
    rf"(?:最多)?{_ASK}(?:最多)?(?P<verb>{_SAVE}|同时连接)(?P<count>{_COUNT}|几|多少){_RECORD}(?:吗|呢)?"
)
_LIMIT = re.compile(
    rf"(?:最多(?:能|可以|可)?|(?:能|可以|可)最多|只能|仅能)(?P<verb>{_SAVE}|同时连接)"
    rf"(?P<count>{_COUNT}){_RECORD}"
    rf"(?:,配对第(?P<next>{_COUNT})台(?:设备)?前(?:必须|需要|需)删除一条旧记录)?"
)


def _limit(text: str, active: bool) -> int | None:
    match = _LIMIT.fullmatch(text)
    if not match or (match["verb"] == "同时连接") != active:
        return None
    count = _number(match["count"])
    # A pairing instruction is only consistent if it concerns the next device.
    if match["next"] and (active or _number(match["next"]) != count + 1):
        return None
    if active and "记录" in text:
        return None
    return count


_CABLE = r"(?:随附|附带|原配)的?充电线"
_SIGNAL = r"(?:向电脑)?传输鼠标操作信号"
_WIRED = r"(?:作为|当作)有线鼠标(?:操作电脑|使用)"
_ASK_CABLE = re.compile(
    rf"(?:(?:仅靠|只靠|通过)?{_CABLE}(?:就)?{_ASK}|{_ASK}(?:仅靠|只靠|通过){_CABLE})"
    rf"(?P<function>供电|{_SIGNAL}|{_WIRED})(?:吗|呢)?"
)
_CABLE_FACT = re.compile(
    rf"{_CABLE}(?:(?P<supply>只能|仅能|可以|能|可|不能|无法)供电)?"
    rf"(?:(?(supply)[,;])(?P<verb>能|可以|可|不能|无法|不可){_SIGNAL})?"
)
_WIRED_FACT = re.compile(rf"(?:仅靠|只靠){_CABLE}(?:就)?(能|可以|可|不能|无法|不可){_WIRED}")


def _cable(text: str) -> dict[str, bool]:
    if wired := _WIRED_FACT.fullmatch(text):
        return {"wired": wired[1] not in {"不能", "无法", "不可"}}
    match = _CABLE_FACT.fullmatch(text)
    if not match:
        return {}
    functions = {}
    if supply := match["supply"]:
        functions["power"] = supply not in {"不能", "无法"}
        if supply in {"只能", "仅能"}:
            functions["signal"] = False
    if verb := match["verb"]:
        signal = verb not in {"不能", "无法", "不可"}
        if signal and functions.get("signal") is False:
            return {}
        functions["signal"] = signal
    # Explicit lack of signal rules out wired operation. The converse is not established.
    if functions.get("signal") is False:
        functions["wired"] = False
    return functions


def reply(question: str, code: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对完整型号和原文。" + (
        "供电、传输操作信号与单独有线使用需要分别核实。" if _WIRE.search(question)
        else "蓝牙配对记录数量与同时连接数量需要分别核实。"
    ))
    if _codes(question) != [code] or _CONDITIONAL.search(_without_name(question, name)):
        return unknown
    target = _product(question, code, name)
    if not target:
        return unknown
    family, device_type, rest = target
    limit = _ASK_LIMIT.fullmatch(rest.replace("bluetooth", "蓝牙"))
    cable = _ASK_CABLE.fullmatch(rest)
    if limit:
        active = limit["verb"] == "同时连接"
        if active and "记录" in rest:
            return unknown
        key = "active" if active else "memory"
    elif cable:
        key = "power" if cable["function"] == "供电" else "signal"
        if "有线鼠标" in cable["function"]:
            key = "wired"
    else:
        return unknown

    found = {}
    for hit in hits:
        if not related(hit.content, code, question):
            continue
        product = _product(hit.content, code, name)
        if (not product or _codes(hit.content) != [code] or product[0] != family
                or (device_type and not product[1].endswith(device_type))
                or hit.kind not in {"products", "faq"} or not _reliable(hit)
                or " ".join(hit.content.split()) != " ".join((hit.evidence or "").split())
                or not _neutral_context(hit, _TOPICS, family + code)):
            return unknown
        if limit:
            value = _limit(product[2].replace("bluetooth", "蓝牙"), active)
            if value is None:
                return unknown
            values = {key: value}
        else:
            values = _cable(product[2])
            if not values:
                return unknown
        for function, value in values.items():
            if function in found and found[function][0] != value:
                return "同一型号的功能说明相互矛盾，请先核对产品资料。", [], _CONFLICT
            found.setdefault(function, (value, hit))
    if key not in found:
        return unknown
    value, hit = found[key]
    if limit:
        label = "可同时连接的蓝牙设备" if active else "可保留蓝牙配对记录的设备"
        scope = f"{label}上限为 {value} 台。"
        if limit["count"] not in {"几", "多少"}:
            n = _number(limit["count"])
            scope += f"所问的 {n} 台{'超过' if n > value else '未超过'}上限。"
        scope += "配对记录数和同时连接数是两个不同的指标。"
    elif key == "power":
        scope = f"随附充电线{'可以' if value else '不能'}供电。供电能力不能证明支持有线操作。"
    elif key == "wired":
        scope = f"{'可以' if value else '不能'}仅靠这根线作为有线鼠标操作电脑。"
    else:
        scope = f"随附充电线{'可以' if value else '不能'}传输鼠标操作信号。"
    return _quote(hit, scope)

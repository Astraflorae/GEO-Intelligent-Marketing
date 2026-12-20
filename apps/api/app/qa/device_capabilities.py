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


# A quiet main button does not establish how the wheel clicks. Cable and
# charging specifications are similarly silent on concurrent operation.
_BUTTONS = {
    "滚轮中键": re.compile(r"滚轮中键|滚轮按键|中键|滚轮|中间.{0,4}轮子"),
    "侧键": re.compile(r"侧键|侧面按键|拇指键"),
}
_CHARGING = re.compile(r"边充(?:电)?边|充电(?:时|中|期间|过程)|一边充电|插(?:上|着|入)?(?:了)?充电线")
_OPERATE = re.compile(r"使用|操作|工作|干活|继续用|接着用|边用|能用|能否用|可以用|可用")
_QUIET_VERB = r"(?:采用|使用|配备|支持|是|为)"
_SCOPE_LABELS = _TOPICS | {"按键", "充电说明", "充电", "滚轮", "侧键", "按键说明"}


def component_request(question: str) -> bool:
    q = _compact(question)
    return bool((_CHARGING.search(q) and _OPERATE.search(q)) or
                ("静音" in q and any(pattern.search(q) for pattern in _BUTTONS.values())))


def component_related(text: str, question: str) -> bool:
    q, body = _compact(question), _compact(text)
    if _CHARGING.search(q) and _OPERATE.search(q):
        return bool(_CHARGING.search(body) and _OPERATE.search(body))
    return any(p.search(q) and p.search(body) and ("静音" in body or "声音" in body or "有声" in body)
               for p in _BUTTONS.values())


def component_reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    """Only quote a same-subject, same-component statement, including explicit negatives."""
    q = _without_name(question, name)
    charging = _CHARGING.search(q) and _OPERATE.search(q)
    buttons = [k for k, p in _BUTTONS.items() if p.search(q)]
    if charging:
        unknown = _uncertain("缺少该款产品能否边充电边使用的明确说明。充电接口、指示灯和线缆保修均不能证明这项能力。")
        ask = r"(?:能否|是否|可以|能|可|是否可以)?(?:支持)?(?:边充电边使用|边充边用|充电时继续使用)"
        rule = r"(?P<verb>支持|不支持|可以|不能|无法|可|不可)(?:边充电边使用|边充边用|充电时继续使用)"
    else:
        if len(buttons) != 1:
            return _uncertain("请分开核对各个按键的静音说明。")
        label = buttons[0]
        unknown = _uncertain(f"缺少该款产品{label}的静音说明。其他按键的静音配置不能代替这项依据。")
        # Do not treat a description of scrolling noise as a switch specification.
        part = r"(?:滚轮中键|滚轮按键|中键)" if label == "滚轮中键" else r"(?:侧键|侧面按键|拇指键)"
        ask = rf"{part}(?:是否|有没有|是不是)?{_QUIET_VERB}?静音(?:微动|开关|设计|按键)?"
        rule = rf"{part}(?P<verb>不{_QUIET_VERB}|未{_QUIET_VERB}|{_QUIET_VERB})静音(?P<type>微动|开关|设计|按键)?"
    match = re.fullmatch(r"(?P<subject>[a-z0-9\u4e00-\u9fff_-]{1,18}?)的?" + ask + r"(?:吗|呢)?", q)
    if not match or _CONDITIONAL.search(q):
        return unknown
    subject = match["subject"]
    if re.search(r"不|未|非|还是|但|且|或|只有|以前|除了|可能|如果|是否|假设|听说", subject):
        return unknown
    found = {}
    for hit in hits:
        if not component_related(hit.content, q):
            continue
        fact = re.fullmatch(re.escape(subject) + r"的?" + rule, _without_name(hit.content, name))
        if (not fact or hit.kind not in {"products", "faq"} or not _reliable(hit)
                or not _neutral_context(hit, _SCOPE_LABELS, subject)
                or hit.content.strip() != (hit.evidence or "").strip()):
            return unknown
        if not charging and any(k in q and fact["type"] != k for k in ("微动", "开关")):
            return unknown
        negative = fact["verb"].startswith(("不", "未", "无法"))
        found.setdefault(negative, hit)
    if len(found) > 1:
        return "这项功能的资料相互矛盾，请核对具体型号和版本。", [], _CONFLICT
    if not found:
        return unknown
    return _quote(next(iter(found.values())), "该说明仅适用于原文所列产品和功能。")

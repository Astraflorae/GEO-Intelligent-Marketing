"""Resolve restaurant order cutoffs without assuming orders run until closing."""

from dataclasses import dataclass, replace
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _compact, _neutral_context, _number, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_WHEN = r"(?:几点|什么时候|何时|啥时候)"
_ORDER = r"(?:下单|点单|点餐|点菜|接单|把菜点好)"
_CLOSE = r"(?:打烊|闭店|关门)"
_STOP = r"(?:停止|不再)(?:接受)?(?:接单|点单|下单|点餐|点菜|订单)"
_TOPICS = {"营业时间", "营业安排", "接单时间", "点餐说明", "接单说明", "最后接单时间", "下单时间"}


def request(question: str) -> bool:
    q = _compact(question)
    if (not re.search(_WHEN, q) or not re.search(_ORDER + r"|接.{1,10}订单|来不及点", q)
            or not re.search(r"最迟|最晚|最后|截止|停止|不再|来不及|到几点", q)
            or re.search(r"打烊|关门|预订|订位|预约|还能|能否|[0-9]:[0-9]", q)):
        return False
    # Leave broad questions like 周五几点停止接单 to the general QA path.
    scope = _question(_without_name(q, ""))
    return bool((scope and (scope.meal or scope.channel or scope.dish))
                or _CHANNEL.search(q) or any(word in q for word in _MEALS))


def related(text: str, question: str) -> bool:
    return bool(re.search(_CLOSE + "|" + _ORDER + r"|(?:停止|不再)接.{0,10}订单|营业|歇业|店休|休息日|"
                          r"停送|停售|暂停供应|延迟|提前收市|截止|例外", _compact(text)))


_WEEK = "一二三四五六日"
_DAY = r"(?:周|星期|礼拜)[一二三四五六日天]"
_DAYS = re.compile(rf"每天|每日|每?周末|(?:每逢|每)?{_DAY}(?:[和与、]{_DAY})*")
_MEALS = {"午市": "午餐", "午饭": "午餐", "午餐": "午餐", "晚市": "晚餐", "晚餐": "晚餐",
          "晚饭": "晚餐", "早餐": "早餐", "早市": "早餐"}
_CHANNEL = re.compile(r"外送|配送|外卖|堂食|外带|自取")


@dataclass(frozen=True)
class _Scope:
    days: str = ""
    meal: str = ""
    channel: str = ""
    dish: str = ""


def _split(text: str) -> tuple[_Scope, str]:
    """Accept day, meal and channel in any order, each specified once."""
    days = meal = channel = ""
    for _ in range(3):
        if not days and (match := _DAYS.match(text)):
            token = match[0]
            days = _WEEK if token in {"每日", "每天"} else "六日" if token.endswith("周末") else "".join(
                d[-1].replace("天", "日") for d in re.findall(_DAY, token))
        elif not meal and text[:2] in _MEALS:
            token = text[:2]
            meal = _MEALS[token]
        elif not channel and (match := _CHANNEL.match(text)):
            token = match[0]
            channel = "外送" if token == "配送" else token
        else:
            break
        text = text[len(token):].removeprefix("的")
    return _Scope(days, meal, channel), text


_DISH = r"(?P<dish>[\u4e00-\u9fff]{1,10}?)"
_EXCEPTION = re.compile(r"假日|节日|临时|例外|除外|仅限|可能|部分|预计|大约|改为|延长|延迟|提前|次日|跨日|隔日|暂停")
_ASK = (
    rf"{_WHEN}(?:停止|不再)接{_DISH}订单",
    rf"(?:想|要)(?:赶着)?(?:吃|点)(?:口|份|个)?{_DISH},(?:最迟|最晚)(?:得|要)?{_WHEN}(?:前)?{_ORDER}",
    rf"{_DISH}?(?:最迟|最晚|最后)(?:得|要)?{_WHEN}(?:前)?(?:能|可以)?{_ORDER}",
    rf"{_DISH}?{_WHEN}{_STOP}",
    rf"{_DISH}?{_WHEN}截止{_ORDER}",
    rf"{_DISH}?{_ORDER}(?:截止|截止时间|最晚|最迟)(?:是|到)?{_WHEN}",
    rf"{_DISH}??(?:最迟|最晚)?(?:能|可以)?{_ORDER}到{_WHEN}",
    rf"(?:我)?(?:拖|等)?到{_WHEN}就来不及(?:点|下单|点菜|点餐)了?",
)


def _question(text: str) -> _Scope | None:
    text = re.sub(r"^(?:请问|想问一下),?", "", text).rstrip("呀啊呢")
    for phrase, label in (("中午", "午餐"), ("晚上", "晚餐"), ("早上", "早餐")):
        text = text.replace(phrase, label)
    text = re.sub(r"(?:想|要)让(?:你们|店里)送(?:饭|餐),?", "外送", text)
    scope, body = _split(text)
    if not (scope.days or scope.meal):
        return None
    for pattern in _ASK:
        if m := re.fullmatch(pattern, body):
            return replace(scope, dish=m.groupdict().get("dish") or "")
    return None


_NUM = r"(?:[0-9]{1,2}|[一二两三四五六七八九十]{1,3})"
_TIME = rf"(?:(?:[01]?[0-9]|2[0-3]):[0-5][0-9]|(?:上午|早上|中午|下午|晚上|晚)?{_NUM}点(?:半|{_NUM}分)?)"
_HOURS = re.compile(rf"(?:从(?P<open>{_TIME})开始,)?(?P<end>{_TIME}){_CLOSE}")
_SPAN = re.compile(rf"营业时间(?:为|是|:)?(?P<open>{_TIME})(?:至|到|-|~)(?P<end>{_TIME})")
_DIRECT = re.compile(rf"(?:(?P<open>{_TIME})(?:开放|开始)(?:下单|接单|点餐),)?(?P<end>{_TIME}){_STOP}")
_OFFSET = re.compile(rf"{_DISH}??在?{_CLOSE}前(?P<offset>{_NUM}分钟|半小时|一小时){_STOP}")


def _minutes(token: str) -> int:
    if ":" in token:
        h, m = token.split(":")
        return int(h) * 60 + int(m)
    match = re.fullmatch(rf"(上午|早上|中午|下午|晚上|晚)?({_NUM})点(半|{_NUM}分)?", token)
    period, hour, part = match.groups()
    h = _number(hour)
    m = 30 if part == "半" else _number((part or "0").rstrip("分"))
    if period:
        if not 1 <= h <= 12 or (period == "中午") != (h == 12):
            return -1
        if period in {"下午", "晚上", "晚"}:
            h += 12
    elif h < 12:
        return -1
    return h * 60 + m if h < 24 and 0 <= m < 60 else -1


def _rule(text: str) -> tuple[_Scope, str, int | tuple[int, int]] | None:
    scope, body = _split(text)
    if not scope.days or _EXCEPTION.search(body):
        return None
    if match := _OFFSET.fullmatch(body):
        delay = match["offset"]
        minutes = _number(delay[:-2]) if delay.endswith("分钟") else {"半小时": 30, "一小时": 60}[delay]
        if minutes > 0:
            return replace(scope, dish=match["dish"] or ""), "delay", minutes
        return None
    for pattern, key in ((_HOURS, "close"), (_SPAN, "close"), (_DIRECT, "cutoff")):
        if match := pattern.fullmatch(body):
            start = _minutes(match["open"]) if match["open"] else 0
            end = _minutes(match["end"])
            if 0 <= start < end:
                return scope, key, (start, end)
    return None


def _hm(t: int) -> str:
    return f"{t // 60:02}:{t % 60:02}"


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("无法核实所问日期、餐段、菜品或下单方式的截止时间，请核对接单和营业安排。")
    conflict = ("同一时段的接单或营业安排相互矛盾，请先复核。", [], _CONFLICT)
    asked = _question(_without_name(question, name))
    if not asked or not request(question):
        return unknown
    days = set(asked.days or _WEEK)
    facts = {}
    for hit in hits:
        if not related(hit.content, question):
            continue
        rule = _rule(_without_name(hit.content, name))
        if not rule:
            return unknown
        scope, key, value = rule
        if not days.intersection(scope.days) or any(
            a and b and a != b for a, b in ((asked.meal, scope.meal), (asked.channel, scope.channel),
                                             (asked.dish, scope.dish))
        ):
            continue
        if (not days.issubset(scope.days) or asked.meal != scope.meal
                or (scope.channel != asked.channel and (key != "close" or scope.channel))
                or (key != "close" and scope.dish != asked.dish)
                or hit.merchant_name != name or not _reliable(hit) or hit.kind not in {"hours", "faq"}
                or (hit.snippet or hit.content).strip() != hit.content.strip()
                or not _neutral_context(hit, _TOPICS)
                or " ".join(hit.content.split()) != " ".join((hit.evidence or "").split())):
            return unknown
        if key in facts and facts[key][0] != value:
            return conflict
        facts.setdefault(key, (value, hit))
    if "delay" in facts:
        if "close" not in facts:
            return unknown
        (start, end), hours = facts["close"]
        delay, policy = facts["delay"]
        cutoff = end - delay
        if cutoff <= start or hours.item_id == policy.item_id:
            return unknown
        if "cutoff" in facts and facts["cutoff"][0][1] != cutoff:
            return conflict
        explanation = f"打烊时间为 {_hm(end)}，往前推 {delay} 分钟。"
        sources = [hours, policy]
    elif "cutoff" in facts:
        (_, cutoff), source = facts["cutoff"]
        if "close" in facts:
            start, end = facts["close"][0]
            if not start < cutoff <= end:
                return conflict
        explanation = ""
        sources = [source]
    else:
        return unknown
    day = "每天" if days == set(_WEEK) else "、".join("周" + d for d in asked.days)
    label = day + asked.meal + asked.channel + asked.dish
    quotes = "\n".join(f"资料原文：“{h.content.strip()}”" for h in sources)
    answer = f"{label}在 {_hm(cutoff)} 停止接单。{explanation}建议在截止前完成下单。"
    return f"{answer}\n{quotes}", [h.item_id for h in sources], ""

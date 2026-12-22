"""Advance reservations and weekday takeaway deadlines with explicit applicability."""
import re

from app.qa.order_schedule import _DAY, _TIME, _WEEK, _hm, _minutes
from app.qa.scope_support import (
    Reply, _CONFLICT, _neutral_context, _number, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_NUM = r"(?:[1-9]\d{0,2}|[一二两三四五六七八九十]{1,3})"
_TABLE = r"(?:订位|订座|订桌|预约座位)"
_CHANNEL = r"(?:打电话|电话|微信)"
_DAY_SCOPE = rf"(?:{_DAY}(?:至{_DAY})?|周末|每天|每日)"
_DAY_QUERY = rf"(?P<day>{_DAY})"
_GROUP = r"团(?:体)?餐"
_DELIVERY = r"(?P<channel>外卖|外送)"
_DINNER_DAY = rf"(?P<days>周末|周六(?:和|或|或者|、)周[日天]|{_DAY})"
_MEAL = r"(?P<meal>午餐|中午|午市|晚餐|晚上|晚市)"
_ASK = {
    "deadline": (
        rf"{_DINNER_DAY}的?{_MEAL}{_TABLE}的?(?:截止时间是|最晚|最迟)(?:几点|什么时候)",
        rf"{_DINNER_DAY}{_MEAL}(?:想|打算)来吃饭,?(?:最晚|最迟)(?:得|要)?在?(?:几点|什么时候)"
        r"(?:把)?(?:位子|座位|桌子)(?:订好|预订好)[呢呀啊]?",
    ),
    "table": (
        rf"{_DAY_QUERY}{_TABLE}(?:最迟|最晚)(?:哪天|星期几|周几)(?P<method>{_CHANNEL})",
        rf"(?:我)?想订这?{_DAY_QUERY}的?(?:桌子|座位),我?到(?P<call>{_DAY})再(?P<method>{_CHANNEL})还?来得及吗",
    ),
    "group": (
        rf"(?:想|要)?(?:订|预订)?(?P<count>{_NUM})碗{_GROUP}(?:怎么|如何|何时|什么时候)(?:预订|预约)",
        rf"(?P<tomorrow>明天)?(?:同事|朋友|同学)们?想一起吃[\u4e00-\u9fff]{{1,8}},一共(?P<count>{_NUM})碗,"
        r"我?(?:得|要)?什么时候联系你们,怎么订[呀啊]?",
    ),
    "delivery": (
        rf"(?:我)?{_DAY_QUERY}(?:要到|到)?(?P<time>{_TIME})(?:才有空,那时候你们)?"
        rf"(?:还)?(?:能|可以)?(?:点|接|下){_DELIVERY}(?:单|订单)?吗",
    ),
}
_BOOKING = re.compile(
    rf"(?P<days>{_DAY_SCOPE}){_TABLE}(?:请|需|需要)?至少提前(?P<lead>{_NUM})天"
    rf"(?:通过|用)?(?P<method>{_CHANNEL})(?:预约|预订)"
)
_DEADLINE = re.compile(
    rf"(?P<days>周六(?:和|、)周[日天]|{_DAY_SCOPE})的?{_MEAL}(?:都)?(?:能|可)?{_TABLE},"
    rf"(?:请|须|需要|需)在(?:用餐)?(?P<when>当天|前一天)(?P<time>{_TIME})前完成(?:预约|预订|订位|订座)"
)
# A channel listing alone does not state a cutoff or restrict the booking day.
_CONTACT_ONLY = re.compile(
    rf"{_TABLE}可通过(?:店铺)?(?:小程序|公众号)(?:的[“「](?:留座|订位|订座|预约)[”」]入口)?联系(?:前台|店员)"
)
_BULK = re.compile(
    rf"(?P<limit>{_NUM})碗(?:及以上|起)的?{_GROUP}(?:需要|需|请)(?P<when>前|提前)(?P<lead>{_NUM})天"
    rf"(?:通过|用)?(?P<method>{_CHANNEL})(?:预约|预订)"
)
_HOURS = re.compile(
    rf"(?P<days>{_DAY_SCOPE})(?P<open>{_TIME})(?:营业到|至|到|-)(?P<close>{_TIME})"
    rf"(?:,(?P<off>{_DAY})(?:休息|歇业|店休))?"
)
_STOP = re.compile(rf"营业日的?{_DELIVERY}(?:订单|单)(?:只接到|接到|截止到)(?P<end>{_TIME})")
_CUES = {
    "deadline": re.compile(_TABLE + r"|订餐|预订|预约|预定|停订|留座|暂停开放|不接待|不营业|临时休息"),
    "table": re.compile(_TABLE + r"|订餐|预订|预约|预定|停订"),
    "group": re.compile(_GROUP + r"|订餐|预订|预约|预定|停订|限购|最多.{0,5}碗"),
    "delivery": re.compile(r"营业|开门|打烊|歇业|休息|店休|接单|停送|暂停|截止|外[卖送].*(?:点|订单|限时|停止|仅限|不送)"),
}
_TOPICS = {"订位", "订座", "预约", "预订", "订桌", "联系方式", "团餐", "营业时间", "营业安排", "外卖", "接单时间"}
_UNKNOWN = "无法确认该日期、数量或渠道的适用规则。请核对营业安排、预约与接单条件。"


def _parse(q):
    for kind, patterns in _ASK.items():
        for pattern in patterns:
            if m := re.fullmatch(pattern, q):
                return kind, m
    return "", None


def request(question: str) -> bool:
    return bool(_parse(_without_name(question, ""))[0])


def related(text: str, question: str) -> bool:
    kind, _ = _parse(_without_name(question, ""))
    return bool(kind and _CUES[kind].search(_without_name(text, "")))


def _day(token):
    return _WEEK.index(token[-1].replace("天", "日"))


def _days(token):
    if token in ("每天", "每日"):
        return set(range(7))
    if token == "周末":
        return {5, 6}
    a, _, b = token.partition("至")
    start = _day(a)
    end = _day(b or a)
    return {(start + d) % 7 for d in range((end - start) % 7 + 1)}


def _method(m):
    return m["method"].removeprefix("打")


def _meal(m):
    return "午餐" if m["meal"] in ("午餐", "中午", "午市") else "晚餐"


def _requested_days(m):
    return {5, 6} if re.fullmatch(r"周六(?:和|或|或者|、)周[日天]", m["days"]) else _days(m["days"])


def _resolve(kind, ask, facts):
    if kind == "deadline":
        when, end = facts["deadline"][0]
        if not 0 <= end < 1440:
            return ""
        return f"{_meal(ask)}须在用餐{when} {_hm(end)} 前完成预约。请预留办理时间，座位余量需另行确认。"
    if kind == "table":
        lead, method = facts["table"][0]
        if not 1 <= lead <= 7 or _method(ask) != method:
            return ""
        target = _day(ask["day"])
        latest = target - lead
        label = ("前一周" if latest < 0 else "") + "周" + _WEEK[latest]
        line = f"按用餐日前至少 {lead} 天计算，最迟{label}通过{method}预约。"
        if ask.groupdict().get("call"):
            call = _day(ask["call"])
            if call > target:
                return ""
            line += f"若指用餐当周的周{_WEEK[call]}，" + ("符合提前天数要求。" if call <= latest else "已晚于预约期限。")
        return line + "是否有空位还需门店确认。"
    if kind == "group":
        threshold, lead, method = facts["group"][0]
        count = _number(ask["count"])
        if not 0 < threshold <= count or not 1 <= lead <= 7:
            return ""
        line = f"按团体餐计算，{count} 碗达到 {threshold} 碗门槛，需提前 {lead} 天通过{method}预订。"
        if ask.groupdict().get("tomorrow"):
            line += "明天用餐，应在今天预订。" if lead == 1 else "明天用餐已不足规定的提前天数。"
        return line
    if "hours" not in facts or "stop" not in facts:
        return ""
    opened, closed = facts["hours"][0]
    stop = facts["stop"][0]
    at = _minutes(ask["time"])
    if not 0 <= opened < stop <= closed or at < opened:
        return ""
    if at > stop:
        result = "已过截止时间，不能再下单。"
    elif at == stop:
        result = "正好是截止时刻，是否仍接单需向门店确认。"
    else:
        result = "尚未到截止时间，是否能接单还需门店确认。"
    return f"{ask['day']}为营业日，{ask['channel']}订单截止 {_hm(stop)}。{_hm(at)} {result}"


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain(_UNKNOWN)
    conflict = ("预约或接单资料存在冲突，请核对门店与适用日期。", [], _CONFLICT)
    kind, ask = _parse(_without_name(question, name))
    if not ask or len({h.merchant_id for h in hits}) != 1:
        return unknown
    facts = {}
    for hit in hits:
        text = _without_name(hit.content, name)
        if not _CUES[kind].search(text):
            continue
        if (hit.merchant_name != name or not _reliable(hit) or not _neutral_context(hit, _TOPICS)
                or hit.kind not in ({"faq", "hours"} if kind == "delivery" else {"faq", "contact"})
                or hit.content.strip() != (hit.evidence or "").strip()
                or re.search(r"\d\s+\d", hit.content)):
            return unknown
        if kind == "deadline" and _CONTACT_ONLY.fullmatch(text):
            continue
        if kind == "deadline" and (m := _DEADLINE.fullmatch(text)):
            if _meal(ask) != _meal(m) or _requested_days(ask).isdisjoint(_requested_days(m)):
                continue
            if not _requested_days(ask) <= _requested_days(m):
                return unknown
            key, value = "deadline", (m["when"], _minutes(m["time"]))
        elif kind == "table" and (m := _BOOKING.fullmatch(text)):
            if _day(ask["day"]) not in _days(m["days"]):
                continue
            key, value = "table", (_number(m["lead"]), _method(m))
        elif kind == "group" and (m := _BULK.fullmatch(text)):
            if m["when"] == "前" and _number(m["lead"]) != 1:
                return unknown
            key, value = "group", (_number(m["limit"]), _number(m["lead"]), _method(m))
        elif kind == "delivery" and (m := _HOURS.fullmatch(text)):
            covered = _days(m["days"])
            if m["off"] and _day(m["off"]) in covered:
                return conflict
            if _day(ask["day"]) not in covered:
                return unknown
            key, value = "hours", (_minutes(m["open"]), _minutes(m["close"]))
        elif kind == "delivery" and (m := _STOP.fullmatch(text)) and m["channel"] == ask["channel"]:
            key, value = "stop", _minutes(m["end"])
        else:
            return unknown
        if key in facts and facts[key][0] != value:
            return conflict
        facts.setdefault(key, (value, hit))
    if not facts or not (answer := _resolve(kind, ask, facts)):
        return unknown
    originals = [h for _, h in facts.values()]
    if len({h.item_id for h in originals}) != len(originals):
        return unknown
    return (answer + "\n" + "\n".join(f"资料原文：“{h.content.strip()}”" for h in originals),
            [h.item_id for h in originals], "")

"""Quoted restaurant policies for set meal drinks and private room bookings."""
from __future__ import annotations

import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _compact, _neutral_context, _quote, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_DRINK = r"(?:饮料|饮品)"
_SIZE = r"(?P<size>10|[1-9单双一二两三四五六七八九十])人套餐"
_NUMBERS = {c: str(n) for n, c in enumerate("一二三四五六七八九十", 1)}
_NUMBERS.update({"单": "1", "双": "2", "两": "2"})
_MEAL_ASK = re.compile(
    _SIZE + r"(?:里|内)?(?:是否|是不是)?(?:有没有|有无|不包含|不包括|不含|包含|包括|含有|含|有|没有)"
    + _DRINK + r"(?:吗|呢|么)?"
)
_MEAL_FACT = re.compile(
    _SIZE + r"(?:里|内)?(?P<verb>不包含|不包括|不含|没有|含有|含|包含|包括|有)" + _DRINK
)
_ROOM = r"(?:包间|包厢)"
_BOOK = r"(?:预订|预定|预约|订)"
_CHANNEL = r"(?:打电话|电话|致电|微信|到店|现场)"
_METHOD = r"(?P<method>" + _CHANNEL + ")"
_WAYS = re.compile(_ROOM + _BOOK + r"方式(?:是什么|有哪些)?|" + _ROOM + r"(?:怎么|如何)" + _BOOK
                   + r"|(?:怎么|如何)" + _BOOK + _ROOM)
_ASK = (r"(?:是否|是不是|能否|能不能|可不可以|可否)?"
        r"(?:不接受|不支持|不能|不可|不可以|可以|可|能|接受|支持)?(?:通过|用)?" + _METHOD + _BOOK)
_BOOK_FACT = (r"(?P<verb>只接受|仅接受|仅支持|只支持|只允许|仅允许|只能|仅可|必须|"
              r"不接受|不支持|不能|不允许|不可|不可以|可以|可|能|接受|支持|允许)(?:通过|用)?" + _METHOD + _BOOK)
_NEGATIVE = {"不接受", "不支持", "不能", "不允许", "不可", "不可以"}
_MEAL_TOPICS = {"菜单", "套餐", "套餐说明", "产品及服务", "菜品", "餐品", "套餐内容"}
_ROOM_TOPICS = {"联系方式", "包间", "包厢", "预订", "预订方式", "包间预订", "包厢预订", "预约方式"}


def request(q: str) -> bool:
    q = _compact(q)
    return bool(("套餐" in q and re.search(_DRINK, q)) or
                (re.search(_ROOM, q) and re.search(_BOOK, q) and
                 re.search(_CHANNEL + r"|方式|怎么|如何", q)))


def related(text: str, question: str) -> bool:
    """Catch potential exceptions even when a full sentence cannot be parsed."""
    text = _compact(text)
    q = _compact(question)
    return bool(("套餐" in q and re.search(r"套餐|饮料|饮品", text))
                or (re.search(_ROOM, q) and re.search(_ROOM + r"|预订|预定|预约|订位|订座", text)))


def _body(text: str, name: str) -> str:
    body = _without_name(text, name)
    if _compact(text).startswith(("本店的", "这家店的")):
        return body.removeprefix("的")
    return body


def _eligible(hit: EvidenceHit, name: str, meal: bool) -> bool:
    return (hit.merchant_name == name and _reliable(hit)
            and (hit.snippet or hit.content).strip() == hit.content.strip()
            and hit.kind in ({"products", "faq"} if meal else {"contact", "faq"})
            and _neutral_context(hit, _MEAL_TOPICS if meal else _ROOM_TOPICS)
            and " ".join(hit.content.split()) == " ".join((hit.evidence or "").split()))


def _size(match: re.Match) -> str:
    return _NUMBERS.get(match["size"], match["size"])


def _meal(q: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("请核对套餐名称、用餐人数及饮料是否包含在内。")
    ask = _MEAL_ASK.fullmatch(q)
    if not ask:
        return unknown
    values = {}
    for hit in hits:
        fact = _MEAL_FACT.fullmatch(_body(hit.content, name))
        if not fact or not _eligible(hit, name, True):
            return unknown
        if _size(fact) == _size(ask):
            values.setdefault(fact["verb"] not in {"不包含", "不包括", "不含", "没有"}, hit)
    if not values:
        return unknown
    if len(values) > 1:
        return "同一人数的套餐对饮料是否包含有不同说明，需先核对。", [], _CONFLICT
    included, hit = next(iter(values.items()))
    return _quote(hit, f"所问的{_size(ask)}人套餐{'包含' if included else '不含'}饮料。")


def _booking(text: str, pattern: str) -> re.Match | None:
    return re.fullmatch(_ROOM + pattern, text) or re.fullmatch(pattern + _ROOM, text)


def _method(match: re.Match) -> str:
    channel = match["method"]
    return {"打电话": "电话", "致电": "电话", "现场": "到店"}.get(channel, channel)


def _room(q: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("无法核实所问的包间预订方式，请核对商家的预订说明与限制。")
    body = re.sub(r"[吗呢么]$", "", q)
    ask = _booking(body, _ASK)
    if not ask and not _WAYS.fullmatch(body):
        return unknown
    allowed, denied, only = {}, {}, {}
    for hit in hits:
        fact = _booking(_body(hit.content, name), _BOOK_FACT)
        if not fact or not _eligible(hit, name, False):
            return unknown
        channel = _method(fact)
        if fact["verb"] in _NEGATIVE:
            denied.setdefault(channel, hit)
        else:
            allowed.setdefault(channel, hit)
            if fact["verb"].startswith(("只", "仅", "必须")):
                only.setdefault(channel, hit)
    if allowed.keys() & denied.keys() or (only and len(allowed) > 1):
        return "同一门店的包间预订方式相互矛盾，请先核对商家说明。", [], _CONFLICT
    # A permitted method alone does not establish an exclusive list. Never
    # infer availability of a specific room, date or time from booking policy.
    if only:
        channel, hit = next(iter(only.items()))
        return _quote(hit, f"包间仅接受{channel}预订。具体时段是否有空位需另行确认。")
    if ask:
        channel = _method(ask)
        if channel in allowed:
            method = "到店" if channel == "到店" else "通过" + channel
            return _quote(allowed[channel], f"包间可{method}预订。具体时段是否有空位需另行确认。")
        if channel in denied:
            return _quote(denied[channel], f"包间不接受{channel}预订。")
    elif len(allowed) == 1:
        return _quote(next(iter(allowed.values())), "以上是一种可用方式，具体时段是否有空位需另行确认。")
    return unknown


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    q = _body(question, name)
    candidates = [hit for hit in hits if related(hit.content, q)]
    if "套餐" in q:
        return _meal(q, name, candidates)
    return _room(q, name, candidates)

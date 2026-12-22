"""Operating times for one named weekday, without pooling clocks across statements."""

from __future__ import annotations

import re
import unicodedata

from app.knowledge.conflicts import _DAY, _days, _periods

_OPEN = r"(?:开门|开店|开业|开始营业|开张)"
_CLOSE = r"(?:打烊|关门|闭店|关店|结束营业|停止营业|营业结束)"
_EARLY_ENTRY = re.compile(r"最早(?:能|可以)?(?:几点钟?|何时|什么时候)(?:就|开始|才)?(?:可以|能|可)?(?:进去|进店|入店|进门)")
_FOUNDING = re.compile(r"(?:19|20)\d{2}年(?:\d{1,2}月(?:\d{1,2}日)?)?(?:起|正式)?(?:开业|开张|开始营业)了?$")
_OTHER = re.compile(
    r"配送|派送|外卖|外送|送餐|自取|取餐|外带|取号|排队|预约|预订|订座|点单|点餐|接单|"
    r"优惠|活动|折扣|供应|供餐|促销|午市|晚市|早市|早餐|午餐|晚餐|客服|热线|停车|"
    r"上班|下班|儿童|亲子|价格|多少钱|地址|电话|推荐|在哪|最后入场|受理|取货|抢购|领券|"
    r"(?:最晚|最迟|最后)[^,。]{0,8}(?:进去|进店|入店|进门)"
)
_UNCERTAIN = re.compile(
    r"不|非|未|暂停|停业|并非|例外|除|休|临时|节日|假日|次日|跨日|隔天|凌晨|"
    r"左右|大约|预计|据说|可能|计划|拟定|变更|提前|延后|旧|原为|曾经|已取消|待定|待核|仅限|是否|[?@]"
)
_CLOSED = re.compile(r"不营业|暂停营业|闭店休息|全天休息|休息日|店休|休业|停业|公休|^休息$|^闭店$")
_DAY_GROUP = re.compile(rf"(?:{_DAY.pattern})(?:[和及与、,](?:{_DAY.pattern}))*")
_BRANCH = re.compile(r"([\w·]{1,32}?店)(?=[:,()的]|每|营业|上午|下午|晚上|早上|几点|休息|$)")
_CLOCK = re.compile(
    r"(?<![\d零〇一二两三四五六七八九十])(?P<period>早上|早晨|上午|中午|下午|傍晚|晚上|早|晚)?"
    r"(?P<hour>[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
    r"(?::(?P<digital>[0-9]{2})|[时点]钟?(?P<spoken>半|一刻|三刻|(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})分?)?)"
    r"(?![\d:零〇一二两三四五六七八九十])"
)


def _compact(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split())


def _intent(q: str) -> str:
    entry = _EARLY_ENTRY.search(q)
    if (not re.search(r"(?:周|星期|礼拜)[一二三四五六日天]", q) or len(_days(q)) != 1
            or _OTHER.search(q) or not (entry or re.search(rf"营业|{_OPEN}|{_CLOSE}|开到", q))):
        return ""
    if not re.search(r"几点|何时|什么时候|啥时候|时间|时段|起止|营业安排", q):
        return ""
    start = bool(entry or re.search(rf"{_OPEN}|从几点|几点(?:开始|营业)|开始时间", q))
    end = bool(re.search(rf"{_CLOSE}|(?:到|至)几点|(?:营业|开)到|结束时间|几点结束", q))
    return "both" if start == end else "open" if start else "close"


def requested(question: str) -> bool:
    return bool(_intent(_compact(question)))


def _number(token: str) -> int:
    if token.isdecimal():
        return int(token)
    digit = "零一二三四五六七八九"
    token = token.replace("两", "二").replace("〇", "零")
    if re.fullmatch(r"[一二三四五]?十[一二三四五六七八九]?", token):
        tens, _, units = token.partition("十")
        return digit.index(tens or "一") * 10 + digit.index(units or "零")
    if re.fullmatch(r"零?[零一二三四五六七八九]", token):
        return digit.index(token[-1])
    return -1


def _time(match: re.Match) -> str | None:
    h = _number(match["hour"])
    suffix = match["digital"] or (match["spoken"] or "0").rstrip("分")
    minute = {"半": 30, "一刻": 15, "三刻": 45}.get(suffix, _number(suffix))
    if not (0 <= h <= 24 and 0 <= minute < 60) or (h == 24 and minute):
        return None
    if period := match["period"]:
        if not 1 <= h <= 12 or (period == "中午") != (h == 12):
            return None
        if period in {"下午", "傍晚", "晚上", "晚"}:
            h += 12
    elif not match["digital"] and h < 12 and not match["hour"].isdecimal():
        # A bare 八点 might mean 08:00 or 20:00.
        return None
    return f"{h:02}:{minute:02}"


def _branches(text: str) -> set[str]:
    clean = _DAY.sub(",", re.sub(r"闭店|关店|开店|进店|入店", ",", text))
    clean = re.sub(r"请问|我?想知道|我?想了解|麻烦问一下|每(?=,)", "", clean)
    return set(_BRANCH.findall(clean)) - {"本店", "该店", "门店", "这家店", "分店", "闭店", "关店", "开店"}


def _interval(text: str, question: str) -> tuple[str, str] | None:
    """An empty pair denotes a closed day. A lone endpoint cannot answer a full range."""
    if _OTHER.search(text) or "?" in text:
        return None
    if _CLOSED.search(text) and not re.search(r"并非|不是|可能|临时|预计|取消|没有|除外", text):
        return "", ""
    if _UNCERTAIN.search(text):
        return None
    if re.fullmatch(r"(?:24小时营业|全天营业|营业24小时)", text):
        return "00:00", "24:00"
    matches = list(_CLOCK.finditer(text))
    if len(matches) not in {1, 2}:
        return None
    times = [_time(m) for m in matches]
    if None in times:
        return None
    prefix = text[:matches[0].start()]
    tail = _CLOCK.sub("@", text[matches[0].start():])
    if len(times) == 2 and times[0] < times[1]:
        schedule = r"(?:营业(?:时间|时段|安排)?|开门时间|时段|店|馆|厅|铺|^)[为是:从自]{0,2}$"
        link = rf"[-~–—至到]|(?:起|开始)?(?:{_OPEN}|营业|开始)[,、]?(?:一直)?(?:营业)?(?:直?到|至)?"
        # When the subject follows the weekday, bind an unfamiliar business
        # name to the question itself and insist on both explicit verbs.
        if (re.fullmatch(r"[\w·]{2,32}", prefix) and prefix in question
                and re.fullmatch(rf"@{_OPEN}[,、]?@{_CLOSE}", tail)):
            return times[0], times[1]
        if re.search(schedule, prefix) and re.fullmatch(rf"@(?:{link})@(?:{_CLOSE}|结束|为营业时间)?", tail):
            return times[0], times[1]
    if len(times) == 1:
        if not matches[0]["period"] and not matches[0]["digital"] and times[0] < "12:00":
            return None
        if re.fullmatch(rf"@{_OPEN}", tail) or (tail == "@" and re.search(rf"{_OPEN}(?:时间)?[为是:]?$", prefix)):
            return times[0], ""
        if re.fullmatch(rf"@{_CLOSE}", tail) or (tail == "@" and re.search(rf"{_CLOSE}(?:时间)?[为是:]?$|(?:营业|开)[至到]$", prefix)):
            return "", times[0]
    return None


def _scoped(q: str, text: str, *, allow_unknown=False):
    day, names = _days(q), _branches(q)
    for line in re.split(r"[。;!\r\n]", unicodedata.normalize("NFKC", text)):
        line = _compact(line)
        found = _branches(line)
        if names and found and names.isdisjoint(found):
            continue
        if not allow_unknown and names and names != found:
            continue
        groups = list(_DAY_GROUP.finditer(line))
        if allow_unknown and not groups:
            yield "", line
        if not allow_unknown and _periods(line) != _periods(q):
            continue
        for i, group in enumerate(groups):
            if not day <= _days(group[0]):
                continue
            # The next weekday starts a new schedule. Never pair two partial lines.
            end = groups[i + 1].start() if i + 1 < len(groups) else len(line)
            # Keep a common heading (e.g. 配送时间) for *every* day in a table.
            prefix = line[:groups[0].start()]
            if i:
                extra = line[groups[i - 1].end():group.start()].rpartition(",")
                if extra[1] and not _CLOCK.search(extra[2]):
                    prefix += extra[2]
            body = line[group.end():end].strip(",:的")
            yield prefix, body


def _records(q: str, text: str):
    for prefix, body in _scoped(q, text):
        if _OTHER.search(prefix) or _UNCERTAIN.search(prefix) or _CLOCK.search(prefix):
            continue
        if interval := _interval(body, q):
            yield interval


def may_answer(question: str, text: str) -> bool:
    """Only veto a proposed site change. A plausible schedule is not proof."""
    q = _compact(question)
    if not _intent(q):
        return False
    for prefix, body in _scoped(q, text, allow_unknown=True):
        for clause in re.split(",", prefix + body):
            if _OTHER.search(clause):
                continue
            if _FOUNDING.search(clause) and not _CLOCK.search(clause) and "营业时间" not in clause:
                continue
            if (_CLOSED.search(clause) or re.search(rf"营业|{_OPEN}|{_CLOSE}|休息|歇业", clause)
                    or len(_CLOCK.findall(clause)) >= 2):
                return True
    return False


def values(question: str, text: str) -> set[str]:
    q = _compact(question)
    intent = _intent(q)
    if not intent:
        return set()
    records = set(_records(q, text))
    if ("", "") in records:
        return set()
    if intent == "open":
        return {start for start, _ in records if start}
    if intent == "close":
        return {end for _, end in records if end}
    return {f"{start}-{end}" for start, end in records if start and end}


def conflict(question: str, entries: list[str]) -> bool:
    q = _compact(question)
    intent = _intent(q)
    if not intent:
        return False
    records = {pair for text in entries for pair in _records(q, text)}
    return (
        (("", "") in records and len(records) > 1)
        or (intent != "close" and len({a for a, _ in records if a}) > 1)
        or (intent != "open" and len({b for _, b in records if b}) > 1)
    )

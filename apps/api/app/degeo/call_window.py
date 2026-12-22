"""Evidence for reservation phone hours. Keep call time, booking horizon and service time separate."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from app.degeo import booking_calendar, day_hours
from app.knowledge.conflicts import _DAY, _days, _periods

_CALL = re.compile(r"电话|热线|专线|接听|接通|有人接|接线|拨|致电|打(?=\d)")
_BOOK = re.compile(r"订[位座桌台]|留桌|订[早午晚][餐饭]|订餐位|订.{0,10}(?:桌|座位|位子)|预[约订定](?:热线|电话|专线|餐位|座位)|堂食预[订约定]")
_OTHER = re.compile(r"送餐|外卖|外送|点餐|配送|加盟|招商|客房|包间|团餐|停车|团购|自取|投诉|转接|分机|售后|微信|短信")
_BARRIER = re.compile(r"尚未|待(?:定|确认|核)|暂|另行|可能|据说|大约|预计|听说|以前|原来|原为|曾经|变更|改为|调整|"
                      r"休息|例外|公休|休业|暂停|除.{0,8}外|仅限|仅供|过时|预约已满|客满|打烊后|限时|只在|只限|当日有效|"
                      r"过期|不|未开通|非|已取消|失效|勿拨|停用|作废|旧号|取消|拒接|除外|节假日|假期|会员|次日|隔日|跨日|[\?？]")
_HOUR = re.compile(r"几点|何时|什么时候|时段|接听时间|几时|接到几点|接线时间")
_LIMIT = re.compile(r"最迟|最晚|截至|截止|结束|到几点|接到|接至|停止")
_SCHEDULE = re.compile(r"接听|接线|接电话|有人接|接到|受理时间|电话服务时间|热线时间|值班时间")
_ALL = frozenset(range(7))
_BRANCH = re.compile(r"([\u4e00-\u9fffA-Za-z0-9]{1,14}?店)(?=周|星期|礼拜|每天|每日|[早午晚]|订|的|电话|堂食|[,。]|$)")
_VISIT = re.compile(r"开餐|开门|营业|迎客|打烊|接待|闭店|到店")
_HORIZON = re.compile(r"本周|这周|下周|下一周|当日|当天")
_LOOKAHEAD = re.compile(r"(?:可以?|允许|接受|受理|支持|开放)(?:预订|订位|预约|订座)?"
                        r"(?P<weeks>(?:本周|下周|这周|当天|当日|下一周)(?:[及与和、](?:本周|这周|下周|下一周))?)"
                        r"的?(?:位子|餐位|座位|预约|预订|订位|桌位|桌子)?$")
_BAD_QUERY = re.compile(r"多久|提前几|提前多少|还有位|空桌|几人|人数|最低|至少|最少|比较|还是|分别|能订到|开餐|开门|营业|打烊|到店|今天|明天|下下周|下个月")
_START = re.compile(r"几点起|几点开始|几时起|何时起|开始|最早|什么时候起")


def _compact(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text or "").split())


def _phones(text: str):
    from app.degeo.facts import PHONE_RE

    return [m for m in PHONE_RE.finditer(text) if not (
        text[max(m.start() - 1, 0):m.start()].isdigit() or text[m.end():m.end() + 1].isdigit())]


def _digits(phone):
    return re.sub(r"\D", "", phone)


def _meal(text):
    return {name for name, rule in (("早", "早市|早餐|早茶"), ("午", "午餐|午饭|午市"), ("晚", "晚餐|晚饭|晚市"))
            if re.search(rule, text)}


def _stores(text):
    return {re.sub(r"^(?:请问|想问|在|去)", "", name) for name in _BRANCH.findall(text)} - {"本店", "这家店", "到店", "门店"}


def _weeks(text):
    return set(_HORIZON.findall(text.replace("下一周", "下周").replace("这周", "本周").replace("当日", "当天")))


def _clock(match):
    stamp = day_hours._time(match)
    # A redundant period is acceptable only if consistent with a 24-hour clock.
    if not stamp and match["digital"] and match["period"] in ("晚上", "晚", "下午", "傍晚"):
        bare = match[0][len(match["period"]):]
        if 13 <= day_hours._number(match["hour"]) <= 23:
            return day_hours._time(day_hours._CLOCK.fullmatch(bare))
    # Formal 24-hour notation such as 每日十时至二十一时.
    if not stamp and match[0].endswith("时"):
        hour = day_hours._number(match["hour"])
        if 0 <= hour < 12:
            return f"{hour:02}:00"
    return stamp


def time_range(text):
    """Read a single increasing interval, carrying an explicit afternoon prefix across a range."""
    clocks = list(day_hours._CLOCK.finditer(text))
    if len(clocks) != 2:
        return None
    first, second = clocks
    if not re.fullmatch(r"到|至|~|[-—–]|接到|接听至|接听到", text[first.end():second.start()]):
        return None
    start = _clock(first)
    end = _clock(second)
    if first["period"] and not second["period"] and day_hours._number(second["hour"]) < 12:
        carried = day_hours._CLOCK.fullmatch(first["period"] + second[0])
        end = _clock(carried) if carried else None
    return (start, end) if start and end and start < end else None


@dataclass(frozen=True)
class Query:
    phone: str
    mode: str
    day: frozenset
    at: str
    horizon: frozenset
    meal: frozenset
    stores: frozenset
    period: str
    supported: bool


def request(question: str) -> Query | booking_calendar.DatedRequest | None:
    if not any(c.isdecimal() for c in question):
        return None
    text = _compact(question)
    phones = _phones(text)
    # A question may ask about booking dates without supplying the number.
    # Keep it on the calendar path even if the caller or year is ambiguous.
    # Otherwise a plain phone number could appear to answer the date question.
    if (len(phones) != 1 and _CALL.search(text) and re.search(r"订|定桌|留座|预约", text)
            and (dated := booking_calendar.parse(text, "", _meal(text), _stores(text)))):
        return dated
    if not phones:
        return None
    phone = phones[0]
    masked = text[:phone.start()] + "#" + text[phone.end():]
    if len(phones) == 1 and (dated := booking_calendar.parse(masked, _digits(phone[0]), _meal(masked), _stores(masked))):
        return dated
    if not _CALL.search(text) or not _BOOK.search(text):
        return None
    periods = [*_HORIZON.finditer(masked)]
    days = frozenset(_days(masked))
    multi = bool(re.search(r"哪两?个?时段|哪两段|哪几个时段|分几段", masked))
    # A weekday after "订" may describe the visit, not the call.
    when = _DAY.sub(",", masked)
    times = [_clock(m) for m in day_hours._CLOCK.finditer(when)]
    if not (multi or _HOUR.search(masked) or times or _SCHEDULE.search(masked)):
        return None
    if multi:
        mode = "multiple"
    elif times:
        mode = "at"
    elif _LIMIT.search(masked) and not (_START.search(masked) or masked.count("几点") > 1):
        mode = "end"
    else:
        mode = "start" if _START.search(masked) and not _LIMIT.search(masked) else "range"
    horizon = frozenset(_weeks(masked))
    period = re.search(r"(早上|上午|中午|下午|晚上|傍晚)(?:最早|最晚|从)?(?:几点|何时|什么时候)", masked)
    stores = frozenset(_stores(masked))
    meal = frozenset(_meal(re.sub(r"(午市|晚市)结束后", "", masked)))
    supported = (
        len(phones) == 1 and len(times) <= 1 and all(times) and len(meal) <= 1 and len(stores) <= 1
        and (len(days) <= 1 or days == _ALL) and len(periods) <= 1 and not _periods(masked)
        and not (_OTHER.search(masked) or _BAD_QUERY.search(masked))
        and not re.search(r"(?:订|预约)(?:这|下|本)?(?:周|星期|礼拜)[一二三四五六日天]", masked)
        and not re.search(r"停用|取消|临时|转接|是否还有|需要提前|提前多少|周末|节假日|几天|最晚预约", masked)
        and (not horizon or bool(re.search(r"(?:订|预约)(?:本周|下周|下一周|这周|当天|当日)", masked)))
        and (mode != "at" or (not _HOUR.search(masked) and
             bool(re.search(r"(?:点[半钟]?|时|:\d\d)(?:再|还|可以|能|能否|给|去|我|才|就|,)*(?:打|拨|致电|接(?:堂食)?(?:订位)?电话|有人接)", when))))
    )
    return Query(_digits(phone[0]), mode, days or _ALL, (times[0] or "") if times else "",
                 horizon, meal, stores, period[1] if period else "", bool(supported))


def _hours(tail: str):
    """Require a call-specific predicate and an explicit schedule in the same clause."""
    if not _SCHEDULE.search(tail):
        return None
    days = frozenset(_days(tail))
    raw = _DAY.sub("", tail).replace("全周开放", "").strip(",:").removeprefix("每")
    stamps = list(day_hours._CLOCK.finditer(raw))
    if not 1 <= len(stamps) <= 2:
        return None
    times = [_clock(m) for m in stamps]
    if not all(times):
        return None
    shape = day_hours._CLOCK.sub("@", raw)
    shape = re.sub(r"^(?:的)?(?:接听|接线|电话服务)(?:时段|时间)?[为是:]*", "", shape)
    if len(times) == 2 and times[0] < times[1] and re.fullmatch(
        r"(?:从|自)?@(?:-|—|~|至|到|接到|接听至|接听到|开始接听,?至)@(?:接听|接线|停止接听|有人接听)?", shape
    ):
        return days, times[0], times[1]
    if len(times) == 1:
        if re.fullmatch(r"(?:自|从)?@(?:起|开始)(?:有人)?(?:接听|接线|接电话)|(?:自|从)?@起", shape):
            return days, times[0], ""
        if re.fullmatch(r"@(?:截止|停止接听|结束接听)|(?:到|至|截至|接到)@", shape):
            return days, "", times[0]
    return None


@dataclass(frozen=True)
class Assessment:
    checks: list[dict]
    value: str
    review: bool
    denied: bool
    windows: tuple

    @property
    def reason(self):
        return "、".join(c["label"] for c in self.checks if not c["ok"]) + "尚未核实"


def _multiple(line, phone):
    left, tail = line[:phone.start()], line[phone.end():].strip(",:")
    if not (_SCHEDULE.search(line) and _days(line) == _ALL and len(_DAY.findall(line)) == 1):
        return ""
    if _days(left) and _days(left) != _ALL:
        return ""
    parts = re.split(r"[,、]", tail)
    if len(parts) != 2 or _VISIT.search(tail) or re.search("午市|晚市|堂食|送餐|休息", tail):
        return ""
    first, second = (time_range(_DAY.sub("", part)) for part in parts)
    if not first or not second or first[1] >= second[0]:
        return ""
    return "、".join(" 至 ".join(pair) for pair in (first, second))


def _around_phone(line, phone, days):
    """A call center may state the start before its number and the end after it."""
    if "@" in line or "#" in line:
        return None
    masked = line[:phone.start()] + "#" + line[phone.end():]
    if not days <= _days(masked) or not re.search(r"开始接听#的?(?:堂食)?订[位桌座]来电", masked):
        return None
    masked = _DAY.sub("", masked)
    if not re.fullmatch(r"[\w·]*@开始接听#的?(?:堂食)?订[位桌座]来电,@(?:停接|停止接听)",
                        day_hours._CLOCK.sub("@", masked)):
        return None
    stamps = [_clock(match) for match in day_hours._CLOCK.finditer(masked)]
    if len(stamps) != 2:
        return None
    start, end = stamps
    return (start, end, frozenset()) if start and end and start < end else None


def assess(q: Query | booking_calendar.DatedRequest, content: str) -> Assessment:
    if isinstance(q, booking_calendar.DatedRequest):
        return booking_calendar.assess(q, content)
    text = _compact(content)
    matches = _phones(text)
    same = [m for m in matches if _digits(m[0]) == q.phone]
    linked = False
    generic_number = False
    windows = []
    unresolved_call = False
    denial = bool((_BARRIER.search(text) or _periods(text)) and (same or _BOOK.search(text)))
    for line in re.split(r"[。;!?]", text):
        numbers = _phones(line)
        if len(numbers) != 1 or _digits(numbers[0][0]) != q.phone:
            continue
        phone = numbers[0]
        before, tail = line[:phone.start()], line[phone.end():]
        if (not _OTHER.search(line) and _stores(line) == q.stores and _meal(line) == q.meal
                and (span := _around_phone(line, phone, q.day))):
            linked = True
            if q.mode != "multiple":
                windows.append(span)
            continue
        offered_meal = _meal(re.sub(r"(午市|晚市)结束后", "", before))
        unresolved_call |= bool(_SCHEDULE.search(line) and not (
            _BOOK.search(before) and not _OTHER.search(line) and _stores(before) == q.stores
            and offered_meal == q.meal))
        if not _BOOK.search(before) or _OTHER.search(line) or _stores(before) != q.stores:
            continue
        if not re.search(r"(?:订[座桌位]|订餐位|留桌|预订|预约)(?:请|可)?(?:请拨|致电|拨打?|电话|专线|热线|号码|联系电话)?[为是:]*$", before):
            continue
        if offered_meal != q.meal:
            generic_number |= not _meal(before) and not tail
            continue
        linked = True
        if q.mode == "multiple":
            if span := _multiple(line, phone):
                windows.append((span, "", frozenset()))
            continue
        # A later sentence or another number must never supply a missing condition.
        parts = tail.strip(",:").split(",")
        horizon = set()
        for part in parts:
            if found := _LOOKAHEAD.fullmatch(part):
                horizon.update(_weeks(found["weeks"]))
        for i, part in enumerate(parts):
            parsed = _hours(re.sub(r"^(?:下午|上午)(?=接听时间)", "", part))
            if not parsed or (i and any(p != "全周开放" for p in parts[:i])):
                continue
            if any(_DAY.search(p) or _SCHEDULE.search(p) or day_hours._CLOCK.search(p)
                   or (_weeks(p) and not _LOOKAHEAD.fullmatch(p)) for p in parts[i+1:]):
                continue
            days, start, end = parsed
            leading = frozenset(_days(before))
            if leading and days and leading != days:
                continue
            if not q.day <= (days or leading):
                continue
            windows.append((start, end, frozenset(horizon)))
    # Adding an intact same-number policy after a contact-only sentence
    # must be verifiable. Never combine parts of two incomplete policies.
    unique = {_digits(m[0]) for m in matches}
    windows = list(dict.fromkeys(windows))
    stable = q.supported and not denial and not unresolved_call and len(unique) <= 1 and len(windows) <= 1
    start, end, horizon = windows[0] if windows else ("", "", frozenset())
    if q.mode == "multiple":
        complete = bool(start)
    elif q.mode == "at":
        complete = bool(start and end and start <= q.at < end)
    elif q.mode == "range":
        complete = bool(start and end)
    else:
        endpoint = start if q.mode == "start" else end
        complete = bool(endpoint)
        if endpoint and q.period:
            begin, stop = {"早上": (5, 12), "上午": (5, 12), "中午": (11, 14), "下午": (12, 19),
                           "晚上": (18, 24), "傍晚": (16, 20)}[q.period]
            complete = begin <= int(endpoint[:2]) < stop
    timing = {"start": "开始接听时间", "end": "停止接听时间", "range": "接听时段", "at": "来电时刻",
              "multiple": "分段接听时间"}[q.mode]
    interval = f"{start} 至 {end}" if start and end else f"{start} 起" if start else f"截至 {end}" if end else "缺少适用的接听时间"
    checks = [
        dict(label="订座号码和用途", value="同号、同用途" if linked else "未核实同一订座专线", ok=linked),
        dict(label=timing, value=start if q.mode == "multiple" and start else interval, ok=complete),
    ]
    if q.horizon:
        checks.append(dict(label="可预约日期", value="、".join(w for w in ("当天", "本周", "下周") if w in horizon)
                           or "未明确允许预约该日期",
                           ok=q.horizon <= horizon))
    if not stable:
        checks.append(dict(label="适用条件", value="有额外限制、多条记录或待确认信息", ok=False))
    sufficient = all(c["ok"] for c in checks)
    value = ""
    if sufficient:
        value = start if q.mode in ("start", "multiple") else end if q.mode == "end" else f"{start}-{end}"
    # The number and dining-room opening hours alone do not discuss the
    # requested telephone schedule. Unclear call schedules require review.
    review = bool(denial or _SCHEDULE.search(text) or _LOOKAHEAD.search(text.rstrip("。"))
                  or (same and (not (linked or generic_number) or len(matches) > 1))
                  or (not same and matches and _BOOK.search(text))
                  or (linked and any(day_hours._CLOCK.search(line) and not _VISIT.search(line)
                                     and not (re.search(r"午市|晚市|早市", line) and not _phones(line))
                                     for line in re.split(r"[。;!]", text))))
    return Assessment(checks, value, review, denial, tuple(windows))


def conflict(q: Query | booking_calendar.DatedRequest, entries: list[str]) -> bool:
    observed = [assess(q, text) for text in entries]
    windows = [r for o in observed for r in o.windows]
    return bool((windows and any(o.denied for o in observed))
                or any(len({w[i] for w in windows if w[i]}) > 1 for i in (0, 1)))

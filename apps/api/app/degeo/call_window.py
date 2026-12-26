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
_HOUR = re.compile(r"几点|何时|什么时候|什么时间|时段|接听时间|几时|接到几点|接线时间")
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
    if first["period"] and not second["period"] and not second["digital"] and day_hours._number(second["hour"]) < 12:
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
    context: str = ""
    merchant: str = ""


def _other_venue(text, merchant):
    """A named venue can be a neighbour or part of a longer name."""
    if not merchant:
        return False
    if re.search(r"隔壁|对面|旁边|旁的|附近的|另一家|旁那家|分店|分馆|分部", text):
        return True
    if merchant in text:
        before, after = text.split(merchant, 1)
        if before and not re.search(r"(?:问|给|去|到|在|向|找|订|约|联系|拨打|致电|关于|咨询|听说|请问一下|[,:。?])$", before):
            return True
        if re.match(r"(?:[\w·]{0,8}(?:分店|分馆|饭店|餐厅|小馆|饭馆|饭堂|门店)|店(?:的|地址))", after):
            return True
        text = text.replace(merchant, "")
    # A generic description ("你们餐厅") is not a competing name.
    text = re.sub(r"(?:你们|贵|你家|这家|本)(?:饭店|餐厅|小馆|饭馆|饭堂|馆|店)", "", text)
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z0-9·]{2,}(?:餐厅|小馆|菜馆|饭堂|食府|酒楼|饭店|饭馆|面馆|饭庄|火锅|砂锅)", text))


def _implicit_request(text, mode, period, stores):
    """A service-hours question without a dialled number must still identify one task."""
    if re.search(r"号码|哪条|打哪个|打多少|多少钱|价格|几元|哪天|几号|哪一?周|提前|预付|订金|排队|地址|能坐|几桌|要求|"
                 r"订满|限制|人数|够不够|会员|专享|日期|何时开放|开始预订|预约时间|放号|下周|本周|当日|当天|"
                 r"节日|今晚|昨晚|明晚|(?:[一二三四五六七八九十\d]+)[月日号]|\d{3}|[/@#]", text):
        return False
    if not stores and re.search("店|分馆|分部", re.sub(r"本店|这家店|店里|店内|门店", "", text)):
        return False
    # A weekday close to a booking/arrival verb can refer to the meal. Do not
    # silently read "订周三的桌" or "周三想吃饭" as a Wednesday phone call.
    day = _DAY.search(text)
    if day and day[0] not in ("每天", "每日", "天天"):
        tail = text[day.end():].split(",")[0]
        call = re.search(r"打电话|拨|接听|致电|电话|订[位桌座](?:专线|电话|热线)|打过去", tail)
        if not call or _BOOK.search(tail[:call.start()]) or re.search(
                r"吃|用餐|到店|到场|饭|聚餐|聚会|预订|预约|堂食|餐位|座位", tail[:call.start()]):
            return False
    return not (period and mode == "range")


def request(question: str, *, merchant_name: str = "") -> Query | booking_calendar.DatedRequest | None:
    text = _compact(question)
    has_call = _CALL.search(text)
    if not has_call and not any(c.isdecimal() for c in text):
        return None
    phones = _phones(text)
    # A question may ask about booking dates without supplying the number.
    # Keep it on the calendar path even if the caller or year is ambiguous.
    # Otherwise a plain phone number could appear to answer the date question.
    if (len(phones) != 1 and has_call and re.search(r"订|定桌|留座|预约", text)
            and (dated := booking_calendar.parse(text, "", _meal(text), _stores(text)))):
        return dated
    phone = phones[0] if phones else None
    number = _digits(phone[0]) if phone else ""
    masked = text[:phone.start()] + "#" + text[phone.end():] if phone else text
    if len(phones) == 1 and (dated := booking_calendar.parse(masked, number, _meal(masked), _stores(masked))):
        return dated
    if not has_call or not _BOOK.search(text):
        return None
    periods = [*_HORIZON.finditer(masked)]
    days = frozenset(_days(masked))
    shifts = re.search(r"(?:上午[和与及、]下午|早班[和与及、]晚班)(?:分别|各)?", masked)
    multi = bool(shifts or re.search(r"哪两?个?时段|哪两段|哪几个时段|分几段", masked))
    # A weekday after "订" may describe the visit, not the call.
    when = _DAY.sub(",", masked)
    times = [_clock(m) for m in day_hours._CLOCK.finditer(when)]
    if not (multi or _HOUR.search(masked) or times or (phone and _SCHEDULE.search(masked))):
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
        (len(phones) == 1 or (not phones and _implicit_request(text, mode, period, stores)))
        and len(times) <= 1 and all(times) and len(meal) <= 1 and len(stores) <= 1
        and (len(days) <= 1 or days == _ALL or (not phone and _DAY.findall(masked) == ["工作日"]))
        and len(periods) <= 1 and not _periods(masked)
        and not (_OTHER.search(masked) or _BAD_QUERY.search(masked.replace(shifts[0], "") if shifts else masked))
        and not re.search(r"(?:订|预约)(?:这|下|本)?(?:周|星期|礼拜)[一二三四五六日天]", masked)
        and not re.search(r"停用|取消|临时|转接|是否还有|需要提前|提前多少|周末|节假日|几天|最晚预约", masked)
        and (not horizon or bool(re.search(r"(?:订|预约)(?:本周|下周|下一周|这周|当天|当日)", masked)))
        and (mode != "at" or (not _HOUR.search(masked) and
             bool(re.search(r"(?:点[半钟]?|时|:\d\d)(?:再|还|可以|能|能否|给|去|我|才|就|,)*(?:打|拨|致电|接(?:堂食)?(?:订位)?电话|有人接)", when))))
    )
    period_name = period[1] if period else ""
    if shifts:
        period_name = "早班和晚班" if shifts[0].startswith("早班") else "上午和下午"
    owner = _compact(merchant_name)
    supported = supported and not _other_venue(text, owner)
    return Query(number, mode, days or _ALL, (times[0] or "") if times else "",
                 horizon, meal, stores, period_name, bool(supported), text if not phone else "", owner)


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
    inferred_phone: str = ""

    @property
    def reason(self):
        return "、".join(c["label"] for c in self.checks if not c["ok"]) + "尚未核实"


def _split_hours(q, first, second, *, named_early_late=False):
    if not first or not second or first[1] >= second[0]:
        return ""
    if q.period == "早班和晚班" and not named_early_late:
        return ""
    if q.period == "上午和下午" and not (first[1] <= "12:00" <= second[0] < "19:00"):
        return ""
    return "、".join(" 至 ".join(pair) for pair in (first, second))


def _multiple(q, line, phone):
    left, tail = line[:phone.start()], line[phone.end():].strip(",:")
    if not (_SCHEDULE.search(line) and _days(line) == _ALL and len(_DAY.findall(line)) == 1):
        return ""
    if _days(left) and _days(left) != _ALL:
        return ""
    parts = re.split(r"[,、]", tail)
    if len(parts) != 2 or _VISIT.search(tail) or re.search("午市|晚市|堂食|送餐|休息", tail):
        return ""
    first, second = (time_range(_DAY.sub("", part)) for part in parts)
    return _split_hours(q, first, second)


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


_RESERVE = r"(?:堂食|店内)?(?:早茶|早餐|午餐|晚餐)?(?:订[位座桌台]|预约|预订|留桌)"
_LINE = r"(?:专线|电话|热线|联系电话|号码)"
_DIAL = r"(?:致电|拨打?|打(?:电话)?)"
_CONTACT = re.compile(rf"{_RESERVE}(?:请|可)?(?:{_LINE}|{_DIAL})[为是:]*#")
_SPAN = r"@(?:至|到|[-—–~]|接听至|接听到|接到)@"
_HOURS = rf"(?:从|自|在|只在|仅在)?{_SPAN}(?:[,、或和及]{_SPAN})?"
_BEFORE = re.compile(
    rf"(?:{_HOURS}(?:有人)?接听{_RESERVE}{_LINE},?(?:{_LINE}[是为:]?)?#|"
    rf"{_RESERVE}{_LINE}接听(?:时间|时段)[为是:]?{_HOURS},{_LINE}[是为:]?#|"
    rf"{_RESERVE}(?:请|可)?{_HOURS}{_DIAL}#|"
    rf"#{_HOURS}接听{_RESERVE}{_LINE})"
)
_AFTER = re.compile(rf"(?:(?:电话)?接听(?:时间|时段)?[为是:]?{_HOURS}|{_HOURS}(?:有人)?(?:接听|接线|接电话)|"
                    rf"(?:从|自)?@接听至@)")
_OMISSION = re.compile(r"(?:本页|网页)?(?:电话|专线|热线)?接听(?:时间|时段)(?:暂|尚)?未(?:公布|列出|列明|注明|标明|写明|公示)|"
                       r"(?:本页|网页)?(?:暂|尚)?未(?:公布|列出|列明|注明|标明|写明|公示)(?:电话|专线|热线)?接听(?:时间|时段)")
_SERVICE = re.compile(r"(?:早市|午市|晚市|早餐|午餐|晚餐)?(?:供餐|营业|开餐|迎客|用餐)(?:时间|时段)?[为是:]?"
                      rf"(?:{_HOURS}|@)|(?:早市|午市|晚市|早餐|午餐|晚餐)?@(?:开餐|迎客|营业)")


def _subject(q, raw):
    """Only discard a subject previously identified in this customer's question."""
    for heading in (re.search(_RESERVE, raw), day_hours._CLOCK.search(raw)):
        if heading is None or not heading.start():
            continue
        label = raw[:heading.start()]
        subject = label.removesuffix("前台").removesuffix("的")
        if ((label == "前台" or not q.merchant and len(subject) >= 2 and subject in q.context)
                and not _OTHER.search(subject) and not _BARRIER.search(subject) and not _VISIT.search(subject)
                and not re.search(r"店|限|指定|停|分馆|区域|仅|需|只|专属|[#,]", subject)):
            return raw[heading.start():]
    return raw


def _endpoints(raw):
    """Read labelled start/stop statements. Two clocks by themselves are not such a pair."""
    # A period can qualify the whole predicate, e.g. 晚上接听专线的截止时间为八点.
    heading = re.fullmatch(r"(上午|下午|早上|晚上)?接听(?:这部|该)?(?:专线|电话|热线)?的?"
                           r"(截止|结束|开始)(?:时间|时刻)?[为是:]?(.+)", raw)
    if heading:
        prefix = heading[1] or ""
        if not day_hours._CLOCK.fullmatch(prefix + heading[3]):
            return None
        raw = prefix + heading[3] + ("开始接听" if heading[2] == "开始" else "停止接听")
    matches = list(day_hours._CLOCK.finditer(raw))
    if not 1 <= len(matches) <= 2:
        return None
    stamps = [_clock(m) for m in matches]
    if not all(stamps):
        return None
    shape = day_hours._CLOCK.sub("@", raw)
    start = r"(?:从|自|于)?@(?:才)?(?:起|开始)(?:接听|接电话)"
    end = r"(?:于?@(?:停止|结束)接听|(?:在)?(?:只|仅)?(?:截至|接至|接到)@)"
    if len(stamps) == 2 and stamps[0] < stamps[1] and re.fullmatch(start + ",?(?:" + end + "|@结束)", shape):
        return stamps[0], stamps[1], frozenset()
    if len(stamps) == 1 and re.fullmatch(end, shape):
        return "", stamps[0], frozenset()
    if len(stamps) == 1 and re.fullmatch(start, shape):
        return stamps[0], "", frozenset()
    return None


def _normalize_notice(raw):
    """Remove speaker and shift markers, preserving the service, number and clock order."""
    raw = raw.replace("午后", "下午").replace("晚间", "晚上")
    raw = re.sub(r"(?:都)?(?:由|有)?(?:前台|专人|店员|工作人员|接线员)(?=接听|接电话)", "", raw)
    raw = re.sub(rf"^(?:唯一的?|仅设一(?:部|条)|设有一(?:部|条))(?={_RESERVE}{_LINE})", "", raw)
    raw = re.sub(r"^安排(?:专人|店员|前台)于(?=\d)", "", raw)
    raw = re.sub(r"(?<=#),?人工接听(?=时段|时间)", ",接听", raw)
    lead, _, body = raw.partition(",")
    if body and re.fullmatch(rf"(?:下班后)?(?:想|如需|要)(?:打电话|来电|致电){_RESERVE}(?:的客人)?", lead):
        raw = re.sub(r"^请(?:留意|注意)", "", body)
    # Normalize the two word orders "call X during Y" / "X takes calls
    # during Y". Require a booking role and a single exact time range.
    lead, _, confirmation = raw.partition(",")
    dial = re.fullmatch(rf"(?:请|可)?在(.+?)(?:之间)?{_DIAL}({_RESERVE}{_LINE}#)", lead)
    if (dial and re.fullmatch(_SPAN, day_hours._CLOCK.sub("@", dial[1]))
            and (not confirmation or re.fullmatch(r"(?:前台|专人)?(?:在)?(?:此时|该时段|这段时间)接听", confirmation))):
        raw = dial[2] + dial[1] + "接听"
    # The assigned booking line can be the object of the starting predicate.
    # Move only that object, never a clock or a weekday, across the predicate.
    contact = _CONTACT.search(raw)
    if contact and raw[:contact.start()].endswith("开始接听"):
        raw = contact[0] + raw[:contact.start()] + raw[contact.end():]
    if len(day_hours._CLOCK.findall(raw)) == 4:
        raw = re.sub(r"分[两二2](?:班|段)接听,?", "接听时间为", raw)
    return raw


def _instructions(text):
    """Ancillary instructions to identify the party are not call times or booking conditions."""
    return bool(re.fullmatch(r"(?:请|需)?(?:告诉|告知|提供|说明)(?:我们|前台)?"
                             r"(?:您的?)?(?:(?:用餐日期|姓名|称呼|怎么称呼您|用餐人数|人数)[和、]?){1,4}", text))


# A dining-room reservation can be the object of the dialling instruction.
# Keep this grammar separate from the wider query vocabulary. Neither an
# unqualified phone number nor "call for information" establishes its role.
_TABLE = r"(?:预订|预约|订|留)(?:堂食|店内)?(?:餐桌|桌位|餐位|座位|桌子|位子|桌|座|位)"
_INVITATION = re.compile(
    rf"(?:(?:来店|到店|店内)(?:用餐|就餐),?)?(?:也|均|都)?(?:可以?|请|能)?(?:先)?"
    rf"{_DIAL}(?:{_RESERVE}{_LINE})?#(?:来)?{_TABLE}(?P<tail>,.+)?"
)
_SHARED = re.compile(
    rf"(?:堂食)?(?:散座|大厅|大堂)(?:和|与|、)(?:包间|包厢)(?:均|都)(?:可(?:以)?|能)"
    rf"(?:通过|拨打?){_RESERVE}{_LINE}#(?:预约|预订|留桌)"
)
# An optional seating preference or a change for existing bookings does
# not constrain when the line accepts a new reservation. Match the whole
# instruction, so a restriction or deadline cannot be discarded with it.
_SEAT_NOTE = re.compile(
    r"(?:如需|需要|想要|要)(?:给(?:小朋友|孩子)留)?(?:靠窗的?(?:桌子|座位)|儿童餐椅|餐椅|宝宝椅)(?:的话)?,"
    rf"(?:请)?(?:在)?(?:{_RESERVE}|打电话|来电|致电)时(?:向前台|一起|一并)?(?:说|说明|告知)(?:就行|即可)?"
)
_CHILD_SEAT = re.compile(
    r"(?:带(?:孩子|小孩|小朋友|宝宝)(?:的客人)?)?(?:可(?:以)?|能)(?:提前)?(?:预订|预约|留好?|预留)"
    r"(?:儿童餐椅|儿童椅|宝宝椅)"
)
_PARTY_NOTE = re.compile(
    r"(?:已经|已)(?:订好|预订)(?:座位|餐位|餐桌)的客人也可以(?:打|拨打?)"
    r"(?:这个|该)(?:号码|电话)(?:更改|调整)(?:用餐)?人数"
)


def _continuation(following, invited):
    """Link a single adjacent call schedule. Return the unabridged clocks for validation."""
    if _phones(following) or _meal(following):
        return ""
    line = following.removeprefix("我们")
    reference = re.search(rf"(?<=接听)(?:这部|该){_RESERVE}{_LINE}", line)
    if reference:
        return line[:reference.start()] + line[reference.end():]
    named = re.fullmatch(rf"(?:这部|这条|这个|该)(?:{_RESERVE})?{_LINE}(.+)", line)
    if named and _SCHEDULE.search(named[1]):
        return named[1]
    # A bare catalogue entry followed by floating clocks is insufficient.
    # A direct invitation followed immediately by a staffed call window
    # supplies both the assignment and a distinct answering predicate.
    if invited:
        match = re.fullmatch(rf"(每?(?:{_DAY.pattern}))(.+?)(?:都)?有(?:专人|前台)(?:接电话|接听)"
                             r"(?:,(周末|双休日|工作日)也(?:一样|相同))?", line)
        if (match and (not match[3] or _days(match[1]) == _ALL)
                and re.fullmatch(_SPAN, day_hours._CLOCK.sub("@", match[2]))):
            return match[1] + match[2] + "接听"
    return ""


def _assignment(line, phone):
    """Canonicalize an unambiguous table assignment for parsing, never for display."""
    masked = line[:phone.start()] + "#" + line[phone.end():]
    if _meal(masked):
        return line, False
    day = re.match(rf"每?(?:{_DAY.pattern}),?", masked)
    head = masked[day.end():] if day else masked
    # Both clauses must specify the same activity. A nearby telephone
    # without a second explicit role could belong to a different service.
    formal = re.fullmatch(rf"(?:本店)?(?:接受|提供|支持)电话{_TABLE},"
                          rf"{_RESERVE}(?:请|可)?(?:{_DIAL}|{_LINE}[为是:]?)#", head)
    if formal:
        return (day[0] if day else "") + "堂食订座专线" + phone[0], False
    invitation = _INVITATION.fullmatch(head)
    if not invitation and not _SHARED.fullmatch(head):
        return line, False
    tail = invitation["tail"] if invitation else ""
    if day and tail:
        # In "周三来店用餐…", Wednesday may be the visit day. Never
        # assign it to an unqualified schedule later in the sentence.
        return line, False
    prefix = day[0] if day else ""
    return prefix + "堂食订座专线" + phone[0] + (tail or ""), bool(invitation and not tail)


def _owned_notice(q, line):
    """Strip only the supplied merchant's literal title. Never infer a name from a substring."""
    name = q.merchant
    if (not name or q.stores or not re.fullmatch(r"[\w·]{2,40}", name)
            or _BARRIER.search(name) or _OTHER.search(name) or _DAY.search(name)
            or _meal(name) or _phones(name) or day_hours._CLOCK.search(name)):
        return line
    # Arrival at the named restaurant does not establish the day of a
    # phone call. Only accept this invitation with no other visit limits.
    invitation = re.fullmatch(rf"(?:来|到){re.escape(name)}(?:吃饭|用餐|就餐),"
                              rf"(?:想|如需)?(?:提前)?{_TABLE}(?:请|可)?{_DIAL}({_RESERVE}{_LINE}.+)", line)
    if invitation and re.fullmatch(rf"{_RESERVE}{_LINE}#", _masked(invitation[1])):
        return invitation[1]
    day = re.match(rf"每?(?:{_DAY.pattern}),?", line)
    pos = day.end() if day else 0
    if not line.startswith(name, pos):
        return line
    tail = line[pos + len(name):].removeprefix("的").removeprefix(":")
    if not re.match(rf"(?:每?(?:{_DAY.pattern})|前台|{_RESERVE}|{_DIAL}|唯一|仅设|分两班|安排|接受|提供|支持|公布)", tail):
        return line
    return line[:pos] + tail


def _masked(text):
    numbers = _phones(text)
    if len(numbers) != 1:
        return ""
    m = numbers[0]
    return text[:m.start()] + "#" + text[m.end():]


_SHIFT_HEADER = re.compile(rf"(?:分[两二2](?:班|段)接听{_RESERVE}{_LINE}[为是:]?#|"
                           rf"{_RESERVE}{_LINE}[为是:]?#,?分[两二2](?:班|段)接听|"
                           rf"(?:公布了?)?{_RESERVE}{_LINE}[为是:]?#的?接听(?:班次|时段)[为是:]?)")
_SHIFT_START = r"(?:接听(?:时间|时段)?[为是:]?)?(?:从|自)?"
_SHIFT_PAIR = re.compile(rf"(上午班|早班){_SHIFT_START}({_SPAN})[,、](下午班|晚班){_SHIFT_START}({_SPAN})")


def _shift_window(q, raw):
    """Two labelled shifts belong to one explicitly staffed reservation phone."""
    shape = day_hours._CLOCK.sub("@", raw)
    # Labelled clock pairs without an answering predicate may just be staff hours.
    if not re.search("接听|接到", shape):
        return None
    header = _SHIFT_HEADER.match(shape)
    if not header:
        header = _CONTACT.match(shape)
    if not header:
        return None
    rest = shape[header.end():].lstrip(",:")
    pair = _SHIFT_PAIR.fullmatch(rest)
    if not pair or (pair[1], pair[3]) not in (("早班", "晚班"), ("上午班", "下午班")):
        return None
    if not _SHIFT_HEADER.fullmatch(header[0]) and any(
        not re.search(r"接听|接到", s) for s in re.split("[,、]", rest)
    ):
        return None
    clocks = list(day_hours._CLOCK.finditer(raw))
    if len(clocks) != 4:
        return None
    a, b, c, d = clocks
    first = time_range(raw[a.start():b.end()])
    second = time_range(raw[c.start():d.end()])
    if not first or not second or not (first[0] < "12:00" <= second[0]):
        return None
    if pair[1] == "上午班" and (first[1] > "12:00" or second[0] >= "19:00"):
        return None
    return _split_hours(q, first, second, named_early_late=pair[1] == "早班")


def _notices(text, q):
    """A single adjacent sentence may clarify the role of a numbered notice."""
    parts = [line for line in re.split(r"[。;!?]", text) if line]
    for i, line in enumerate(parts):
        if not line:
            continue
        if len(day_hours._CLOCK.findall(line)) >= 2 and _SCHEDULE.search(line):
            line = re.sub(r",(?:其余|其他)时间(?:无人接听|请勿拨打)$", "", line)
        phones = _phones(line)
        if len(phones) == 1:
            owned = _owned_notice(q, line)
            numbers = _phones(owned) if line != owned else phones
            if len(numbers) != 1 or numbers[0][0] != phones[0][0]:
                yield line
                continue
            line, invited = _assignment(owned, numbers[0])
            if i + 1 < len(parts):
                following = parts[i + 1]
                header = _DAY.sub("", line.replace(numbers[0][0], "#")).strip(",")
                if (_SHIFT_HEADER.fullmatch(header) and _DAY.search(line)
                        and _SHIFT_PAIR.fullmatch(day_hours._CLOCK.sub("@", following))):
                    line += "," + following
                    parts[i + 1] = ""
                elif any(note.fullmatch(following) for note in (_SEAT_NOTE, _CHILD_SEAT, _PARTY_NOTE)):
                    parts[i + 1] = ""
                elif (not _DAY.search(line) and not _meal(line)
                      and (extra := _continuation(following, invited))):
                    # Revalidate the whole joined notice with the usual grammar.
                    line = line.removeprefix("电话") + "," + extra
                    parts[i + 1] = ""
        yield line


def _implicit_line(q, line):
    """Read a single numbered booking notice, including any explicit continuation."""
    if _meal(line) != q.meal or re.search(r"(?:订|预订|预约|留)(?:周|星期|礼拜)", line):
        return False, None
    days = _days(line)
    if (days and not q.day <= days) or len(_DAY.findall(line)) > 1:
        return False, None
    clock = day_hours._CLOCK.search(line)
    if clock and _DAY.search(line, clock.end()):
        # A day on the second shift cannot be carried back to the first.
        return False, None
    raw = re.sub(rf"每?(?:{_DAY.pattern})", "", line.replace("全年每天", "每天").replace("全年每日", "每日")).strip(",:")
    if q.mode == "multiple" and days and (shifts := _shift_window(q, raw)):
        return True, (shifts, "", frozenset())
    raw = _normalize_notice(_subject(q, raw))
    clocks = list(day_hours._CLOCK.finditer(raw))
    shape = day_hours._CLOCK.sub("@", raw)
    if contact := _CONTACT.match(shape):
        tail = shape[contact.end():].strip(",:")
        if not tail or _OMISSION.fullmatch(tail) or _instructions(tail):
            return True, None
        if not _AFTER.fullmatch(tail):
            # Keep the explicit endpoint rules in one place.
            wording = raw.partition("#")[2].strip(",:")
            if days and q.mode != "multiple" and (bounds := _endpoints(wording)):
                return True, bounds
            timing = _hours(wording)
            if not timing or not days or q.mode == "multiple":
                return False, None
            return True, (*timing[1:], frozenset())
    elif not _BEFORE.fullmatch(shape):
        return False, None
    if not days or len(clocks) not in (2, 4):
        return False, None
    slots = [time_range(raw[a.start():b.end()]) for a, b in zip(clocks[::2], clocks[1::2])]
    if not all(slots):
        return False, None
    if len(slots) == 2:
        if q.mode != "multiple" or not (both := _split_hours(q, *slots)):
            return False, None
        return True, (both, "", frozenset())
    return (True, (*slots[0], frozenset())) if q.mode != "multiple" else (False, None)


def _implicit(q, text, matches):
    """Resolve a number locally. Cross-document agreement is checked in conflict()."""
    numbers = {_digits(m[0]) for m in matches}
    phone = next(iter(numbers)) if len(numbers) == 1 else ""
    windows = []
    linked = omitted = False
    ambiguous = not phone or bool(re.search("[#@?]", text))
    lines = list(_notices(text, q))
    text = "。".join(lines)
    denied = bool(_BOOK.search(text) and not _OTHER.search(text)
                  and re.search(r"停用|暂停|已取消|作废|勿拨|不再|不接受|不接听|无法接听|不受理|禁止", text)
                  and (not _days(text) or q.day.intersection(_days(text)))
                  and _meal(text) == q.meal and _stores(text) == q.stores)
    for line in lines:
        found = _phones(line)
        if not found:
            # Opening times may explain why two clocks are present. They
            # never supply any part of a booking schedule.
            for clause in line.split(","):
                plain = _DAY.sub("", clause).removeprefix("每")
                if _OMISSION.fullmatch(plain):
                    omitted = True
                    if _days(clause) and not q.day <= _days(clause):
                        ambiguous = True
                elif not _SERVICE.fullmatch(day_hours._CLOCK.sub("@", plain)):
                    ambiguous = True
            continue
        if len(found) != 1:
            ambiguous = True
            continue
        masked = line[:found[0].start()] + "#" + line[found[0].end():]
        if q.stores:
            branch = next(iter(q.stores))
            if not masked.startswith(branch):
                ambiguous = True
                continue
            masked = masked[len(branch):].lstrip(",:")
        else:
            masked = masked.removeprefix("本店")
        bound, window = _implicit_line(q, masked)
        linked |= bound
        ambiguous |= not bound
        if window:
            windows.append(window)
        elif _OMISSION.search(line):
            omitted = True
    windows = list(dict.fromkeys(windows))
    stable = q.supported and not (denied or ambiguous or omitted and windows) and len(windows) <= 1
    # A number-free question can produce a gap only when the site itself
    # identifies a unique matching booking line and lacks its call hours.
    review = not (linked and stable and not windows)
    return _assessment(q, linked and bool(phone), windows, stable, review, denied, phone if linked else "")


def assess(q: Query | booking_calendar.DatedRequest, content: str) -> Assessment:
    if isinstance(q, booking_calendar.DatedRequest):
        return booking_calendar.assess(q, content)
    text = _compact(content)
    matches = _phones(text)
    if not q.phone:
        return _implicit(q, text, matches)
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
            if span := _multiple(q, line, phone):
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
    # The number and dining-room opening hours alone do not discuss the
    # requested telephone schedule. Unclear call schedules require review.
    review = bool(denial or _SCHEDULE.search(text) or _LOOKAHEAD.search(text.rstrip("。"))
                  or (same and (not (linked or generic_number) or len(matches) > 1))
                  or (not same and matches and _BOOK.search(text))
                  or (linked and any(day_hours._CLOCK.search(line) and not _VISIT.search(line)
                                     and not (re.search(r"午市|晚市|早市", line) and not _phones(line))
                                     for line in re.split(r"[。;!]", text))))
    return _assessment(q, linked, windows, stable, review, denial)


def _assessment(q, linked, windows, stable, review, denial, inferred_phone=""):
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
    contact = (f"订座专线 {inferred_phone}" if inferred_phone else "同号、同用途")
    checks = [
        dict(label="订座号码和用途", value=contact if linked else "未核实同一订座专线", ok=linked),
        dict(label=timing, value=start if q.mode == "multiple" and start else interval, ok=complete),
    ]
    if q.horizon:
        checks.append(dict(label="可预约日期", value="、".join(w for w in ("当天", "本周", "下周") if w in horizon)
                           or "未明确允许预约该日期",
                           ok=q.horizon <= horizon))
    if not stable:
        if not q.supported and _other_venue(q.context, q.merchant):
            checks.append(dict(label="提问对象", value="请核对问题所指商家和分店是否与所选商家一致", ok=False))
        else:
            checks.append(dict(label="适用条件", value="有额外限制、多条记录或待确认信息", ok=False))
    sufficient = all(c["ok"] for c in checks)
    value = ""
    if sufficient:
        value = start if q.mode in ("start", "multiple") else end if q.mode == "end" else f"{start}-{end}"
    return Assessment(checks, value, review, denial, tuple(windows), inferred_phone)


def conflict(q: Query | booking_calendar.DatedRequest, entries: list[str]) -> bool:
    observed = [assess(q, text) for text in entries]
    windows = [r for o in observed for r in o.windows]
    return bool(len({o.inferred_phone for o in observed if o.inferred_phone}) > 1
                or (windows and any(o.denied for o in observed))
                or any(len({w[i] for w in windows if w[i]}) > 1 for i in (0, 1)))

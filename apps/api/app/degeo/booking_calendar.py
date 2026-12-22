"""Calendar-specific reservation evidence.

A date when a restaurant accepts calls and the dates available for dining
are different facts. Only use documents that explicitly relate those dates.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

from app.degeo import day_hours

_DATE = re.compile(r"(?<!\d)(?:(?P<y>20\d{2})年)?(?P<m>\d{1,2})月(?P<d>\d{1,2})[日号]"
                   r"(?:\(?周(?P<weekday>[一二三四五六日天])\)?)?")
_END = re.compile(r"^(?:至|到|-|~)(\d{1,2})[日号]")
_WINDOW = re.compile(r"哪天|几号|什么日期|哪一?周|何时开始|开放日|什么时候开|哪[一几]天|日期")
_CALL = re.compile(r"致电|来电|电话|专线|打(?=\d|#)|订位|预订|订座|预约|留座|订堂食|来订")
_TARGET = re.compile(r"能选|可选|能订.{0,6}(?:哪周|哪一周|几号|哪几天)|订的是|可(?:预约|预订).{0,6}(?:几号|哪天)|能预订哪")
_VENUE = re.compile(r"素宴|鱼宴|家宴|面宴|夜宴|午宴|晚宴|年夜饭|海鲜宴|跨年晚餐")
_UNCERTAIN = re.compile(r"待定|尚未|暂未|未确认|未确定|暂定|待核|尚待|待确认|未定|待公布|待通知|还?没(?:有)?(?:确)?定|尚不明确|另行|暂停|调整|预计|据说|可能|有变|不确定|错误|作废|取消|已满|"
                        r"以.+为准|不接受电话|不能预约|不开放|未开放|不支持|禁止|不可|并非|不是|非本|已改|延后|提前至|更正|原先|周末除外|"
                        r"不再|更改|变更|例外|除外|推迟|临时|原定|过期|撤销|停用|会员|包间|订金|预付|网上|抽签|微信|外卖|外送|配送|团购|\?")
_RELEASE = re.compile(r"开始接受|开始受理|接受预订|开放预订|开放订位|开始预订|首次开放|集中受理|开放时间|开订|首次受理|开始接听|"
                      r"(?:起|开始)(?:通过|可|接受)|只在|仅在|订位仅限|当天来电|接听#|#受理|#开放")
_AVAILABLE = re.compile(r"可预订|可订|可预约|受理.{0,20}订位|可选|可选择|限于|覆盖|开放|限订|受理本场")
_LINK = re.compile(r"预订|订位|订桌|订座|留座|留桌|预约|订餐位")
_HOUR_ASK = re.compile(r"几点|何时接听|接听时段|接听时间|几时")
_CALL_TIME = re.compile(r"接听|接线|接电话|来电时间|受理电话")
_WEEKDAY = "一二三四五六日"


@dataclass(frozen=True)
class DatedRequest:
    number: str
    anchor: date | None
    wants_visit: bool
    needs_time: bool
    requested_visit: date | None
    meal: frozenset
    event: frozenset
    stores: frozenset
    supported: bool


def _dates(text: str):
    """Never import the question's year into an undated source."""
    years = {int(m["y"]) for m in _DATE.finditer(text) if m["y"]}
    stamps = []
    for m in _DATE.finditer(text):
        if not m["y"] and len(years) != 1:
            return []
        year = int(m["y"]) if m["y"] else next(iter(years))
        try:
            value = date(year, int(m["m"]), int(m["d"]))
            weekday = m["weekday"]
            if weekday and weekday.replace("天", "日") != _WEEKDAY[value.weekday()]:
                return []
            stamps.append((value, m.start(), m.end()))
            if end := _END.match(text[m.end():]):
                last = value.replace(day=int(end[1]))
                stamps.append((last, m.end() + 1, m.end() + end.end()))
        except ValueError:
            return []
    return stamps


def parse(question, number, meal, stores):
    if not _DATE.search(question) or not _CALL.search(question):
        return None
    stamps = _dates(question)
    specific = (len(stamps) == 2 and stamps[0][0] < stamps[1][0]
                and re.search(r"#.*(?:能|可以|可否)(?:预订|订|预约)$", question[stamps[0][2]:stamps[1][1]]))
    visits = bool(_TARGET.search(question) or specific)
    eligible = (number and (specific or (len(stamps) == 1 and _WINDOW.search(question))) and len(meal) <= 1 and len(stores) <= 1
                and not re.search(r"多少天|提前几|人数|最晚|还能订到|预约费|有空位|哪家|能否|可以吗|或者|外卖", question))
    return DatedRequest(number, stamps[0][0] if stamps else None, visits, bool(_HOUR_ASK.search(question)),
                        stamps[1][0] if specific else None, frozenset(meal), frozenset(_VENUE.findall(question)),
                        frozenset(stores), bool(eligible))


def _times(text):
    from app.degeo.call_window import time_range

    rows = []
    for clause in re.split(r"[。;!?]", text):
        # Never read a time belonging to event admission as a call window.
        if "#" not in clause or not _CALL_TIME.search(clause) or re.search(r"迎客|开餐|入席|用餐时间|营业时间|开席", clause):
            continue
        pair = time_range(clause)
        if pair and re.search(r"(?:接听|接线)(?:时间|时段)?(?:是|为|:)?(?:上午|下午|晚上)?[\d一二三四五六七八九十]"
                              r"|(?:\d|时|点|分|半)(?:有人)?(?:接听|接线)", clause):
            rows.append(pair)
    return rows[0] if len(rows) == 1 else None


def _relation(text, stamps):
    """Return (call date, first visit, last visit) only when the verbs identify both roles."""
    if len(stamps) not in (2, 3) or not _LINK.search(text):
        return None
    first, second = stamps[:2]
    a, b = first[0], second[0]
    between = text[first[2]:second[1]]
    anchor = first if a <= b else second
    call_sentence = text[:anchor[1]].rsplit("。", 1)[-1] + text[anchor[1]:].split("。", 1)[0]
    if "#" not in call_sentence or not _LINK.search(call_sentence):
        return None
    if a <= b:
        # Both dates must describe one booking policy, not unrelated news.
        local = text[:first[1]].rsplit("。", 1)[-1][-12:] + between
        if re.search(r"[。;]", between) or not (_RELEASE.search(local) or _AVAILABLE.search(local)):
            return None
        if not re.search(r"#|订位|专线|预订|预约|接听|受理|接受|首次开放|开放(?:电话|堂食)", between) or re.search(
                r"开席|开餐|营业|用餐|入住|换货|装修|开业|禁止|闭店", between):
            return None
        end = b
        if len(stamps) == 3:
            end = stamps[-1][0]
            if end < b or not re.fullmatch(r"至|到|-|~", text[second[2]:stamps[-1][1]]):
                return None
        return a, b, end
    # An event can precede its phone announcement. A second date
    # without an explicit booking predicate is not a release date.
    if len(stamps) == 2 and re.search(r"(?:订位|订座|预订|预约|专线|受理|开放|接听)", text):
        near = (text[:second[1]].rsplit("。", 1)[-1][-12:] + text[second[1]:].split("。", 1)[0])
        if (re.search(r"开始接受|仅在|仅限|限于|当天来电|接听|开始受理", near)
                and ("。" not in between or re.search(r"本场|当场|该场|当天来电", near))):
            return b, a, a
    return None


def assess(q: DatedRequest, content: str):
    from app.degeo.call_window import Assessment, _compact, _digits, _meal, _phones, _stores

    text = _compact(content)
    phones = _phones(text)
    own = len(phones) == 1 and _digits(phones[0][0]) == q.number
    if own:
        m = phones[0]
        text = text[:m.start()] + "#" + text[m.end():]
    related = bool(_LINK.search(text))
    qualified = (own and related and q.meal == _meal(text) and q.stores == _stores(text)
                 and q.event == set(_VENUE.findall(text)) and not re.search(r"客房|外带|外卖|配送|加盟|团餐", text))
    stamps = _dates(text)
    relation = _relation(text, stamps) if qualified and q.supported else None
    blocked = bool(_UNCERTAIN.search(text))
    if relation:
        call, first, last = relation
        if q.wants_visit:
            if call != q.anchor or not _AVAILABLE.search(text):
                relation = None
        elif first != last or first != q.anchor or not _RELEASE.search(text):
            relation = None
    timing = _times(text) if relation else None
    checks = [dict(label="订座号码和场次", value="号码和场次一致" if qualified else "未确认对应场次", ok=qualified)]
    if not q.number:
        checks.append(dict(label="问题中的订座专线", value="问题未指定唯一号码，无法核对两份资料的受理范围", ok=False))
    if not q.anchor:
        checks.append(dict(label="问题中的日期", value="缺少明确年份、日期无效或前后不一致", ok=False))
    if relation:
        call, first, last = relation
        checks.extend([
            dict(label="来电日期", value=call.isoformat(), ok=True),
            dict(label="用餐日期", value=first.isoformat() + (" 至 " + last.isoformat() if last != first else ""),
                 ok=not q.requested_visit or first <= q.requested_visit <= last),
        ])
    else:
        checks.append(dict(label="来电与用餐日期", value="两种日期的关系不明确", ok=False))
    if q.needs_time:
        checks.append(dict(label="接听时段", value=" 至 ".join(timing) if timing else "没有对应接听时段", ok=bool(timing)))
    if blocked or not q.supported:
        checks.append(dict(label="适用条件", value="资料待确认或暂不支持该条件", ok=False))
    date_key = "/".join(x.isoformat() for x in relation) if relation else ""
    time_key = "-".join(timing) if timing and q.needs_time else ""
    key = date_key + time_key if all(c["ok"] for c in checks) else ""
    # An explicit date without a clock can be supplemented. Preserve
    # uncertainty, partial schedules, conflicting dates and other numbers.
    review = bool(blocked or not q.supported or (
        not key and related and (
            not own or len(stamps) > 1 and not relation or _CALL_TIME.search(text) or bool(q.requested_visit)
            or re.search(r"仅限|来电日期|另行|开始接受|限订|只在|开始预约|[每本下]周|开放|开始受理", text)
            and not relation
        )
    ))
    return Assessment(checks, key, review, bool(blocked and related),
                      ((date_key, time_key, frozenset()),) if relation else ())

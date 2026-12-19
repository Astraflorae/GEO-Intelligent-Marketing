"""Compare facts in the same scope, shared by persisted knowledge and QA."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from itertools import combinations

from app.knowledge.limits import CONFLICT_KINDS
from app.knowledge import warranty


_DAY = re.compile(r"工作日|周末|双休日|(?:法定)?节假日|每天|每日|天天|(?:周|星期|礼拜)[一二三四五六日天]"
                  r"(?:[至到~\-–—](?:周|星期|礼拜)?[一二三四五六日天])?")
_PERIOD = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{4}年|\d{1,2}月|\d{1,2}日|夏季|冬季|春季|秋季|暑假|寒假")
_TIME = re.compile(r"(?<!\d)([01]?\d|2[0-4]):([0-5]\d)(?!\d)")
_CLOSED = re.compile(r"不营业|闭店休息|全天休息|店休|休业|休息日")
_CONTACT = re.compile(r"[\w.+-]+@[a-z0-9.-]+\.[a-z]{2,}|(?<!\d)\+?\d(?:[ ()-]*\d){6,14}(?!\d)", re.I)
_ROLE = re.compile(r"预订|预约|订座|订位|订桌|订餐|预定|客服|售前|售后|加盟|招聘|投诉|商务|外卖|配送|传真")
_FOUNDING = re.compile(
    r"(?:创立|成立|创始|创办|始建|创建|始)于?\s*(\d{4})年|"
    r"(\d{4})年(?:正式)?(?:创立|成立|创始|创办|始建|创建)"
)
_BRANCH = re.compile(r"([\w·]{1,12}?(?:分店|店|分部|分馆))(?=[:\s,，、]|地址|周|星期|工作日|营业|电话|联系|预订|预约|订座|$)")


def _normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def _periods(text: str) -> tuple[str, ...]:
    periods = []
    for word in _PERIOD.findall(text):
        parts = re.split(r"[-/.]", word)
        if len(parts) == 3:
            periods.extend(str(int(n)) + unit for n, unit in zip(parts, "年月日"))
        else:
            periods.append(word.lstrip("0"))
    return tuple(periods)


def _days(text: str) -> set:
    days = set()
    for match in _DAY.finditer(text.replace(" ", "")):
        word = match[0]
        if word in ("每天", "每日", "天天"):
            days.update(range(7))
        elif word in ("周末", "双休日"):
            days.update((5, 6))
        elif word == "工作日":
            days.update(range(5))
        elif word.endswith("节假日"):
            days.add("holiday")
        else:
            numbers = ["一二三四五六日".index(d) for d in re.findall("[一二三四五六日]", word.replace("天", "日"))]
            start, end = numbers[0], numbers[-1]
            days.update((start + i) % 7 for i in range((end - start) % 7 + 1))
    return days


def _subject(item, text: str) -> str:
    # The extractor usually derives entity_key from the *value*. Treating a
    # phone number or time as a branch identifier would hide disagreements.
    # Avoid lazy-loading deferred columns during the pre-0012 migration.
    key = _normal(vars(item).get("entity_key", ""))
    if key and re.match(r"^(?:store|shop|branch|outlet|sku)[:_/-]", key):
        return key
    for source in (vars(item).get("section_title", ""), text, key):
        branch = _BRANCH.search(_normal(source))
        if branch and branch[1] not in {"本店", "门店", "各店", "分店", "该店"}:
            return branch[1]
    return ""


def _hours(text: str):
    # Compare open with open and close with close, even when one source
    # supplies only the closing time. Keep lunch and dinner shifts separate.
    days, last = set(), 0
    times = list(_TIME.finditer(text))
    for i, match in enumerate(times):
        prefix = text[last:match.start()]
        days = _days(prefix) or days
        last = match.end()
        following = text[last:times[i+1].start() if i+1 < len(times) else None]
        if re.fullmatch(r"\s*[-~–—至到]\s*", following):
            slot = "open"
        elif re.fullmatch(r"\s*[-~–—至到]\s*", prefix) or re.search(r"到|至|结束|打烊|关门|闭店", _DAY.sub("", prefix)[-6:]):
            slot = "close"
        elif re.search(r"开门|开始", prefix[-6:]):
            slot = "open"
        elif re.match(r"\s*(?:打烊|关门|闭店)", following):
            slot = "close"
        elif re.match(r"\s*开门", following):
            slot = "open"
        else:
            continue
        for day in days or {"unspecified"}:
            yield (day, "operating"), "open"
            yield (day, slot), int(match[1]) * 60 + int(match[2])
    if not times and _CLOSED.search(text):
        for day in _days(text) or {"unspecified"}:
            yield (day, "operating"), "closed"


def _contacts(text: str):
    # A merchant may publish several numbers. Only a named role and the
    # same channel justify a comparison, never just two unlabelled contacts.
    for match in _CONTACT.finditer(text):
        roles = list(_ROLE.finditer(text[:match.start()]))
        if not roles:
            continue
        role = roles[-1][0]
        if role in {"预订", "预约", "订座", "订位", "订桌", "预定"}:
            role = "reservation"
        if "@" in match[0]:
            yield (role, "email"), match[0]
        else:
            digits = re.sub(r"\D", "", match[0])
            if match[0].startswith("+86"):
                digits = digits[2:]
            yield (role, "phone"), digits


def _facts(item):
    text = _normal(item.content)
    excerpt = _normal(getattr(item, "evidence", ""))
    if item.kind in {"contact", "hours"} and text in excerpt:
        # Crawled phone values often have the purpose in the left context.
        # Do not import a neighbouring number from the right of the window.
        left = re.split(r"[。；;]", excerpt[:excerpt.index(text)])[-1][-24:]
        text = _TIME.sub("", _CONTACT.sub("", left)) + text
    title = _normal(vars(item).get("section_title", ""))
    if (item.kind == "contact" and _ROLE.search(title) and not _ROLE.search(text)
            or item.kind == "hours" and _days(title) and not _days(text)):
        text = title + " " + text
    owner = getattr(item, "merchant_id", None) or getattr(item, "library_id", None)
    scope = (owner, item.kind, _subject(item, text))
    if item.kind in {"contact", "hours"}:
        when = _periods(text)
        if item.kind == "hours":
            shifts = tuple(re.findall(r"早餐|午餐|晚餐|午市|晚市|夜宵", text))
            for prop, value in _hours(text):
                yield (*scope, when, shifts, prop), value
        else:
            for prop, value in _contacts(text):
                for day in _days(text) or {"unspecified"}:
                    yield (*scope, when, day, prop), value
    elif item.kind == "history":
        # Different descriptions of the same year are not an inconsistency.
        # Expansion and renovation dates describe different events.
        for match in _FOUNDING.finditer(text):
            yield (*scope, "founding_year"), match[1] or match[2]
    else:
        if item.kind == "address":
            text = re.sub(r"^.*?地址(?:为|是|:)?", "", text)
            text = re.split(r"[,。;]", text)[0].replace(" ", "")
        if text:
            yield scope, text


def conflict_components(items) -> list[list[int]]:
    """Connected sets of contradictory rows. One row can carry several facts."""
    buckets = defaultdict(lambda: defaultdict(set))
    for index, item in enumerate(items):
        if getattr(item, "review_status", "") == "rejected":
            continue
        if item.kind in warranty.KINDS:
            # A policy may be stated in a catalog and again in its FAQ.
            # Different products are not alternatives to a single-valued field.
            policy = warranty.parse_policy(item.content)
            if policy and all(warranty.neutral_heading(vars(item).get(attr) or "", item.content)
                              for attr in ("section_title", "section_path")):
                owner = getattr(item, "merchant_id", None) or getattr(item, "library_id", None)
                buckets[(owner, "warranty", policy.scope)][index].add(policy.months)
        elif item.kind in CONFLICT_KINDS:
            for key, value in _facts(item):
                buckets[key][index].add(value)

    # A contact list may have been extracted as one item per number.
    # Co-listed alternatives on the same source are one set of valid values.
    links = defaultdict(set)
    for key, values in buckets.items():
        if len(values) < 2:
            continue
        if key[1] == "contact":
            by_source = defaultdict(set)
            for idx, numbers in values.items():
                source = getattr(items[idx], "source_url", "") or idx
                by_source[source].update(numbers)
            values = {i: by_source[getattr(items[i], "source_url", "") or i] for i in values}
        # A single-valued field with distinct alternatives has one connected
        # component. Keep a spanning tree instead of a quadratic edge list.
        if all(len(v) == 1 for v in values.values()):
            first = next(iter(values))
            if any(v != values[first] for v in values.values()):
                for other in values:
                    if other != first:
                        links[first].add(other)
                        links[other].add(first)
            continue
        for a, b in combinations(values, 2):
            if values[a].isdisjoint(values[b]):
                links[a].add(b)
                links[b].add(a)
    groups = []
    while links:
        stack = [next(iter(links))]
        group = []
        while stack:
            index = stack.pop()
            if index in links:
                group.append(index)
                stack.extend(links.pop(index))
        groups.append(sorted(group))
    return groups

"""Conservative aggregation for operating hours, location and child amenities."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlsplit

from app.degeo.scenes import Scene
from app.knowledge.conflicts import _DAY, _PERIOD, _days, _periods


LABEL = {"hours": "营业时间", "address": "门店地址", "child_seat": "儿童餐椅",
         "child_meal": "儿童餐", "family": "亲子设施"}
_HOURS = re.compile(r"营业时间|几点(?:开门|关门|闭店|打烊|营业)|营业到|开到几点|打烊时间|闭店时间")
_ADDRESS = re.compile(r"地址|怎么走|门店位置|位置在哪|店在哪")
_SEAT = r"(?:儿童|幼儿|婴儿|宝宝|小朋友)(?:高脚椅|餐椅|座椅|椅)|高脚椅"
_MEAL = r"(?:儿童|宝宝|幼儿|亲子)(?:套餐|餐)(?!椅)"
_FAMILY = re.compile(r"亲子|带(?:着)?(?:孩子|小孩|娃|宝宝|小朋友)|儿童友好")
_SERVICE = {"child_seat": _SEAT, "child_meal": _MEAL,
            "family": _SEAT + "|" + _MEAL + r"|儿童游乐区|亲子(?:包间|用餐区)|儿童餐具|绘本角"}
_NEGATIVE = re.compile(r"不(?:可|能|再|设|接受|提供|支持|允许)|无(?!障碍)|没有|未(?:设|提供|配备|确定)|暂停|撤销|停用|"
                       r"据说|或许|可能|临时|暂无|不确定|待核实|暂时|尚未|"
                       r"已满|借完|仅限|仅在|只在|需预约|需提前预约|自备|筹备|计划|即将|待定|另行通知|已搬迁|旧址|除外")
_MULTI_STORE = re.compile(r"多家门店|各(?:家)?门店|不同门店|其余分店|其他门店|连锁|分店列表|门店列表")
_STORE = re.compile(r"([a-zA-Z0-9\u4e00-\u9fff]{1,16}?店)(?=[:：,，。；\s、]|周|星期|工作日|营业|地址|有|设|提供|的|位于|$)")
_GENERIC = {"门店", "本店", "到店", "该店", "分店", "店", "小店", "商店", "酒店", "餐饮店", "闭店"}
_SHIFTS = (r"早晨|早上|早餐|上午|早市", r"午市|午餐|中午", r"晚间|晚上|晚餐|晚市")


def split_question(question: str) -> dict[str, str]:
    """Only split recognized conjunctions. Never assume the hours are the entire answer."""
    requested = {}
    if _HOURS.search(question):
        dates = [m[0] for pattern in (_DAY, _PERIOD) for m in pattern.finditer(question)]
        requested["hours"] = " ".join([*dates, "营业时间"])
    if _ADDRESS.search(question):
        requested["address"] = "门店地址"
    for key in ("child_seat", "child_meal"):
        if re.search(_SERVICE[key], question):
            requested[key] = LABEL[key]
    if not any(k in requested for k in _SERVICE) and _FAMILY.search(question):
        requested["family"] = LABEL["family"]
    return requested if len(requested) >= 2 else {}


def scene_for(key: str) -> Scene:
    return Scene(key, LABEL[key], "attribute", True)


def _addresses(text):
    from app.degeo.facts import ADDRESS_RE

    values = set()
    for hit in ADDRESS_RE.finditer(re.sub(r"\s+", "", text)):
        addr = re.sub(r"^(?:地址[:：]?|地址为|位于)(?:位于|为|是)?", "", hit[0])
        if re.search(r"\d+号$", addr):
            values.add(addr)
    return values


def _hours(text):
    from app.degeo.facts import HOURS_RE

    values = set()
    for match in HOURS_RE.finditer(text):
        clocks = re.findall(r"(\d{1,2})\s*[:：点]\s*(\d{0,2})", match[0])
        if len(clocks) == 2:
            times = tuple(int(h) * 60 + int(m or 0) for h, m in clocks)
            if all(int(m or 0) < 60 for _, m in clocks) and 0 <= times[0] < times[1] <= 1440:
                values.add(times)
        elif match[0] == "24小时营业":
            values.add((0, 1440))
    return values


def _matches_conditions(question, text, key):
    if key in _SERVICE:
        clauses = [s for s in re.split(r"[，,。；;\n]", text) if family_fact(key, s)]
        if not clauses or any(not _matches_conditions(question, clause, "amenity") for clause in clauses):
            return False
    if key == "address":
        clauses = [s for s in re.split(r"[，,。；;\n]", text) if _addresses(s)]
        if len(clauses) != 1 or not _matches_conditions(question, clauses[0], "location"):
            return False
    if _NEGATIVE.search(text):
        return False
    dates = _days(text)
    if dates and not (_days(question) or set(range(7))) <= dates:
        return False
    if _periods(text) and set(_periods(text)) != set(_periods(question)):
        return False
    times = {i for i, pattern in enumerate(_SHIFTS) if re.search(pattern, text)}
    requested = {i for i, pattern in enumerate(_SHIFTS) if re.search(pattern, question)}
    if times and (not requested or not requested <= times):
        return False
    if key == "hours":
        hours = _hours(text)
        if len(hours) != 1 or re.search("配送|取号|预约时段|活动时间|店休|不营业", text):
            return False
        start, end = next(iter(hours))
        if any(start >= until or end <= since for i, (since, until)
               in enumerate(((0, 720), (660, 840), (1080, 1440))) if i in requested):
            return False
    if key == "address" and len(_addresses(text)) != 1:
        return False
    return True


def family_fact(kind, text):
    """Require a positive service statement, not merely a keyword or a question."""
    cue = _SERVICE[kind]
    for clause in re.split(r"[。；;\n]", text):
        if _NEGATIVE.search(clause) or re.search("是否|有没有|[?？]", clause):
            continue
        if re.search(rf"(?:设有|配有|提供|备有|可借用|有|供应)[^，,]{{0,12}}(?:{cue})"
                     rf"|(?:{cue})[^，,]{{0,5}}(?:可借用|可用|可提供|有现货|数量为[1-9])", clause):
            return True
    return False


def qualify(row, question, key):
    """Each supplied excerpt must satisfy its own scope before it can enter a joint result."""
    reasons = row["reject_reasons"]
    if row["source_class"] not in {"official_site", "same_brand_host", "manual"}:
        reasons.append("来源不能用于多段核对")
    if row.get("freshness_status") != "fresh":
        reasons.append("缺少可核对的时效")
    if row["layer"] == "kb" and row.get("review_status") != "confirmed":
        reasons.append("知识未确认")
    if not _matches_conditions(question, row["excerpt"], key):
        reasons.append(f"{LABEL[key]}的日期、范围或取值不明确")
    if reasons:
        row["sufficient"] = row["fact_supported"] = False


def _stores(text, merchant):
    if merchant:
        text = text.replace(merchant, " ")
    text = re.sub(r"(?:请问|想了解|需要知道|[和与及的](?=门店))", " ", text)
    return {m[1] for m in _STORE.finditer(text) if m[1] not in _GENERIC}


def _branch(row):
    value = row.get("store_id") or row.get("branch_id")
    if value:
        return str(value).strip().casefold()
    match = re.match(r"^(?:store|shop|branch|outlet)[:_/-](.+)$", str(row.get("entity_key") or ""), re.I)
    return match[1].strip().casefold() if match else ""


def _url_stores(url):
    parts = urlsplit(url or "")
    names = re.findall(r"/(?:stores?|branch(?:es)?|shops?|outlets?)/([^/]+)", unquote(parts.path), re.I)
    names.extend(value for key, value in parse_qsl(parts.query, keep_blank_values=True)
                 if re.fullmatch(r"(?:store|shop|branch|outlet)(?:[_-]?id)?", key, re.I))
    return frozenset(name.strip().casefold() for name in names)


_ADDRESS_STORE = re.compile(
    r"(?<![a-z0-9·\u4e00-\u9fff])([a-z0-9·\u4e00-\u9fff]{1,48}?店)"
    r"(?=$|[\W_]|地址|的|在|位于|位置|具体|详细|怎么|搬|暂|已|原|旧|不|是|门牌|营业|未|将|现|开在|坐落)"
)
_ADDRESS_PREFIX = re.compile(
    r"^(?:请问|请告诉我|我?想知道|我?想去|我?想了解|麻烦查一下|前往|去|的|"
    r"(?:我们|我)?(?:预订|预定|订|约|选|预约)的(?:是|为))+"
)
_ADDRESS_DOUBT = re.compile(
    r"不在|不位于|不是|并非|不再|未知|未核|未确认|待定|待核|不确定|可能|听说|据说|传闻|"
    r"暂时|临时|原址|旧址|已迁|搬至|搬离|搬家|搬迁|停业|闭店|注销|是否|[?？]|"
    r"收货地址|寄件地址|退货地址|配送地址|停车场|对面|旁边|附近"
)
_STREET_NUMBER = re.compile(r"(?<!\w)[a-z0-9\u4e00-\u9fff]{1,48}(?:路|街|大道|巷|镇|乡|弄)\d+号(?:\d+(?:楼|层|室|单元))*")


def _address_names(text, merchant):
    # Preserve a branch in parentheses. Compare whole names, never substrings
    # such as 南岸店 inside 新南岸店. Exclude question wording from the name.
    brand = re.split(r"[（(]", merchant or "")[0].strip().casefold()
    text = text.casefold()
    if brand and not brand.endswith("分店"):
        text = text.replace(brand, " ")
    # Counts like “有三家分店” are background, not the branch name.
    text = re.sub(r"(?:一共|总共)?有(?:好?几|多|[一二两三四五六七八九十\d]+)家(?:分店|门店)(?=$|[\W_])", " ", text)
    text = re.sub(r"(?<=店)[和与及]|(?<=号)[是为]", " ", text)
    names = {_ADDRESS_PREFIX.sub("", match[1]) for match in _ADDRESS_STORE.finditer(text)}
    return names - _GENERIC - {"这家店", "这家门店", "该门店", "这家分店", "各店", "此店", "你们门店", "你们的门店"}


def detail_branch(question: str, merchant: str, text: str, heading: str = "") -> str:
    """Check named restaurant branches before combining times, phone numbers or prices."""
    def names(s):
        # Split the predicate from a branch even without punctuation, e.g. 西街店周一.
        s = re.sub(r"几点(?:钟)?(?:能|可以|可)?(?:进|到|开|关|闭)店", " ", s)
        s = re.sub(r"(?<=店)(?=每|周|星期|礼拜|堂食|订|预|上午|早|晚上|午|电话|专线|外卖|双人|套餐)", " ", s)
        s = re.sub(r"^(?:我?想在|我?要在|在|预订|预定|去|到|请问)+", "", s)
        return _address_names(s, merchant) - {"开店", "关店", "到店用餐"}

    requested = names(question)
    if not requested:
        return ""
    found = names(text) | names(heading)
    if len(requested) != 1 or len(found) > 1 or _MULTI_STORE.search(text):
        return "分店范围不唯一"
    if not found:
        return "没有明确标出所问分店"
    if found != requested:
        return "该条资料属于其他分店"
    return ""


def scope_address(question, merchant, rows):
    """Limit single-address evidence before ranking and retrieval-ID checks."""
    requested = _address_names(question, merchant)
    if not requested:
        return False
    locations, identifiers, paths = set(), set(), set()
    unresolved = len(requested) != 1
    for row in rows:
        if row.get("review_status") == "rejected":
            continue
        text = row["excerpt"]
        heading = _address_names(row.get("section_title") or "", merchant)
        names = heading | _address_names(text, merchant)
        reason = ""
        if names and names.isdisjoint(requested):
            reason = "地址属于其他分店"
        elif row["supports_fact"] or row["sufficient"] or (names and ("地址" in text or _ADDRESS_DOUBT.search(text))):
            # An address without an explicit branch is not proof that the
            # requested branch is absent. Do not propose a site edit on it.
            numbered = [s for s in re.split(r"[。；;\n]", text) if re.search(r"\d+\s*号", s)]
            if (names != requested or len(numbered) != 1
                    or (heading | _address_names(numbered[0], merchant)) != requested
                    or _ADDRESS_DOUBT.search(text) or _MULTI_STORE.search(text)):
                reason = "无法确认所问分店与当前地址的对应关系"
            else:
                clause = re.sub(r"地址(?:是|为)?|位于|坐落在|店在|店开在|(?:请)?导航(?:到|至)", " ", numbered[0].casefold())
                values = _STREET_NUMBER.findall(clause)
                if len(values) != 1 or len(re.findall(r"\d+\s*号", clause)) != 1:
                    reason = "需核实所问分店的唯一门牌"
                elif re.search(r"市[和与、及]?区(?:名|也|都|一[起并]|信息|写|列|$)", question) and not re.search(
                        r"[\u4e00-\u9fff]+市[\u4e00-\u9fff]+区", values[0]):
                    reason = "地址未明确所问城市与行政区"
                elif row["sufficient"]:
                    locations.add(values[0])
                    try:
                        slugs = _url_stores(row["url"])
                    except ValueError:
                        reason = "无法核对分店网址"
                    else:
                        branch = _branch(row)
                        if branch:
                            identifiers.add(branch)
                        paths.update(slugs)
                        tags = _address_names(" ".join([branch, *slugs]), merchant)
                        if "" in slugs or tags - requested:
                            reason = "分店标识与所问门店不一致"
            unresolved |= bool(reason)
        if reason:
            row["reject_reasons"].append(reason)
            row["sufficient"] = row["fact_supported"] = row["supports_fact"] = False
    if unresolved:
        for row in rows:
            if row["sufficient"]:
                row["reject_reasons"].append("分店或地址仍有歧义，需先人工复核")
                row["sufficient"] = row["fact_supported"] = False
    return len(locations) > 1 or len(identifiers) > 1 or len(paths) > 1


def _counterclaim(question, rows, docs):
    """Scan beyond the winners. A Saturday closure also contradicts a weekend schedule."""
    requested = split_question(question)
    hours = set().union(*(_hours(row["excerpt"]) for row in rows))
    for doc in docs:
        if doc.extra.get("review_status") == "rejected":
            continue
        for clause in re.split(r"[。；;\n]", doc.content):
            if _days(clause) and _days(question) and not _days(clause) & _days(question):
                continue
            for key in requested.keys() & _SERVICE.keys():
                if re.search(_SERVICE[key], clause) and _NEGATIVE.search(clause):
                    return "服务适用条件或肯定与否需要核实"
            if "hours" in requested and hours:
                if re.search(r"不营业|暂停营业|店休|休业|休息日|闭店休息", clause):
                    return "营业日与闭店说明有冲突"
                if re.search(r"营业|开门|关门|打烊", clause) and _hours(clause) - hours:
                    return "另有重叠日期的不同营业时段"
    return ""


def scope_check(question, merchant, rows, docs):
    """No joins on hostname alone. A cross-page inference requires corroboration in both layers."""
    def verdict(basis, reason=""):
        return {"linked": not reason, "basis": basis, "reason": reason}

    if not rows:
        return verdict("none", "缺少可核对的分项证据")
    if re.search(r"或者|还是|对比|比较|电话|邮箱|价格|费用|停车|轮椅|过敏|无糖|包间|预约|保证|一定有|"
                 r"数量|几把|几张|有多少|附近|距离|多远|实时|今天|明天|现在|还剩", question):
        return verdict("other_constraints", "另有未拆分的请求条件，不能合并为完整回答")
    owners = {row.get("merchant_id") for row in rows}
    if len(owners) != 1 or not all(owners):
        return verdict("merchant", "无法确认各段来自同一商家")
    locations = {_branch(row) for row in rows}
    urls = {row["url"] for row in rows}
    try:
        url_stores = {_url_stores(url) for url in urls}
    except ValueError:
        return verdict("unresolved", "无法核对来源")
    if len(url_stores) > 1 or any(len(ids) > 1 or "" in ids for ids in url_stores):
        return verdict("branch", "来源链接的门店标识不一致或不完整")
    names = [_stores((r.get("section_title") or "") + " " + r["excerpt"], merchant) for r in rows]
    requested = _stores(question, merchant)
    branches = set().union(*names)
    if (len(locations) > 1 or len(branches) > 1 or (requested and requested != branches)
            or (branches and not all(names) and not all(locations))):
        return verdict("branch", "门店不一致或缺少明确分店关联")
    if any(_MULTI_STORE.search((row.get("section_title") or "") + " " + row["excerpt"]) for row in rows):
        return verdict("branch", "材料涉及多个门店，需先拆分核实")
    conflict = _counterclaim(question, rows, docs)
    if conflict:
        return verdict("conflict", conflict)
    for extract in (_hours, _addresses):
        values = set().union(*(extract(row["excerpt"]) for row in rows))
        if len(values) > 1:
            return verdict("conflict", "地址或营业时段不一致")
    if all(locations):
        return verdict("store_id")
    if branches:
        return verdict("named_branch")
    pages = {row.get("page_id") for row in rows}
    if (len(pages) == 1 and all(pages)) or (len(urls) == 1 and all(urls)):
        return verdict("same_page")
    if not merchant or not any(merchant in row["excerpt"] for row in rows):
        return verdict("unresolved", "跨页摘录未明确关联到所问商家")
    try:
        hosts = {urlsplit(url or "").hostname for url in urls}
    except ValueError:
        return verdict("unresolved", "无法核对来源")
    if len(hosts) != 1 or not all(hosts) or any(r["source_class"] != "official_site" for r in rows):
        return verdict("unresolved", "跨页资料没有共同的官网来源")
    if any(_MULTI_STORE.search(d.content) or _stores(d.content, merchant) for d in docs):
        return verdict("unresolved", "存在分店线索，不能默认同一家门店")
    all_addresses = set().union(*(_addresses(d.content) for d in docs))
    if len(all_addresses) == 1:
        for layer in ("site", "kb"):
            local = [row for row in rows if row["layer"] == layer]
            if not (any(_addresses(row["excerpt"]) == all_addresses for row in local)
                    and any(_hours(row["excerpt"]) for row in local)):
                break
        else:
            return verdict("corroborated_single_address")
    return verdict("unresolved", "跨页材料缺少同一门店的明确关联")

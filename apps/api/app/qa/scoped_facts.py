"""Route narrowly scoped requests and quote complete, reviewed evidence."""

from __future__ import annotations

from decimal import Decimal
import re

from app.qa import (
    booking_window, delivery_fee, device_capabilities, implicit_mouse, meal_services,
    order_schedule, package_details, pairing, part_warranty,
)
from app.qa.scope_support import (
    Reply, _CONDITIONAL, _CONFLICT, _PRODUCT_TOPICS, _codes, _compact, _neutral_context,
    _normal, _number, _product, _quote, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_MODE = re.compile(r"蓝牙|bluetooth|接收器")
_CONNECT = re.compile(r"连接|直连|支持|兼容|能用|能否用|可以用|可用|能使用|可以使用|有蓝牙")
_OTHER_INTENT = re.compile(r"怎么|如何|教程|步骤|驱动|故障|掉线|连不上|失灵|坏了|哪里买|多少钱")
_CHANNEL = r"(?:蓝牙|bluetooth|(?:2\.4g(?:hz)?)?(?:专用)?(?:usb)?(?:无线)?接收器)"
_CLAUSE = re.compile(
    r"(?:也|还)?(?P<verb>不支持|不能|无法|不可以|不可|不兼容|仅支持|只支持|支持|可以|可|能|兼容)"
    r"(?:选|单独|直接)?(?:通过|使用|用|借助|搭配|配合|连接)?(?:随附的|原配的)?"
    rf"(?P<mode>{_CHANNEL})(?:无线)?(?:连接|直连|配对|功能|模式)?(?:电脑)?"
)
_NEGATIVE = {"不支持", "不能", "无法", "不可以", "不可", "不兼容"}
_ASK_CONNECTION = re.compile(
    r"(?:是否|能否|可否|能不能|可不可以|是不是)?(?:不支持|不可以|无法|不能|不|能|可以|可|有)?"
    r"(?:单独|直接)?(?:通过|使用|用|支持|搭配|配合|兼容|连接)?(?:随附的|原配的)?"
    rf"(?P<mode>{_CHANNEL})(?:无线)?(?:连接|直连|配对|功能|模式)?(?:电脑)?(?:吗|么|呢)?"
)


def _connection(question: str, code: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("资料不足以确认该型号在所问条件下的连接方式。请核对完整型号、接收器规格和适用条件。")
    target = _product(question, code, name)
    if not target or _CONDITIONAL.search(_without_name(question, name)):
        return unknown
    prefix, requested_type, rest = target
    ask = _ASK_CONNECTION.fullmatch(rest)
    # Without Bluetooth *direct* pairing does not imply a particular radio protocol.
    alternate = re.fullmatch(r"(?:不使用|不用|无需)蓝牙直连也?(?:能否|可以|能|可)?(?:无线)?连接电脑吗?", rest)
    without_receiver = re.fullmatch(r"(?:无需|不用|不插|不使用|不插入)(?:usb)?接收器也?(?:能否|可以|能|可)?(?:无线)?连接电脑吗?", rest)
    if not ask and not alternate and not without_receiver:
        return unknown
    requested = ask["mode"] if ask else ("蓝牙" if without_receiver else "接收器")
    receiver = "接收器" in requested
    facts = []
    # Record both capabilities. Even a clause about the *other* channel can
    # invalidate an exclusive claim in a sentence we would otherwise quote.
    positive, negative, excluded = set(), set(), set()
    for hit in hits:
        text = hit.snippet or hit.content
        codes = _codes(text)
        if code not in codes or not _MODE.search(_compact(text)):
            continue
        product = _product(text, code, name)
        if not product or len(codes) != 1 or _CONDITIONAL.search(_without_name(text, name)):
            return unknown
        family, product_type, description = product
        if prefix != family:
            return _uncertain("资料中的系列名称与提问未能完整对应。请核对系列名称和完整型号。")
        if requested_type and not product_type.endswith(requested_type):
            return unknown
        if (not _neutral_context(hit, _PRODUCT_TOPICS, family + code)
                or not _reliable(hit) or hit.kind not in {"products", "faq"}):
            return unknown
        # Bluetooth alone does not prove receiver-free operation. Keep the
        # explicit exemption tied to the same item's affirmative statement.
        exemption = re.fullmatch(r"([^,;]+)[,;](?:无须|无需|不用)(?:插入|使用)?接收器", description)
        clauses = [_CLAUSE.fullmatch(part) for part in re.split("[,;]", exemption[1] if exemption else description)]
        if not all(clauses):
            return unknown
        for clause in clauses:
            mode = clause["mode"].replace("bluetooth", "蓝牙").replace("2.4ghz", "2.4g")
            is_receiver = "接收器" in mode
            if exemption and (is_receiver or clause["verb"] in _NEGATIVE or "直连" not in clause[0]):
                return unknown
            if clause["verb"] in _NEGATIVE:
                negative.add(mode)
            else:
                positive.add(mode)
            if clause["verb"] in {"只支持", "仅支持"}:
                excluded.add(not is_receiver)
            if receiver != is_receiver:
                continue
            if without_receiver and not exemption:
                return unknown
            if any(key in requested and key not in mode for key in ("2.4g", "usb", "专用")):
                return unknown
            if alternate and ("单独" not in clause[0] or clause["verb"] in _NEGATIVE):
                return unknown
            facts.append(hit)
    if not facts:
        return unknown
    if positive & negative or any(("接收器" in mode) in excluded for mode in positive):
        return "同一型号的连接说明互相矛盾，请先核实产品规格。", [], _CONFLICT
    if any("接收器" in mode for mode in positive) and any("接收器" in mode for mode in negative):
        return unknown  # Different receiver specifications need not be contradictory.
    return _quote(facts[0], "上述说明仅适用于原文中的型号和连接方式。")


_MASS = re.compile(r"重量|多重|重于|重多少|重约|重\d|克重|\d(?:克|g\b)")
_QUIET = re.compile(r"静音|左右键|左键|右键")
_LOAD = r"(?:装入|装上|安装)原配电池后(?:的)?整机"
_GRAMS = r"([1-9]\d{0,3}(?:\.\d{1,3})?)\s*(?:克|g)"
_ASK_MASS = re.compile(_LOAD + r"(?:重量|重)?(?:是|为|是否|有)?(?:多重|多少克|"
                       r"(?:高于|低于|重于|轻于|超过|不超过|不少于|等于|大于|小于)?" + _GRAMS + r")(?:吗|呢)?")
_MASS_FACT = re.compile(_LOAD + r"(?:重量|重)(?:是|为)?" + _GRAMS)
_ASK_QUIET = re.compile(r"左右键(?:是否)?(?:都|均)?(?:是|为|采用|支持)?静音(?:按键|设计)?(?:吗|呢)?")
_QUIET_FACT = re.compile(
    r"左右键(?:都|均)(?:是|为|采用|支持)?静音(?:按键|设计)?(?:,适合(?:共享|安静)?办公(?:空间|环境))?"
)


def _spec_reply(part: str, subject: tuple[str, str], code: str, name: str, hits: list[EvidenceHit]) -> Reply:
    """Quote a complete scoped measurement or an explicit two-button specification."""
    mass = _ASK_MASS.fullmatch(part)
    if not mass and not _ASK_QUIET.fullmatch(part):
        return _uncertain("请分别核对完整型号、连接方式和其他产品条件。")
    cue = _MASS if mass else _QUIET
    label = "装入原配电池后的整机重量" if mass else "左右键是否都静音"
    unknown = _uncertain(f"缺少适用于所问型号的完整原文，无法核实{label}。")
    family, product_type = subject
    found = {}
    for hit in hits:
        codes = _codes(hit.content)
        if code not in codes or not cue.search(_compact(hit.content)):
            continue
        product = _product(hit.content, code, name)
        if (not product or codes != [code] or product[0] != family
                or (product_type and not product[1].endswith(product_type))
                or hit.kind not in {"products", "faq"} or not _reliable(hit)
                or " ".join(hit.content.split()) != " ".join((hit.evidence or "").split())
                or not _neutral_context(hit, _PRODUCT_TOPICS | {"重量", "按键"}, family + code)):
            return unknown
        match = (_MASS_FACT if mass else _QUIET_FACT).fullmatch(product[2])
        if not match:
            return unknown
        value = Decimal(match[1]) if mass else True
        found.setdefault(value, hit)
    if not found:
        return unknown
    if len(found) > 1:
        return "同一型号在相同条件下有不同重量记录，请复核产品参数。", [], _CONFLICT
    value, hit = next(iter(found.items()))
    explanation = f"以上原文仅用于核对{label}。"
    if mass and mass[1]:
        limit = Decimal(mass[1])
        relation = "高于" if value > limit else "低于" if value < limit else "等于"
        explanation = f"装入原配电池后的整机重量为 {value} 克，{relation}问题中的 {limit} 克。"
    return _quote(hit, explanation)


def _product_reply(question: str, code: str, name: str, hits: list[EvidenceHit]) -> Reply:
    product = _product(question, code, name)
    if not product or not (_MASS.search(product[2]) or _QUIET.search(product[2])):
        return _connection(question, code, name, hits)
    family, product_type, rest = product
    parts = re.split(r",?(?:并且|而且|且|同时)", rest)
    if len(parts) == 1:
        return _spec_reply(rest, (family, product_type), code, name, hits)
    unknown = _uncertain("尚未核对全部条件，请分开查询连接方式、按键或重量。")
    if len(parts) != 2 or not all(parts):
        return unknown
    results = []
    for part in parts:
        if _MODE.search(part):
            result = _connection(family + code + product_type + part, code, name, hits)
        else:
            result = _spec_reply(part, (family, product_type), code, name, hits)
        if result[2]:
            return result
        results.append(result)
    ids = [r[1][0] for r in results]
    if len(set(ids)) != 2:
        return unknown
    # A bare model number can be reused for different product variants.
    selected = [_product(hit.content, code, name) for hit in hits if hit.item_id in ids]
    if len(selected) != 2 or any(not entry for entry in selected):
        return unknown
    if len({entry[1] for entry in selected}) != 1:
        return _uncertain("两条资料的产品类别未能完整对应，请核对型号和版本。")
    return "\n\n".join(r[0] for r in results), ids, ""


_DAY = re.compile(r"每?(?:周|星期|礼拜)([一二三四五六日天])|每天|每日")
_NUMBER = r"[零〇一二两三四五六七八九十]{1,3}|\d{1,2}"
_CLOCK = re.compile(
    rf"(?<![\d:])(?P<period>上午|早上|中午|下午|傍晚|晚上|晚)?(?P<h>{_NUMBER})"
    rf"(?::(?P<m>\d{{2}})|[时点](?:半|(?:{_NUMBER})分?)?)(?![\d:餐单])"
)
_ORDER = re.compile(r"接单|点单|点餐|接受(?:堂食|外带|外卖)?订单|(?:堂食|外带|外卖)下单")
_ORDER_TOPICS = {"营业时间", "接单时间", "最后接单时间", "点单时间", "点餐时间", "点餐说明", "接单说明"}
_SERVICE = re.compile(r"堂食|外带|外卖|外送|配送|自取|打包")
_CUTOFF = re.compile(
    r"(?:#(?:起)?(?:停止|不再)(?:接受)?(?:点餐|接单|点单|订单)|"
    r"(?:最后(?:接受)?(?:点单|点餐|接单)|停止(?:接单|点餐|点单)|(?:点单|点餐|接单)截止)(?:的)?(?:时间)?(?:是|为|到)?#)"
)


def _minutes(clock: re.Match) -> int | None:
    hour = _number(clock["h"])
    period = clock["period"]
    tail = clock[0][clock.end("h") - clock.start() + 1:].rstrip("分")
    minute = 30 if tail == "半" else _number(tail or "0")
    if not 0 <= hour < 24 or not 0 <= minute < 60:
        return None
    if period:
        if not 1 <= hour <= 12 or (period == "中午" and hour != 12) or (period != "中午" and hour == 12):
            return None
        if period in {"下午", "傍晚", "晚上", "晚"}:
            hour += 12
    elif hour < 12 and ":" not in clock[0]:
        return None  # 八点 can mean either 08:00 or 20:00.
    return 60 * hour + minute


def _order_parts(text: str):
    days = list(_DAY.finditer(text))
    if len(days) > 1 or _CONDITIONAL.search(text):
        return None
    day = (days[0][1] or "每日").replace("天", "日") if days else ""
    rest = _DAY.sub("", text)
    clocks = list(_CLOCK.finditer(rest))
    if len(clocks) != 1 or (minute := _minutes(clocks[0])) is None:
        return None
    services = set(_SERVICE.findall(rest))
    return day, minute, services, _SERVICE.sub("", _CLOCK.sub("#", rest)).replace("下单", "点单")


def _order(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("无法确认该时点是否接受点单。请核对日期、堂食或外带范围及接单截止时间，营业时间不能代替接单规则。")
    parts = _order_parts(_without_name(question, name))
    if not parts:
        return unknown
    day, requested, channels, ask = parts
    if len(channels) > 1 or not re.fullmatch(
        r"(?:在|到)?#(?:还|仍|仍然)?(?:能否|是否|可以|能|会|可|能不能)?"
        r"(?:接受)?(?:点单|点餐|接单|订单)(?:吗|么|呢)?", ask
    ):
        return unknown
    matches = []
    for hit in hits:
        text = _without_name(hit.snippet or hit.content, name)
        if not related_clause(text, ""):
            continue
        entry = _order_parts(text)
        if not entry:
            return unknown
        when, cutoff, services, rule = entry
        if when not in (day, "每日") or not when:
            continue
        if services and not (channels and channels <= services):
            continue
        if len(services) > 1:
            suffix = re.search(r",(?:和都一样|与都一样|、均适用)$", rule)
            if not suffix:
                return unknown
            rule = rule[:suffix.start()]
        if (not _neutral_context(hit, _ORDER_TOPICS)
                or not _CUTOFF.fullmatch(rule) or not _reliable(hit) or hit.kind not in {"hours", "faq"}):
            return unknown
        matches.append((cutoff, hit))
    if not matches:
        return unknown
    if len({time for time, _ in matches}) > 1:
        return "同一时段的接单截止时间互相矛盾，请先核对商家说明。", [], _CONFLICT
    cutoff, hit = matches[0]
    if requested <= cutoff:
        return _uncertain("仅知道停止接单的时间，无法确认该时点一定可以下单。请核对开始接单时间和截止时刻的规则。")
    return _quote(hit, f"所问时点已晚于上述接单截止时间（{cutoff // 60:02}:{cutoff % 60:02}）。")


_SEAT = re.compile(r"(?:儿童|宝宝|婴儿)(?:高脚椅|餐椅|座椅|椅)")
_SEAT_COST = re.compile(r"收费|免费|要钱|给钱|另付|另收|付钱|付费|花钱|费用")
_BORROW = re.compile(
    r"(?:(?:我家)?(?:娃|孩子|小朋友)(?:坐不了|不能坐)大人的椅子,)?"
    r"(?:(?:让|请)(?:店员|服务员)(?:拿|帮忙拿)(?:一?把)?|借用|借|使用|用)?"
    r"(?:儿童|宝宝)(?:餐椅|座椅|椅)(?:是否|是|要|需要|需|还要)?(?:另外|额外)?"
    r"(?:收费|免费|给钱|付钱|付费|花钱|要钱)(?:的)?(?:吗|么|呢)?"
)
_FREE_SEAT = re.compile(
    r"(?:带孩子用餐的客人|到店用餐的顾客|来店用餐的客人)?(?:可以|可)?(?:向服务员)?"
    r"免费(?:借用|使用|提供)儿童(?:餐椅|座椅|椅)|儿童(?:餐椅|座椅|椅)(?:可)?免费(?:借用|使用)"
)
_PAID_SEAT = re.compile(r"(?:借用|使用)儿童(?:餐椅|座椅|椅)(?:需要|需|要)?(?:收费|付费)")
_VISIT = re.compile(r"打烊|关门|营业到|全天不营业|全天歇业|全天休息")
_HOURS = re.compile(r"营业|打烊|关门|休息|休店|闭店|歇业|店休|暂停|例外|除外|公休|\d{1,2}:\d{2}\s*[-–—~至到]")
_WHEN = re.compile(r"每?(?:周末|(?:周|星期|礼拜)[一二三四五六日天])|每天|每日")
_RANGE = re.compile(r"(?:的?营业时间|营业)?(?:是|为|:)?(\d\d?:\d\d)[-–—~至到](\d\d?:\d\d)")
_CLOSED = {"全天不营业", "全天歇业", "全天休息", "店休", "休息", "歇业"}
_VISIT_TOPICS = {"营业时间", "营业安排", "营业时段", "门店设施", "儿童设施", "儿童餐椅"}


def visit_request(q: str) -> bool:
    q = _compact(q)
    return bool((_WHEN.search(q) and _VISIT.search(q)) or (_SEAT.search(q) and _SEAT_COST.search(q)) or
                (_SEAT.search(q) and not re.search(r"预约|预订|价格|收费|几把|多少|哪里|怎么|如何", q)))


def _seat_fee(q: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("没有可核实的儿童餐椅借用费用说明。提供餐椅不代表免费。")
    if not _BORROW.fullmatch(q):
        return unknown
    rules = {}
    for hit in hits:
        text = _without_name(hit.content, name)
        if not _SEAT.search(text):
            continue
        free = bool(_FREE_SEAT.fullmatch(text))
        if (not free and not _PAID_SEAT.fullmatch(text)) or (
            hit.kind != "faq" or not _reliable(hit) or not _neutral_context(hit, _VISIT_TOPICS)
            or hit.content.strip() != (hit.evidence or "").strip()
        ):
            return unknown
        rules.setdefault(free, hit)
    if not rules:
        return unknown
    if len(rules) > 1:
        return "儿童餐椅的借用费用说明有分歧，请先核实。", [], _CONFLICT
    free, hit = next(iter(rules.items()))
    cost = "免费" if free else "需要付费，具体金额请向门店确认"
    return _quote(hit, f"按原文，用餐时借用儿童餐椅{cost}。椅型和现场余量请另行确认。")


def _days(token: str) -> str:
    if token in {"每日", "每天"}:
        return "一二三四五六日"
    return "六日" if token.endswith("周末") else token[-1].replace("天", "日")


def _schedule(text: str) -> dict[str, str] | None:
    # Parse every clause, including exceptions following a plausible interval.
    result = {}
    for part in re.split("[,;]", text):
        match = _WHEN.match(part.removeprefix("每逢"))
        if not match:
            return None
        rule = part.removeprefix("每逢")[match.end():]
        if rule in _CLOSED:
            end = "全天歇业"
        elif span := _RANGE.fullmatch(rule):
            times = [_minutes(m) if (m := _CLOCK.fullmatch(t)) else None for t in span.groups()]
            if None in times or times[0] >= times[1]:
                return None
            end = f"{times[1] // 60:02}:{times[1] % 60:02}"
        else:
            return None
        for day in _days(match[0]):
            if day in result:
                return None
            result[day] = end
    return result


def _visit(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    q = _without_name(question, name)
    if _SEAT.search(q) and _SEAT_COST.search(q):
        return _seat_fee(q, name, hits)
    unclear = _uncertain("请分别核对具体星期、门店营业时间与儿童餐椅。临时安排需另行确认。")
    q = re.sub(r"^(?:我们|我)?带(?:个|着)?(?:[一二两三四五六七八九0-9]岁(?:的)?)?(?:小孩|孩子|宝宝)来吃饭,", "", q)
    wanted = []
    for part in re.split(r"[,;?]|并且|而且", q):
        if re.fullmatch(r"(?:店里)?(?:能给[他她]安排个|需要|是否有|有没有|有|是否提供|可提供|提供|能否提供|可以提供|备有)"
                        r"(?:儿童|宝宝)(?:餐椅|座椅|椅)(?:吗|呢)?", part):
            wanted.append("椅")
            continue
        day = _WHEN.match(part)
        if not day or day[0] in {"每天", "每日"}:
            return unclear
        ask = part[day.end():].rstrip("吗呢")
        when = _CLOCK.match(ask)
        if ask not in {"几点打烊", "几点关门", "营业到几点", "全天不营业", "全天歇业", "全天休息"} and not (
                when and _minutes(when) is not None and ask[when.end():] in {"打烊", "关门"}):
            return unclear
        wanted.extend(_days(day[0]))
    if len(set(wanted)) != len(wanted):
        return unclear
    found = {}
    for hit in hits:
        text = _without_name(hit.content, name)
        seat = "椅" in wanted and _SEAT.search(text)
        hours = any(k != "椅" for k in wanted) and _HOURS.search(text)
        if not seat and not hours:
            continue
        if (not _reliable(hit) or not _neutral_context(hit, _VISIT_TOPICS)
                or " ".join((hit.evidence or "").split()) != " ".join(hit.content.split())):
            return unclear
        if seat:
            chair = re.fullmatch(r"(?:店里)?(不提供|没有|有|备有|提供|可提供)(?:儿童|宝宝)(?:餐椅|椅|座椅)"
                                 r"(?:,入座时跟店员说一声就行)?", text)
            if not chair or hit.kind != "faq":
                return unclear
            values = {"椅": "不提供" if chair[1] in {"不提供", "没有"} else "提供"}
        else:
            values = _schedule(text)
            if not values or hit.kind not in {"hours", "faq"}:
                return unclear
        for key, value in values.items():
            if key not in wanted:
                continue
            if key in found and found[key][0] != value:
                return "同一门店的营业安排或儿童餐椅记录相互矛盾，请先核对原文。", [], _CONFLICT
            found.setdefault(key, (value, hit))
    missing = ["儿童餐椅" if k == "椅" else f"周{k}营业安排" for k in wanted if k not in found]
    if missing:
        return _uncertain("缺少可核对的" + "、".join(missing) + "资料，暂时无法确认全部条件。")
    refs = {found[k][1].item_id: found[k][1] for k in wanted}
    lines = []
    for k in wanted:
        value = found[k][0]
        if k == "椅":
            lines.append(value + "儿童餐椅" + ("，到店时是否有空余需另行确认" if value == "提供" else ""))
        else:
            lines.append("周" + k + ("全天歇业" if value == "全天歇业" else "营业至 " + value))
    if any(k != "椅" for k in wanted):
        lines.append("营业安排不代表最后接单时间")
    quotes = "\n".join(f"资料原文：“{h.content.strip()}”" for h in refs.values())
    return "。".join(lines) + "。\n" + quotes, list(refs), ""


def product_rule(question: str):
    """Route multi-clause questions before the generic single-property checks."""
    return next((rule for rule in (part_warranty, implicit_mouse, pairing, package_details) if rule.request(question)), None)


def rule_scope(question: str) -> tuple[str, str] | None:
    """Return the normalized request and its SKU, or an empty SKU for rules that resolve their own subject."""
    wrapped = re.fullmatch(r'能否确认(?:“([^”]+)”|"([^"]+)")\??', _normal(question))
    if wrapped:
        question = wrapped[1] or wrapped[2]
    question = re.sub(r"^(?:请问|想问一下)[,，]?", "", question.strip())
    q = _compact(question)
    codes = _codes(question)
    product = (len(set(codes)) == 1 and not _OTHER_INTENT.search(q)
               and ((_MODE.search(q) and _CONNECT.search(q)) or _MASS.search(q) or _QUIET.search(q)
                    or device_capabilities.request(q)))
    order = _ORDER.search(q) and _CLOCK.search(_DAY.sub("", q))
    if product_rule(question):
        return question, ""
    if product:
        return question, codes[0]
    if (order or booking_window.request(q) or delivery_fee.minimum_request(q) or order_schedule.request(q)
            or visit_request(q) or delivery_fee.request(q) or delivery_fee.basket_request(q)
            or meal_services.request(q) or device_capabilities.component_request(q)):
        return question, ""
    return None


def supplementary_kinds(question: str, code: str) -> tuple[str, ...]:
    """Policies can be filed as contact, product, FAQ or store information."""
    if (product_rule(question) or device_capabilities.component_request(question)
            or (code and device_capabilities.request(question))):
        return ("products", "faq", "introduction")
    if not code and (booking_window.request(question) or delivery_fee.minimum_request(question)
                     or delivery_fee.request(question) or delivery_fee.basket_request(question)
                     or meal_services.request(question) or order_schedule.request(question)):
        return ("hours", "faq", "products", "stores", "contact", "introduction")
    if not code and visit_request(question):
        return ("hours", "faq", "products")
    return ()


def related_clause(text: str, code: str, question: str = "", name: str = "") -> bool:
    if rule := product_rule(question):
        return rule.related(text, question, name) if rule is pairing else rule.related(text, question)
    if not code and booking_window.request(question):
        return booking_window.related(text, question)
    if device_capabilities.component_request(question):
        return device_capabilities.component_related(text, question)
    if code and device_capabilities.request(question):
        return device_capabilities.related(text, code, question)
    if not code and delivery_fee.minimum_request(question):
        return delivery_fee.minimum_related(text, _without_name(question, name))
    if not code and delivery_fee.basket_request(question):
        return delivery_fee.basket_related(text, question, name)
    if not code and delivery_fee.request(question):
        return delivery_fee.related(text)
    if not code and meal_services.request(question):
        return meal_services.related(text, question)
    if not code and order_schedule.request(question):
        return order_schedule.related(text, question)
    if not code and question and visit_request(question):
        return bool((_SEAT.search(question) and _SEAT.search(_compact(text))) or
                    (_VISIT.search(question) and _HOURS.search(_compact(text))))
    if code:
        return code in _codes(text) and any(
            cue.search(_compact(text)) and (not question or cue.search(_compact(question)))
            for cue in (_MODE, _MASS, _QUIET)
        )
    return bool(_ORDER.search(text) or (_SERVICE.search(text) and re.search(r"下单|订单|截止|延长|延迟|例外|除外", text)))


def scoped_reply(question: str, hits: list[EvidenceHit], merchant_id: str) -> Reply | None:
    """Return a quoted scoped fact or abstention before any model output."""
    request = rule_scope(question)
    if request is None:
        return None
    question, code = request
    if not merchant_id or any(hit.merchant_id != merchant_id for hit in hits):
        return _uncertain("请先限定同一家商家，再核对其资料中的适用条件。")
    names = {hit.merchant_name for hit in hits}
    if len(names) != 1:
        return _uncertain("本轮资料无法唯一确定所问商家。")
    name = names.pop()
    if rule := product_rule(question):
        return rule.reply(question, name, hits)
    if not code and booking_window.request(question):
        return booking_window.reply(question, name, hits)
    if device_capabilities.component_request(question):
        return device_capabilities.component_reply(question, name, hits)
    if code and device_capabilities.request(question):
        return device_capabilities.reply(question, code, name, hits)
    if not code and delivery_fee.minimum_request(question):
        return delivery_fee.minimum_reply(question, name, hits)
    if not code and delivery_fee.basket_request(question):
        return delivery_fee.basket_reply(question, name, hits)
    if not code and delivery_fee.request(question):
        return delivery_fee.reply(question, name, hits)
    if not code and meal_services.request(question):
        return meal_services.reply(question, name, hits)
    if not code and order_schedule.request(question):
        return order_schedule.reply(question, name, hits)
    if not code and visit_request(question):
        return _visit(question, name, hits)
    return _product_reply(question, code, name, hits) if code else _order(question, name, hits)

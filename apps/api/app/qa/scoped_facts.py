"""Extractive answers for two narrow cases where a valid citation can still mislead."""

from __future__ import annotations

import re
import unicodedata

from app.knowledge.limits import QA_MIN_CREDIBILITY, RETRIEVAL_SNIPPET_CHARS
from app.retrieval.evidence_builder import EvidenceHit

Reply = tuple[str, list[str], str]
_INSUFFICIENT = "insufficient_scoped_evidence"
_CONFLICT = "conflicting_scoped_evidence"
_CONDITIONAL = re.compile(
    r"假日|节日|周末|工作日|周[一二三四五六日天](?:至|到|[-~])|年|月|日期|期间|临时|仅限|除外|"
    r"可能|大约|预计|不确定|部分|特定|暂时|跨日|次日|凌晨|分店|门店|国内版|海外版|升级版|试用版"
)


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip()


def _compact(text: str) -> str:
    return "".join(_normal(text).split()).rstrip("。?！!")


def _without_name(text: str, name: str) -> str:
    text = re.sub(r"^(?:本店|这家店|这款)", "", _compact(text))
    if name and text.startswith(_compact(name)):
        text = text[len(_compact(name)):].lstrip("的:")
    return text


def _uncertain(explanation: str) -> Reply:
    return explanation, [], _INSUFFICIENT


def _reliable(hit: EvidenceHit) -> bool:
    # A clipped line can hide an exception. Do not recover details from the
    # unprompted evidence field or rely on a qualification in another section.
    text = hit.snippet or hit.content
    return bool(
        hit.item_id and hit.source_kind == "item" and hit.review_status == "confirmed"
        and hit.trust_status != "conflict" and not hit.conflict_group_id
        and hit.freshness_status == "fresh" and hit.credibility_score >= QA_MIN_CREDIBILITY
        and len(text) < RETRIEVAL_SNIPPET_CHARS and "?" not in _normal(text)
        and _compact(text) == _compact(hit.content)
    )


def _neutral_context(hit: EvidenceHit, topics: set[str], sku: str = "") -> bool:
    """A nested heading can silently restrict an otherwise complete sentence."""
    neutral = {"", "首页", "常见问题", "问答", "faq", "详情", "说明", _compact(hit.merchant_name)}
    allowed = topics | neutral
    if sku:
        allowed |= {sku + title for title in topics | {""}}
    for heading in (hit.section_title, hit.section_path):
        for part in re.split(r"[>›»→/|:]+", _normal(heading)):
            if "".join(part.split()) not in allowed:
                return False
    # Older items often use the literal value as their key. Only interpret
    # explicit scoped keys, never arbitrary text as a product/branch identity.
    key = _compact(hit.entity_key)
    if re.match(r"^(?:store|shop|branch|outlet|sku)[:_/-]", key):
        return bool(sku and key == "sku:" + sku)
    return True


def _quote(hit: EvidenceHit, scope: str) -> Reply:
    return f"资料原文：“{(hit.snippet or hit.content).strip()}”\n{scope}", [hit.item_id], ""


# Preserve token boundaries. K2, K20, K2-Pro and K2S identify different products.
_CODE = re.compile(r"(?<![a-z0-9_-])[a-z]+[-_]?\d+[a-z0-9]*(?:[-_][a-z0-9]+)*(?![a-z0-9_-])")
_MODE = re.compile(r"蓝牙|bluetooth|接收器")
_CONNECT = re.compile(r"连接|直连|支持|兼容|能用|能否用|可以用|可用|能使用|可以使用|有蓝牙")
_OTHER_INTENT = re.compile(r"怎么|如何|教程|步骤|驱动|故障|掉线|连不上|失灵|坏了|哪里买|多少钱")
_PRODUCT_TOPICS = {"产品", "产品及服务", "产品介绍", "产品详情", "产品参数", "商品", "商品详情", "规格",
                   "规格参数", "参数", "连接方式", "连接说明", "鼠标", "办公鼠标", "无线鼠标", "游戏鼠标"}
_MODIFIERS = re.compile(r"^的?(?P<type>(?:办公|无线|蓝牙|游戏){0,2}鼠标)?的?")
_QUALIFIER = re.compile(
    r"不|非|未|除|限|如果|假如|据|听|说|传|称|可能|猜|疑|或|版|请|问|示例|例如|仅|计划|预计|声称|"
    r"假设|否认|传言|测试|升级|旧款|新款|门店|分店|专属|海外|国内|国行|港行|样机|翻新|二手"
)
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


def _codes(text: str) -> list[str]:
    return [code for code in _CODE.findall(_normal(text))
            if not re.match(r"(?:usb|bluetooth|bt|wifi|windows|ios|android)\d", code)]


def _product(text: str, code: str, name: str) -> tuple[str, str, str] | None:
    body = _without_name(text, name)
    prefix, found, rest = body.partition(code)
    if not found or not re.fullmatch(r"[\u4e00-\u9fff]{0,10}", prefix):
        return None
    if _QUALIFIER.search(prefix):
        return None
    modifiers = _MODIFIERS.match(rest)
    return prefix, modifiers["type"] or "", rest[modifiers.end():]


def _connection(question: str, code: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("资料不足以确认该型号在所问条件下的连接方式。请核对完整型号、接收器规格和适用条件。")
    target = _product(question, code, name)
    if not target or _CONDITIONAL.search(_without_name(question, name)):
        return unknown
    prefix, requested_type, rest = target
    ask = _ASK_CONNECTION.fullmatch(rest)
    # Without Bluetooth *direct* pairing does not imply a particular radio protocol.
    alternate = re.fullmatch(r"(?:不使用|不用|无需)蓝牙直连也?(?:能否|可以|能|可)?(?:无线)?连接电脑吗?", rest)
    if not ask and not alternate:
        return unknown
    requested = ask["mode"] if ask else "接收器"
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
        clauses = [_CLAUSE.fullmatch(part) for part in re.split("[,;]", description)]
        if not all(clauses):
            return unknown
        for clause in clauses:
            mode = clause["mode"].replace("bluetooth", "蓝牙").replace("2.4ghz", "2.4g")
            is_receiver = "接收器" in mode
            if clause["verb"] in _NEGATIVE:
                negative.add(mode)
            else:
                positive.add(mode)
            if clause["verb"] in {"只支持", "仅支持"}:
                excluded.add(not is_receiver)
            if receiver != is_receiver:
                continue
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


def _number(word: str) -> int:
    if word.isdecimal():
        return int(word)
    digits = "零一二三四五六七八九"
    word = word.replace("〇", "零").replace("两", "二")
    if re.fullmatch(r"[一二三四五]?十[一二三四五六七八九]?", word):
        a, _, b = word.partition("十")
        return digits.index(a or "一") * 10 + digits.index(b or "零")
    if len(word) == 1:
        return digits.index(word)
    return -1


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


def rule_scope(question: str) -> tuple[str, str] | None:
    """Return the normalized request and its SKU, or an empty SKU for orders."""
    wrapped = re.fullmatch(r'能否确认(?:“([^”]+)”|"([^"]+)")\??', _normal(question))
    if wrapped:
        question = wrapped[1] or wrapped[2]
    question = re.sub(r"^(?:请问|想问一下)[,，]?", "", question.strip())
    q = _compact(question)
    codes = _codes(question)
    connect = (len(set(codes)) == 1 and _MODE.search(q) and _CONNECT.search(q)
               and not _OTHER_INTENT.search(q))
    order = _ORDER.search(q) and _CLOCK.search(_DAY.sub("", q))
    return (question, codes[0] if connect else "") if connect or order else None


def related_clause(text: str, code: str) -> bool:
    if code:
        return code in _codes(text) and bool(_MODE.search(_compact(text)))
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
    return _connection(question, code, name, hits) if code else _order(question, name, hits)

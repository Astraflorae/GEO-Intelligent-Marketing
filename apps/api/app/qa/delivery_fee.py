"""Check exact food delivery charges against one complete restaurant policy."""
from decimal import Decimal
import re

from app.qa.scope_support import (
    Reply, _CONFLICT, _compact, _neutral_context, _number, _quote, _reliable, _uncertain, _without_name,
)
from app.retrieval.evidence_builder import EvidenceHit

_FEE = r"(?:配送费|运费|外送费|送餐费)"
_CUE = re.compile(_FEE + r"|免配送|免费配送|包邮|免邮|配送附加|配送加收|配送收费")
_AMOUNT = r"(?:[1-9][0-9]{0,4}(?:\.[0-9]{1,2})?|0\.[0-9]{1,2}|[一二两三四五六七八九十]{1,3})元"
_BASE = r"(?P<channel>外送|外卖|配送)?餐费"
_SPLIT_DIGITS = re.compile(r"(?<=[\d.一二两三四五六七八九十])\s+(?=[\d.一二两三四五六七八九十])")
_FREE = rf"(?:免(?:收)?{_FEE}|免费配送)"
_ASK = re.compile(
    rf"的?{_BASE}(?:恰好|正好|刚好)?(?:为|是|等于)?(?P<amount>{_AMOUNT})(?:时)?[,]?"
    rf"(?:是否|能否|可以|会)?(?:{_FREE}|(?:还|仍)?(?:需要|需|要)?(?:另付|支付|收取|收|付|交){_FEE}|"
    rf"{_FEE}(?:是|为|要)?多少(?:钱)?)(?:吗|呢)?"
)
_POLICY = re.compile(
    rf"的?{_BASE}(?P<op>满|达到|超过)(?P<limit>{_AMOUNT})(?:就|即可|可|则)?{_FREE}"
    rf"(?:[,;](?P<other>未满|不足|不超过)(?P<second>{_AMOUNT})(?:则)?"
    rf"(?:另收|加收|需付|收取|收)(?P<fee>{_AMOUNT}){_FEE})?"
)
_CONTEXT = {"配送费", "配送说明", "配送政策", "外送说明", "外卖说明", "运费"}


def request(question: str) -> bool:
    q = _compact(question)
    return bool("餐费" in q and "元" in q and _CUE.search(q))


def related(text: str) -> bool:
    text = _compact(text)
    return bool(_CUE.search(text) or re.search(r"(?:外送|配送|外卖|送餐).*(?:另收|另计|除外|例外|加收|不适用|仅限|范围)", text))


def _money(token: str) -> Decimal | None:
    number = token[:-1]
    if number.isascii():
        value = Decimal(number)
    elif number.startswith(("一十", "两十")):
        return None
    elif "十" in number:
        tens, units = number.split("十", 1)
        if not re.fullmatch("[二三四五六七八九]?", tens) or not re.fullmatch("[一二三四五六七八九]?", units):
            return None
        value = Decimal(_number(tens or "一") * 10 + _number(units or "0"))
    else:
        value = Decimal(_number(number))
    return value if value > 0 else None


def _terms(text: str, channel: str | None):
    rule = _POLICY.fullmatch(text)
    if not rule or rule["channel"] != channel or (limit := _money(rule["limit"])) is None:
        return None
    strict = rule["op"] == "超过"
    fee = None
    if rule["other"]:
        if strict != (rule["other"] == "不超过") or limit != _money(rule["second"]):
            return None
        fee = _money(rule["fee"])
        if fee is None:
            return None
    return limit, strict, fee


def reply(question: str, name: str, hits: list[EvidenceHit]) -> Reply:
    unknown = _uncertain("无法核实这笔餐费对应的配送费，请核对计费金额、门槛及地区或活动限制。")
    ask = _ASK.fullmatch(_without_name(question, name))
    if not ask or _SPLIT_DIGITS.search(question) or (amount := _money(ask["amount"])) is None:
        return unknown
    policies = {}
    for hit in hits:
        if not related(hit.content):
            continue
        if (not _reliable(hit) or hit.kind not in {"products", "faq"} or not _neutral_context(hit, _CONTEXT)
                or " ".join(hit.content.split()) != " ".join((hit.evidence or "").split())):
            return unknown
        if _SPLIT_DIGITS.search(hit.content):
            return unknown
        terms = _terms(_without_name(hit.content, name), ask["channel"])
        if not terms:
            return unknown
        policies.setdefault(terms, hit)
    if not policies:
        return unknown
    if len({(limit, strict) for limit, strict, _ in policies}) > 1 or len(
            {fee for _, _, fee in policies if fee is not None}) > 1:
        return "同一商家的配送费规则不一致，请先核对适用范围与生效时间。", [], _CONFLICT
    # A one-sided promise cannot establish how much a smaller order costs.
    limit, strict, fee = max(policies, key=lambda key: key[2] is not None)
    free = amount > limit if strict else amount >= limit
    if not free and fee is None:
        return _uncertain("只查到免配送费条件，未查到这笔餐费适用的收费说明。")
    result = "免收配送费" if free else f"需另付配送费 {fee} 元"
    threshold = "超过" if strict else "满"
    return _quote(policies[(limit, strict, fee)],
                  f"按餐费{threshold} {limit} 元免配送费的规则，餐费 {amount} 元时{result}。")

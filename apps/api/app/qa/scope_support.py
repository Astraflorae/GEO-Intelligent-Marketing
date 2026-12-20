"""Shared normalization, source eligibility and product identity for precise quotations."""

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
_PRODUCT_TOPICS = {"产品", "产品及服务", "产品介绍", "产品详情", "产品参数", "商品", "商品详情", "规格",
                   "规格参数", "参数", "连接方式", "连接说明", "鼠标", "办公鼠标", "无线鼠标", "游戏鼠标"}
_MODIFIERS = re.compile(r"^的?(?P<type>(?:办公|无线|蓝牙|游戏){0,2}鼠标)?的?")
_QUALIFIER = re.compile(
    r"不|非|未|除|限|如果|假如|据|听|说|传|称|可能|猜|疑|或|版|请|问|示例|例如|仅|计划|预计|声称|"
    r"假设|否认|传言|测试|升级|旧款|新款|门店|分店|专属|海外|国内|国行|港行|样机|翻新|二手"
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

"""Conservative meal search. A vegetarian dish is a lead, not an ingredient guarantee."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.retrieval.evidence_builder import EvidenceHit, build
from app.retrieval.query_processor import ProcessedQuery, SearchTerm
from app.retrieval.ranker import Ranked
from app.retrieval.retriever import retrieve


_SCOPE = re.compile(r"动物(?:性|源性|来源)?(?:食材|配料|成分|原料|食品|制品)")
_AVOID = re.compile(r"不吃|不用|不食|不含|不加|不添加|无任何|无动物|不允许|不带|不掺|避免|排除|不碰|不能吃|忌口|不使用|没有|拒绝")
_FULL = re.compile(r"(?:不含|不使用|不添加|不用)任何动物(?:性|来源|源性)?(?:食材|配料|成分|原料)")
_TERMS = ("纯素", "全素", "素食", "素菜", "素面", "素餐", "动物性", "不含肉", "不用肉", "无肉", "植物基", "vegan")
_CODE = re.compile(r"[A-Za-z]+[-_]?\d{2,}[a-zA-Z0-9]*(?:[-_][A-Za-z0-9]+)*")
_MEALS = (r"面条|拌面|汤面|拉面|素面(?!向|包|膜)|米线|米粉|[啥种么碗的]面(?:[？?。，\s]|$)", r"饮料|饮品|奶茶|咖啡|茶饮", r"蛋糕|甜品|点心|甜点")
_FOOD = (r"素面(?!向|包|膜)|拌面|面条|汤面|拉面|面食|面汤|米线|米粉|面[，。为是用]", r"饮料|饮品|茶|咖啡", r"蛋糕|甜品|点心|甜点")


def strict_diet(question: str) -> bool:
    if re.search(r"护肤|化妆|护发|皮革|面膜|洗发|口红|素面朝天", question):
        return False
    return bool(re.search(r"纯素|全素|(?<![a-z])vegan(?![a-z])", question, re.I)
                or _SCOPE.search(question) and _AVOID.search(question))


def _in_scope(question: str, text: str) -> bool:
    codes = set(_CODE.findall(question.casefold()))
    if codes and not codes.intersection(_CODE.findall(text.casefold())):
        return False
    groups = [food for cue, food in zip(_MEALS, _FOOD, strict=True) if re.search(cue, question)]
    return not groups or any(re.search(group, text) for group in groups)


def keep_dishes(hits: list[EvidenceHit], question: str) -> list[EvidenceHit]:
    selected = [h for h in hits if _in_scope(question.replace(h.merchant_name, ""),
                                             h.content.replace(h.merchant_name, ""))]
    for i, hit in enumerate(selected, start=1):
        hit.rank = i
    return selected


def food_leads(db: Session, processed: ProcessedQuery, merchant_id: str, kind: str,
               confirmed: bool, limit: int) -> list[EvidenceHit]:
    """Use structured food records only and keep the original merchant and review filters."""
    if kind and kind not in {"products", "faq"}:
        return []
    partial = ProcessedQuery(processed.raw, processed.normalized, processed.merchant_hint,
                             terms=[SearchTerm(word, "token") for word in _TERMS])
    question = processed.raw.replace(processed.merchant_hint, "") if processed.merchant_hint else processed.raw
    ranked = []
    for row in retrieve(db, partial, merchant_id, kind=kind, confirmed_only=confirmed):
        item = row.item
        if (item.kind not in {"products", "faq"} or item.freshness_status == "stale"
                or item.trust_status == "conflict" or item.conflict_group_id):
            continue
        text = item.content.replace(row.merchant_name, "").casefold()
        if not _in_scope(question, text):
            continue
        matched = [word for word in _TERMS if word in text]
        if not matched:
            continue
        score = 0.4 * bool(_FULL.search(text)) + 0.3 * row.fuzzy + 0.3 * item.credibility_score / 100
        ranked.append(Ranked(row, round(score, 4), matched, item.credibility_score))
    ranked.sort(key=lambda row: (-row.score, row.candidate.item.id))
    return build(ranked, limit)


def _explicit(hit: EvidenceHit, question: str) -> bool:
    """Allow a short, unqualified ingredient statement, never an isolated substring."""
    if (hit.source_kind != "item" or hit.kind != "products" or hit.review_status != "confirmed"
            or hit.trust_status == "conflict" or hit.conflict_group_id or hit.freshness_status == "stale"):
        return False
    text = hit.content.strip().removesuffix("。")
    if hit.snippet and text not in hit.snippet:
        return False
    # Require a complete, single-product declaration. Restrict the prefix to a
    # name, excluding qualifications, quoted slogans and joined dishes.
    parts = _FULL.split(text)
    if len(parts) != 2 or parts[1] or not re.fullmatch(r"[\w \-]{1,48}", parts[0]):
        return False
    if re.search(r"不|未|无|否|非|免|却|仅|可能|保证|确认|承诺|声称|并|除外|和|及|或|与|无法", parts[0]):
        return False
    codes = set(_CODE.findall(question.casefold()))
    if codes and codes != set(_CODE.findall(text.casefold())):
        return False
    stripped = text.replace(hit.merchant_name, "")
    name = parts[0].replace(hit.merchant_name, "").strip()
    if not name or name.casefold() not in question.casefold():
        return False
    remainder = question.casefold().replace(name.casefold(), "")
    if re.search(r"换|加|额外|另|版本|套餐|选配|配菜|改成|搭配|例外|去掉|升级|大小份|做法|混合", remainder):
        return False
    return all(not re.search(cue, question) or re.search(food, stripped)
               for cue, food in zip(_MEALS, _FOOD, strict=True))


def flag_partial(hits: list[EvidenceHit], question: str) -> bool:
    """Keep evidence visible but prevent a model from completing an incomplete exclusion list."""
    for hit in hits:
        if not _explicit(hit, question):
            hit.match_method = "dietary_lead"
    return any(h.match_method == "dietary_lead" for h in hits)

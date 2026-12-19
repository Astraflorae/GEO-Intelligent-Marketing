"""Adaptive retrieval over the existing hybrid pipeline. No graph database."""

from __future__ import annotations

import re

from app.knowledge import warranty
from app.knowledge.limits import BASELINE_TOP_K, QA_LLM_HIT_CAP
from app.retrieval.evidence_builder import EvidenceHit

COUNT_CUE = re.compile(r"列出|列举|哪[些几]|都卖|畅销|热销|爆款|卖什么|商品|产品|饮品")
COUNT_N = re.compile(r"(?:前|列出|列举)?\s*(\d{1,2})\s*(?:个(?!\s*(?:月|工作日|小时|星期|礼拜|自然日))|款|种|条|项)")
PROCESS_CUE = re.compile(r"流程|步骤|如何加盟|怎样加盟|怎么加盟|申请加盟|加盟申请")
SUMMARY_CUE = re.compile(r"介绍一下|总结|概述|综合|定位|品牌介绍")
PROCESS_ORDER = ("申请", "面试", "资质", "选址", "签约", "合同", "培训", "装修", "开业")


def classify_intent(question: str) -> tuple[str, int | None]:
    text = question.strip()
    if warranty.TERM.search(text) and len(warranty.models(text)) == 1:
        return "fact", None
    numbered = COUNT_N.search(text)
    requested = int(numbered.group(1)) if numbered else None
    if 0 < (requested or 0) <= 40 and requested is not None:
        requested = max(1, min(requested, 30))
    else:
        requested = None
    if PROCESS_CUE.search(text):
        return "process", requested
    if SUMMARY_CUE.search(text) and not COUNT_CUE.search(text):
        return "summary", requested
    if COUNT_CUE.search(text) or requested:
        return "count_list", requested or 8
    return "fact", None


def fetch_limit(intent: str, requested: int | None, baseline: bool = False) -> int:
    if baseline:
        return BASELINE_TOP_K
    if intent == "count_list":
        need = requested or 8
        return min(40, max(need * 3, 16))
    if intent == "process":
        return 16
    if intent == "summary":
        return 12
    return BASELINE_TOP_K


def context_cap(intent: str) -> int:
    if intent == "summary":
        return 8
    if intent == "count_list":
        return 12
    if intent == "process":
        return 8
    return BASELINE_TOP_K


def llm_hits(hits: list[EvidenceHit], intent: str, requested: int | None = None) -> list[EvidenceHit]:
    """Fewer, denser blocks for the model. Retrieval sources may still be wider."""
    cap = QA_LLM_HIT_CAP
    if intent == "count_list":
        need = min(requested or 8, cap)
        return _count_list(hits, need)[:cap]
    if intent == "process":
        return _process(hits)[: min(cap, context_cap("process"))]
    if intent == "summary":
        return _summary(hits)[: min(cap, context_cap("summary"))]
    return hits[: min(BASELINE_TOP_K, cap)]


def shape_hits(hits: list[EvidenceHit], intent: str, requested: int | None, baseline: bool = False) -> list[EvidenceHit]:
    if baseline:
        return hits[:BASELINE_TOP_K]
    if intent == "count_list":
        return _count_list(hits, requested or 8)
    if intent == "process":
        return _process(hits)[: context_cap(intent)]
    if intent == "summary":
        return _summary(hits)[: context_cap(intent)]
    return hits[:BASELINE_TOP_K]


def _key(hit: EvidenceHit) -> str:
    return (hit.entity_key or " ".join((hit.content or "").split()).casefold())[:80]


def _count_list(hits: list[EvidenceHit], need: int) -> list[EvidenceHit]:
    products: list[EvidenceHit] = []
    seen: set[str] = set()
    for hit in hits:
        if hit.kind != "products" and hit.source_kind != "item":
            continue
        if hit.kind != "products":
            continue
        key = _key(hit)
        if not key or key in seen:
            continue
        seen.add(key)
        products.append(hit)
        if len(products) >= need:
            break
    rest: list[EvidenceHit] = []
    for hit in hits:
        key = _key(hit)
        if key in seen:
            continue
        seen.add(key)
        rest.append(hit)
        if len(products) + len(rest) >= max(need, context_cap("count_list")):
            break
    ordered = products + rest
    for index, hit in enumerate(ordered, start=1):
        hit.rank = index
    return ordered


def _process(hits: list[EvidenceHit]) -> list[EvidenceHit]:
    def rank_of(hit: EvidenceHit) -> tuple[int, int]:
        blob = f"{hit.section_title} {hit.content} {hit.evidence}"
        for index, word in enumerate(PROCESS_ORDER):
            if word in blob:
                return (index, hit.rank)
        return (len(PROCESS_ORDER), hit.rank)

    ordered = sorted(hits, key=rank_of)
    for index, hit in enumerate(ordered, start=1):
        hit.rank = index
    return ordered


def _summary(hits: list[EvidenceHit]) -> list[EvidenceHit]:
    seen_kind: dict[str, int] = {}
    kept: list[EvidenceHit] = []
    for hit in hits:
        count = seen_kind.get(hit.kind, 0)
        if count >= 3:
            continue
        seen_kind[hit.kind] = count + 1
        kept.append(hit)
    for index, hit in enumerate(kept, start=1):
        hit.rank = index
    return kept

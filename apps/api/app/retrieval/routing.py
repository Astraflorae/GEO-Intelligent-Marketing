"""Deterministic query routing and merchant → attribute → evidence lookup."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, undefer

from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
from app.retrieval.evidence_builder import EvidenceHit, build
from app.retrieval.query_processor import ProcessedQuery, SearchTerm
from app.retrieval.ranker import Ranked
from app.retrieval.retriever import Candidate, retrieve
from app.retrieval.service import RetrievalOutcome


@dataclass(frozen=True)
class Route:
    channel: str
    reason: str
    relations: tuple[str, ...] = ()
    conflicts_only: bool = False


_FACTS = {
    "hours": r"营业时间|营业到|几点(开|关|打烊|营业)|开门时间|打烊|开到几点|营业吗|几点闭店|何时开门",
    "address": r"地址|位置在哪|怎么走|店在哪|具体位置",
    "contact": r"电话|联系(方式|号码)|怎么联系|热线|邮箱|联系谁",
    "history": r"何时创|成立于|什么时候成立|哪年(创|成立)|什么时候创",
}


def choose_route(question: str, kind: str, confirmed: bool, scoped: bool) -> Route:
    relations = tuple(k for k, cue in _FACTS.items() if re.search(cue, question))
    if re.search(r"冲突|矛盾|说法不同|不一致", question):
        return Route("graph", "沿冲突关系核查来源，保留互相矛盾的证据。", (kind,) if kind else relations, True)
    complex_query = re.search(r"对比|区别|哪家|推荐|比较|适合|性价比|口碑|优缺点|分别|能否|需要|是否提供", question)
    if scoped and relations and not complex_query and (not kind or kind in relations):
        return Route("graph", "问题指向具体商家属性，优先查找可追溯的结构化事实。", (kind,) if kind else relations)
    if scoped and relations and complex_query and not kind:
        return Route("combined", "问题涉及多项需求，分别查询商家属性和补充条件，再合并证据。", relations)
    if confirmed or kind:
        return Route("keyword", "指定审核状态或知识类型，只检索满足条件的知识条目。")
    if not complex_query and re.search(r"[A-Za-z]+[-_]?[0-9]{2,}|[「“《][^」”》]+[」”》]", question):
        return Route("keyword", "识别到产品型号或明确名称，优先匹配原词。")
    if not relations and re.search(r"氛围|感觉|风格|类似|适合|体验", question) and not re.search(r"比较|对比|哪家", question):
        return Route("vector", "问题描述使用场景或感受，优先查找语义相近的正文。")
    return Route("hybrid", "问题需要综合多条线索，合并结构化知识、关键词与可用的向量证据。")


def phrase_evidence(db: Session, processed: ProcessedQuery, merchant_id: str,
                    confirmed_only: bool, limit: int, exclude: tuple[str, ...] = ()) -> list[EvidenceHit]:
    """Recover short anchors from long unsegmented Chinese clauses after an empty lookup."""
    text = processed.normalized
    if processed.merchant_hint:
        text = text.replace(processed.merchant_hint, " ")
    for cue in _FACTS.values():
        text = re.sub(cue, " ", text)
    text = re.sub(r"请问|有没有|能不能|我想|想要|适合|是否|有无|怎么|可以|需要|哪家|如何|什么|周[一二三四五六日末]|几点|工作日", " ", text)
    tokens = dict.fromkeys(gram for phrase in re.findall(r"[\u4e00-\u9fff]{2,}", text)
                           for gram in re.findall(r"(?=([\u4e00-\u9fff]{2}))", phrase)
                           if not re.search(r"[的了和吗有与在能给为]", gram))
    if not tokens:
        return []
    partial = ProcessedQuery(processed.raw, processed.normalized, processed.merchant_hint,
                             terms=[SearchTerm(word, "token") for word in list(tokens)[:12]])
    candidates = retrieve(db, partial, merchant_id, confirmed_only=confirmed_only)
    candidates = [row for row in candidates if row.item.kind not in exclude
                  and row.item.freshness_status != "stale" and row.item.trust_status != "conflict"
                  and not row.item.conflict_group_id]
    ranked = []
    for candidate in candidates:
        fact = candidate.item
        matched = [word for word in partial.content_terms if word in fact.content]
        if not matched:
            continue
        # A weak, literal match is a lead for review, not proof that all needs are met.
        coverage = len(matched) / len(partial.content_terms)
        score = 0.65 * coverage + 0.2 * candidate.fuzzy + 0.15 * fact.credibility_score / 100
        ranked.append(Ranked(candidate, round(score, 4), matched, fact.credibility_score))
    ranked.sort(key=lambda row: (-row.score, row.candidate.item.id))
    return build(ranked, limit)


def graph_lookup(db: Session, processed: ProcessedQuery, merchant_id: str, route: Route,
                 confirmed: bool, limit: int) -> RetrievalOutcome:
    item = KnowledgeItem
    query = (
        select(item, Merchant.id, Merchant.name, Merchant.site)
        .join(KnowledgeLibrary, item.library_id == KnowledgeLibrary.id)
        .join(Merchant, KnowledgeLibrary.merchant_id == Merchant.id)
        .options(undefer(item.entity_key), undefer(item.section_title), undefer(item.section_path))
        .where(item.review_status != "rejected")
    )
    if merchant_id:
        query = query.where(Merchant.id == merchant_id)
    elif processed.merchant_hint:
        query = query.where(Merchant.name == processed.merchant_hint)
    if route.relations:
        query = query.where(item.kind.in_(route.relations))
    if confirmed:
        query = query.where(item.review_status == "confirmed")
    in_conflict = or_(item.conflict_group_id.is_not(None), item.trust_status == "conflict")
    if route.conflicts_only:
        query = query.where(in_conflict)
    else:
        query = query.where(~in_conflict, item.freshness_status != "stale")

    # A weekend question must not silently use an explicitly weekday-only fact.
    weekend = r"周末|周六|周日|星期六|星期日|星期天|周天|双休日"
    weekdays = r"工作日|周一至周五|周一到周五|星期一至星期五"
    when = re.search(weekend, processed.raw)
    requested, other = (weekend, weekdays) if when else (weekdays, weekend)
    if "hours" in route.relations and re.search(requested, processed.raw) and not re.search(other, processed.raw):
        query = query.where(or_(item.kind != "hours", ~item.content.regexp_match(other),
                                item.content.regexp_match(requested + "|每天|每日")))

    rows = db.execute(query.order_by((item.review_status == "confirmed").desc(),
                                     item.credibility_score.desc(), item.updated_at.desc(), item.id).limit(250))
    ranked = []
    for fact, mid, name, site in rows:
        blob = f"{fact.content} {fact.entity_key} {fact.section_title}".casefold()
        matches = [term for term in processed.content_terms if term.casefold() in blob]
        score = (0.4 + 0.2 * (fact.review_status == "confirmed") + 0.15 * fact.credibility_score / 100
                 + 0.1 * min(1, len(matches) / max(1, len(processed.content_terms)))
                 + 0.15 * bool(re.search(requested, processed.raw) and re.search(requested, blob)))
        ranked.append(Ranked(Candidate(fact, mid, name, 0, site), round(score, 4), matches, fact.credibility_score))
    ranked.sort(key=lambda row: -row.score)
    hits = build(ranked, limit)
    for hit in hits:
        hit.match_method = "graph"
    diagnostics = {"structured_candidates": len(ranked), "structured_after_filter": len(hits),
                   "relations": list(route.relations), "conflicts_only": route.conflicts_only,
                   "embed_status": "not_requested"}
    if route.conflicts_only:
        message = "以下证据存在冲突，需要人工核对。" if hits else "当前范围内未发现已标记的冲突。"
    else:
        message = "按商家与知识类型找到以下来源，待审核内容请核实后使用。" if hits else "没有符合条件的有效属性证据。"
    return RetrievalOutcome(processed, hits, message, diagnostics)

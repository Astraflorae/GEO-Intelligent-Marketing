"""Deterministic query routing and merchant → attribute → evidence lookup."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, undefer

from app.knowledge import warranty
from app.knowledge.conflicts import _DAY, _days, _normal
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
    audit = bool(re.search(r"冲突|矛盾|说法不同|不一致", question))
    if (scoped and warranty.TERM.search(question) and len(warranty.models(question)) == 1
            and (not kind or kind in warranty.KINDS)):
        return Route("graph", "核对同一型号和适用条件的保修说明，保留争议来源。",
                     (kind,) if kind else warranty.KINDS, audit)
    if audit:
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


_CHILD_SEAT = re.compile(r"(?:儿童|宝宝|婴儿|幼儿|小孩|孩子).{0,10}?(?:座椅|餐椅|高脚椅|椅子|椅)|高脚椅")
_EXCEPT = re.compile(rf"(?:(?:除|除了)(?:{_DAY.pattern})以?外|(?:{_DAY.pattern})除外)")


def _scope_days(text: str) -> set:
    normalized = re.sub(r"(?<=[明今昨后前])天天(?=气)", "日天气", _normal(text).replace(" ", ""))
    normalized = re.sub(r"(周|星期|礼拜)六[、和及](日|天)", r"\1六、\1\2", normalized)
    excluded = set()
    for match in _EXCEPT.finditer(normalized):
        excluded.update(_days(match[0]))
    declared = _days(_EXCEPT.sub("", normalized))
    if not excluded:
        return declared
    # Distinguish an explicitly excluded day from an unspecified schedule.
    return ((declared or set(range(7))) - excluded) or {"no_regular_day"}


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
    seat = bool(exclude and _CHILD_SEAT.search(processed.raw))
    if seat:
        tokens = dict.fromkeys(("餐椅", "座椅", "高脚椅", "椅子", "儿童椅", "宝宝椅", "婴儿椅", *tokens))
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
        if seat and not _CHILD_SEAT.search(fact.content):
            continue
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
    policy_lookup = (warranty.TERM.search(processed.raw) and len(warranty.models(processed.raw)) == 1
                     and route.relations and set(route.relations) <= set(warranty.KINDS))
    if policy_lookup:
        # Apply the SKU and conditions before the ordinary top-k. Do not let
        # unrelated high-scoring products obscure the other side of a dispute.
        query = query.where(or_(item.content.contains("保修"), item.content.contains("质保")))
    if route.conflicts_only:
        query = query.where(in_conflict)
    elif policy_lookup:
        query = query.where(or_(in_conflict, item.freshness_status != "stale"))
    else:
        query = query.where(~in_conflict, item.freshness_status != "stale")

    query = query.order_by((item.review_status == "confirmed").desc(),
                           item.credibility_score.desc(), item.updated_at.desc(), item.id)
    rows = db.execute(query.execution_options(yield_per=128) if policy_lookup else query.limit(250))
    ranked = []
    for fact, mid, name, site in rows:
        if policy_lookup and not warranty.eligible(fact.content, processed.raw, merchant=name if merchant_id else ""):
            continue
        blob = f"{fact.content} {fact.entity_key} {fact.section_title}".casefold()
        # Use the same weekday/range interpretation as conflict detection. A store
        # name containing 天天 must not turn a Sunday-only fact into daily hours.
        day_score = 0
        if fact.kind == "hours":
            requested = _scope_days(processed.raw.replace(name, " "))
            available = _scope_days(fact.content.replace(name, " ")) or _scope_days((fact.section_title or "").replace(name, " "))
            if requested and available:
                if requested.isdisjoint(available):
                    continue
                day_score = len(requested & available) / len(requested)
        matches = [term for term in processed.content_terms if term.casefold() in blob]
        score = (0.4 + 0.2 * (fact.review_status == "confirmed") + 0.15 * fact.credibility_score / 100
                 + 0.1 * min(1, len(matches) / max(1, len(processed.content_terms)))
                 + 0.15 * day_score)
        ranked.append(Ranked(Candidate(fact, mid, name, 0, site), round(score, 4), matches, fact.credibility_score))
    ranked.sort(key=lambda row: -row.score)
    if policy_lookup:
        ranked.sort(key=lambda row: not (row.candidate.item.conflict_group_id
                                         or row.candidate.item.trust_status == "conflict"))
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
    if policy_lookup and any(h.conflict_group_id or h.trust_status == "conflict" for h in hits):
        message = "保修期资料存在冲突，请核对型号、购买条件和起算日。"
    return RetrievalOutcome(processed, hits, message, diagnostics)

"""关键词基线、网页正文和向量结果的融合检索。基线函数保持原样。"""

from __future__ import annotations

import math
import time
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.knowledge import warranty
from app.knowledge.credibility import make_snippet, score_passage
from app.knowledge.domains import hostname, registrable_domain
from app.knowledge.limits import RETRIEVAL_SNIPPET_CHARS
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage, RetrievalQuery
from app.retrieval.diagnostics import ChannelStats
from app.retrieval.device_scope import device_match, device_request
from app.retrieval.dietary import flag_partial, food_leads, keep_dishes, strict_diet
from app.retrieval.dining_scope import SERVICE_TERMS, dining_match, service_request
from app.retrieval.embedder import embed_query, embedding_status
from app.retrieval.evidence_builder import EvidenceHit, build
from app.retrieval.query_processor import SearchTerm, merchant_mentions, process_query
from app.retrieval.ranker import rank
from app.retrieval.retriever import retrieve
from app.retrieval.adapt import classify_intent, fetch_limit, shape_hits
from app.retrieval.routing import Route, choose_route, graph_lookup, phrase_evidence
from app.retrieval.service import RetrievalOutcome, search

VECTOR_FLOOR = 0.60
INTENT_TOKENS = {"畅销商品", "热销商品", "爆款商品", "都卖"}


def _empty_message(has_corpus: bool) -> str:
    if not has_corpus:
        return "当前知识库还没有收录可用知识。"
    return "没有与这个问题匹配的知识。"


def _corpus_present(db: Session, merchants: list[str] | None) -> bool:
    item_q = select(KnowledgeItem.id).join(KnowledgeLibrary, KnowledgeItem.library_id == KnowledgeLibrary.id).limit(1)
    passage_q = select(PagePassage.id).limit(1)
    if merchants is not None:
        if not merchants:
            return False
        item_q = item_q.where(KnowledgeLibrary.merchant_id.in_(merchants))
        passage_q = passage_q.where(PagePassage.merchant_id.in_(merchants))
    return db.scalar(item_q) is not None or db.scalar(passage_q) is not None


def search_for_answer(
    db: Session,
    question: str,
    merchant_id: str,
    kind: str,
    confirmed_only: bool,
    limit: int | None = None,
    baseline: bool = False,
) -> RetrievalOutcome:
    started = time.perf_counter()
    intent, requested = classify_intent(question)
    fetch = fetch_limit(intent, requested, baseline=baseline) if limit is None else limit
    retrieve_method = retrieve_hybrid if baseline else retrieve_adaptive
    outcome = retrieve_method(db, question, merchant_id, kind, confirmed_only, fetch)
    hits = _focus_hits(outcome.hits, outcome.processed)
    shaped_at = time.perf_counter()
    hits = shape_hits(hits, intent, requested, baseline=baseline)
    message = outcome.message if hits else _empty_message(_corpus_present(db, _merchant_ids(db, merchant_id, outcome.processed.merchant_hint)))
    diagnostics = dict(outcome.diagnostics or {})
    stages = dict(diagnostics.get("stages") or {})
    stages["intent_ms"] = stages.get("intent_ms") or 0
    stages["adaptive_ms"] = int((time.perf_counter() - shaped_at) * 1000)
    stages["search_ms"] = int((time.perf_counter() - started) * 1000)
    diagnostics["stages"] = stages
    diagnostics["intent"] = intent
    diagnostics["baseline"] = baseline
    outcome = RetrievalOutcome(outcome.processed, hits, message, diagnostics)
    db.add(
        RetrievalQuery(
            question=question.strip()[:500],
            merchant_id=merchant_id or None,
            kind=kind,
            confirmed_only=confirmed_only,
            result_count=len(outcome.hits),
            mode="qa",
            channel_stats=outcome.diagnostics or {},
        )
    )
    db.commit()
    return outcome


def retrieve_adaptive(
    db: Session, question: str, merchant_id: str = "", kind: str = "",
    confirmed_only: bool = False, limit: int = 8, *, use_graph: bool = True,
) -> RetrievalOutcome:
    started = time.perf_counter()
    names = [] if merchant_id else list(db.scalars(select(Merchant.name)).all())
    if not merchant_id:
        mentions = merchant_mentions(question.casefold(), names)
        if len(mentions) > 1:
            if len(mentions) > 6:
                return RetrievalOutcome(process_query(question, names), [], "一次最多比较六家商家，请缩小范围。")
            pairs = db.execute(select(Merchant.id, Merchant.name).where(Merchant.name.in_(mentions))).all()
            if len(pairs) != len(mentions):
                return RetrievalOutcome(process_query(question, names), [], "商家名称存在歧义，请先指定一家商家。")
            by_name = {name: mid for mid, name in pairs}
            scoped_question = question
            for label in sorted(mentions, key=len, reverse=True):
                scoped_question = scoped_question.replace(label, " ")
            outcomes = [
                retrieve_adaptive(db, scoped_question.strip() or question, by_name[name], kind, confirmed_only,
                                  limit, use_graph=use_graph) for name in mentions
            ]
            hits = [o.hits[i] for i in range(limit) for o in outcomes if i < len(o.hits)][:limit]
            for index, hit in enumerate(hits, 1):
                hit.rank = index
            missing = [name for name in mentions if not any(h.merchant_id == by_name[name] for h in hits)]
            message = "已按商家分别检索。" + ("未展示证据的商家有 " + "、".join(missing) if missing else "")
            if any(h.match_method == "dietary_lead" for h in hits):
                message += " 部分商家仅有配料线索，尚不能确认是否排除了所有动物性成分。"
            paths = [o.diagnostics["route"] for o in outcomes]
            return RetrievalOutcome(process_query(question, []), hits, message, {
                "route": {"channel": "comparison", "reason": "逐家限定证据范围，同一排名的结果交替显示。",
                          "attempts": list(dict.fromkeys(p["channel"] for p in paths)),
                          "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)},
                "merchants": dict(zip(mentions, paths, strict=True)),
            })
    processed = process_query(question, names)
    route = choose_route(question, kind, confirmed_only, bool(merchant_id or processed.merchant_hint))
    channel = route.channel
    reason = route.reason
    if not use_graph and channel in {"graph", "combined"}:
        channel = "keyword" if confirmed_only or kind else "hybrid"
        reason = "已关闭图谱查询，使用基础检索。"
    attempts = ["graph", "keyword"] if channel == "combined" else [channel]
    if channel in {"graph", "combined"}:
        result = graph_lookup(db, processed, merchant_id, route, confirmed_only, limit)
        if not result.hits and not route.conflicts_only:
            # A missing safe fact and conflicting sources are different outcomes.
            # Consult the same merchant and relation, never unrelated web text.
            conflict_route = Route("graph", "仅有冲突证据，需核对来源。", route.relations, True)
            conflict = graph_lookup(db, processed, merchant_id, conflict_route, confirmed_only, limit)
            if conflict.hits:
                result = conflict
                reason = conflict_route.reason
        if channel == "combined":
            extra = phrase_evidence(db, processed, merchant_id, confirmed_only, limit, route.relations)
            facts = result.hits
            result.hits = (facts[:1] + extra[:1] + facts[1:] + extra[1:])[:limit]
            for index, hit in enumerate(result.hits, 1):
                hit.rank = index
            result.diagnostics["structured_after_filter"] = len(result.hits)
            if not facts or not extra:
                result.message = "仅查到部分条件的证据，请核实其余要求。" if result.hits else "尚未找到符合这些条件的证据。"
    elif channel == "keyword":
        result = search(db, question, merchant_id, kind, confirmed_only, limit, record=False)
    elif channel == "vector":
        result = retrieve_vectors(db, question, merchant_id, limit)
    else:
        result = retrieve_hybrid(db, question, merchant_id, kind, confirmed_only, limit)
    if not result.hits and channel in {"keyword", "vector"} and not (kind or confirmed_only or route.conflicts_only):
        channel = "hybrid"
        attempts.append(channel)
        reason += " 首选通道未命中，已尝试混合检索。"
        result = retrieve_hybrid(db, question, merchant_id, kind, confirmed_only, limit)
    if not result.hits and channel == "hybrid" and not kind and not route.conflicts_only:
        partial = phrase_evidence(db, processed, merchant_id, confirmed_only, limit)
        if partial:
            result.hits = partial
            result.message = "以下条目只匹配部分词组，请核对是否满足全部条件。"
            result.diagnostics["structured_after_filter"] = len(partial)
            attempts.append("keyword")
            channel = "keyword"
            reason += " 已按短词组补充查找。"
    if merchant_id and not route.conflicts_only and not strict_diet(question):
        channel, reason = _check_scope(db, result, question, merchant_id, kind, confirmed_only,
                                       limit, attempts, channel, reason)
    if (not route.conflicts_only and not warranty.TERM.search(question)
            and warranty.models(question)):
        # A shared SKU alone does not make a warranty clause evidence for
        # connectivity, weight or other product features.
        scoped_hits = [h for h in result.hits if not (
            h.kind in warranty.KINDS and warranty.parse_policy(h.content))]
        if len(scoped_hits) != len(result.hits):
            result.hits = scoped_hits
            for index, hit in enumerate(scoped_hits, 1):
                hit.rank = index
            result.diagnostics = {**(result.diagnostics or {}), "structured_after_filter":
                                  sum(h.source_kind == "item" for h in scoped_hits)}
            reason += " 已排除仅说明保修期的资料。"
            if not scoped_hits:
                result.message = "只找到保修资料，缺少所问属性的证据。"
    if strict_diet(question) and not route.conflicts_only:
        if not route.relations:
            scoped = keep_dishes(result.hits, question)
            if len(scoped) < len(result.hits):
                result.hits = scoped
                result.diagnostics = {**(result.diagnostics or {}), "structured_after_filter":
                                      sum(h.source_kind == "item" for h in scoped)}
                reason += " 已排除不符的餐品类别或编号。"
                if not scoped:
                    result.message = "未找到匹配餐品类别或编号的配料资料。"
        if not result.hits and channel in {"keyword", "hybrid", "vector"} and not route.relations:
            result.hits = food_leads(db, processed, merchant_id, kind, confirmed_only, limit)
            if result.hits:
                if attempts[-1] != "keyword":
                    attempts.append("keyword")
                channel = "keyword"
                result.diagnostics = {**(result.diagnostics or {}), "structured_after_filter": len(result.hits)}
                reason += " 原查询未命中，按饮食相关词查找同一范围内的餐品资料。"
                result.message = "请核对餐品名称、适用门店与配料说明。"
        if flag_partial(result.hits, question):
            result.message = "以下资料可供核对，尚不能确认餐品排除了全部动物性成分。"
            reason += " 部分资料未明确覆盖全部成分，仅保留为线索。"
    result.diagnostics = {
        **(result.diagnostics or {}),
        "route": {"channel": channel, "reason": reason, "attempts": attempts,
                  "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)},
    }
    return result


def _check_scope(db, result, question, merchant_id, kind, confirmed_only, limit, attempts, channel, reason):
    """Check explicit conditions before treating a nonempty retrieval as a hit.

    Only add unreviewed passages for the selected merchant, never infer an
    approved fact or replace a conflict with a more convenient source.
    """
    initial = result.hits
    if any(h.conflict_group_id or h.trust_status == "conflict" for h in initial):
        return channel, reason
    device = device_request(question)
    if device:
        def match(hit):
            return device_match(question, hit.content)
        scope = "型号和所问属性"
    else:
        service = service_request(question)
        if not service and "店" not in question and "套餐" not in question and "人" not in question:
            return channel, reason
        merchant = initial[0].merchant_name if initial else (
            db.scalar(select(Merchant.name).where(Merchant.id == merchant_id)) or "")
        if dining_match(question, "", merchant) is None:
            return channel, reason
        def match(hit):
            return dining_match(question, hit.content, merchant)
        scope = service or "门店或套餐条件"
    ranked = [(match(h), h) for h in initial]
    exact = [h for grade, h in ranked if grade == 1]
    leads = [h for grade, h in ranked if grade in (None, 0)]
    excluded = len(initial) - len(exact) - len(leads)
    retry = not (exact or confirmed_only or kind or "hybrid" in attempts)
    extra = []
    stats = dict(result.diagnostics or {})
    if retry:
        attempts.append("hybrid")
        # Use a named entity and its requested condition in place of the broad
        # literal-token filter. "四人套餐一共多少钱" need not occur verbatim.
        lookup = result.processed
        if scope in SERVICE_TERMS:
            synonyms = [SearchTerm(t, "synonym") for t in SERVICE_TERMS[scope]]
            lookup = replace(lookup, terms=synonyms + [t for t in lookup.terms if t.text not in SERVICE_TERMS[scope]])
        words = _keyword_passages(db, lookup, [merchant_id], limit)
        vectors = _vector_passages(db, question, [merchant_id], limit)
        stats.update(keyword_passages=len(words), vector_passages=len(vectors), embed_status=embedding_status())
        for hit in _fuse([words, vectors], result.processed, limit):
            if (hit.source_kind != "passage" or hit.merchant_id != merchant_id
                    or hit.freshness_status == "stale" or match(hit) != 1):
                continue
            if warranty.TERM.search(question) and not warranty.eligible(hit.content, question, merchant=hit.merchant_name):
                continue
            extra.append(hit)
        if extra:
            channel = "hybrid"
    result.hits = (exact + extra + leads)[:limit]
    for index, hit in enumerate(result.hits, 1):
        hit.rank = index
    stats["scope_check"] = {"constraint": scope, "excluded": excluded, "matched": len(exact),
                            "leads": len(leads), "retried": retry, "added_passages": len(extra)}
    stats["structured_after_filter"] = sum(h.source_kind == "item" for h in result.hits)
    result.diagnostics = stats
    reason += f" 已核对{scope}，排除 {excluded} 条不符资料。"
    if retry:
        reason += f" 同商家补检找到 {len(extra)} 条符合条件的网页线索。"
    if extra:
        result.message = "补检返回未经审核的网页正文，请核对适用条件与原始来源。"
    elif not exact:
        result.message = (f"仅有部分线索，尚不能确认{scope}。" if leads
                          else f"当前范围内未找到符合{scope}的证据。")
    return channel, reason


def retrieve_hybrid(
    db: Session,
    question: str,
    merchant_id: str = "",
    kind: str = "",
    confirmed_only: bool = False,
    limit: int = 8,
) -> RetrievalOutcome:
    clock = time.perf_counter()
    names = list(db.scalars(select(Merchant.name)).all())
    processed = process_query(question, names)
    intent_ms = int((time.perf_counter() - clock) * 1000)
    merchants = _merchant_ids(db, merchant_id, processed.merchant_hint)
    has_corpus = _corpus_present(db, merchants)
    db_at = time.perf_counter()
    candidates = retrieve(db, processed, "", kind, confirmed_only, merchants)
    structured_all = build(rank(processed, candidates, scoped=bool(merchants)), limit)
    db_ms = int((time.perf_counter() - db_at) * 1000)
    stats = ChannelStats(structured_candidates=len(candidates), embed_status=embedding_status(), stages={"intent_ms": intent_ms, "db_ms": db_ms})
    if confirmed_only or kind:
        stats.structured_after_filter = len(structured_all)
        message = _empty_message(has_corpus) if not structured_all else "这些结果来自知识库中的已有条目，不是生成的回答。"
        return RetrievalOutcome(processed, structured_all, message, stats.as_dict())
    specific = _specific_tokens(processed)
    structured = structured_all
    stats.structured_after_filter = len(structured)
    keyword_at = time.perf_counter()
    keyword_hits = [hit for hit in _keyword_passages(db, processed, merchants, limit) if _contains_specific(hit.content, specific)]
    stats.keyword_passages = len(keyword_hits)
    stats.stages["keyword_ms"] = int((time.perf_counter() - keyword_at) * 1000)
    vector_hits, bge_ms, scan_ms = _vector_passages(db, question, merchants, limit, timed=True)
    stats.stages["bge_ms"] = bge_ms
    stats.stages["vector_scan_ms"] = scan_ms
    stats.embed_status = embedding_status()
    stats.vector_passages = len(vector_hits)
    if specific and not any(_contains_specific(hit.content, specific) for hit in [*structured, *keyword_hits, *vector_hits]):
        vector_hits = [hit for hit in vector_hits if hit.score >= VECTOR_FLOOR]
    fuse_at = time.perf_counter()
    fused = _fuse([structured, keyword_hits, vector_hits], processed, limit)
    stats.stages["hybrid_ms"] = int((time.perf_counter() - fuse_at) * 1000)
    message = _empty_message(has_corpus) if not fused else "结果包含结构化知识和未经审核的网页正文。"
    if fused and stats.embed_status == "skip":
        message += " 本库暂无向量（已跳过嵌入），混合结果不含语义通道。"
    elif fused and stats.embed_status == "fail":
        extra = " 向量通道失败，混合结果不含语义通道。"
        if extra.strip() not in message:
            message = (message + extra).strip()
    return RetrievalOutcome(processed, fused, message, stats.as_dict())


def retrieve_vectors(db: Session, question: str, merchant_id: str = "", limit: int = 8) -> RetrievalOutcome:
    names = list(db.scalars(select(Merchant.name)).all())
    processed = process_query(question, names)
    hits = _vector_passages(db, question, _merchant_ids(db, merchant_id, processed.merchant_hint), limit)
    for index, hit in enumerate(hits, start=1):
        hit.rank = index
    status = embedding_status()
    if not hits:
        if status == "skip":
            message = "没有找到语义相近的网页正文。本库暂无向量（已跳过嵌入）。"
        elif status == "fail":
            message = "没有找到语义相近的网页正文。向量通道失败。"
        else:
            message = "没有找到语义相近的网页正文。"
    else:
        message = "这些结果来自网页正文的向量相似度，尚未审核。"
    stats = ChannelStats(vector_passages=len(hits), embed_status=status)
    return RetrievalOutcome(processed, hits, message, stats.as_dict())


def _merchant_ids(db: Session, merchant_id: str, hint: str) -> list[str] | None:
    if merchant_id:
        merchant = db.get(Merchant, merchant_id)
        return [merchant.id] if merchant is not None else []
    if not hint:
        return None
    pattern = hint.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    seeds = list(db.scalars(select(Merchant).where(or_(Merchant.name == hint, Merchant.name.ilike(pattern + "%", escape="\\")))).all())
    domains = {registrable_domain(hostname(item.site or "")) for item in seeds}
    domains = {item for item in domains if "." in item}
    ids = [item.id for item in seeds]
    if domains:
        for merchant in db.scalars(select(Merchant)).all():
            if registrable_domain(hostname(merchant.site or "")) in domains:
                ids.append(merchant.id)
    return list(dict.fromkeys(ids))


def _keyword_passages(db: Session, processed, merchants: list[str] | None, limit: int) -> list[EvidenceHit]:
    statement = select(PagePassage, Merchant.name, Merchant.site).join(Merchant, Merchant.id == PagePassage.merchant_id)
    if merchants is not None:
        if not merchants:
            return []
        statement = statement.where(PagePassage.merchant_id.in_(merchants))
    lexical = []
    for term in processed.content_terms[:8]:
        lexical.append(PagePassage.content.ilike(f"%{term.replace('%', '')}%"))
    fuzzy = func.greatest(func.word_similarity(processed.normalized, PagePassage.content), func.similarity(processed.normalized, PagePassage.content))
    if lexical:
        statement = statement.where(or_(*lexical, fuzzy > 0.18))
    else:
        statement = statement.where(fuzzy > 0.25)
    statement = statement.order_by(fuzzy.desc()).limit(30)
    hits: list[EvidenceHit] = []
    for passage, merchant_name, merchant_site in db.execute(statement).all():
        matched = [term for term in processed.content_terms if term.casefold() in passage.content.casefold()]
        if processed.content_terms and not matched:
            continue
        coverage = len(matched) / len(processed.content_terms) if processed.content_terms else 1.0
        hits.append(_passage_hit(passage, merchant_name, merchant_site, matched, round(coverage, 4), "keyword"))
        if len(hits) >= limit:
            break
    return hits


def _vector_passages(
    db: Session, question: str, merchants: list[str] | None, limit: int, timed: bool = False
) -> list[EvidenceHit] | tuple[list[EvidenceHit], int, int]:
    embed_at = time.perf_counter()
    query = embed_query(question)
    bge_ms = int((time.perf_counter() - embed_at) * 1000)
    if not query:
        empty: list[EvidenceHit] = []
        return (empty, bge_ms, 0) if timed else empty
    statement = select(PagePassage, Merchant.name, Merchant.site).join(Merchant, Merchant.id == PagePassage.merchant_id).where(PagePassage.embedding.is_not(None))
    if merchants is not None:
        if not merchants:
            empty = []
            return (empty, bge_ms, 0) if timed else empty
        statement = statement.where(PagePassage.merchant_id.in_(merchants))
    statement = statement.limit(800)
    scan_at = time.perf_counter()
    scored: list[tuple[float, PagePassage, str, str]] = []
    for passage, merchant_name, merchant_site in db.execute(statement).all():
        vector = passage.embedding if isinstance(passage.embedding, list) else None
        if not vector or len(vector) != len(query):
            continue
        score = _cosine(query, vector)
        if score >= VECTOR_FLOOR:
            scored.append((score, passage, merchant_name, merchant_site))
    scored.sort(key=lambda item: item[0], reverse=True)
    hits = [_passage_hit(passage, merchant_name, merchant_site, [], round(score, 4), "vector") for score, passage, merchant_name, merchant_site in scored[:limit]]
    scan_ms = int((time.perf_counter() - scan_at) * 1000)
    if timed:
        return hits, bge_ms, scan_ms
    return hits


def _focus_hits(hits: list[EvidenceHit], processed) -> list[EvidenceHit]:
    """问答只把和问题有词面关系的网页正文交给模型。高可信语义命中保留。"""
    if not hits:
        return hits
    useful = []
    for hit in hits:
        if hit.source_kind == "item":
            useful.append(hit)
            continue
        if _coverage(hit.content, processed) > 0:
            useful.append(hit)
            continue
        if "vector" in hit.match_method and hit.score >= 0.70 and hit.credibility_score >= 40:
            useful.append(hit)
    return useful or hits


def _specific_tokens(processed) -> list[str]:
    return [
        term.text
        for term in processed.terms
        if term.role == "token" and len(term.text) >= 4 and term.text not in INTENT_TOKENS and "products" not in processed.kind_hints
    ]


def _contains_specific(content: str, tokens: list[str]) -> bool:
    if not tokens:
        return True
    folded = content.casefold()
    return any(token.casefold() in folded for token in tokens)


def _coverage(content: str, processed) -> float:
    terms = processed.content_terms
    if not terms:
        return 0.0
    folded = content.casefold()
    return sum(term.casefold() in folded for term in terms) / len(terms)


def _fuse(groups: list[list[EvidenceHit]], processed, limit: int) -> list[EvidenceHit]:
    scores: dict[tuple[str, str], float] = {}
    methods: dict[tuple[str, str], set[str]] = {}
    chosen: dict[tuple[str, str], EvidenceHit] = {}
    seen_text: dict[str, tuple[str, str]] = {}
    for group in groups:
        for rank_index, hit in enumerate(group, start=1):
            key = (hit.source_kind, hit.item_id)
            fingerprint = " ".join((hit.content or "")[:240].split()).casefold()
            if fingerprint and fingerprint in seen_text and seen_text[fingerprint] != key:
                continue
            scores[key] = scores.get(key, 0.0) + 1 / (60 + rank_index)
            methods.setdefault(key, set()).add(hit.match_method)
            current = chosen.get(key)
            if current is None or hit.credibility_score > current.credibility_score or (
                hit.review_status == "confirmed" and current.review_status != "confirmed"
            ):
                chosen[key] = hit
            if fingerprint:
                seen_text[fingerprint] = key
    totals = {
        key: scores[key]
        + 0.35 * _coverage(chosen[key].content, processed)
        + 0.06 * (chosen[key].credibility_score / 100)
        + (0.05 if chosen[key].review_status == "confirmed" and chosen[key].source_kind == "item" else 0.0)
        for key in chosen
    }
    ordered = sorted(chosen, key=lambda key: (totals[key], chosen[key].credibility_score, chosen[key].review_status == "confirmed"), reverse=True)
    hits: list[EvidenceHit] = []
    for index, key in enumerate(ordered[:limit], start=1):
        hit = chosen[key]
        hit.rank = index
        hit.score = round(totals[key], 4)
        hit.match_method = "hybrid" if len(methods[key]) > 1 else next(iter(methods[key]))
        hits.append(hit)
    return hits


def _passage_hit(passage: PagePassage, merchant_name: str, merchant_site: str, matched: list[str], score: float, method: str) -> EvidenceHit:
    moment = passage.crawled_at or datetime.now(UTC)
    cred = int(passage.credibility_score or 0)
    source = passage.source_class or ""
    fresh = passage.freshness_status or ""
    if cred == 0:
        computed, _reasons, source, fresh = score_passage(passage, merchant_site, datetime.now(UTC))
        cred = computed
    snippet = passage.snippet or make_snippet(passage.content, RETRIEVAL_SNIPPET_CHARS)
    return EvidenceHit(
        rank=0,
        item_id=passage.id,
        merchant_id=passage.merchant_id or "",
        merchant_name=merchant_name,
        kind="passage",
        kind_label="网页正文",
        content=passage.content,
        review_status="pending",
        trust_status="extracted",
        source_url=passage.source_url,
        evidence=passage.evidence,
        extracted_at=moment,
        updated_at=moment,
        score=score,
        matched_terms=matched,
        source_kind="passage",
        match_method=method,
        snippet=snippet,
        source_class=source,
        credibility_score=cred,
        freshness_status=fresh,
        section_title=getattr(passage, "section_title", "") or "",
        entity_key="",
    )


def _cosine(left: list[float], right: list[float]) -> float:
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for one, other in zip(left, right, strict=True):
        dot += one * other
        left_norm += one * one
        right_norm += other * other
    if left_norm <= 0 or right_norm <= 0:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)

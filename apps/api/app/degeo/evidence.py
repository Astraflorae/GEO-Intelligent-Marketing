"""Dual-layer evidence: site passages vs knowledge items. Scores stay separate."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.degeo import day_hours, dining_details, product_scope, requirements
from app.degeo.facts import (
    AWARD_ONLY_RE,
    MODEL_RE,
    SELF_DESCRIPTION_RE,
    claim_class,
    evaluate_layers,
    fact_hits,
)
from app.degeo.product_scope import catalog_conflict
from app.degeo.labels import MAX_EVIDENCE, TAU_KB, TAU_SITE
from app.degeo.scenes import Scene, detail_kind, detect_scene
from app.degeo.similarity import sim, skip_embed
from app.degeo.traces import Tracer
from app.models import KnowledgeItem, KnowledgeLibrary, PagePassage
from app.retrieval.embedder import embed_query

SITE_CLASSES = frozenset({"official_site", "same_brand_host"})


@dataclass
class Doc:
    row_id: str
    table: str
    kind: str
    layer: str
    content: str
    source_class: str
    source_url: str
    vector: list[float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LayerMatch:
    score: float
    doc: Doc | None
    size: int
    covered: bool


def _library(db: Session, merchant_id: str) -> KnowledgeLibrary | None:
    return db.scalar(select(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == merchant_id))


def passage_doc(passage: PagePassage, merchant_id: str, *, include_vector: bool = True) -> Doc:
    return Doc(
        row_id=passage.id,
        table="page_passages",
        kind="passage",
        layer="site",
        content=passage.content or "",
        source_class=passage.source_class or "",
        source_url=passage.source_url or "",
        vector=passage.embedding if include_vector and isinstance(passage.embedding, list) else None,
        extra={"merchant_id": merchant_id, "section_title": passage.section_title,
               "page_id": passage.page_id, "freshness_status": passage.freshness_status,
               "credibility": passage.credibility_score},
    )


def item_doc(item: KnowledgeItem, merchant_id: str) -> Doc:
    return Doc(
        row_id=item.id,
        table="knowledge_items",
        kind="item",
        layer="kb",
        content=item.content or "",
        source_class=item.source_class or "",
        source_url=item.source_url or "",
        extra={"merchant_id": merchant_id, "section_title": item.section_title, "entity_key": item.entity_key,
               "page_id": item.page_id, "item_kind": item.kind, "credibility": item.credibility_score,
               "freshness_status": item.freshness_status, "review_status": item.review_status,
               "trust_status": item.trust_status, "conflict_group_id": item.conflict_group_id},
    )


def load_site_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    for passage in db.scalars(select(PagePassage).options(undefer(PagePassage.section_title)).where(
        PagePassage.library_id == library.id, PagePassage.source_class.in_(SITE_CLASSES),
        (PagePassage.merchant_id == merchant_id) | PagePassage.merchant_id.is_(None),
    )).all():
        docs.append(passage_doc(passage, merchant_id))
    # Official-source knowledge is still a KB item, not a second copy of a crawled passage.
    return docs


def load_kb_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    items = db.scalars(
        select(KnowledgeItem).options(undefer(KnowledgeItem.entity_key), undefer(KnowledgeItem.section_title))
        .where(KnowledgeItem.library_id == library.id)
    ).all()
    for item in items:
        docs.append(item_doc(item, merchant_id))
    return docs


def _kind_adjust(value: float, wanted_kind: str, item_kind: str, content: str) -> float:
    adjusted = value
    if wanted_kind and item_kind == wanted_kind:
        adjusted = min(1.0, adjusted + 0.22)
    elif wanted_kind == "contact" and item_kind in {"products", "hours", "faq"}:
        adjusted = max(0.0, adjusted - 0.4)
    elif wanted_kind == "products" and item_kind == "contact":
        adjusted = max(0.0, adjusted - 0.25)
    elif wanted_kind == "reputation" and (
        item_kind in {"brand_name", "brand", "honors", "history", "about"}
        or AWARD_ONLY_RE.search(content or "")
        or SELF_DESCRIPTION_RE.search(content or "")
    ):
        # Surface adjacent-but-rejected honors/self-desc over unrelated product lists.
        # This is ranking only; evaluate_layers still refuses them as consumer reputation.
        adjusted = min(1.0, adjusted + 0.08)
    scene = Scene(wanted_kind, "", "attribute", True)
    layers = evaluate_layers(scene, content, item_kind=item_kind)
    if wanted_kind and layers.supports_fact:
        adjusted = min(1.0, adjusted + 0.12)
    return adjusted


def best_match(
    query: str,
    docs: list[Doc],
    query_vec: list[float] | None,
    tau: float,
    wanted_kind: str = "",
) -> LayerMatch:
    best: Doc | None = None
    score = -1.0
    for doc in docs:
        value = sim(query, doc.content, query_vec, doc.vector)
        item_kind = str((doc.extra or {}).get("item_kind") or "")
        value = _kind_adjust(value, wanted_kind, item_kind, doc.content)
        if best is None or value > score:
            score = value
            best = doc
    if score < 0:
        score = 0.0
    return LayerMatch(score=round(score, 4), doc=best, size=len(docs), covered=score >= tau)


def query_vector(question: str) -> list[float] | None:
    if skip_embed():
        return None
    return embed_query(question)


def _doc_payload(
    match: LayerMatch,
    scene: Scene,
    *,
    merchant_name: str = "",
    question: str = "",
) -> dict[str, Any] | None:
    if match.doc is None:
        return None
    doc = match.doc
    item_kind = str((match.doc.extra or {}).get("item_kind") or match.doc.kind)
    related = match.score >= (TAU_SITE * 0.5) or match.covered
    layers = evaluate_layers(
        scene,
        match.doc.content,
        question=question,
        merchant_name=merchant_name,
        item_kind=item_kind,
        related=related,
    )
    if doc.extra.get("trust_status") == "conflict" or doc.extra.get("conflict_group_id"):
        layers.reject_reasons.append("知识条目有冲突，需先核实")
    if doc.extra.get("review_status") in {"rejected", "needs_review"}:
        layers.reject_reasons.append("已驳回或需复审，不能作为支持证据")
    if doc.extra.get("freshness_status") in {"stale", "aging"}:
        layers.reject_reasons.append("资料已过时或临近过期，需复核时效")
    if doc.layer == "site" and doc.source_class not in SITE_CLASSES:
        layers.reject_reasons.append("无法确认来自官网")
    if not doc.row_id:
        layers.reject_reasons.append("缺少可核对的来源记录")
    if layers.reject_reasons:
        layers.sufficient = False
    return {
        **doc.extra,
        "layer": doc.layer,
        "score": match.score,
        "id": match.doc.row_id,
        "table": match.doc.table,
        "kind": item_kind,
        "url": match.doc.source_url or None,
        "excerpt": doc.content,
        "fact_supported": layers.sufficient,
        "claim_class": layers.claim_class,
        "related": layers.related or layers.supports_fact,
        "supports_fact": layers.supports_fact,
        "sufficient": layers.sufficient,
        "reject_reasons": layers.reject_reasons,
        "source_class": match.doc.source_class,
        "duplicate": False,
    }


def _same_origin(left: dict, right: dict) -> bool:
    def url(row: dict) -> str:
        return (row.get("url") or "").split("#")[0].split("?")[0].rstrip("/")

    a, b = [re.sub(r"\W+", "", row["excerpt"]).casefold() for row in (left, right)]
    return bool((left.get("page_id") and left["page_id"] == right.get("page_id"))
                or (url(left) and url(left) == url(right))
                or (a and b and (a in b or b in a)))


def _conflicting(rows: list[dict], kind: str) -> bool:
    if kind not in {"contact", "price", "history", "hours"}:
        return False
    values = []
    for row in rows:
        if not row["sufficient"]:
            continue
        hits = fact_hits(kind, row["excerpt"])
        normalized = {re.sub(r"[\s-]", "", hit).casefold() for hit in hits}
        if kind == "history":
            normalized = set(re.findall(r"(?:19|20)\d{2}", " ".join(hits)))
        if normalized:
            values.append(normalized)
    return len(values) > 1 and not set.intersection(*values)


def _detail_checks(question, merchant, kind, rows):
    """Compare only the requested attribute. Include denials and lower ranked sources."""
    eligible = []
    conflict, may_answer = {
        "products": (product_scope.detail_conflict, product_scope.detail_may_answer),
        "hours": (day_hours.conflict, day_hours.may_answer),
        "price": (dining_details.conflict, dining_details.may_answer),
        "contact": (partial(dining_details.conflict, merchant_name=merchant),
                    partial(dining_details.may_answer, merchant_name=merchant)),
    }[kind]
    for row in rows:
        if row.get("review_status") == "rejected" or (
            row["layer"] == "site" and row["source_class"] not in SITE_CLASSES
        ):
            continue
        if kind != "products" and row.get("section_title"):
            reason = requirements.detail_branch(question, merchant, row["excerpt"], row.get("section_title") or "")
            if reason:
                if row["supports_fact"]:
                    row["reject_reasons"].append(reason)
                    row["supports_fact"] = row["fact_supported"] = row["sufficient"] = False
                if row["layer"] == "site" and may_answer(question, row["excerpt"]):
                    row["needs_scope_review"] = True
                continue
        if row["layer"] == "site" and not row["sufficient"] and may_answer(question, row["excerpt"]):
            row["needs_scope_review"] = True
            row["reject_reasons"].append("网页已有相关表述，需核实后再判断是否缺失")
        eligible.append(row["excerpt"])
    return conflict(question, eligible)


def match_documents(
    question: str, site_docs: list[Doc], kb_docs: list[Doc], *,
    merchant_name: str = "", question_type: str = "", tracer: Tracer | None = None,
    qv: list[float] | None = None, tau_site: float = TAU_SITE, tau_kb: float = TAU_KB,
) -> dict[str, Any]:
    """Same fact gate for live stored data and offline replay. Scores only rank candidates."""
    parts = requirements.split_question(question)
    if not parts:
        return _match_one(question, site_docs, kb_docs, scene=detect_scene(question, question_type),
                          merchant_name=merchant_name, tracer=tracer, qv=qv, tau_site=tau_site, tau_kb=tau_kb)
    checks = {
        key: _match_one(atom, site_docs, kb_docs, scene=requirements.scene_for(key), scope_question=question,
                        merchant_name=merchant_name, tracer=tracer, qv=qv, tau_site=tau_site, tau_kb=tau_kb)
        for key, atom in parts.items()
    }
    return _join_checks(question, merchant_name, checks, site_docs + kb_docs)


def _match_one(
    question, site_docs, kb_docs, *, scene, merchant_name, tracer, qv, tau_site, tau_kb, scope_question=None,
):
    layers: list[list[dict]] = []
    for docs, tau in ((site_docs, tau_site), (kb_docs, tau_kb)):
        rows = []
        for doc in docs:
            match = best_match(question, [doc], qv, tau, scene.kind)
            row = _doc_payload(match, scene, merchant_name=merchant_name, question=question)
            if row:
                if scope_question:
                    requirements.qualify(row, scope_question, scene.kind)
                rows.append(row)
        layers.append(rows)
    sites, items = layers
    detail = detail_kind(question)
    for row in items:
        # A pending official extraction may demonstrate coverage of a fact already
        # present on the site. It cannot independently authorize publication.
        if row["sufficient"] and row.get("review_status") != "confirmed":
            corroborated = scene.kind == "products" and row["source_class"] in SITE_CLASSES and any(
                s["sufficient"] and (set(fact_hits("products", row["excerpt"])) & set(fact_hits("products", s["excerpt"]))
                                     or row["excerpt"] in s["excerpt"]) for s in sites
            )
            if not corroborated:
                row["reject_reasons"].append("知识尚未确认，不能独立作为事实依据")
                row["sufficient"] = row["fact_supported"] = False
            else:
                row["corroborated_only"] = True
    branch_conflict = (scene.kind == "address" and not scope_question
                       and requirements.scope_address(question, merchant_name, sites + items))
    value_conflict = (_detail_checks(question, merchant_name, detail, sites + items)
                      if detail and detail == scene.kind else _conflicting(sites + items, scene.kind))
    conflict = branch_conflict or value_conflict or any(
        row["supports_fact"] and row.get("review_status") != "rejected"
        and (row.get("trust_status") == "conflict" or row.get("conflict_group_id")) for row in items
    )
    if scene.kind == "products" and MODEL_RE.search(question):
        conflict |= catalog_conflict(question, [
            r["excerpt"] for r in sites + items
            if r.get("review_status") != "rejected" and (r["layer"] != "site" or r["source_class"] in SITE_CLASSES)
        ])
    if scope_question and scene.kind == "address":
        addresses = {addr for row in sites + items if row["sufficient"]
                     for addr in requirements._addresses(row["excerpt"])}
        conflict |= len(addresses) > 1
    if conflict:
        for row in sites + items:
            if row["supports_fact"]:
                row["sufficient"] = row["fact_supported"] = False
                row["reject_reasons"].append("同类事实存在冲突，先核实版本与适用范围")
    def rank(row: dict) -> tuple:
        # Prefer named product lists over adjacent company introductions, even when
        # the brand name itself gives the introduction a higher similarity score.
        products = len(set(fact_hits("products", row["excerpt"]))) if scene.kind == "products" else 0
        return (not row["sufficient"], not row.get("needs_scope_review"), not row["supports_fact"], row["kind"] != scene.kind,
                -products, -row["score"], row["id"])

    for rows in layers:
        rows.sort(key=rank)
    site, kb = (rows[0] if rows else {} for rows in layers)
    duplicate = bool(site and kb and _same_origin(site, kb))
    if kb:
        kb["duplicate"] = duplicate or any(_same_origin(s, kb) for s in sites if s["sufficient"])
    ids = []
    for row in (site, kb):
        if not row:
            continue
        eid = tracer.add_evidence(kind=row["kind"], table=row["table"], row_id=row["id"], field="content",
                                  excerpt=row["excerpt"], layer=row["layer"], score=row["score"]) if tracer else row["id"]
        if eid:
            row["evidence_id"] = eid
            ids.append(eid)
    site_ok, kb_ok = bool(site.get("sufficient")), bool(kb.get("sufficient"))
    independent = int(site_ok) + int(kb_ok and not (site_ok and (kb.get("duplicate") or kb.get("corroborated_only"))))
    m_site, m_kb = site.get("score", 0.0), kb.get("score", 0.0)
    candidates = [row for rows in layers for row in rows[:MAX_EVIDENCE]]
    return {
        "match_site_score": m_site, "match_kb_score": m_kb, "match_fused_score": max(m_site, m_kb),
        "site_covered": m_site >= tau_site, "kb_covered": m_kb >= tau_kb,
        "site_n": len(sites), "kb_n": len(items), "site_doc": site or None, "kb_doc": kb or None,
        "candidates": candidates, "candidate_total": len(sites) + len(items),
        "evidence_ids": ids, "embed_skipped": tracer is None or skip_embed(),
        "tau_site": tau_site, "tau_kb": tau_kb, "scene": scene.label, "scene_kind": scene.kind,
        "scene_region": scene.region, "claim_class": claim_class(question, scene.kind), "requires_fact": True,
        "fact_site": site_ok, "fact_kb": kb_ok, "sufficient_site": site_ok, "sufficient_kb": kb_ok,
        "related_site": bool(site.get("related")), "related_kb": bool(kb.get("related")),
        "unresolved_site": bool(not site_ok and site.get("needs_scope_review")),
        "duplicate_layers": duplicate, "independent_source_n": independent, "conflict": bool(conflict),
        "supporting_kb_ids": [r["id"] for r in items if r["sufficient"]],
        "site_kind": site.get("kind"), "kb_kind": kb.get("kind"), "no_supply": not sites and not items,
        "evidence_layers": {
            "retrieved_or_related": bool(site.get("related") or kb.get("related")),
            "supports_required_facts": bool(site.get("supports_fact") or kb.get("supports_fact")),
            "sufficient_to_answer": site_ok or kb_ok,
        },
    }


def _join_checks(question, merchant, checks, docs):
    """Preserve one source per requirement and per layer, never concatenate raw excerpts."""
    dual = dict(next(iter(checks.values())))
    selected = {"site": {}, "kb": {}}
    resolved = []
    for key, part in checks.items():
        result = {"key": key, "label": requirements.LABEL[key]}
        for layer, rows in selected.items():
            row = part[layer + "_doc"]
            result[layer + "_id"] = row["id"] if row and row["sufficient"] else None
            result[layer + "_evidence_id"] = row.get("evidence_id") if row and row["sufficient"] else None
            if row and row["sufficient"]:
                rows.setdefault(row["id"], {**row, "requirements": []})["requirements"].append(key)
            elif row:
                result[layer + "_rejected"] = {
                    "id": row["id"], "evidence_id": row.get("evidence_id"), "reasons": row["reject_reasons"],
                }
        resolved.append(result)
    winners = [row for rows in selected.values() for row in rows.values()]
    scope = requirements.scope_check(question, merchant, winners, docs)
    conflict = any(r["conflict"] for r in checks.values()) or scope["basis"] == "conflict"
    if conflict and scope["basis"] != "conflict":
        scope = {"linked": False, "basis": "conflict", "reason": "相关证据有冲突，需人工核实"}
    if not scope["linked"]:
        for row in winners:
            row["sufficient"] = row["fact_supported"] = False
            row["reject_reasons"] = [*row["reject_reasons"], scope["reason"]]
    missing = {}
    for layer, rows in selected.items():
        missing[layer] = [r["label"] for r in resolved if not r[layer + "_id"] or not scope["linked"]]
        complete = not missing[layer]
        dual["sufficient_" + layer] = dual["fact_" + layer] = complete
        dual[layer + "_covered"] = complete
        dual["related_" + layer] = any(p["related_" + layer] for p in checks.values())
        dual[layer + "_docs"] = list(rows.values())
        dual[layer + "_doc"] = next(iter(rows.values()), None)
        dual[layer + "_kind"] = (dual[layer + "_doc"] or {}).get("kind")
        dual["match_" + layer + "_score"] = min(p["match_" + layer + "_score"] for p in checks.values())
    site_ok, kb_ok = dual["fact_site"], dual["fact_kb"]
    duplicate = any(p["duplicate_layers"] for p in checks.values()) or scope["basis"] in {
        "same_page", "corroborated_single_address"}
    dual.update(
        scene="及".join(r["label"] for r in resolved), requirements=resolved, scope_check=scope,
        missing_requirements=missing, candidates=winners, conflict=conflict,
        evidence_ids=list(dict.fromkeys(r["evidence_id"] for r in winners if r.get("evidence_id"))),
        supporting_kb_ids=list(selected["kb"]) if kb_ok else [],
        match_fused_score=max(dual["match_site_score"], dual["match_kb_score"]),
        duplicate_layers=duplicate, independent_source_n=int(site_ok) + int(kb_ok and not (site_ok and duplicate)),
        evidence_layers={"retrieved_or_related": dual["related_site"] or dual["related_kb"],
                         "supports_required_facts": site_ok or kb_ok, "sufficient_to_answer": site_ok or kb_ok},
    )
    return dual


def dual_match(
    db: Session,
    merchant_id: str,
    question: str,
    tracer: Tracer | None = None,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
    question_type: str = "",
    merchant_name: str = "",
) -> dict[str, Any]:
    return match_documents(question, load_site_docs(db, merchant_id), load_kb_docs(db, merchant_id),
                           qv=query_vector(question), tau_site=tau_site, tau_kb=tau_kb,
                           merchant_name=merchant_name, question_type=question_type, tracer=tracer)

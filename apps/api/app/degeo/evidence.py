"""Dual-layer evidence: site passages vs knowledge items. Scores stay separate."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.degeo.facts import (
    AWARD_ONLY_RE,
    SELF_DESCRIPTION_RE,
    claim_class,
    claim_requires_support,
    evaluate_layers,
    excerpt_window,
)
from app.degeo.labels import TAU_KB, TAU_SITE
from app.degeo.scenes import Scene, detect_scene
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


def load_site_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    for passage in db.scalars(select(PagePassage).where(PagePassage.library_id == library.id)).all():
        docs.append(
            Doc(
                row_id=passage.id,
                table="page_passages",
                kind="passage",
                layer="site",
                content=passage.content or "",
                source_class=passage.source_class or "",
                source_url=passage.source_url or "",
                vector=passage.embedding if isinstance(passage.embedding, list) else None,
            )
        )
    items = db.scalars(
        select(KnowledgeItem).where(
            KnowledgeItem.library_id == library.id,
            KnowledgeItem.review_status != "rejected",
            KnowledgeItem.source_class.in_(tuple(SITE_CLASSES)),
        )
    ).all()
    for item in items:
        docs.append(
            Doc(
                row_id=item.id,
                table="knowledge_items",
                kind="item",
                layer="site",
                content=item.content or "",
                source_class=item.source_class or "",
                source_url=item.source_url or "",
                extra={"entity_key": item.entity_key, "item_kind": item.kind},
            )
        )
    return docs


def load_kb_docs(db: Session, merchant_id: str) -> list[Doc]:
    library = _library(db, merchant_id)
    if library is None:
        return []
    docs: list[Doc] = []
    items = db.scalars(
        select(KnowledgeItem).where(KnowledgeItem.library_id == library.id, KnowledgeItem.review_status != "rejected")
    ).all()
    for item in items:
        docs.append(
            Doc(
                row_id=item.id,
                table="knowledge_items",
                kind="item",
                layer="kb",
                content=item.content or "",
                source_class=item.source_class or "",
                source_url=item.source_url or "",
                extra={"entity_key": item.entity_key, "item_kind": item.kind, "credibility": item.credibility_score},
            )
        )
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


def _norm_text(text: str) -> str:
    return " ".join((text or "").split())[:240]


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
    duplicate: bool = False,
) -> dict[str, Any] | None:
    if match.doc is None:
        return None
    excerpt = excerpt_window(match.doc.content)
    item_kind = str((match.doc.extra or {}).get("item_kind") or match.doc.kind)
    related = match.score >= (TAU_SITE * 0.5) or match.covered
    layers = evaluate_layers(
        scene,
        match.doc.content,
        question=question,
        merchant_name=merchant_name,
        item_kind=item_kind,
        related=related,
        duplicate=duplicate,
    )
    return {
        "id": match.doc.row_id,
        "table": match.doc.table,
        "kind": item_kind,
        "url": match.doc.source_url or None,
        "excerpt": excerpt,
        "fact_supported": layers.sufficient,
        "claim_class": layers.claim_class,
        "related": layers.related,
        "supports_fact": layers.supports_fact,
        "sufficient": layers.sufficient,
        "reject_reasons": layers.reject_reasons,
        "source_class": match.doc.source_class,
        "duplicate": duplicate,
    }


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
    scene = detect_scene(question, question_type)
    qv = query_vector(question)
    site_docs = load_site_docs(db, merchant_id)
    kb_docs = load_kb_docs(db, merchant_id)
    site = best_match(question, site_docs, qv, tau_site, scene.kind)
    kb = best_match(question, kb_docs, qv, tau_kb, scene.kind)
    fused_docs = site_docs + kb_docs
    fused = best_match(question, fused_docs, qv, min(tau_site, tau_kb), scene.kind)
    ids: list[str] = []
    duplicate = False
    if site.doc and kb.doc:
        same_url = bool(site.doc.source_url) and site.doc.source_url == kb.doc.source_url
        same_text = _norm_text(site.doc.content) == _norm_text(kb.doc.content)
        duplicate = same_url or same_text
    site_payload = _doc_payload(site, scene, merchant_name=merchant_name, question=question)
    kb_payload = _doc_payload(kb, scene, merchant_name=merchant_name, question=question, duplicate=duplicate)
    if tracer and site.doc:
        eid = tracer.add_evidence(
            kind=site.doc.kind,
            table=site.doc.table,
            row_id=site.doc.row_id,
            field="content",
            excerpt=site.doc.content,
            layer="site",
            score=site.score,
        )
        if eid:
            ids.append(eid)
            if site_payload is not None:
                site_payload["evidence_id"] = eid
    if tracer and kb.doc:
        eid = tracer.add_evidence(
            kind=kb.doc.kind,
            table=kb.doc.table,
            row_id=kb.doc.row_id,
            field="content",
            excerpt=kb.doc.content,
            layer="kb",
            score=kb.score,
        )
        if eid:
            ids.append(eid)
            if kb_payload is not None:
                kb_payload["evidence_id"] = eid
    fact_site = bool(site_payload and site_payload.get("fact_supported"))
    fact_kb = bool(kb_payload and kb_payload.get("fact_supported"))
    related_site = bool(site_payload and site_payload.get("related"))
    related_kb = bool(kb_payload and kb_payload.get("related"))
    return {
        "match_site_score": site.score,
        "match_kb_score": kb.score,
        "match_fused_score": fused.score,
        "site_covered": site.covered,
        "kb_covered": kb.covered,
        "site_n": site.size,
        "kb_n": kb.size,
        "site_doc": site_payload,
        "kb_doc": kb_payload,
        "evidence_ids": ids,
        "embed_skipped": skip_embed(),
        "tau_site": tau_site,
        "tau_kb": tau_kb,
        "scene": scene.label,
        "scene_kind": scene.kind,
        "scene_region": scene.region,
        "claim_class": claim_class(question, scene.kind),
        "requires_fact": scene.requires_fact or claim_requires_support(question, scene.kind),
        "fact_site": fact_site,
        "fact_kb": fact_kb,
        "related_site": related_site,
        "related_kb": related_kb,
        "sufficient_site": bool(site_payload and site_payload.get("sufficient")),
        "sufficient_kb": bool(kb_payload and kb_payload.get("sufficient")),
        "duplicate_layers": duplicate,
        "site_kind": None if site_payload is None else site_payload.get("kind"),
        "kb_kind": None if kb_payload is None else kb_payload.get("kind"),
        "no_supply": site.size == 0 and kb.size == 0,
        "evidence_layers": {
            "retrieved_or_related": related_site or related_kb or site.covered or kb.covered,
            "supports_required_facts": fact_site or fact_kb,
            "sufficient_to_answer": bool(site_payload and site_payload.get("sufficient"))
            or bool(kb_payload and kb_payload.get("sufficient")),
        },
    }

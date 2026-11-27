"""Independent S2G-style structured sufficiency/gap judge (rules, no LoRA).

Schema inspired by S2G-RAG (Li et al., ACL 2026) control interface:
y = (sufficient, gaps) with evidence_ids, uncertainty, next_action.
Not a copy of nianaaa/S2G-RAG (no LICENSE) and not their Llama/LoRA judge.
"""

from __future__ import annotations

from typing import Any

from app.degeo.labels import (
    GAP_LABELS,
    MAX_GAP_RETRIEVE,
    NEXT_ACTIONS,
    S2G_CATEGORIES,
    TAU_KB,
    TAU_RETRIEVE,
    TAU_SITE,
)
from app.knowledge.limits import MAX_PAGES
from app.retrieval.query_processor import process_query

SLOT_HINTS = (
    ("price", "价格", "attribute"),
    ("hours", "营业时间", "attribute"),
    ("address", "地址", "attribute"),
    ("product", "产品", "entity"),
    ("contact", "电话", "attribute"),
)


def _slot(question: str) -> tuple[str, str]:
    folded = (question or "").casefold()
    for key, cue, category in SLOT_HINTS:
        if cue in folded:
            return key, category
    processed = process_query(question or "", [])
    if processed.kind_hints:
        kind = processed.kind_hints[0]
        return kind, "attribute" if kind in {"hours", "address", "contact", "products"} else "entity"
    return "topic", "other"


def classify_gap(
    *,
    crawl: dict[str, Any],
    dual: dict[str, Any],
    retrieve_score: float,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
    tau_retrieve: float = TAU_RETRIEVE,
) -> str:
    status = crawl.get("status") or "never"
    pages_ok = int(crawl.get("pages_ok") or 0)
    site_n = int(dual.get("site_n") or 0)
    kb_n = int(dual.get("kb_n") or 0)
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)

    never_crawled = status in {"never", ""} and site_n == 0
    crawl_failed = status in {"failed", "cancelled"} and pages_ok == 0 and site_n == 0
    completed_empty = status == "completed" and pages_ok == 0 and site_n == 0
    if never_crawled or crawl_failed:
        return "crawl_gap"
    if completed_empty and m_kb < tau_kb:
        return "crawl_gap"

    if m_site >= tau_site and retrieve_score < tau_retrieve:
        return "retrieve_gap"
    if m_site >= tau_site and m_kb < tau_kb:
        return "extract_gap"
    if m_site < tau_site:
        return "missing_site"
    if m_kb < tau_kb:
        return "extract_gap"
    return "unknown"


def judge(
    *,
    question: str,
    crawl: dict[str, Any],
    dual: dict[str, Any],
    retrieve_score: float,
    retrieve_ids: list[str],
    extra_retrieves_left: int,
    monitor_valid_n: int | None,
    tau_site: float = TAU_SITE,
    tau_kb: float = TAU_KB,
    tau_retrieve: float = TAU_RETRIEVE,
) -> dict[str, Any]:
    slot, category = _slot(question)
    label = classify_gap(
        crawl=crawl, dual=dual, retrieve_score=retrieve_score, tau_site=tau_site, tau_kb=tau_kb, tau_retrieve=tau_retrieve
    )
    m_site = float(dual.get("match_site_score") or 0)
    m_kb = float(dual.get("match_kb_score") or 0)
    evidence_ids = list(dict.fromkeys([*(dual.get("evidence_ids") or []), *retrieve_ids]))
    crawl_bounded = bool(crawl.get("bounded")) or bool(crawl.get("hit_page_cap"))
    uncertainty = {
        "n": monitor_valid_n,
        "crawl_bounded": crawl_bounded,
        "max_pages": crawl.get("max_pages") or MAX_PAGES,
        "embed_skipped": bool(dual.get("embed_skipped")),
        "reason": "",
    }
    if crawl_bounded and label == "missing_site":
        uncertainty["reason"] = "只根据已爬子集判定 missing_site，不能推出整站没有该内容。"
    elif label == "crawl_gap":
        uncertainty["reason"] = "采集未提供可用官网正文。有限页数上限不是整站缺失。"
    elif not evidence_ids:
        uncertainty["reason"] = "没有可回指的证据行。"

    if label == "retrieve_gap" and extra_retrieves_left > 0:
        next_action = "retrieve"
        sufficient = False
    elif label in {"crawl_gap", "extract_gap", "missing_site"} and evidence_ids:
        next_action = "act"
        sufficient = True
    elif label in {"crawl_gap", "extract_gap", "missing_site"}:
        next_action = "act" if crawl.get("status") in {"never", "failed", "cancelled", "completed"} else "abstain"
        sufficient = bool(crawl.get("job_id") or dual.get("kb_n") or dual.get("site_n"))
    elif m_site >= tau_site or m_kb >= tau_kb:
        next_action = "diagnose"
        sufficient = bool(evidence_ids)
    else:
        next_action = "abstain"
        sufficient = False
        if label not in GAP_LABELS:
            label = "unknown"
        if not evidence_ids:
            label = "insufficient"

    if next_action not in NEXT_ACTIONS:
        next_action = "abstain"
    if category not in S2G_CATEGORIES:
        category = "other"

    gaps: list[dict[str, Any]] = []
    if not (m_site >= tau_site and m_kb >= tau_kb and retrieve_score >= tau_retrieve):
        target = ""
        doc = dual.get("site_doc") or dual.get("kb_doc") or {}
        if isinstance(doc, dict):
            target = str(doc.get("id") or "")
        gaps.append(
            {
                "category": category,
                "target": target,
                "slot": slot,
                "description": GAP_LABELS and _describe(label, m_site, m_kb, retrieve_score),
                "label": label,
            }
        )

    if sufficient and next_action == "abstain":
        sufficient = False
    if not evidence_ids and next_action == "act" and label not in {"crawl_gap"}:
        sufficient = False
        next_action = "abstain"
        label = "insufficient"
        if gaps:
            gaps[0]["label"] = "insufficient"

    return {
        "sufficient": bool(sufficient),
        "gaps": gaps,
        "evidence_ids": evidence_ids,
        "uncertainty": uncertainty,
        "next_action": next_action,
        "label": label,
        "scores": {
            "match_site": m_site,
            "match_kb": m_kb,
            "retrieve": round(float(retrieve_score), 4),
            "tau_site": tau_site,
            "tau_kb": tau_kb,
            "tau_retrieve": tau_retrieve,
        },
        "max_gap_retrieve": MAX_GAP_RETRIEVE,
        "schema": "jianyin-s2g-rules-v1",
        "note": "规则版 sufficiency/gap，不是 S2G-RAG LoRA 复现。",
    }


def _describe(label: str, m_site: float, m_kb: float, retrieve: float) -> str:
    return f"{label}：m_site={m_site:.2f} m_kb={m_kb:.2f} retrieve={retrieve:.2f}"

"""Experiment baselines. DE-GEO is dual-evidence + sufficiency gate."""

from __future__ import annotations

from typing import Any

from app.degeo.labels import TAU_KB, TAU_SITE
from app.degeo.similarity import coverage, jaccard, skip_embed


def dk_gap_label(m_site: float, m_kb: float, tau_s: float = TAU_SITE, tau_k: float = TAU_KB) -> str:
    missing_site = m_site < tau_s
    missing_kb = m_kb < tau_k
    if missing_site and not missing_kb:
        return "missing_site"
    if missing_kb and not missing_site:
        return "extract_gap"
    if missing_site and missing_kb:
        return "missing_site"
    return "unknown"


def single_layer_label(m_fused: float, tau: float = TAU_SITE) -> str:
    return "missing_site" if m_fused < tau else "unknown"


def keyword_score(question: str, document: str) -> float:
    return max(coverage(question, document), jaccard(question, document))


def bge_available() -> bool:
    return not skip_embed()


def map_baseline(method: str, dual: dict[str, Any], retrieve: float, crawl_label: str | None = None) -> str:
    if method == "dk_gap":
        return dk_gap_label(float(dual.get("match_site_score") or 0), float(dual.get("match_kb_score") or 0))
    if method == "single_layer":
        return single_layer_label(float(dual.get("match_fused_score") or 0))
    if method == "keyword":
        fused = float(dual.get("match_fused_score") or 0)
        return "missing_site" if fused < TAU_SITE else "unknown"
    if method == "bge":
        if skip_embed():
            return "unknown"
        fused = float(dual.get("match_fused_score") or 0)
        return "missing_site" if fused < TAU_SITE else "unknown"
    if crawl_label:
        return crawl_label
    return str(dual.get("label") or "unknown")

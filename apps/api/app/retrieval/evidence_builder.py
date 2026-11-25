"""把排序后的知识条目整理成可追溯的检索结果。不改写原文。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.knowledge.limits import KINDS
from app.retrieval.ranker import Ranked

LABELS = {key: title for key, title in KINDS}


@dataclass
class EvidenceHit:
    rank: int
    item_id: str
    merchant_id: str
    merchant_name: str
    kind: str
    kind_label: str
    content: str
    review_status: str
    trust_status: str
    source_url: str
    evidence: str
    extracted_at: datetime
    updated_at: datetime
    score: float
    matched_terms: list[str]
    source_kind: str = "item"
    match_method: str = "keyword"


def build(ranked: list[Ranked], limit: int) -> list[EvidenceHit]:
    hits: list[EvidenceHit] = []
    for index, item in enumerate(ranked[:limit], start=1):
        source = item.candidate.item
        hits.append(
            EvidenceHit(
                rank=index,
                item_id=source.id,
                merchant_id=item.candidate.merchant_id,
                merchant_name=item.candidate.merchant_name,
                kind=source.kind,
                kind_label=LABELS.get(source.kind, source.kind),
                content=source.content,
                review_status=source.review_status,
                trust_status=source.trust_status,
                source_url=source.source_url,
                evidence=source.evidence,
                extracted_at=source.extracted_at,
                updated_at=source.updated_at,
                score=item.score,
                matched_terms=item.matched_terms,
            )
        )
    return hits

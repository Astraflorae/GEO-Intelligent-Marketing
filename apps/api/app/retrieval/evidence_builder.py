"""把排序后的知识条目整理成可追溯的检索结果。不改写原文。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.knowledge.credibility import make_snippet
from app.knowledge.limits import KINDS, RETRIEVAL_SNIPPET_CHARS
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
    snippet: str = ""
    source_class: str = ""
    credibility_score: int = 0
    freshness_status: str = ""
    conflict_group_id: str | None = None
    section_title: str = ""
    section_path: str = ""
    entity_key: str = ""


def build(ranked: list[Ranked], limit: int) -> list[EvidenceHit]:
    hits: list[EvidenceHit] = []
    for index, item in enumerate(ranked[:limit], start=1):
        source = item.candidate.item
        content = source.content
        hits.append(
            EvidenceHit(
                rank=index,
                item_id=source.id,
                merchant_id=item.candidate.merchant_id,
                merchant_name=item.candidate.merchant_name,
                kind=source.kind,
                kind_label=LABELS.get(source.kind, source.kind),
                content=content,
                review_status=source.review_status,
                trust_status=source.trust_status,
                source_url=source.source_url,
                evidence=source.evidence,
                extracted_at=source.extracted_at,
                updated_at=source.updated_at,
                score=item.score,
                matched_terms=item.matched_terms,
                snippet=make_snippet(content, RETRIEVAL_SNIPPET_CHARS),
                source_class=source.source_class or "",
                credibility_score=item.credibility_score or int(source.credibility_score or 0),
                freshness_status=source.freshness_status or "",
                conflict_group_id=source.conflict_group_id,
                section_title=getattr(source, "section_title", "") or "",
                section_path=getattr(source, "section_path", "") or "",
                entity_key=getattr(source, "entity_key", "") or "",
            )
        )
    return hits

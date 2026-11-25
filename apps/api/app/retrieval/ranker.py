"""按词汇重合、模糊相关度、类型、人工审核和机器可信度排序。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.knowledge.credibility import score_item
from app.retrieval.query_processor import ProcessedQuery
from app.retrieval.retriever import Candidate

REVIEW_WEIGHT = {"confirmed": 1.0, "needs_review": 0.45, "pending": 0.3}
REVIEW_ORDER = {"confirmed": 0, "needs_review": 1, "pending": 2}


@dataclass
class Ranked:
    candidate: Candidate
    score: float
    matched_terms: list[str]
    credibility_score: int = 0


def rank(processed: ProcessedQuery, candidates: list[Candidate], scoped: bool = False) -> list[Ranked]:
    ranked: list[Ranked] = []
    now = datetime.now(UTC)
    for candidate in candidates:
        matched = _matched(processed, candidate)
        lexical = _coverage(processed, matched)
        kind_hit = candidate.item.kind in processed.kind_hints
        if processed.content_terms and lexical <= 0 and not (scoped and kind_hit):
            continue
        if not processed.content_terms and candidate.fuzzy < 0.2 and not matched:
            continue
        review = REVIEW_WEIGHT.get(candidate.item.review_status, 0.2)
        cred = _credibility(candidate, now)
        score = 0.46 * lexical + 0.24 * min(candidate.fuzzy, 1.0) + 0.18 * (1.0 if kind_hit else 0.0) + 0.06 * review + 0.06 * (cred / 100)
        if scoped and kind_hit:
            score = max(score, 0.22)
        if score < 0.2:
            continue
        ranked.append(Ranked(candidate, round(score, 4), matched, cred))
    ranked.sort(
        key=lambda item: (
            -item.score,
            -item.credibility_score,
            REVIEW_ORDER.get(item.candidate.item.review_status, 9),
            item.candidate.item.updated_at.isoformat() if item.candidate.item.updated_at else "",
        )
    )
    return ranked


def _credibility(candidate: Candidate, now: datetime) -> int:
    stored = int(candidate.item.credibility_score or 0)
    if stored > 0:
        return stored
    conflict = candidate.item.trust_status == "conflict" or bool(candidate.item.conflict_group_id)
    score, _reasons, _source, _fresh, _days = score_item(candidate.item, candidate.merchant_site, now, conflict)
    return score


def _matched(processed: ProcessedQuery, candidate: Candidate) -> list[str]:
    haystack = f"{candidate.item.content}\n{candidate.item.evidence}".casefold()
    found: list[str] = []
    for term in processed.terms:
        if term.role == "merchant":
            continue
        if term.text.casefold() in haystack and term.text not in found:
            found.append(term.text)
    return found


def _coverage(processed: ProcessedQuery, matched: list[str]) -> float:
    expected = processed.content_terms
    if not expected:
        return 1.0 if matched else 0.0
    return len({item.casefold() for item in matched}) / len({item.casefold() for item in expected})

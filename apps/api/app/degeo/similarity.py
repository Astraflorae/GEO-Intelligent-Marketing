"""Lexical similarity for dual-layer matching. Optional BGE when not skipped."""

from __future__ import annotations

import math
import os
import re

from app.retrieval.query_processor import process_query

_PUNCT = re.compile(r"[，。？！、,.!?;；:：\"“”'‘’()（）\[\]【】\s]+")


def skip_embed() -> bool:
    return os.environ.get("GEO_SKIP_EMBED") == "1"


def tokens(text: str) -> list[str]:
    processed = process_query(text or "", [])
    terms = [item for item in processed.content_terms if item]
    if terms:
        return terms
    compact = _PUNCT.sub("", (text or "").casefold())
    if len(compact) < 2:
        return [compact] if compact else []
    return [compact[i : i + 2] for i in range(0, len(compact) - 1, 1)][:24]


def bigram_set(text: str) -> set[str]:
    compact = _PUNCT.sub("", (text or "").casefold())
    if len(compact) < 2:
        return {compact} if compact else set()
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def jaccard(left: str, right: str) -> float:
    a, b = bigram_set(left), bigram_set(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def coverage(query: str, document: str) -> float:
    terms = tokens(query)
    folded = (document or "").casefold()
    term_hit = 0.0
    if terms:
        term_hit = sum(term.casefold() in folded for term in terms) / len(terms)
    q_grams = bigram_set(query)
    d_grams = bigram_set(document)
    gram_hit = (len(q_grams & d_grams) / len(q_grams)) if q_grams else 0.0
    return max(term_hit, gram_hit)


def cosine(left: list[float] | None, right: list[float] | None) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = left_n = right_n = 0.0
    for one, other in zip(left, right, strict=True):
        dot += one * other
        left_n += one * one
        right_n += other * other
    if left_n <= 0 or right_n <= 0:
        return 0.0
    return dot / math.sqrt(left_n * right_n)


def sim(query: str, document: str, query_vec: list[float] | None = None, doc_vec: list[float] | None = None) -> float:
    lexical = max(coverage(query, document), jaccard(query, document))
    if skip_embed() or not query_vec or not doc_vec:
        return round(lexical, 4)
    return round(max(lexical, cosine(query_vec, doc_vec)), 4)

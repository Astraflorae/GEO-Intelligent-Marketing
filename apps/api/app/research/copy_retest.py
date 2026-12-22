"""Local, within-copy BM25 retrieval on decisions already checked by review.replay."""

import re

from .bm25 import BM25Index, Config, Page, tokenize
from .dataset import normalized_text


_BREAK = re.compile(r"[。！？!?；;\r\n]+|\.(?=\s|$)|\Z")
_WIDTH, _OVERLAP = 256, 32
_LIMIT = 4096
# One BM25 page per distinct fragment. Allow expansion from Unicode normalization
# without introducing another layer of windows in normalized coordinates.
_CONFIG = Config(candidate_depth=_LIMIT, chunk_chars=8192, overlap_chars=0)


def _spans(text):
    """Yield half-open Unicode code point offsets in the unmodified version."""
    cursor = 0
    for match in _BREAK.finditer(text):
        sentence = text[cursor:match.end()]
        left = cursor + len(sentence) - len(sentence.lstrip())
        right = cursor + len(sentence.rstrip())
        cursor = match.end()
        while left < right:
            end = min(right, left + _WIDTH)
            yield left, end
            if end == right:
                break
            left = end - _OVERLAP


def _retrieve(text, question):
    """Rank solely on question and the current copy. Never fill a missing hit."""
    # Repeated headings must not inflate document frequencies. Keep the first
    # original occurrence for display and every occurrence for the tie count.
    groups = {}
    count = 0
    for start, end in _spans(text):
        key = normalized_text(text[start:end])
        if not any(tokenize(key)):
            continue
        count += 1
        if count > _LIMIT or len(key) > _CONFIG.chunk_chars:
            raise ValueError("copy fragment limit exceeded")
        groups.setdefault(key, []).append((start, end))
    if not groups:
        return 0, None, 0

    # Local identifiers meet BM25Index's uniqueness contract. No URLs are read.
    pages = [Page(str(i), f"https://copy.test/{i}", key) for i, key in enumerate(groups)]
    ranked = BM25Index(pages, _CONFIG).search(question)
    if not ranked:
        return count, None, 0
    occurrences = list(groups.values())
    score = ranked[0].score
    tied = [occurrences[int(hit.document_id)] for hit in ranked if hit.score == score]
    start, end = min(group[0] for group in tied)
    return count, dict(text=text[start:end], start=start, end=end, score=score), sum(map(len, tied))


def retest(material: dict, records: list[dict]) -> dict:
    """Re-index each version independently, checking the literal quote only after ranking.

    Scores use each version's own corpus statistics and are not comparable across
    versions. The caller must first replay the complete decision archive.
    """
    if not records:
        raise ValueError("expected a reviewed copy")
    question = material["question"]
    quote = material["case"]["evidence"]["evidence_span"]["quote"]
    versions = {"before": material["page"]["text"], "after": records[0]["after"]["text"]}
    if records[-1]["restored"] is not None:
        versions["restored"] = records[-1]["restored"]["text"]
    rows = []
    for stage, text in versions.items():
        count, hit, ties = _retrieve(text, question)
        contains = (hit is not None and quote in hit["text"]) if quote else None
        rows.append(dict(stage=stage, count=count, hit=hit, contains_quote=contains, ties=ties))
    return dict(method="BM25", question=question, rows=rows)

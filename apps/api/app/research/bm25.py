"""Independent, deterministic page retrieval for the offline GEO experiment.

Neither the index nor its query interface has access to experiment arms, target
labels, knowledge, gold answers or the production retrieval stack.
"""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass

from .dataset import canonical_url, normalized_text, text_hash
from .manifest import canonical_hash


_HAN = r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002ebef]"
_TERMS = re.compile(rf"{_HAN}+|[a-z0-9]+(?:[.\-][a-z0-9]+)*")


def tokenize(text):
    """Unigrams + adjacent bigrams in each Han run, whole Latin/model tokens."""
    for match in _TERMS.finditer(normalized_text(text).casefold()):
        term = match.group()
        if term.isascii():
            yield term
        else:
            yield from term
            for i in range(len(term) - 1):
                yield term[i:i + 2]


@dataclass(frozen=True)
class Config:
    # The first five fields accept the existing wireless_mouse_v1.retrieval object.
    method: str = "BM25"
    candidate_depth: int = 20
    page_k: int = 10
    context_pages: int = 5
    reranker: str = "none"
    chunk_chars: int = 256
    overlap_chars: int = 32
    k1: float = 1.2
    b: float = 0.75

    def __post_init__(self):
        if self.method != "BM25" or self.reranker != "none":
            raise ValueError("only BM25 with identity reranking is supported")
        counts = (self.candidate_depth, self.page_k, self.context_pages,
                  self.chunk_chars, self.overlap_chars)
        if not all(type(n) is int for n in counts):
            raise ValueError("depths and character limits must be integers")
        if not (0 < self.context_pages <= self.page_k <= self.candidate_depth
                and self.page_k >= 10 and 0 <= self.overlap_chars < self.chunk_chars):
            raise ValueError("invalid retrieval depths or chunk boundaries")
        if (not all(type(v) in (int, float) and math.isfinite(v) for v in (self.k1, self.b))
                or self.k1 <= 0 or not 0 <= self.b <= 1):
            raise ValueError("require finite k1 > 0 and 0 <= b <= 1")

    def specification(self):
        return {
            **asdict(self),
            "algorithm": "bm25-page-v1",
            "tokenizer": "nfkc-casefold-han-1-2-latin-model-v1",
            "unicode": unicodedata.unidata_version,
            "aggregation": "max_chunk_then_canonical_url_hash_then_start",
            "query_weight": "unique_terms",
        }


@dataclass(frozen=True)
class Page:
    document_id: str
    canonical_url: str
    text: str

    def __post_init__(self):
        if not self.document_id.strip() or canonical_url(self.canonical_url) != self.canonical_url:
            raise ValueError("invalid document identity")
        object.__setattr__(self, "text", normalized_text(self.text))
        if not self.text:
            raise ValueError("empty document")

    @property
    def version_hash(self):
        return text_hash(self.text)

    def identity(self):
        return (self.document_id, self.canonical_url, self.version_hash)


@dataclass(frozen=True)
class Hit:
    rank: int
    document_id: str
    version_hash: str
    score: float
    start: int
    end: int


class BM25Index:
    """A new index per snapshot. Page ranking uses the best matching chunk."""

    def __init__(self, pages, config=Config()):
        self.config = config
        self.pages = tuple(sorted(pages, key=lambda p: p.document_id))
        if not self.pages:
            raise ValueError("empty index")
        identities = [p.identity() for p in self.pages]
        # Reject mirrors rather than picking a winner based on input order.
        if any(len(set(column)) != len(identities) for column in zip(*identities)):
            raise ValueError("duplicate id, canonical URL or normalized content")
        self.index_hash = canonical_hash([config.specification(), identities])
        self._chunks = []
        df = Counter()
        total = 0
        for page in self.pages:
            tie = canonical_hash(page.canonical_url)
            step = config.chunk_chars - config.overlap_chars
            for start in range(0, len(page.text), step):
                end = min(len(page.text), start + config.chunk_chars)
                terms = Counter(tokenize(page.text[start:end]))
                if terms:
                    size = sum(terms.values())
                    self._chunks.append((page, tie, start, end, terms, size))
                    df.update(terms.keys())
                    total += size
                if end == len(page.text):
                    break
        n = len(self._chunks)
        if len({row[0].document_id for row in self._chunks}) != len(self.pages):
            raise ValueError("at least one page contains no indexable terms")
        self._avg = total / n
        self._idf = {t: math.log1p((n - freq + 0.5) / (freq + 0.5)) for t, freq in df.items()}

    def search(self, text):
        """Return only positive matches. A target miss is never filled in."""
        query = sorted(set(tokenize(text)) & self._idf.keys())
        k1, b = self.config.k1, self.config.b
        best = {}
        for page, tie, start, end, counts, length in self._chunks:
            norm = k1 * (1 - b + b * length / self._avg)
            score = math.fsum(self._idf[t] * (k1 + 1) * counts[t] / (counts[t] + norm)
                              for t in query if t in counts)
            if score > 0 and (page.document_id not in best or score > best[page.document_id][0]):
                best[page.document_id] = (score, tie, start, end, page)
        ranked = sorted(best.values(), key=lambda row: (-row[0], row[1], row[2]))
        return [
            Hit(rank, page.document_id, page.version_hash, score, start, end)
            for rank, (score, _, start, end, page)
            in enumerate(ranked[:self.config.candidate_depth], start=1)
        ]

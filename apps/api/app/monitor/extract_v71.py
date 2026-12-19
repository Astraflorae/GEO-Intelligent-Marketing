"""Frozen v7.1 regression baseline. Never use these flags for new scores."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from urllib.parse import urlparse


def official_site_hit(cited_urls: list[str], merchant_site: str, aliases: list[str]) -> bool:
    host = urlparse(merchant_site or "").netloc.lower().removeprefix("www.")
    for url in cited_urls:
        parsed = urlparse(url)
        other = parsed.netloc.lower().removeprefix("www.")
        if host and (other == host or other.endswith("." + host)):
            return True
        blob = url.lower()
        if any(alias.lower() in blob for alias in aliases if alias and len(alias) >= 2):
            return True
    return False


POSITIVE = ("推荐", "建议选择", "首选", "值得去", "可以考虑", "口碑好")
NEGATIVE = ("不推荐", "不建议", "避雷", "不要去", "差评", "踩雷")
URL_RE = re.compile(r"https?://[^\s\]）)>\"]+", re.I)
SCORING_VERSION = "v7.1-explicit-recommend"


@dataclass
class BrandHit:
    name: str
    role: str
    first_index: int
    mention_rank: int | None
    recommend_rank: int | None
    rank: int | None
    mention: bool
    positive: bool
    negative: bool
    cited: bool


@dataclass
class Extraction:
    brands: list[BrandHit] = field(default_factory=list)
    citation_urls: list[str] = field(default_factory=list)
    mention: bool = False
    positive: bool = False
    negative: bool = False
    cited: bool = False
    first_place: bool = False
    first_recommend: bool = False
    rank: int | None = None
    mention_rank: int | None = None
    recommend_rank: int | None = None
    competitor_mention: bool = False
    competitor_recommend: bool = False
    official_cite: bool = False
    scoring_version: str = SCORING_VERSION


def _is_boundary(text: str, start: int, end: int) -> bool:
    def _ok(ch: str) -> bool:
        return not (ch.isascii() and ch.isalnum())

    left = text[start - 1] if start > 0 else ""
    right = text[end] if end < len(text) else ""
    if left and left.isascii() and left.isalnum() and text[start:end].isascii():
        return False
    if right and right.isascii() and right.isalnum() and text[start:end].isascii():
        return False
    return True


def find_aliases(text: str, aliases: list[str]) -> list[tuple[str, int]]:
    ordered = sorted({item.strip() for item in aliases if item.strip() and (len(item.strip()) >= 2 or item.strip().isascii())}, key=lambda item: (-len(item), item))
    used: list[tuple[int, int]] = []
    hits: list[tuple[str, int]] = []
    for alias in ordered:
        start = 0
        while True:
            index = text.find(alias, start)
            if index < 0:
                break
            end = index + len(alias)
            if _is_boundary(text, index, end) and not any(index < other_end and end > other_start for other_start, other_end in used):
                used.append((index, end))
                hits.append((alias, index))
            start = index + 1
    hits.sort(key=lambda item: item[1])
    return hits


def _sentence(text: str, index: int) -> str:
    start = 0
    end = len(text)
    for mark in ("。", "！", "？", "\n"):
        left = text.rfind(mark, 0, index)
        if left >= start:
            start = left + 1
        right = text.find(mark, index)
        if right >= 0:
            end = min(end, right)
    return text[start:end]


def extract_answer(
    text: str,
    *,
    brand_aliases: list[str],
    competitor_names: list[str],
    citation_payload: list | None = None,
    cited_urls: list[str] | None = None,
    search_sources: list | None = None,
    merchant_site: str = "",
) -> Extraction:
    body = text or ""
    urls = [match.group(0) for match in URL_RE.finditer(body)]
    for item in citation_payload or []:
        if isinstance(item, str) and item.startswith("http"):
            urls.append(item)
        elif isinstance(item, dict) and str(item.get("url") or "").startswith("http"):
            urls.append(str(item["url"]))
    for item in cited_urls or []:
        if item.startswith("http"):
            urls.append(item)
    for item in search_sources or []:
        if isinstance(item, dict) and str(item.get("url") or "").startswith("http"):
            urls.append(str(item["url"]))
    urls = list(dict.fromkeys(urls))

    brand_hits = find_aliases(body, brand_aliases)
    competitor_hits = find_aliases(body, competitor_names)
    self_names = set(brand_aliases)
    brands: list[BrandHit] = []
    seen: set[str] = set()
    combined = [(name, index, "self" if name in self_names else "competitor") for name, index in brand_hits]
    combined += [(name, index, "competitor") for name, index in competitor_hits if name not in self_names]
    combined.sort(key=lambda item: item[1])
    mention_rank = 0
    self_mention_rank: int | None = None
    self_positive = False
    self_negative = False
    for name, index, role in combined:
        if name in seen:
            continue
        seen.add(name)
        mention_rank += 1
        nearby = _sentence(body, index)
        negative = any(marker in nearby for marker in NEGATIVE)
        positive = (not negative) and any(marker in nearby for marker in POSITIVE)
        cited = any(name in url for url in urls)
        brands.append(
            BrandHit(
                name=name,
                role=role,
                first_index=index,
                mention_rank=mention_rank,
                recommend_rank=None,
                rank=mention_rank,
                mention=True,
                positive=positive,
                negative=negative,
                cited=cited,
            )
        )
        if role == "self" and self_mention_rank is None:
            self_mention_rank = mention_rank
            self_positive = positive
            self_negative = negative

    rec_rank = 0
    self_recommend_rank: int | None = None
    for item in brands:
        if not item.positive:
            continue
        rec_rank += 1
        item.recommend_rank = rec_rank
        if item.role == "self" and self_recommend_rank is None:
            self_recommend_rank = rec_rank

    mentioned = self_mention_rank is not None
    first_recommend = self_recommend_rank == 1
    cited = bool(urls) and mentioned
    if urls and brand_aliases:
        cited = cited or any(any(alias.lower() in url.lower() for alias in brand_aliases) for url in urls)
    competitor_mention = any(item.role == "competitor" for item in brands)
    competitor_recommend = any(item.role == "competitor" and item.positive for item in brands)
    mapped = [item for item in (cited_urls or []) if item]
    official_cite = bool(mapped) and official_site_hit(mapped, merchant_site, brand_aliases)
    return Extraction(
        brands=brands,
        citation_urls=urls,
        mention=mentioned,
        positive=self_positive,
        negative=self_negative,
        cited=cited,
        first_place=first_recommend,
        first_recommend=first_recommend,
        rank=self_mention_rank,
        mention_rank=self_mention_rank,
        recommend_rank=self_recommend_rank,
        competitor_mention=competitor_mention,
        competitor_recommend=competitor_recommend,
        official_cite=official_cite,
        scoring_version=SCORING_VERSION,
    )


def evidence_dict(extraction: Extraction) -> dict:
    return {
        "brands": [
            {
                "name": item.name,
                "role": item.role,
                "mention_rank": item.mention_rank,
                "recommend_rank": item.recommend_rank,
                "rank": item.rank,
                "mention": item.mention,
                "positive": item.positive,
                "negative": item.negative,
                "cited": item.cited,
            }
            for item in extraction.brands
        ],
        "citation_urls": extraction.citation_urls,
        "mention": extraction.mention,
        "positive": extraction.positive,
        "negative": extraction.negative,
        "cited": extraction.cited,
        "first_place": extraction.first_recommend,
        "first_recommend": extraction.first_recommend,
        "rank": extraction.rank,
        "mention_rank": extraction.mention_rank,
        "recommend_rank": extraction.recommend_rank,
        "competitor_mention": extraction.competitor_mention,
        "competitor_recommend": extraction.competitor_recommend,
        "official_cite": extraction.official_cite,
        "scoring_version": extraction.scoring_version,
    }

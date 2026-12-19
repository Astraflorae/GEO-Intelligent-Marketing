"""Entity-level monitoring. The frozen paired scorer supplies the local cue rules."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from app.monitor import extract_v71, paired_mentions as cues
from app.monitor.dashscope import citation_host, official_host, official_site_hit

SCORING_VERSION = "v7.2-entity-citations"
_PRAISE = re.compile(
    r"^(?:的|都|均|也|很|非常|比较|有|获得|广受|值得|备受|受到|一致|用户|顾客)*"
    r"(?:(?:口碑|评价|服务|体验|品质|质量|味道|手感|性价比)(?:都|很|非常|比较)?"
    r"(?:好|不错|优秀|出色|高|棒)|好评|满意|很棒|优秀|出色|不错)[。.!;\s]*$"
)
_PRAISE_BEFORE = re.compile(r"(?:口碑好|广受好评|服务好|评价很高)的\s*$")


@dataclass
class BrandHit:
    name: str
    role: str
    first_index: int
    mention_rank: int
    rank: int
    recommend_rank: int | None = None
    mention: bool = True
    positive: bool = False
    positive_sentiment: bool = False
    negative: bool = False
    cited: bool = False


@dataclass
class Extraction:
    brands: list[BrandHit] = field(default_factory=list)
    citation_urls: list[str] = field(default_factory=list)
    mention: bool = False
    positive: bool = False
    positive_sentiment: bool = False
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
    citation_verifiable: bool = True
    scoring_version: str = SCORING_VERSION
    scoring_catalog: dict = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    citation_evidence: dict = field(default_factory=dict)
    legacy_v71: dict = field(default_factory=dict)


def _visible(text: str) -> tuple[str, list[int]]:
    """Mirror paired normalization and keep the original character offsets for review."""
    def replace(pattern, body, offsets):
        parts, positions = [], []
        start = 0
        for match in pattern.finditer(body):
            parts.append(body[start:match.start()] + " ")
            positions.extend(offsets[start:match.start() + 1])
            start = match.end()
        return "".join(parts) + body[start:], positions + offsets[start:]

    body, offsets = replace(cues._URL, text, list(range(len(text))))
    folded = cues._fold(body)
    if len(folded) != len(body):
        expanded = [pos for char, pos in zip(body, offsets) for _ in cues._fold(char)]
        # Combining sequences can contract across code points. Never fabricate their positions.
        offsets = expanded if len(expanded) == len(folded) else [-1] * len(folded)
    body, offsets = replace(cues._CITATION, folded, offsets)
    return body.translate(cues._DECORATION), [
        pos for char, pos in zip(body, offsets) if ord(char) not in cues._DECORATION
    ]


def _events(text: str, targets: set[str], rivals: set[str]):
    body, offsets = _visible(text)
    pattern = cues._pattern(targets | rivals)
    for match in cues._SENTENCE.finditer(body):
        sentence = match[0].strip()
        question = cues._QUESTION.search(sentence)
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        previous = 0
        for split in [*cues._CLAUSE.finditer(sentence), None]:
            end = split.start() if split else len(sentence)
            clause = sentence[previous:end]
            groups = cues._groups(clause, pattern)
            left_end = 0
            for index, group in enumerate(groups):
                left = clause[left_end:group[0].start()].strip()
                left_end = group[-1].end()
                right = clause[left_end:].strip() if index == len(groups) - 1 else ""
                stance = 0 if question else cues._stance(left, right)
                praise = bool(not question and stance >= 0 and not cues._BLOCK.search(left + right)
                              and not cues._COMPARISON.search(left)
                              and (_PRAISE.fullmatch(right) or _PRAISE_BEFORE.search(left)))
                for hit in group:
                    shared = hit[0] in targets and hit[0] in rivals
                    yield (hit[0], offsets[start + previous + hit.start()],
                           0 if shared else stance, praise and not shared, shared)
            if split:
                previous = split.end()


def _legacy(text, aliases, rivals, payload, mapped, sources, site) -> dict:
    try:
        return extract_v71.evidence_dict(extract_v71.extract_answer(
            text, brand_aliases=aliases, competitor_names=rivals, citation_payload=payload,
            cited_urls=mapped, search_sources=sources, merchant_site=site,
        ))
    except (ValueError, AttributeError, TypeError):
        # Historical rows can contain malformed URLs that the old implementation cannot parse.
        return {"scoring_version": extract_v71.SCORING_VERSION, "unavailable": "invalid_input"}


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
    targets, rivals = cues._names(brand_aliases), cues._names(competitor_names)
    display = {cues._fold(name).strip(): name.strip() for name in competitor_names + brand_aliases}
    urls = list(dict.fromkeys(url for url in (cited_urls or []) if citation_host(url)))
    official = official_site_hit(urls, merchant_site, brand_aliases)
    has_url = bool(urls) or any(citation_host(hit[0]) for hit in cues._URL.finditer(body))
    for item in [*(search_sources or []), *(citation_payload or [])]:
        has_url = has_url or bool(citation_host(item.get("url") if isinstance(item, dict) else item))

    result = Extraction(
        citation_urls=urls, cited=bool(urls), official_cite=official,
        scoring_catalog={"aliases": sorted(targets), "competitors": sorted(rivals),
                         "official_host": official_host(merchant_site), "citation_mapping": "source-checked-v1"},
        citation_evidence={"url_present": has_url, "mapped": bool(urls), "official_domain": official,
                           "claim_support": None},
        legacy_v71=_legacy(body, brand_aliases, competitor_names, citation_payload,
                           cited_urls, search_sources, merchant_site),
    )
    entities: dict[str, BrandHit] = {}
    recommendations: dict[str, None] = {}
    for alias, pos, stance, praise, shared in _events(body, targets, rivals):
        # All aliases denote one target. Each configured rival name denotes a distinct entity.
        key = "" if alias in targets else alias
        role = "self" if not key else "competitor"
        if key not in entities:
            rank = len(entities) + 1
            entities[key] = BrandHit(display[alias], role, pos, rank, rank, cited=official and not key)
        hit = entities[key]
        result.competitor_mention |= alias in rivals
        hit.negative |= stance < 0
        hit.positive_sentiment |= praise
        if stance > 0:
            recommendations.setdefault(key, None)
        result.events.append({
            "name": display[alias], "role": "shared" if shared else role, "first_index": pos,
            "stance": {1: "recommend", 0: "mention", -1: "negative"}[stance],
            "positive_sentiment": praise, "mention_rank": hit.mention_rank,
        })
    rank = 0
    for key in recommendations:
        hit = entities[key]
        if not hit.negative:
            rank += 1
            hit.positive = True
            hit.recommend_rank = rank
            result.competitor_recommend |= hit.role == "competitor"
    result.brands = list(entities.values())
    if target := entities.get(""):
        result.mention = True
        result.positive = target.positive
        result.positive_sentiment = target.positive_sentiment
        result.negative = target.negative
        result.rank = result.mention_rank = target.mention_rank
        result.recommend_rank = target.recommend_rank
        result.first_place = result.first_recommend = target.recommend_rank == 1
    return result


def evidence_dict(extraction: Extraction) -> dict:
    return asdict(extraction)

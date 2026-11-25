"""Visibility metrics. Failed requests are excluded from recommend denominators."""

from __future__ import annotations

from collections.abc import Iterable

# visibility_score = 100 * (
#   0.25 * mention_rate
# + 0.30 * recommend_rate
# + 0.20 * first_place_rate
# + 0.15 * citation_rate
# + 0.10 * (1 - competitor_recommend_rate)
# )
# All rates use valid_n = count(status == succeeded) only.
WEIGHTS = {
    "mention": 0.25,
    "recommend": 0.30,
    "first_place": 0.20,
    "citation": 0.15,
    "competitor_gap": 0.10,
}

SUCCESS = "succeeded"


def _rate(numer: int, denom: int) -> float | None:
    if denom <= 0:
        return None
    return round(numer / denom, 4)


def summarize(runs: Iterable[dict]) -> dict:
    rows = list(runs)
    total = len(rows)
    succeeded = [row for row in rows if row.get("status") == SUCCESS]
    valid_n = len(succeeded)
    failed_n = sum(1 for row in rows if row.get("status") in {"failed", "unconfigured", "cancelled"})
    mention_n = sum(1 for row in succeeded if row.get("mention"))
    recommend_n = sum(1 for row in succeeded if row.get("positive"))
    negative_n = sum(1 for row in succeeded if row.get("negative"))
    first_n = sum(1 for row in succeeded if row.get("first_place"))
    cite_n = sum(1 for row in succeeded if row.get("cited"))
    competitor_m = sum(1 for row in succeeded if row.get("competitor_mention"))
    competitor_r = sum(1 for row in succeeded if row.get("competitor_recommend"))
    ranks = [int(row["rank"]) for row in succeeded if row.get("rank")]
    avg_rank = round(sum(ranks) / len(ranks), 3) if ranks else None
    mention_rate = _rate(mention_n, valid_n)
    recommend_rate = _rate(recommend_n, valid_n)
    first_rate = _rate(first_n, valid_n)
    citation_rate = _rate(cite_n, valid_n)
    competitor_mention_rate = _rate(competitor_m, valid_n)
    competitor_recommend_rate = _rate(competitor_r, valid_n)
    visibility = None
    if valid_n:
        visibility = round(
            100
            * (
                WEIGHTS["mention"] * (mention_rate or 0)
                + WEIGHTS["recommend"] * (recommend_rate or 0)
                + WEIGHTS["first_place"] * (first_rate or 0)
                + WEIGHTS["citation"] * (citation_rate or 0)
                + WEIGHTS["competitor_gap"] * (1 - (competitor_recommend_rate or 0))
            ),
            2,
        )
    return {
        "total": total,
        "valid_n": valid_n,
        "failed_n": failed_n,
        "success_rate": _rate(valid_n, total) if total else None,
        "mention_n": mention_n,
        "recommend_n": recommend_n,
        "negative_n": negative_n,
        "first_place_n": first_n,
        "citation_n": cite_n,
        "mention_rate": mention_rate,
        "recommend_rate": recommend_rate,
        "negative_rate": _rate(negative_n, valid_n),
        "first_place_rate": first_rate,
        "citation_rate": citation_rate,
        "avg_rank": avg_rank,
        "competitor_mention_rate": competitor_mention_rate,
        "competitor_recommend_rate": competitor_recommend_rate,
        "visibility_score": visibility,
        "weights": WEIGHTS,
        "note": "valid_n 仅计 succeeded。失败/未配置/取消不计入未推荐。提及≠正向推荐≠负向≠引用。",
    }

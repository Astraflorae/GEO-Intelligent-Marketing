"""Visibility metrics. Failed requests are excluded. Web and offline are never mixed."""

from __future__ import annotations

from collections.abc import Iterable

# visibility_score = 100 * (
#   0.25 * mention_rate
# + 0.30 * recommend_rate
# + 0.20 * first_place_rate
# + 0.15 * official_cite_rate
# + 0.10 * (1 - competitor_recommend_rate)
# )
# All rates use valid_n = count(status == succeeded) only, within one slice.
WEIGHTS = {
    "mention": 0.25,
    "recommend": 0.30,
    "first_place": 0.20,
    "official_cite": 0.15,
    "competitor_gap": 0.10,
}

SUCCESS = "succeeded"


def _rate(numer: int, denom: int) -> float | None:
    if denom <= 0:
        return None
    return round(numer / denom, 4)


def _slice(rows: list[dict], *, web_search: bool | None) -> list[dict]:
    if web_search is None:
        return rows
    return [row for row in rows if bool(row.get("web_search")) is web_search]


def summarize_slice(runs: Iterable[dict]) -> dict:
    rows = list(runs)
    total = len(rows)
    succeeded = [row for row in rows if row.get("status") == SUCCESS]
    valid_n = len(succeeded)
    failed_n = sum(1 for row in rows if row.get("status") in {"failed", "unconfigured", "cancelled"})
    incomplete_n = sum(1 for row in rows if row.get("status") in {"queued", "running"})
    mention_n = sum(1 for row in succeeded if row.get("mention"))
    recommend_n = sum(1 for row in succeeded if row.get("positive"))
    negative_n = sum(1 for row in succeeded if row.get("negative"))
    first_n = sum(1 for row in succeeded if row.get("first_place"))
    cite_n = sum(1 for row in succeeded if row.get("cited"))
    official_n = sum(1 for row in succeeded if row.get("official_cite"))
    competitor_m = sum(1 for row in succeeded if row.get("competitor_mention"))
    competitor_r = sum(1 for row in succeeded if row.get("competitor_recommend"))
    ranks = [int(row["rank"]) for row in succeeded if row.get("rank")]
    avg_rank = round(sum(ranks) / len(ranks), 3) if ranks else None
    mention_rate = _rate(mention_n, valid_n)
    recommend_rate = _rate(recommend_n, valid_n)
    first_rate = _rate(first_n, valid_n)
    citation_rate = _rate(cite_n, valid_n)
    official_cite_rate = _rate(official_n, valid_n)
    competitor_mention_rate = _rate(competitor_m, valid_n)
    competitor_recommend_rate = _rate(competitor_r, valid_n)
    visibility = None
    parts = None
    if valid_n:
        mention_term = WEIGHTS["mention"] * (mention_rate or 0)
        recommend_term = WEIGHTS["recommend"] * (recommend_rate or 0)
        first_term = WEIGHTS["first_place"] * (first_rate or 0)
        official_term = WEIGHTS["official_cite"] * (official_cite_rate or 0)
        gap_term = WEIGHTS["competitor_gap"] * (1 - (competitor_recommend_rate or 0))
        visibility = round(100 * (mention_term + recommend_term + first_term + official_term + gap_term), 2)
        parts = {
            "mention": round(100 * mention_term, 2),
            "recommend": round(100 * recommend_term, 2),
            "first_place": round(100 * first_term, 2),
            "official_cite": round(100 * official_term, 2),
            "competitor_gap": round(100 * gap_term, 2),
        }
    family_organic = [row for row in succeeded if row.get("family") == "organic"]
    family_brand = [row for row in succeeded if row.get("family") == "brand_direct"]
    return {
        "total": total,
        "valid_n": valid_n,
        "failed_n": failed_n,
        "incomplete_n": incomplete_n,
        "success_rate": _rate(valid_n, total) if total else None,
        "mention_n": mention_n,
        "recommend_n": recommend_n,
        "negative_n": negative_n,
        "first_place_n": first_n,
        "citation_n": cite_n,
        "official_cite_n": official_n,
        "mention_rate": mention_rate,
        "recommend_rate": recommend_rate,
        "negative_rate": _rate(negative_n, valid_n),
        "first_place_rate": first_rate,
        "citation_rate": citation_rate,
        "official_cite_rate": official_cite_rate,
        "avg_rank": avg_rank,
        "competitor_mention_rate": competitor_mention_rate,
        "competitor_recommend_rate": competitor_recommend_rate,
        "visibility_score": visibility,
        "visibility_explain": None
        if visibility is None
        else (
            f"可见性 {visibility} = 100×(0.25×提及{mention_rate} + 0.30×推荐{recommend_rate} + "
            f"0.20×首位{first_rate} + 0.15×官方引用{official_cite_rate} + 0.10×(1−竞品推荐{competitor_recommend_rate or 0}))。"
            f" 分项：{parts}。分母 valid_n={valid_n}，不含失败/取消/未完成。"
        ),
        "weights": WEIGHTS,
        "organic_valid_n": len(family_organic),
        "brand_direct_valid_n": len(family_brand),
        "note": "valid_n 仅计 succeeded。失败/未配置/取消/未完成不计入未推荐。提及≠正向推荐≠负向≠官方引用。检索来源≠角标引用。品牌直问与自然问句分开计数。",
    }


def summarize(runs: Iterable[dict]) -> dict:
    rows = list(runs)
    web = summarize_slice(_slice(rows, web_search=True))
    offline = summarize_slice(_slice(rows, web_search=False))
    return {
        "web": web,
        "offline": offline,
        "mixed": False,
        "empty": web["valid_n"] == 0 and offline["valid_n"] == 0,
        "valid_n": web["valid_n"],
        "failed_n": web["failed_n"],
        "recommend_n": web["recommend_n"],
        "mention_n": web["mention_n"],
        "total": len(rows),
        "mention_rate": web["mention_rate"],
        "recommend_rate": web["recommend_rate"],
        "first_place_rate": web["first_place_rate"],
        "citation_rate": web["citation_rate"],
        "official_cite_rate": web["official_cite_rate"],
        "competitor_mention_rate": web["competitor_mention_rate"],
        "competitor_recommend_rate": web["competitor_recommend_rate"],
        "visibility_score": web["visibility_score"],
        "visibility_explain": web.get("visibility_explain"),
        "success_rate": web["success_rate"],
        "avg_rank": web["avg_rank"],
        "weights": WEIGHTS,
        "organic_valid_n": web.get("organic_valid_n"),
        "brand_direct_valid_n": web.get("brand_direct_valid_n"),
        "note": "顶层指标只计 web_search=true。离线对照在 offline，从不与联网混算。检索来源≠引用。",
    }

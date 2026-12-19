"""Visibility metrics. Failed requests are excluded. Web and offline are never mixed."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable

from app.monitor.comparability import catalog_key, citation_verifiable, scoring_version, report as comparability_report
from app.monitor.dashscope import citation_host
from app.monitor.extract import SCORING_VERSION

# visibility_score = 100 * (
#   0.25 * mention_rate
# + 0.30 * recommend_rate
# + 0.20 * first_recommend_rate
# + 0.15 * official_cite_rate
# + 0.10 * competitor_gap
# )
# competitor_gap = (1 - competitor_recommend_rate) only when mention_n > 0.
# Zero target exposure (mention_n=0) must not get free gap points from competitor_recommend=0.
# All score terms use valid_n = count(status == succeeded) only, within one slice.
# Positive sentiment is descriptive and requires a recorded boolean.
# first_recommend_rate ≤ recommend_rate ≤ mention_rate (same denominator).
WEIGHTS = {
    "mention": 0.25,
    "recommend": 0.30,
    "first_recommend": 0.20,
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


def _is_recommend(row: dict) -> bool:
    return bool(row.get("mention") and row.get("positive"))


def _is_first_recommend(row: dict) -> bool:
    if not _is_recommend(row):
        return False
    if row.get("first_recommend") is True:
        return True
    if row.get("first_recommend") is False:
        return False
    return bool(row.get("first_place")) and bool(row.get("positive"))


def _versions(succeeded: list[dict]) -> dict:
    counts = Counter(scoring_version(row) or "unknown" for row in succeeded)
    mixed = len(counts) > 1
    return {
        "scoring_version": "mixed" if mixed else next(iter(counts), None),
        "scoring_versions": dict(sorted(counts.items())),
        "legacy_n": len(succeeded) - counts[SCORING_VERSION],
        "mixed_versions": mixed,
    }


def summarize_slice(runs: Iterable[dict]) -> dict:
    rows = list(runs)
    total = len(rows)
    succeeded = [row for row in rows if row.get("status") == SUCCESS]
    valid_n = len(succeeded)
    versions = _versions(succeeded)
    version = versions["scoring_version"]
    sentiments = [row["positive_sentiment"] for row in succeeded if type(row.get("positive_sentiment")) is bool]
    sentiment_n = sum(sentiments)
    failed_n = sum(1 for row in rows if row.get("status") in {"failed", "unconfigured", "cancelled"})
    incomplete_n = sum(1 for row in rows if row.get("status") in {"queued", "running"})
    mention_n = sum(1 for row in succeeded if row.get("mention"))
    recommend_n = sum(1 for row in succeeded if _is_recommend(row))
    negative_n = sum(1 for row in succeeded if row.get("negative"))
    first_n = sum(1 for row in succeeded if _is_first_recommend(row))
    invalid_flags = sum(1 for row in succeeded if
                        (row.get("positive") and not row.get("mention")) or
                        (row.get("first_recommend") and not _is_recommend(row)))
    traceable = [row for row in succeeded if citation_verifiable(row)]
    citation_valid_n = len(traceable)
    cite_n = sum(1 for row in traceable if row.get("cited"))
    official_n = sum(1 for row in traceable if row.get("official_cite"))
    competitor_m = sum(1 for row in succeeded if row.get("competitor_mention"))
    competitor_r = sum(1 for row in succeeded if row.get("competitor_recommend"))
    ranks = [int(row["rank"]) for row in succeeded if row.get("rank")]
    avg_rank = round(sum(ranks) / len(ranks), 3) if ranks else None
    mention_rate = _rate(mention_n, valid_n)
    recommend_rate = _rate(recommend_n, valid_n)
    first_rate = _rate(first_n, valid_n)
    citation_rate = _rate(cite_n, citation_valid_n)
    official_cite_rate = _rate(official_n, citation_valid_n)
    competitor_mention_rate = _rate(competitor_m, valid_n)
    competitor_recommend_rate = _rate(competitor_r, valid_n)
    visibility = None
    parts = None
    if valid_n and not versions["mixed_versions"] and citation_valid_n == valid_n:
        mention_term = WEIGHTS["mention"] * (mention_rate or 0)
        recommend_term = WEIGHTS["recommend"] * (recommend_rate or 0)
        first_term = WEIGHTS["first_recommend"] * (first_rate or 0)
        official_term = WEIGHTS["official_cite"] * (official_cite_rate or 0)
        if mention_n == 0:
            gap_term = 0.0
        else:
            gap_term = WEIGHTS["competitor_gap"] * (1 - (competitor_recommend_rate or 0))
        visibility = round(100 * (mention_term + recommend_term + first_term + official_term + gap_term), 2)
        parts = {
            "mention": round(100 * mention_term, 2),
            "recommend": round(100 * recommend_term, 2),
            "first_recommend": round(100 * first_term, 2),
            "official_cite": round(100 * official_term, 2),
            "competitor_gap": round(100 * gap_term, 2),
        }
    family_organic = [row for row in succeeded if row.get("family") == "organic"]
    family_brand = [row for row in succeeded if row.get("family") == "brand_direct"]
    latencies = [int(row["latency_ms"]) for row in succeeded if row.get("latency_ms")]
    costs = [float(row["cost_cny"]) for row in succeeded if row.get("cost_cny") is not None]
    estimated = [float((row.get("cost") or {}).get("estimated_cny") or 0) for row in rows]
    web_ok = sum(1 for row in succeeded if row.get("web_search") and row.get("search_executed"))
    web_req = sum(1 for row in rows if row.get("search_requested") or row.get("web_search"))
    return {
        **versions,
        "total": total,
        "valid_n": valid_n,
        "failed_n": failed_n,
        "incomplete_n": incomplete_n,
        "inconsistent_recommendation_n": invalid_flags,
        "success_rate": _rate(valid_n, total) if total else None,
        "mention_n": mention_n,
        "recommend_n": recommend_n,
        "positive_sentiment_n": sentiment_n,
        "positive_sentiment_valid_n": len(sentiments),
        "positive_sentiment_rate": _rate(sentiment_n, len(sentiments)),
        "negative_n": negative_n,
        "first_place_n": first_n,
        "first_recommend_n": first_n,
        "citation_n": cite_n,
        "citation_valid_n": citation_valid_n,
        "citation_unverified_n": valid_n - citation_valid_n,
        "official_cite_n": official_n,
        "mention_rate": mention_rate,
        "recommend_rate": recommend_rate,
        "negative_rate": _rate(negative_n, valid_n),
        "first_place_rate": first_rate,
        "first_recommend_rate": first_rate,
        "citation_rate": citation_rate,
        "official_cite_rate": official_cite_rate,
        "avg_rank": avg_rank,
        "competitor_mention_rate": competitor_mention_rate,
        "competitor_recommend_rate": competitor_recommend_rate,
        "competitor_recommend_n": competitor_r,
        "competitor_gap_n": valid_n - competitor_r if mention_n else 0,
        "visibility_score": visibility,
        "visibility_parts": parts,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "actual_cost_cny": round(sum(costs), 4) if costs else 0,
        "estimated_cost_cny": round(sum(estimated), 4) if estimated else 0,
        "web_search_success_rate": _rate(web_ok, web_req) if web_req else None,
        "visibility_explain": ("部分旧回答无法核对引用，暂停综合评分和趋势比较。"
                               if citation_valid_n < valid_n else
                               "成功回答使用了不同计分版本，仅列示历史统计，暂停综合评分和趋势比较。"
                               if versions["mixed_versions"] else None)
        if visibility is None
        else (
            f"可见性 {visibility} = 100×(0.25×提及{mention_rate} + 0.30×推荐{recommend_rate} + "
            f"0.20×首位推荐{first_rate} + 0.15×官方引用{official_cite_rate} + "
            f"0.10×竞品空隙{0 if mention_n == 0 else round(1 - (competitor_recommend_rate or 0), 4)})。"
            f" 分项：{parts}。分母 valid_n={valid_n}，不含失败/取消/未完成。"
            f" 首位推荐≠首次提及。目标零曝光时竞品推荐=0 不加分。算法 {version}。"
        ),
        "weights": WEIGHTS,
        "organic_valid_n": len(family_organic),
        "brand_direct_valid_n": len(family_brand),
        "note": "valid_n 仅计成功回答。正向评价另按有此字段的成功回答计算。历史旧版的推荐与引用判定较宽，混合版本仅供查阅。",
    }


def summarize(runs: Iterable[dict], *, scope: dict | None = None) -> dict:
    rows = list(runs)
    web = summarize_slice(_slice(rows, web_search=True))
    offline = summarize_slice(_slice(rows, web_search=False))
    payload = {
        "web": web,
        "offline": offline,
        "mixed": False,
        "empty": web["valid_n"] == 0 and offline["valid_n"] == 0,
        "valid_n": web["valid_n"],
        "failed_n": web["failed_n"],
        "recommend_n": web["recommend_n"],
        "positive_sentiment_n": web["positive_sentiment_n"],
        "positive_sentiment_valid_n": web["positive_sentiment_valid_n"],
        "positive_sentiment_rate": web["positive_sentiment_rate"],
        "mention_n": web["mention_n"],
        "total": len(rows),
        "mention_rate": web["mention_rate"],
        "recommend_rate": web["recommend_rate"],
        "first_place_rate": web["first_recommend_rate"],
        "first_recommend_rate": web["first_recommend_rate"],
        "citation_rate": web["citation_rate"],
        "citation_valid_n": web["citation_valid_n"],
        "citation_unverified_n": web["citation_unverified_n"],
        "official_cite_rate": web["official_cite_rate"],
        "competitor_mention_rate": web["competitor_mention_rate"],
        "competitor_recommend_rate": web["competitor_recommend_rate"],
        "visibility_score": web["visibility_score"],
        "visibility_explain": web.get("visibility_explain"),
        "success_rate": web["success_rate"],
        "avg_rank": web["avg_rank"],
        "avg_latency_ms": web.get("avg_latency_ms"),
        "actual_cost_cny": web.get("actual_cost_cny"),
        "estimated_cost_cny": web.get("estimated_cost_cny"),
        "web_search_success_rate": web.get("web_search_success_rate"),
        "weights": WEIGHTS,
        "scoring_version": web["scoring_version"],
        "scoring_versions": web["scoring_versions"],
        "legacy_n": web["legacy_n"],
        "mixed_versions": web["mixed_versions"],
        "organic_valid_n": web.get("organic_valid_n"),
        "brand_direct_valid_n": web.get("brand_direct_valid_n"),
        "note": "顶层指标只计联网请求，离线对照单列。历史旧版的推荐与引用判定较宽，混合版本仅供查阅。",
    }
    by_platform: dict[str, list] = defaultdict(list)
    for row in _slice(rows, web_search=True):
        by_platform[str(row.get("platform") or "unknown")].append(row)
    payload["platforms"] = {key: summarize_slice(value) for key, value in by_platform.items()}
    if scope:
        payload["scope"] = scope
    return payload


def paired_compare(runs: Iterable[dict], left: str = "qwen-web-search", right: str = "doubao-web-search") -> dict:
    buckets: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    eligible = 0
    for row in runs:
        platform = str(row.get("platform") or "")
        if platform not in {left, right}:
            continue
        eligible += 1
        if left == right or row.get("status") != SUCCESS:
            continue
        if platform.endswith("-web-search") and not row.get("web_search"):
            continue
        if platform.endswith("-chat") and row.get("web_search"):
            continue
        key = str(row.get("official_question_id") or row.get("question_id") or row.get("prompt_text") or "")
        if not key:
            continue
        group = (row.get("merchant_id"), row.get("batch_id"), key, row.get("prompt_text"))
        buckets[group][platform].append(row)
    pairs = []
    scoring_excluded = 0
    left_rows, right_rows = [], []
    for plats in buckets.values():
        # Multiple successful repetitions without a trial identifier cannot be paired unambiguously.
        if len(plats[left]) != 1 or len(plats[right]) != 1:
            continue
        a, b = plats[left][0], plats[right][0]
        if (scoring_version(a) != scoring_version(b) or catalog_key(a) != catalog_key(b)
                or not citation_verifiable(a) or not citation_verifiable(b)):
            scoring_excluded += 1
            continue
        left_rows.append(a)
        right_rows.append(b)
        pairs.append(
            {
                "merchant_id": a.get("merchant_id"),
                "batch_id": a.get("batch_id"),
                "question_id": a.get("question_id") or b.get("question_id"),
                "prompt_text": a.get("prompt_text") or b.get("prompt_text"),
                "family": a.get("family") or b.get("family"),
                left: {
                    "answer": a.get("answer"),
                    "mention": a.get("mention"),
                    "positive": _is_recommend(a),
                    "positive_sentiment": a.get("positive_sentiment"),
                    "scoring_version": scoring_version(a) or "unknown",
                    "cited": a.get("cited"),
                    "first_recommend": _is_first_recommend(a),
                    "official_cite": a.get("official_cite"),
                    "rank": a.get("rank"),
                    "search_executed": a.get("search_executed"),
                    "search_call_count": a.get("search_call_count"),
                    "cited_urls": a.get("cited_urls") or [],
                    "search_sources": a.get("search_sources") or [],
                    "latency_ms": a.get("latency_ms"),
                    "cost_cny": a.get("cost_cny"),
                    "model": a.get("model"),
                },
                right: {
                    "answer": b.get("answer"),
                    "mention": b.get("mention"),
                    "positive": _is_recommend(b),
                    "positive_sentiment": b.get("positive_sentiment"),
                    "scoring_version": scoring_version(b) or "unknown",
                    "cited": b.get("cited"),
                    "first_recommend": _is_first_recommend(b),
                    "official_cite": b.get("official_cite"),
                    "rank": b.get("rank"),
                    "search_executed": b.get("search_executed"),
                    "search_call_count": b.get("search_call_count"),
                    "cited_urls": b.get("cited_urls") or [],
                    "search_sources": b.get("search_sources") or [],
                    "latency_ms": b.get("latency_ms"),
                    "cost_cny": b.get("cost_cny"),
                    "model": b.get("model"),
                },
            }
        )
    return {
        "left": left,
        "right": right,
        "paired_n": len(pairs),
        "excluded_n": eligible - 2 * len(pairs),
        "pairs": pairs,
        "left_metrics": summarize_slice(left_rows),
        "right_metrics": summarize_slice(right_rows),
        "empty": len(pairs) == 0,
        "note": ("按同商家、同批次、同题配对。两边均需唯一成功回答。"
                 f"因版本、商家配置不同或引用缺失排除 {scoring_excluded} 对。"
                 "版本未知或汇总跨版本时仅供查阅。"),
    }


def _day(row: dict) -> str:
    stamp = str(row.get("finished_at") or row.get("created_at") or "")
    return stamp[:10] if stamp else ""


def chart_payload(runs: Iterable[dict], *, merchant_scoped: bool = True) -> dict:
    rows = list(runs)
    web_rows = _slice(rows, web_search=True)
    succeeded = [row for row in web_rows if row.get("status") == SUCCESS]
    comparability = comparability_report(web_rows, merchant_scoped=merchant_scoped)
    by_day: dict[str, list] = defaultdict(list)
    for row in succeeded:
        day = _day(row)
        if day:
            by_day[day].append(row)
    days = sorted(by_day)
    sparse = len(days) < 3
    merge_days = merchant_scoped and comparability["kind"] == "single" and not comparability["reasons"]
    trends = []
    if merge_days or (merchant_scoped and comparability["kind"] == "single" and comparability["comparable"]):
        for day in days:
            slice_rows = by_day[day]
            web = summarize_slice([row for row in slice_rows if row.get("web_search")])
            trends.append(
                {
                    "date": day,
                    "valid_n": web["valid_n"],
                    "mention": web["mention_rate"],
                    "recommend": web["recommend_rate"],
                    "first_recommend": web["first_recommend_rate"],
                    "official_cite": web["official_cite_rate"],
                    "visibility": web["visibility_score"],
                }
            )
    elif (merchant_scoped and comparability["kind"] == "single" and len(days) == 1
          and not _versions(succeeded)["mixed_versions"]):
        slice_rows = by_day[days[0]]
        web = summarize_slice([row for row in slice_rows if row.get("web_search")])
        trends.append(
            {
                "date": days[0],
                "valid_n": web["valid_n"],
                "mention": web["mention_rate"],
                "recommend": web["recommend_rate"],
                "first_recommend": web["first_recommend_rate"],
                "official_cite": web["official_cite_rate"],
                "visibility": web["visibility_score"],
            }
        )
    platforms: dict[str, list] = defaultdict(list)
    families: dict[str, list] = defaultdict(list)
    for row in web_rows:
        platforms[str(row.get("platform") or "unknown")].append(row)
        families[str(row.get("family") or "unspecified")].append(row)
    domains = Counter()
    source_domains = Counter()
    for row in succeeded:
        for url in (row.get("cited_urls") or []) if citation_verifiable(row) else []:
            host = citation_host(url)
            if host:
                domains[host] += 1
        for item in row.get("search_sources") or []:
            url = item.get("url") if isinstance(item, dict) else item
            host = citation_host(url)
            if host:
                source_domains[host] += 1
    web_n = len(succeeded)
    offline_n = sum(1 for row in rows if row.get("status") == SUCCESS and not row.get("web_search"))
    status_counts = Counter(str(row.get("status") or "") for row in rows)
    funnel_web = summarize_slice([row for row in rows if row.get("web_search")])
    if not comparability["draw_trend"]:
        if comparability["reasons"]:
            sparse_note = comparability["reasons"][0]
        elif sparse:
            sparse_note = "监测天数不足 3 天，不绘制趋势坐标。"
        else:
            sparse_note = "题库、平台、商家或统计口径无法对齐，不能直接比较。"
    else:
        sparse_note = ""
    return {
        **_versions(succeeded),
        "sparse": sparse,
        "sparse_note": sparse_note,
        "comparable": comparability["comparable"],
        "draw_trend": comparability["draw_trend"],
        "comparability_reasons": comparability["reasons"],
        "comparability_kind": comparability["kind"],
        "trends": trends,
        "platforms": {key: summarize_slice(value) for key, value in platforms.items()},
        "question_families": {key: summarize_slice(value) for key, value in families.items()},
        "citation_domains": [{"domain": key, "n": n} for key, n in domains.most_common(12)],
        "source_domains": [{"domain": key, "n": n} for key, n in source_domains.most_common(12)],
        "web_vs_offline": {"web_valid_n": web_n, "offline_valid_n": offline_n},
        "funnel": {
            "valid_n": funnel_web["valid_n"],
            "citation_valid_n": funnel_web["citation_valid_n"],
            "mention_n": funnel_web["mention_n"],
            "recommend_n": funnel_web["recommend_n"],
            "first_recommend_n": funnel_web["first_recommend_n"],
            "official_cite_n": funnel_web["official_cite_n"],
        },
        "outcomes": dict(status_counts),
        "latency": {
            "avg_ms": funnel_web.get("avg_latency_ms"),
            "actual_cost_cny": funnel_web.get("actual_cost_cny"),
        },
        "empty": not web_n and not offline_n,
    }

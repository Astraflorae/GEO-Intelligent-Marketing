"""Offline regression fixtures for operational monitoring, independent of paid adapters."""

from types import SimpleNamespace

import pytest

from app.models import MonitorRun
from app.monitor import extract_v71
from app.monitor.adapters import AdapterResult
from app.monitor.comparability import align
from app.monitor.dashscope import cited_from_answer, official_site_hit
from app.monitor.evals import summarize_eval_kinds
from app.monitor.extract import SCORING_VERSION, evidence_dict, extract_answer
from app.monitor.metrics import chart_payload, paired_compare, summarize
from app.monitor.paired_mentions import score_mentions
from app.monitor.routes import _run_out
from app.monitor.service import apply_extraction, recompute_run_from_saved


TARGETS = ["松涧小厨", "松涧", "ABC", "M650", "同名店"]
RIVALS = ["白瓷小馆", "松涧食堂", "M650L", "同名店"]
SITE = "https://www.official.test/about"


def _extract(answer, **kwargs):
    return extract_answer(answer, brand_aliases=TARGETS, competitor_names=RIVALS, merchant_site=SITE, **kwargs)


def _row(answer="松涧小厨口碑好。", **kwargs):
    row = dict(merchant_id="m1", batch_id="b1", question_id="q1", prompt_text="附近有哪些餐馆？",
               platform="qwen-web-search", model="qwen", web_search=True, status="succeeded",
               created_at="2026-12-01", answer=answer, **evidence_dict(_extract(answer)))
    row.update(kwargs)
    return row


@pytest.mark.parametrize("answer,expected", [
    ("松涧小厨位置较远，更推荐白瓷小馆。", (True, False, True)),
    ("松涧小厨很近。推荐松涧。", (True, True, False)),
    ("不推荐松涧小厨，推荐白瓷小馆。", (True, False, True)),
    ("推荐松涧小厨。不建议去松涧。", (True, False, False)),
    ("推荐白瓷小馆和松涧。不推荐松涧食堂。", (True, True, True)),
    ("推荐松涧食堂，M650L 值得购买。", (False, False, True)),
    ("推荐同名店。", (True, False, False)),
    ("推荐 **ａｂＣ**[1]。", (True, True, False)),
    ("推荐 M650 吗？", (True, False, False)),
    ("推荐 M650PRO 和 xabc。https://example.test/松涧", (False, False, False)),
    ("松涧小厨口碑好。", (True, False, False)),
    ("推荐白瓷小馆而非松涧。", (True, False, True)),
    ("推荐：\n1. 推荐松涧小厨[1]\n   - 不建议去白瓷小馆。", (True, True, False)),
])
def test_entity_flags_track_frozen_paired_rules(answer, expected):
    result = _extract(answer)
    flags = result.mention, result.positive, result.competitor_recommend
    assert flags == expected
    assert dict(zip(("mention", "recommend", "competitor"), flags)) == score_mentions(answer, TARGETS, RIVALS)
    assert result.first_recommend <= result.positive <= result.mention


def test_rank_by_first_endorsement_across_aliases_with_later_veto():
    answer = "松涧小厨很近。推荐白瓷小馆，再推荐松涧。推荐 ABC。"
    result = _extract(answer)
    assert result.mention_rank == 1 and result.recommend_rank == 2
    assert result.positive and not result.first_recommend and len(result.brands) == 2
    assert [answer[item["first_index"]:] for item in result.events][-2:] == ["松涧。推荐 ABC。", "ABC。"]
    assert result.legacy_v71["scoring_version"] == extract_v71.SCORING_VERSION
    assert result.legacy_v71["positive"] is False
    veto = _extract(answer + "不推荐白瓷小馆。")
    assert veto.first_recommend and veto.recommend_rank == 1
    assert not veto.competitor_recommend


@pytest.mark.parametrize("answer,mapped,before,after", [
    ("松涧小厨位置较远，更推荐白瓷小馆。", [], 75, 25),
    ("松涧小厨口碑好。", [], 85, 35),
    ("松涧小厨很近。推荐松涧小厨。", [], 35, 85),
    ("松涧小厨在附近[1]。", ["https://third.test/reviews?ref=abc"], 50, 35),
])
def test_reported_single_answer_examples(answer, mapped, before, after):
    evidence = evidence_dict(_extract(answer, cited_urls=mapped))
    for flags, expected in [(evidence["legacy_v71"], before), (evidence, after)]:
        metrics = summarize([dict(flags, status="succeeded", web_search=True)])
        assert metrics["visibility_score"] == expected


def test_attitude_is_independent_of_recommendation_and_cannot_be_borrowed():
    appraisal = _extract("松涧小厨口碑好，推荐白瓷小馆。")
    assert appraisal.positive_sentiment and not appraisal.positive
    assert not appraisal.first_recommend
    assert appraisal.legacy_v71["positive"] and appraisal.legacy_v71["first_recommend"]
    assert _extract("M650 手感不错。").positive_sentiment
    for text in ("推荐松涧。", "松涧口碑不好。", "松涧口碑好吗？", "松涧很近，白瓷小馆口碑好。"):
        assert not _extract(text).positive_sentiment
    assert summarize([_row()])["visibility_score"] == 35


def test_search_pool_body_and_raw_annotations_are_not_mapped_citations():
    result = _extract("松涧小厨在附近。https://official.test", citation_payload=[{"url": SITE}],
                      search_sources=[{"url": SITE}], cited_urls=[])
    assert result.citation_evidence == dict(url_present=True, mapped=False, official_domain=False, claim_support=None)
    assert not result.cited and not result.official_cite and not result.citation_urls
    assert result.legacy_v71["cited"]
    review = "https://third.test/reviews?ref=abc"
    mapped = _extract("松涧小厨在附近[1]。", cited_urls=[review, review])
    assert mapped.cited and not mapped.official_cite and mapped.citation_urls == [review]
    assert mapped.legacy_v71["official_cite"]
    without_target = _extract("详见说明[1]。", cited_urls=[SITE])
    assert not without_target.mention and without_target.cited and without_target.official_cite
    assert without_target.citation_evidence["claim_support"] is None


def test_official_match_requires_valid_configured_http_host_and_unambiguous_marker():
    assert official_site_hit(["https://Menu.OFFICIAL.test.:8443/abc"], SITE, [])
    assert official_site_hit(["https://official.test"], "www.official.test", [])
    assert official_site_hit(["https://例子.测试"], "https://xn--fsqu00a.xn--0zwm56d", [])
    assert not official_site_hit([SITE], "", ["official"])
    assert not official_site_hit(["https://e.test/official.test", "https://official.test.e.test"], SITE, ["official"])
    for url in ("ftp://official.test/", "https://usr@official.test/", "https://[", "https://official.test:99999",
                "https://e.test\\@official.test", "https://official.test /", 5, None):
        assert not _extract("松涧。", cited_urls=[url]).cited
    sources = [dict(index=1, url=SITE), dict(index=2, url="https://other.test")]
    assert cited_from_answer("见[ref_1][1]。", sources + [sources[0]]) == [SITE]
    assert not cited_from_answer("见[1]。", sources + [dict(index=1, url="https://other.test")])


def test_mixed_versions_expose_historical_denominators_without_merging_scores():
    old = _row(scoring_version=extract_v71.SCORING_VERSION)
    old.pop("positive_sentiment")
    historical = summarize([old])
    assert historical["scoring_version"] == extract_v71.SCORING_VERSION
    assert historical["positive_sentiment_rate"] is None
    assert historical["positive_sentiment_valid_n"] == 0
    assert SCORING_VERSION not in historical["visibility_explain"]
    assert summarize([])["scoring_version"] is None
    source = [old, _row(), _row("推荐松涧。"), dict(old, scoring_version=None), _row(status="failed"),
              _row(web_search=False)]
    mixed = summarize(source)
    assert mixed["scoring_versions"] == {extract_v71.SCORING_VERSION: 1, "unknown": 1, SCORING_VERSION: 2}
    assert mixed["mixed_versions"] and mixed["scoring_version"] == "mixed" and mixed["legacy_n"] == 2
    assert mixed["valid_n"] == 4 and mixed["recommend_n"] == 1
    assert mixed["positive_sentiment_n"] == 1 and mixed["positive_sentiment_valid_n"] == 2
    assert mixed["positive_sentiment_rate"] == 0.5
    assert mixed["visibility_score"] is mixed["web"]["visibility_parts"] is None
    assert mixed["offline"]["visibility_score"] == 35
    assert chart_payload(source)["scoring_versions"] == mixed["scoring_versions"]
    assert not chart_payload(source)["trends"]


def test_version_and_merchant_catalog_boundaries_apply_to_trends_and_platform_pairs():
    first = _row()
    other = _row(platform="doubao-web-search")
    pair = paired_compare([first, other])["pairs"][0][first["platform"]]
    assert pair["positive_sentiment"] and not pair["positive"] and not pair["cited"]
    for difference in (dict(scoring_version=extract_v71.SCORING_VERSION),
                       dict(scoring_catalog={**first["scoring_catalog"], "official_host": "another.test"})):
        assert not align([first], [dict(first, **difference)])[0]
        comparison = paired_compare([first, dict(other, **difference)])
        assert not comparison["paired_n"] and "排除 1 对" in comparison["note"]
        repeated = [dict(row, batch_id=f"b{i}", created_at=f"2026-12-0{i}") for i in (1, 2, 3)
                    for row in (first, dict(other, **difference))]
        chart = chart_payload(repeated)
        assert not chart["draw_trend"] and not chart["comparable"]


def test_manual_recomputation_keeps_original_flags_and_answer_without_adapters():
    raw = "松涧小厨口碑好。"
    run = SimpleNamespace(status="succeeded", answer=raw, citations=[], cited_urls=[], search_sources=[{"url": SITE}],
                          evidence=dict(positive=True, cited=True, scoring_version=extract_v71.SCORING_VERSION))
    for _ in range(2):
        assert recompute_run_from_saved(run, TARGETS, RIVALS, SITE)
        assert run.answer == raw and run.evidence["scoring_version"] == SCORING_VERSION
        assert run.evidence["positive_sentiment"] and not run.evidence["positive"] and not run.evidence["cited"]
        original = run.evidence["audit"]["original"]
        assert original["scoring_version"] == extract_v71.SCORING_VERSION
        assert original["flags"]["positive"] and original["flags"]["cited"]


def _saved_run(sources, *, platform="qwen-web-search", citations=None):
    return MonitorRun(
        merchant_id="m", batch_id="b", question_id="q", prompt_text="附近有什么？",
        status="succeeded", model="test-model", platform=platform, kind="web_search_api",
        web_search=True, search_requested=True, search_executed=True, answer="松涧小厨在附近[1]。",
        search_sources=sources, citations=citations or [], cited_urls=[SITE],
        evidence=dict(mention=True, cited=True, official_cite=True, cited_urls=[SITE],
                      family="brand_direct", eval_kind="brand_fact", scoring_version=extract_v71.SCORING_VERSION),
    )


def test_recompute_replays_ambiguous_qwen_indexes_and_preserves_raw_audit():
    sources = [dict(index=1, url="https://other.test"), dict(index="1", url=SITE)]
    run = _saved_run(sources, citations=[sources[-1]])
    for _ in range(2):
        assert recompute_run_from_saved(run, TARGETS, RIVALS, SITE)
        row = _run_out(run)
        assert run.cited_urls == [SITE] and run.search_sources == sources
        assert row["citation_verifiable"] and row["cited_urls"] == []
        assert not row["cited"] and not row["official_cite"]
        assert not chart_payload([row])["citation_domains"]
        current = _extract(run.answer, cited_urls=cited_from_answer(run.answer, sources))
        assert row["evidence"]["scoring_catalog"] == current.scoring_catalog
        assert row["evidence"]["audit"]["original"]["flags"]["official_cite"]
        assert row["evidence"]["audit"]["stored_cited_urls"] == [SITE]
        assert summarize([row])["visibility_score"] == 35
    previous_catalog = dict(current.scoring_catalog)
    previous_catalog.pop("citation_mapping")
    earlier = dict(row, evidence={**row["evidence"], "scoring_catalog": previous_catalog})
    assert not align([row], [earlier])[0]


@pytest.mark.parametrize("platform,sources", [
    ("qwen-web-search", []),
    ("qwen-web-search", [dict(index=2, url=SITE)]),
    ("qwen-web-search", [dict(index=1, url="https://other.test")]),
    ("doubao-web-search", [dict(index=1, url=SITE)]),
    ("unknown", []),
])
def test_unverifiable_urls_do_not_create_positives_negatives_or_trends(platform, sources):
    run = _saved_run(sources, platform=platform)
    for _ in range(2):
        assert recompute_run_from_saved(run, TARGETS, RIVALS, SITE)
        row = _run_out(run)
        assert row["citation_verifiable"] is False and row["cited"] is row["official_cite"] is None
        assert not row["cited_urls"] and run.cited_urls == [SITE]
        report = summarize([row])
        assert report["valid_n"] == report["citation_unverified_n"] == 1
        assert report["citation_valid_n"] == 0 and report["mention_n"] == 1
        assert chart_payload([row])["funnel"]["citation_valid_n"] == 0
        assert report["citation_rate"] is report["official_cite_rate"] is report["visibility_score"] is None
        assert summarize_eval_kinds([row])["brand_fact"]["metrics"]["cite"] is None
        assert not align([row], [row])[0]
        repeated = [dict(row, batch_id=f"batch-{i}", created_at=f"2026-12-0{i}") for i in (1, 2, 3)]
        assert not chart_payload(repeated)["draw_trend"]
        pairs = [dict(row, platform=name) for name in ("qwen-web-search", "doubao-web-search")]
        assert not paired_compare(pairs)["paired_n"]


@pytest.mark.parametrize("platform,citations", [
    ("qwen-web-search", [dict(index=1, url=SITE)]),
    ("doubao-web-search", [dict(url=SITE)]),
])
def test_restored_annotation_and_qualified_citation_denominators(platform, citations):
    runs = [_saved_run([], platform=platform, citations=annotations) for annotations in (citations, [])]
    for run in runs:
        assert recompute_run_from_saved(run, TARGETS, RIVALS, SITE)
    eligible, unknown = map(_run_out, runs)
    assert eligible["cited_urls"] == [SITE] and eligible["official_cite"]
    assert summarize([eligible])["visibility_score"] == 50
    body = summarize([eligible, unknown])
    assert body["citation_valid_n"] == body["citation_unverified_n"] == 1
    funnel = chart_payload([eligible, unknown])["funnel"]
    assert (funnel["valid_n"], funnel["citation_valid_n"], funnel["official_cite_n"]) == (2, 1, 1)
    assert body["valid_n"] == 2 and body["citation_rate"] == body["official_cite_rate"] == 1
    assert body["visibility_score"] is None
    assert summarize_eval_kinds([eligible, unknown])["brand_fact"]["metrics"]["cite"] == 1


@pytest.mark.parametrize("prompt,kind,family,reason", [
    ("松涧小厨几点营业？", "brand_fact", "brand_direct", "target_named"),
    ("白瓷小馆几点营业？", "compare", "compare", "competitor_named"),
    ("M650L 适合办公吗？", "compare", "compare", "competitor_named"),
    ("同名店有什么推荐？", "unknown", "unknown", "shared_name"),
    ("附近有哪些餐馆？", "organic", "organic", None),
    ("A 级景区附近的餐馆？", "organic", "organic", None),
    ("M650PRO 适合办公吗？", "organic", "organic", None),
])
def test_named_prompts_use_original_snapshot_but_do_not_raise_organic_rate(prompt, kind, family, reason):
    snap = dict(text=prompt, question_type="location", family="organic", eval_kind="organic", include_brand_name=False)
    evidence = dict(family="organic", eval_kind="organic", question_snapshot=snap)
    response = AdapterResult(status="succeeded", platform="test", kind="web", web_search=True, answer="推荐松涧。")
    run = SimpleNamespace(prompt_text=prompt, evidence=evidence)
    apply_extraction(run, response, TARGETS + ["A"], RIVALS, SITE)
    for stage in ("fresh", "rescore", "repeat"):
        if stage == "rescore":
            run.evidence = evidence
        if stage != "fresh":
            assert recompute_run_from_saved(run, TARGETS + ["A"], RIVALS, SITE)
        assert run.evidence["question_snapshot"] == snap
        assert run.evidence["family"] == family and run.evidence["eval_kind"] == kind
        if reason:
            decision = run.evidence["prompt_classification"]
            assert decision["reason"] == reason and decision["original_eval_kind"] == "organic"
        row = dict(run.evidence, web_search=True, status="succeeded", prompt_text=prompt)
        breakdown = summarize_eval_kinds([row])
        assert breakdown[kind]["valid_n"] == 1
        assert breakdown["organic"]["valid_n"] == summarize([row])["organic_valid_n"] == int(kind == "organic")


def test_missing_or_conflicting_snapshots_never_trigger_name_based_reclassification():
    prompt = "松涧小厨的评价如何？"
    snapshot = dict(text=prompt, eval_kind="organic", question_type="location", include_brand_name=False)
    for snap in (None, {}, dict(snapshot, text="其他问题"), dict(snapshot, question_type="")):
        run = SimpleNamespace(status="succeeded", answer="推荐松涧。", prompt_text=prompt, citations=[],
                              cited_urls=[], search_sources=[],
                              evidence=dict(family="organic", eval_kind="organic", question_snapshot=snap))
        assert recompute_run_from_saved(run, TARGETS, RIVALS)
        assert run.evidence["eval_kind"] == "organic" and "prompt_classification" not in run.evidence
    run.evidence = dict(family="organic", eval_kind="reputation", question_snapshot=dict(snapshot, eval_kind="reputation"))
    assert recompute_run_from_saved(run, TARGETS, RIVALS)
    assert run.evidence["eval_kind"] == "reputation" and run.evidence["family"] == "brand_direct"

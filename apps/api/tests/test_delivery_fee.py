"""Development counterexamples for literal food-fee tiers, without external services."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.scoped_facts import scoped_reply
from app.retrieval.evidence_builder import EvidenceHit


def policy(text, item="f", **changes):
    now = datetime.now(UTC)
    return replace(EvidenceHit(
        rank=1, item_id=item, merchant_id="cafe", merchant_name="青岚茶屋", kind="faq", kind_label="问答",
        content=text, evidence=text, snippet=text, review_status="confirmed", freshness_status="fresh",
        trust_status="manual", credibility_score=75, source_url="https://tea.example.test/delivery",
        updated_at=now, extracted_at=now, score=0, matched_terms=[],
    ), **changes)


BASE = policy("青岚茶屋的外送餐费满35.50元免配送费，未满35.5元另收4.80元运费。")
STRICT = policy("外送餐费超过三十元免费配送，不超过30元收取六元配送费。")


def ask(amount, *facts):
    q = f"请问，外送餐费正好是{amount}元时还要付配送费吗？"
    result = scoped_reply(q, list(facts), "cafe")
    assert result is not None
    return result


@pytest.mark.parametrize("fact,amount,expected", [
    (BASE, "35.49", "另付配送费 4.80 元"), (BASE, "35.50", "免收配送费"),
    (BASE, "３５．５１", "免收配送费"), (STRICT, "三十", "另付配送费 6 元"),
    (STRICT, "30.01", "免收配送费"), (STRICT, "29.99", "另付配送费 6 元"),
    (policy("外送餐费满九十八元免运费。"), "98", "免收配送费"),
])
def test_comparison_uses_policy_not_question_polarity(fact, amount, expected):
    body, refs, reason = ask(amount, fact)
    assert refs == ["f"] and not reason
    assert fact.content in body and expected in body.splitlines()[-1]


@pytest.mark.parametrize("text", [
    "外送餐费超过30元免配送费，未满30元另收5元运费。",
    "外送餐费满30元免运费，不超过30元另收4元配送费。",
    "外送餐费满30元免运费，未满25元另收5元运费。",
    "外送餐费满30元免运费，仅限两公里以内。", "外送餐费满30元免配送费（节假日除外）。",
    "线上平台券后餐费满30元免运费。", "外送餐费满三五元免运费。",
    "外送餐费满二十十元免运费。", "外卖餐费满30元免运费。",
    "外送餐费满3 0元免运费。", "外送餐费满30.001元免运费。",
])
def test_invalid_or_limited_policy(text):
    _, refs, reason = ask("30", policy(text))
    assert reason and not refs


def test_one_sided_and_incompatible_records():
    partial = policy("外送餐费满35.5元免运费。", "partial")
    assert ask("35", partial)[2]
    assert ask("35", partial, BASE)[1] == ["f"]
    assert ask("35", BASE, replace(STRICT, item_id="other"))[2] == "conflicting_scoped_evidence"
    assert ask("35", BASE, policy("周末配送另收服务费。", "weekend"))[2]
    assert ask("35", BASE, policy("本区暂免配送费。", "extra"))[2]


@pytest.mark.parametrize("changes", [
    {"merchant_id": "elsewhere"}, {"trust_status": "conflict"}, {"review_status": "pending"},
    {"section_path": "首页/限时活动/配送费"}, {"freshness_status": "stale"}, {"evidence": "规则不明。"},
    {"source_kind": "passage"}, {"credibility_score": 10}, {"entity_key": "branch:4"},
])
def test_unreliable_policy(changes):
    assert ask("35", replace(BASE, **changes))[2]

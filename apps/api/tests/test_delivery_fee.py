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

MENU = policy("外送菜单上的茄汁意面每份17.50元。", "menu", kind="products")
TARIFF = policy("门店2.5公里以内的外送订单每单收取5.5元配送费，餐品满35元免配送费。", "fee")
ORDER = "送到2500米外，只点两份茄汁意面的配送费是多少？"


@pytest.mark.parametrize("question,charge", [
    (ORDER, "免收配送费"),
    ("我家离店1.25公里，想叫一份茄汁意面，送过来要加多少钱呀？", "配送费为 5.5 元"),
    ("我这里离店两公里，点3份茄汁意面，要多少配送费？", "免收配送费"),
    ("只点１份茄汁意面，送到２公里外，配送费要多少钱？", "配送费为 5.5 元"),
    ("青岚茶屋送到2000米外，只点2份茄汁意面，能免运费吗？", "免收配送费"),
])
def test_menu_tariff_two_sources_and_units(question, charge):
    result, ids, reason = scoped_reply(question, [TARIFF, MENU], "cafe")
    assert not reason and ids == ["menu", "fee"] and charge in result.splitlines()[0]
    assert MENU.content in result and TARIFF.content in result


@pytest.mark.parametrize("question", [
    ORDER.replace("2500米", "2501米"), ORDER.replace("2500米", "2.51公里"),
    ORDER.replace("2500米", "约两公里"), ORDER.replace("2500米", "0公里"),
    ORDER.replace("两份", "半份"), ORDER.replace("两份", "二三份"), ORDER.replace("两份", "1 2份"),
    ORDER.replace("两份", "两份热狗和一份"), ORDER.replace("茄汁意面", "奶油意面"),
    ORDER.replace("只点", "用券后点"), ORDER.replace("配送费", "节假日配送费"),
    "点两份茄汁意面，配送费是多少？", "送到三公里以外，点两份茄汁意面配送费多少钱？",
])
def test_no_distance_or_serving_assumptions(question):
    body, ids, reason = scoped_reply(question, [MENU, TARIFF], "cafe")
    assert reason and not ids and "35" not in body and "5.5" not in body


@pytest.mark.parametrize("changes", [
    {"merchant_id": "other"}, {"freshness_status": "stale"}, {"review_status": "pending"},
    {"evidence": "旧价格"}, {"section_path": "菜单/周末特价"}, {"source_kind": "passage"},
    {"item_id": "fee"}, {"credibility_score": 11}, {"trust_status": "conflict"},
])
def test_cannot_substitute_ineligible_price(changes):
    assert scoped_reply(ORDER, [TARIFF, replace(MENU, **changes)], "cafe")[2]


def test_two_sources_are_required_and_conflicts_veto():
    for hits in ([MENU], [TARIFF], [MENU, policy(TARIFF.content.replace("外送", "外卖"))],
                 [MENU, TARIFF, policy("周日外送配送费另计。")],
                 [MENU, TARIFF, policy("茄汁意面已售罄。")]):
        assert scoped_reply(ORDER, hits, "cafe")[2]
    for new in (MENU.content.replace("17.50", "19"), TARIFF.content.replace("35元", "50元")):
        assert scoped_reply(ORDER, [TARIFF, MENU, policy(new, "other")], "cafe")[2] == "conflicting_scoped_evidence"
    strict = policy(TARIFF.content.replace("满35元", "超过35元"))
    assert "配送费为 5.5 元" in scoped_reply(ORDER, [MENU, strict], "cafe")[0]

"""Menu and delivery evidence for conditional totals, without a model or database."""
from dataclasses import replace
from datetime import UTC, datetime
import json
from pathlib import Path

import pytest

from app.qa.scoped_facts import related_clause, rule_scope, scoped_reply, supplementary_kinds
from app.retrieval.evidence_builder import EvidenceHit


def item(key, text, kind="faq"):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name="谷雨小馆", kind=kind, kind_label="说明",
        content=text, snippet=text, evidence=text, review_status="confirmed", freshness_status="fresh",
        trust_status="manual", credibility_score=85, source_url="https://restaurant.example.test/info",
        updated_at=now, extracted_at=now, score=0, matched_terms=[],
    )


QUESTION = "两份番茄意面送到1500米外共多少钱？"
MENU = item("menu", "番茄意面每份18.25元，含一份小菜。", "products")
FLAT = item("policy", "本店只送周边1.5公里以内的地址，每单另收3.8元配送费。")


def ask(q, *facts):
    assert rule_scope(q) is not None
    answer = scoped_reply(q, list(facts), "shop")
    assert answer is not None
    return answer


@pytest.mark.parametrize("style", ["short", "casual"])
def test_development_basket_needs_two_separate_visible_sources(style):
    path = Path(__file__).resolve().parents[3] / "research/fixtures/qa_fresh/food.json"
    data = json.loads(path.read_text(encoding="utf8"))
    q = data["pairs"]["e3"][style]
    facts = [item(k, **row) for k, row in data["items"].items() if k.startswith("e")]
    assert {"faq", "products"} <= set(supplementary_kinds(q, ""))
    assert [x.item_id for x in facts if related_clause(x.content, "", q, x.merchant_name)] == ["e04", "e05"]
    body, refs, reason = ask(q, *reversed(facts))
    assert refs == ["e04", "e05"] and not reason
    for phrase in ("若外送与门店标价相同", "1 份 × 26 元", "配送费为 4 元", "合计约 30 元"):
        assert phrase in body.splitlines()[0]
    assert all(data["items"][k]["text"] in body for k in refs)


@pytest.mark.parametrize("q,price,fee,expected", [
    (QUESTION, "18.25", "3.8", "40.30"),
    ("我家离店1.2千米，想点2份番茄意面，算上运费一共要付多少钱？", "11", "四", "26"),
    ("谷雨小馆一份番茄意面送到９００米外总共多少钱？", "十六", "4.50", "20.50"),
    ("我这里距门店1.5km，只点三份番茄意面，连配送费合计多少元？", "10.05", "0.25", "30.40"),
])
def test_changing_quantity_unit_distance_price_and_fee(q, price, fee, expected):
    menu = item("m", f"番茄意面每份{price}元。", "products")
    tariff = item("t", f"门店配送1.5千米内的订单，每单收取{fee}元配送费。")
    text, ids, reason = ask(q, tariff, menu)
    assert not reason and ids == ["m", "t"]
    assert f"合计约 {expected} 元" in text.splitlines()[0]
    assert menu.content in text and tariff.content in text


@pytest.mark.parametrize("op,expected", [("满", "36.50"), ("超过", "41.50")])
def test_existing_delivery_fee_tiers_charge_once_and_compare_inclusive_limits(op, expected):
    menu = item("m", "外送菜单上的番茄意面每份18.25元。", "products")
    tariff = item("t", f"门店1.5公里以内的外送订单每单收取5元配送费，餐品{op}36.5元免配送费。")
    text, ids, reason = ask(QUESTION, tariff, menu)
    assert ids == ["m", "t"] and not reason
    assert f"合计约 {expected} 元" in text and "若外送" not in text
    # A delivery-fee-only question still gets the fee, not a total.
    fee, ids, reason = ask("点两份番茄意面送到1公里外配送费多少钱？", menu, tariff)
    assert ids == ["m", "t"] and not reason and "合计" not in fee


@pytest.mark.parametrize("q", [
    QUESTION.replace("1500米", v) for v in ("1501米", "1.51公里", "0米", "一两公里", "约500米", "1 500米")
] + [
    QUESTION.replace("两份", v) for v in ("半份", "二三份", "三五份", "1 2份", "两份热汤再加一份")
] + [
    "我家离店一公里外，点两份番茄意面总共多少钱？",
    "两份番茄意面送到一公里外用券后共多少钱？", "两份番茄意面送到家共多少钱？",
    "两份小菜送到一公里外共多少钱？", "两份番茄意面和一杯饮料送到一公里外共多少钱？",
])
def test_no_total_for_ambiguous_or_out_of_range_requests(q):
    body, refs, reason = ask(q, MENU, FLAT)
    assert reason and not refs and "40.30" not in body


@pytest.mark.parametrize("extra", [
    "餐品满45元起送。", "送餐另付1元餐盒费。", "每单加收2元。", "晚上暂停配送。",
    "番茄意面限工作日供应。", "周末只送500米以内。", "外送价格有调整。", "1公里以上另收2元。",
    "外卖比店内贵两元。", "外送与堂食不同价。",
])
def test_additional_qualifiers_are_checked_even_outside_first_search_results(extra):
    assert related_clause(extra, "", QUESTION, "谷雨小馆")
    text, refs, reason = ask(QUESTION, MENU, FLAT, item("other", extra))
    assert reason and not refs and "40.30" not in text


@pytest.mark.parametrize("replacement", [
    "番茄意面每份18.25元，含一份小菜仅堂食。", "番茄意面每份18.25元，含一碗汤不可外送。",
    "堂食番茄意面每份18.25元。", "外卖平台番茄意面每份18.25元。",
    "番茄意面每份18.25元起。", "番茄意面每份18.25元，附加费另计。",
])
def test_do_not_discard_price_conditions(replacement):
    assert ask(QUESTION, item("m", replacement), FLAT)[2]


@pytest.mark.parametrize("scope", ["堂食", "机场分店", "外卖平台", "周末半价"])
def test_matching_text_cannot_turn_a_restriction_into_a_dish_name(scope):
    question = QUESTION.replace("番茄意面", scope + "番茄意面")
    assert ask(question, item("m", scope + MENU.content), FLAT)[2]


def test_missing_conflicting_or_other_merchant_evidence():
    for facts in ([MENU], [FLAT], [MENU, replace(FLAT, merchant_id="another")],
                  [replace(MENU, entity_key="branch:east"), FLAT],
                  [MENU, replace(FLAT, merchant_name="谷雨小馆机场店")],
                  [replace(MENU, snippet="番茄意面"), FLAT],
                  [MENU, replace(FLAT, section_title="工作日配送政策")],
                  [MENU, replace(FLAT, item_id="menu")], [MENU, replace(FLAT, review_status="pending")]):
        _, refs, reason = ask(QUESTION, *facts)
        assert reason and not refs
    for conflict in (MENU.content.replace("18.25", "17"), FLAT.content.replace("3.8", "5"),
                     FLAT.content.replace("1.5公里", "2公里")):
        _, refs, reason = ask(QUESTION, MENU, FLAT, item("another", conflict))
        assert not refs and reason == "conflicting_scoped_evidence"

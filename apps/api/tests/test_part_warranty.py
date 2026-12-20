"""Check paired accessory terms independently of retrieval or a database."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.part_warranty import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit

BODY = "本店售出的小岬鼠标主机自签收之日起享受 18 个月的保修服务。"
CABLE = "小岬随附的充电线单独计算保修期，自签收之日起保修 3 个月。"
SHORT = "小岬主机和附赠充电线分别保修多久？"
CASUAL = "小岬鼠标本体能保几个月呀，送的那根充电线又能保几个月？"


def item(text, key):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name="海滩店",
        kind="faq", kind_label="常见问题", content=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", evidence=text, extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("q", [SHORT, CASUAL])
def test_exact_sources_in_stable_order(q):
    assert request(q) and related(BODY, q) and related(CABLE, q)
    assert not related("小岬的充电线长两米。", q)
    answer, ids, reason = reply(q, "海滩店", [item(CABLE, "wire"), item(BODY, "main")])
    assert ids == ["main", "wire"] and not reason
    assert BODY in answer and CABLE in answer
    assert "鼠标主机自签收之日起保修 18 个月" in answer and "随附充电线自签收之日起保修 3 个月" in answer


def test_independent_origins_durations_and_products():
    q = "雾林K7的鼠标主机与附赠的充电线各质保多久？"
    a = "雾林K7主机从购买日起质保两年。"
    b = "雾林K7附赠的充电线从收货日起保修六个月。"
    text, ids, reason = reply(q, "海滩店", [item(a, "main"), item(b, "wire")])
    assert ids == ["main", "wire"] and not reason
    assert "自购买之日起保修 24 个月" in text and "自收货之日起保修 6 个月" in text
    assert not reply(q, "海滩店", [item(a, "main"), item(b.replace("K7", "K70"), "wire")])[1]


@pytest.mark.parametrize("other", [BODY.replace("18", "21"), CABLE.replace("签收", "发货")])
def test_conflicting_origin_or_term(other):
    _, ids, reason = reply(SHORT, "海滩店", [item(BODY, "a"), item(CABLE, "b"), item(other, "c")])
    assert not ids and reason == "conflicting_scoped_evidence"


@pytest.mark.parametrize("exception", ["随附配件除外。", "充电线只保1个月。", "本店配件不在售后服务范围内。"])
def test_extra_exclusion_can_veto_two_otherwise_complete_clauses(exception):
    assert related(exception, SHORT)
    _, ids, reason = reply(SHORT, "海滩店", [item(BODY, "a"), item(CABLE, "b"), item(exception, "c")])
    assert not ids and reason == "insufficient_scoped_evidence"


@pytest.mark.parametrize("changes", [
    {"trust_status": "conflict"}, {"conflict_group_id": "policy"}, {"source_kind": "document"},
    {"review_status": "pending"}, {"freshness_status": "stale"}, {"merchant_id": "other"},
    {"evidence": CABLE + "仅限会员。"}, {"snippet": CABLE[:-4]}, {"section_path": "海外版"},
    {"entity_key": "sku:其他款"}, {"item_id": "a"}, {"credibility_score": 0},
])
def test_one_unsafe_clause_blocks_both(changes):
    _, ids, reason = reply(SHORT, "海滩店", [item(BODY, "a"), replace(item(CABLE, "b"), **changes)])
    assert not ids and reason == "insufficient_scoped_evidence"


@pytest.mark.parametrize("alternate", [
    CABLE.replace("随附", "单独购买"), CABLE.replace("小岬", "小岬Pro"), CABLE.replace("自签收之日起", ""),
    CABLE.replace("3", "3至5"), CABLE.replace("3", "0"), CABLE.replace("3", "999"),
    CABLE.replace("3", "约3"), CABLE.replace("保修 3", "不保修 3"), CABLE + "不含人为损伤。",
    "本店一律不保修。", "充电线长一米。",
])
def test_unqualified_or_missing_cable(alternate):
    assert not reply(SHORT, "海滩店", [item(BODY, "a"), item(alternate, "b")])[1]


@pytest.mark.parametrize("q", ["海外版" + SHORT, "本店以外购买的" + SHORT, SHORT.replace("附赠", "单买"),
                               SHORT.replace("小岬", "小岬Pro"), SHORT.replace("？", "，怎么换？")])
def test_question_qualifiers_must_match(q):
    assert not reply(q, "海滩店", [item(BODY, "a"), item(CABLE, "b")])[1]

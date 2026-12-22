"""Synthetic reservation questions through evidence matching, judgment and proposed edits."""
import pytest

from app.degeo.dining_details import conflict, kind, values
from tests.test_detail_evidence import decide


QUESTIONS = [
    "想去星瓯茶社堂食，提前订位打哪个电话？",
    "我们准备去星瓯茶社，想提前打电话留张大桌，拨哪个号码？",
]
SITE = "星瓯茶社堂食订位专线为0000-6254103。"
KB = "如需预留店内座位，可致电 0000-6254103 办理预约。"
DELIVERY = "星瓯茶社外送点餐电话为0000-6254130。"


@pytest.mark.parametrize("question", [
    "午市忙，下午几点起能打 0000-6254103 订晚餐？",
    "周六晚上能打 0000-6254103 订下周的位子吗？",
    "订位专线几点开始接听？",
    "电话订包间找谁？",
    "四个人够得上打 0000-6254103 订桌的人数吗？",
])
def test_number_alone_does_not_prove_a_call_window_or_table_policy(question):
    assert kind(question) == "contact"
    assert not values(question, SITE)
    _, result, edits = decide(question, [SITE + "晚市十七点半迎客。"], KB)
    assert result["verdict"] != "covered" and result["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("question", ["提前订张两人桌，打哪个电话？", "想打电话留个座，号码是多少？"])
def test_casual_table_requests_still_require_a_reservation_number(question):
    assert kind(question) == "contact"
    assert not values(question, DELIVERY)
    assert values(question, SITE) == {"00006254103"}
    assert not values(question, "客服电话为0000-6254130，支持网上订桌。")


@pytest.mark.parametrize("question", QUESTIONS)
def test_reservation_number_is_bound_to_the_service(question):
    assert kind(question) == "contact"
    assert values(question, SITE) == values(question, KB) == {"00006254103"}
    assert not values(question, DELIVERY)
    assert not conflict(question, [SITE, KB, DELIVERY])
    dual, result, edits = decide(question, [DELIVERY, SITE], KB)
    assert dual["site_doc"]["id"] == "s1" and dual["supporting_kb_ids"] == ["k"]
    assert result["verdict"] == "covered" and not edits

    _, result, edits = decide(question, [DELIVERY], KB)
    assert result["verdict"] == "missing_site" and len(edits) == 1
    assert "k" in edits[0]["evidence_ids"]
    _, _, edits = decide(question, [DELIVERY], KB, freshness_status="stale")
    assert not edits


@pytest.mark.parametrize("question", [
    "要提前多久打电话留张大桌，拨哪个号码？",
    "会员提前订位打哪个电话？",
    "提前订位最迟几点打电话，号码多少？",
    "提前订位和外送的电话分别是多少？",
    "星瓯茶社晨露店提前订位打哪个电话？",
])
def test_extra_requests_and_branch_constraints_cannot_be_dropped(question):
    other = "星瓯茶社暮杉店订座热线是0000-6254103。"
    assert kind(question) == "contact"
    assert not values(question, other)
    assert not values(question, KB)


@pytest.mark.parametrize("text", [
    "如需预留店内座位，外送请致电0000-6254130办理预约。",
    "如需预留店内座位，可致电0000-6254103办理预约，须提前一天。",
    "如需预留店内座位，可致电0000-6254103办理预约，仅对会员开放。",
    "会员专享订位专线为0000-6254103。",
    "订位专线为0000-6254103，该号码已作废。",
    "如需预留店内座位，可能要致电0000-6254103办理预约。",
])
def test_conditional_or_uncertain_evidence_must_not_trigger_an_edit(text):
    question = QUESTIONS[1]
    assert not values(question, text)
    dual, result, edits = decide(question, [text], KB)
    assert dual["unresolved_site"] and result["next_action"] == "abstain"
    assert not edits


@pytest.mark.parametrize("contrary", [
    "星瓯茶社订桌电话为0000-6254139。",
    "星瓯茶社已暂停订位。",
])
def test_disagreement_or_denial_blocks_reservation_advice(contrary):
    question = QUESTIONS[0]
    assert conflict(question, [KB, contrary])
    dual, _, edits = decide(question, [SITE, contrary], KB)
    assert dual["conflict"] and not dual["supporting_kb_ids"] and not edits

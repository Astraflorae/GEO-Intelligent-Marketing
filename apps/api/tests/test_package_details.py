"""Packaging claims must be traceable to the exact variant and measuring conditions."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.package_details import related, request
from app.qa.scoped_facts import scoped_reply
from app.retrieval.evidence_builder import EvidenceHit

WEIGHT = "青苔X3无线鼠标净重约 71.5 克，称重时已装入原装电池，未计入接收器。"
POSITION = "青苔X3出厂时已将USB接收器放在底盖内侧的卡槽里。"
CORD = "远山旅行版随附一根1.2米长的充电线。"
ASK = "青苔X3装入原装电池后重几克？"
WHERE = "青苔X3的USB接收器放在哪儿？"
LENGTH = "远山旅行版随附的充电线有多长？"


def item(text):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id="spec", merchant_id="shop", merchant_name="杉社", kind="products",
        kind_label="商品", content=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", evidence=text, extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("q,text", [(ASK, WEIGHT), (WHERE, POSITION), (LENGTH, CORD),
                                   ("请问，青苔Ｘ３装入原装电池后重几克？", WEIGHT),
                                   ("我买远山旅行版的话，包装里送的那根线多少厘米？", CORD)])
def test_original_present(q, text):
    assert request(q) and related(text, q)
    answer, refs, reason = scoped_reply(q, [item(text)], "shop")
    assert not reason and refs == ["spec"] and text in answer


@pytest.mark.parametrize("q,text", [
    (ASK, WEIGHT.replace("X3", "X30")), (ASK, WEIGHT.replace("原装", "另购")),
    (ASK, WEIGHT.replace("未计入", "包括")), (ASK, WEIGHT + "仅供参考，规格可能变更。"),
    (WHERE, WEIGHT), (WHERE, POSITION.replace("底盖", "包装盒")),
    (LENGTH, CORD.replace("旅行版", "标准版")), (LENGTH, CORD.replace("随附", "另购")),
])
def test_wrong_scope(q, text):
    answer, refs, reason = scoped_reply(q, [item(text)], "shop")
    assert not refs and reason and text not in answer


@pytest.mark.parametrize("changes", [
    {"section_title": "其他型号"}, {"entity_key": "sku:x30"}, {"review_status": "pending"},
    {"snippet": WEIGHT[:10]}, {"evidence": WEIGHT + "仅限海外版。"}, {"credibility_score": 0},
    {"merchant_id": "store"}, {"freshness_status": "stale"}, {"trust_status": "conflict"},
])
def test_veto_unreliable_facts(changes):
    answer, refs, reason = scoped_reply(ASK, [replace(item(WEIGHT), **changes)], "shop")
    assert not refs and reason and "71.5" not in answer


def test_conflict():
    other = replace(item(CORD.replace("1.2", "1.8")), item_id="other")
    answer, refs, reason = scoped_reply(LENGTH, [item(CORD), other], "shop")
    assert not refs and reason == "conflicting_scoped_evidence" and "1.2" not in answer

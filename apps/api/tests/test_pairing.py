"""Bluetooth pair count and button instruction must both be substantiated."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.pairing import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit

NAME = "木棉店"
Q = "清溪能记住几台蓝牙设备，如何切换？"
MEM = "清溪的蓝牙模式设有三个独立的配对槽位，每个槽位可以记住一台设备。"
ACT = "在已配对的蓝牙设备之间切换时，短按一次清溪底部的圆键即可，长按会进入重新配对模式。"


def item(text, key):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="merchant", merchant_name=NAME, kind="faq", kind_label="说明",
        content=text, review_status="confirmed", trust_status="manual", source_url="https://shop.example/",
        evidence=text, extracted_at=now, updated_at=now, score=.91, matched_terms=[],
        credibility_score=80, freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("question", [
    Q, "我手头好几台电脑，清溪用蓝牙最多能跟几台配好对留着，想换到另一台用得按哪儿呀？",
    "清溪可以保存多少台设备的蓝牙配对记录，怎样切换设备呢？",
    "木棉店的清溪能记住几台蓝牙设备，如何切换？",
])
def test_joint_answer(question):
    assert request(question)
    text, refs, reason = reply(question, NAME, [item(ACT, "s"), item(MEM, "m")])
    assert not reason and refs == ["m", "s"]
    assert "3 台" in text and "短按一次底部圆键" in text and "长按会进入重新配对模式" in text
    assert MEM in text and ACT in text


def test_distinct_codes_and_limit():
    q = Q.replace("清溪", "M2")
    mem = "M2最多能记住四台蓝牙设备。"
    act = "M2在已配对的蓝牙设备之间切换时,长按侧面的蓝牙键即可。"
    other = act.replace("M2", "M20")
    assert related(mem, q) and related(act, q) and not related(other, q)
    text, refs, reason = reply(q, NAME, [item(mem, "1"), item(act, "2"), item(other, "3")])
    assert not reason and refs == ["1", "2"] and "4 台" in text and "长按一次侧面蓝牙键" in text


@pytest.mark.parametrize("other", [MEM.replace("三个", "两个"), ACT.replace("底部", "侧面")])
def test_conflicting_same_model(other):
    _, refs, reason = reply(Q, NAME, [item(MEM, "a"), item(other, "b"), item(ACT, "c")])
    assert not refs and reason == "conflicting_scoped_evidence"


@pytest.mark.parametrize("mem,act", [
    (MEM, ""), ("", ACT), (MEM, ACT.replace("清溪", "清溪Pro")),
    (MEM.replace("清溪", "重山"), ACT), ("清溪最多能同时连接三台蓝牙设备。", ACT),
    (MEM.replace("独立的", ""), ACT), (MEM.replace("一台", "两台"), ACT),
    (MEM, ACT.replace("长按", "短按")), (MEM, ACT.replace("短按一次", "短按两次")),
    (MEM, ACT + "仅限新款。"), ("据说" + MEM, ACT),
])
def test_no_partial_or_wrong_scope(mem, act):
    _, refs, reason = reply(Q, NAME, [item(mem, "a"), item(act, "b")])
    assert not refs and reason == "insufficient_scoped_evidence"


@pytest.mark.parametrize("fields", [
    {"review_status": "pending"}, {"freshness_status": "stale"}, {"credibility_score": 1},
    {"evidence": "别款"}, {"section_path": "旧款"}, {"entity_key": "sku:别款"},
    {"snippet": ACT[:-5]}, {"item_id": "a"}, {"trust_status": "conflict"}, {"kind": "hours"},
])
def test_reliability(fields):
    _, refs, reason = reply(Q, NAME, [item(MEM, "a"), replace(item(ACT, "b"), **fields)])
    assert not refs and reason == "insufficient_scoped_evidence"


@pytest.mark.parametrize("q", [
    "清溪能记住几台蓝牙设备？", "清溪如何切换蓝牙设备？", "清溪最多能同时连接几台蓝牙设备？",
])
def test_leaves_other_requests_alone(q):
    assert not request(q)

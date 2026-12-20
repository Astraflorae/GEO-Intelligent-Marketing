"""Matched sets and counterexamples for quoting multiple attributes of one SKU."""
from dataclasses import replace
from datetime import UTC, datetime
import pytest

from app.qa.scoped_facts import related_clause, scoped_reply
from app.retrieval.evidence_builder import EvidenceHit


def product(text, key="r", **changes):
    now = datetime.now(UTC)
    row = EvidenceHit(1, key, "store", "演示商家", "products", "产品", text, "confirmed",
                      "manual", "https://shop.example.test/", text, now, now, .8, [],
                      credibility_score=80, freshness_status="fresh", snippet=text)
    return replace(row, **changes)


RADIO = product("雪燕R51支持蓝牙连接。")
WEIGHT = product("雪燕R51装入原配电池后整机重81.5克。", "w")
KEYS = product("雪燕R51左右键均为静音按键。", "k")
QUESTION = "雪燕R51支持蓝牙连接，且装入原配电池后整机重量不超过81克吗？"


def answer(text, *hits):
    reply = scoped_reply(text, list(hits), "store")
    assert reply is not None
    return reply


@pytest.mark.parametrize("limit,relation", [("81", "高于"), ("81.50", "等于"), ("82", "低于")])
def test_comparison_uses_numeric_values_and_exact_battery_scope(limit, relation):
    question = f"雪燕Ｒ５１装入原配电池后整机重量超过{limit}克吗？"
    text, ids, reason = answer(question, WEIGHT)
    assert not reason and ids == ["w"] and WEIGHT.content in text
    assert relation in text and limit in text


@pytest.mark.parametrize("text", [
    "雪燕R51标称重量为78克。", "雪燕R51不含电池时重80克。", "雪燕R51装入电池后整机重81克。",
    "雪燕R51装入原配电池后整机约重80克。", "雪燕R51装入原配电池后整机重81克，限海外版。",
    "雪燕R51 Pro装入原配电池后整机重81克。", "雪燕R510装入原配电池后整机重81克。",
    "青山R51装入原配电池后整机重81克。", "雪燕R51装入原配电池后整机重81千克。"
])
def test_only_one_confirmed_part_does_not_prove_both(text):
    result, ids, reason = answer(QUESTION, RADIO, product(text, "wrong"))
    assert reason and not ids and "重量" in result


@pytest.mark.parametrize("mutate", [
    {"review_status": "pending"}, {"freshness_status": "stale"}, {"source_kind": "passage"},
    {"trust_status": "conflict"}, {"entity_key": "sku:r54"}, {"section_title": "香港版"},
    {"merchant_id": "store-b"}, {"evidence": "原文没有该数值。"}, {"credibility_score": 12},
])
def test_unreviewed_or_inapplicable_second_source(mutate):
    _, ids, reason = answer(QUESTION, RADIO, replace(WEIGHT, **mutate))
    assert reason and not ids


def test_two_properties_need_distinct_complete_originals():
    text, ids, reason = answer(QUESTION, WEIGHT, KEYS, RADIO)
    assert not reason and ids == ["r", "w"]
    assert all(hit.content in text for hit in (RADIO, WEIGHT)) and "高于" in text
    assert KEYS.content not in text
    assert related_clause(WEIGHT.content, "r51", QUESTION)
    assert not related_clause(KEYS.content, "r51", QUESTION)
    assert not related_clause("雪燕R510重80克。", "r51", QUESTION)
    assert answer(QUESTION, RADIO, replace(WEIGHT, item_id="r"))[2]
    conflict = product("雪燕R51装入原配电池后整机重68克。", "other")
    assert answer(QUESTION, RADIO, WEIGHT, conflict)[2] == "conflicting_scoped_evidence"


def test_silent_keys_need_exact_subject_and_unambiguous_connection():
    q = "雪燕R51不插接收器也能连接电脑，且左右键都是静音按键吗？"
    bt = product("雪燕R51可通过蓝牙直连电脑，无须插入接收器。")
    text, ids, reason = answer(q, KEYS, bt)
    assert not reason and ids == ["r", "k"] and KEYS.content in text and bt.content in text
    assert answer(q, RADIO, KEYS)[2]
    for text in ("雪燕R51只有左键静音。", "雪燕R51按键很安静。", "雪燕R51左右键均为静音按键，仅限海外地区。"):
        assert answer(q, bt, product(text, "wrong"))[2]
    assert answer(q, KEYS, bt, product("雪燕R51不支持蓝牙连接。", "other"))[2]


def test_no_partial_answer_on_unsupported_qualifications():
    for q in (QUESTION.replace("且", "或"), QUESTION.replace("吗", "且免邮"),
              QUESTION.replace("原配", "锂"), QUESTION.replace("原配", "两节原配")):
        assert answer(q, RADIO, WEIGHT)[2]


def test_same_code_different_variant_or_invalid_exemption():
    office = product("雪燕R51办公鼠标支持蓝牙连接。")
    gaming = product("雪燕R51游戏鼠标装入原配电池后整机重81克。", "w")
    assert answer(QUESTION, office, gaming)[2]
    for text in ("雪燕R51支持接收器连接电脑，无须插入接收器。",
                 "雪燕R51不支持蓝牙直连电脑，无须插入接收器。"):
        assert answer("雪燕R51支持接收器连接电脑吗？" if "支持接收器" in text else
                      "雪燕R51支持蓝牙连接吗？", product(text))[2]

"""Do not join two unqualified Bluetooth clauses across products or stores."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa import pairing
from app.qa.scoped_facts import related_clause, rule_scope, scoped_reply, supplementary_kinds
from app.retrieval.evidence_builder import EvidenceHit
from scripts.run_qa_fresh import documents


SHOP = "山林铺"
QUESTION = "这款鼠标蓝牙能记住几台设备，如何切换？"
COUNT = "云杉R8无线鼠标可以保存三台蓝牙设备的配对记录。"
BUTTON = "短按一次云杉R8鼠标侧面的切换键即可在已配对的蓝牙设备之间切换。"


def fact(text, key):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name=SHOP, kind="faq", kind_label="问答",
        content=text, review_status="confirmed", trust_status="manual", source_url="https://shop.example/",
        evidence=text, extracted_at=now, updated_at=now, score=.91, matched_terms=[],
        credibility_score=80, freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("style", ["short", "casual"])
def test_fresh_questions_reach_joint_check_and_quote_both_facts(style):
    _, items, _, pairs = documents()
    question = pairs["c3"][style]
    hits = [fact(row["text"], key) for key, row in items.items() if key.startswith("c")]
    assert pairing.request(question)
    assert rule_scope(question) == (question, "")
    assert set(supplementary_kinds(question, "")) >= {"products", "faq"}
    assert all(related_clause(h.content, "", question, SHOP) for h in hits)
    message, ids, reason = scoped_reply(question, list(reversed(hits)), "shop")
    assert ids == pairs["c3"]["requires"] and not reason
    assert all(items[key]["text"] in message for key in ids)
    assert all(part in message for part in ("仅适用于", "栗壳鼠标", "2 台", "短按一次底部圆键", "同时连接数"))


@pytest.mark.parametrize("question", [
    QUESTION, "请问，鼠标可以保留多少台蓝牙设备，怎么切换？",
    "我手上有三台电脑，可以都保留蓝牙配对记录吗？怎样切换设备？",
    "我有两台设备，能都配好蓝牙留着吗？想换到另一台按哪个键？",
    "Bluetooth 模式下可保存多少台设备的配对信息，怎样切换？",
])
def test_other_mouse_with_named_button_and_count(question):
    message, ids, reason = scoped_reply(question, [fact(BUTTON, "s"), fact(COUNT, "m")], "shop")
    assert not reason and ids == ["m", "s"]
    assert "云杉R8鼠标" in message and "3 台" in message and "短按一次侧面切换键" in message
    assert COUNT in message and BUTTON in message


def test_state_the_alternate_press_only_when_present():
    action = BUTTON.replace("短按一次", "长按").replace("。", "，短按会进入重新配对模式。")
    memory = "云杉R8鼠标最多能记住四台蓝牙设备。"
    message, ids, reason = pairing.reply(QUESTION, SHOP, [fact(memory, "m"), fact(action, "s")])
    assert not reason and ids == ["m", "s"]
    assert "4 台" in message and "长按一次侧面切换键" in message and "短按会进入重新配对模式" in message


def test_supported_count_alone_cannot_prove_maximum():
    question = "蓝牙最多能记几台，怎么切换？"
    items = [fact(COUNT, "m"), fact(BUTTON, "s")]
    assert not pairing.reply(question, SHOP, items)[1]
    maximum = fact(COUNT.replace("可以保存", "最多可以保存").replace("记录", "信息"), "max")
    for order in (items + [maximum], [maximum] + items):
        message, ids, reason = pairing.reply(question, SHOP, order)
        assert not reason and ids == ["max", "s"] and maximum.content in message


@pytest.mark.parametrize("question", [
    "我有四台电脑，能都配好蓝牙留着吗？怎么切换？",
    "海外版鼠标蓝牙能记几台，怎么切换？",
    "这款鼠标可同时连接几台蓝牙设备，怎么切换？",
    "蓝牙能记几台，如何切换，能一拖三吗？",
    "我有1 2台设备，能都配好蓝牙留着吗？怎么切换？",
])
def test_dont_assert_a_limit_or_serve_other_intents(question):
    _, ids, reason = pairing.reply(question, SHOP, [fact(COUNT, "m"), fact(BUTTON, "s")])
    assert not ids and reason


@pytest.mark.parametrize("other", [
    "云杉R80无线鼠标重62克。", "云杉R8-Pro鼠标的滚轮静音。", "另一款鼠标售后另议。",
    "云杉R8鼠标和云杉R9鼠标均支持蓝牙。", "R9保修一年。", "鼠标仅限部分设备可切换。",
    "切换按键仅限第二代。", "节日赠品不含蓝牙模块。", "配对记录仅保留一天。",
    COUNT.replace("三台", "两台"), BUTTON.replace("短按一次", "长按"),
])
def test_additional_identity_or_ambiguous_or_conflicting_clause(other):
    assert related_clause(other, "", QUESTION, SHOP)
    message, ids, reason = scoped_reply(QUESTION, [fact(BUTTON, "s"), fact(COUNT, "m"), fact(other, "x")], "shop")
    assert not ids and reason and COUNT not in message
    if other.startswith(("云杉R8无线鼠标可以", "长按")):
        assert reason == "conflicting_scoped_evidence"


@pytest.mark.parametrize("attribute", [
    {"merchant_id": "other"}, {"merchant_id": ""}, {"merchant_name": "山林分店"},
    {"source_kind": "passage"}, {"trust_status": "conflict"}, {"review_status": "pending"},
    {"conflict_group_id": "g"}, {"freshness_status": "stale"}, {"credibility_score": 0},
    {"kind": "hours"}, {"item_id": "m"}, {"section_path": "旧版本"},
    {"snippet": BUTTON[:-1]}, {"entity_key": "sku:r80"}, {"evidence": BUTTON + "限海外版。"},
])
def test_invalid_button_source(attribute):
    message, ids, reason = pairing.reply(QUESTION, SHOP, [
        fact(COUNT, "m"), replace(fact(BUTTON, "s"), **attribute)])
    assert not ids and reason and "3 台" not in message


@pytest.mark.parametrize("count,button", [
    ("", BUTTON), (COUNT, ""), (COUNT, BUTTON.replace("R8", "R80")),
    (COUNT.replace("R8", "R8S"), BUTTON), (COUNT + "仅限部分电脑。", BUTTON),
    (COUNT.replace("三台", "一台"), BUTTON), ("云杉R8鼠标最多能同时连接三台蓝牙设备。", BUTTON),
    (COUNT, BUTTON.replace("一次", "两次")), (COUNT, BUTTON.replace("已配对的蓝牙设备", "电脑")),
    (COUNT, BUTTON.replace("。", "，短按会进入重新配对模式。")),
    (COUNT, BUTTON + "长按仅适用于新版。"),
])
def test_never_fall_back_to_one_quote(count, button):
    hits = [fact(s, key) for s, key in ((count, "m"), (button, "s")) if s]
    message, ids, reason = scoped_reply(QUESTION, hits, "shop")
    assert not ids and reason and "侧面切换键" not in message


@pytest.mark.parametrize("subject", ["这款", "本店", "全系", "无线", "云杉R 8", "普通", "旧款云杉", "品牌"])
def test_not_an_explicit_product_identity(subject):
    hits = [fact(t.replace("云杉R8", subject), key) for t, key in [(COUNT, "m"), (BUTTON, "s")]]
    assert not pairing.reply(QUESTION, SHOP, hits)[1]

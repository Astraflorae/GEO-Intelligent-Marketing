"""Do not join two unqualified Bluetooth clauses across products or stores."""
from dataclasses import replace
from datetime import UTC, datetime
import json
from pathlib import Path

import pytest

from app.qa import pairing
from app.qa.scoped_facts import related_clause, rule_scope, scoped_reply, supplementary_kinds
from app.retrieval.evidence_builder import EvidenceHit
from scripts.run_qa_fresh import documents


SHOP = "山林铺"
QUESTION = "这款鼠标蓝牙能记住几台设备，如何切换？"
COUNT = "云杉R8无线鼠标可以保存三台蓝牙设备的配对记录。"
BUTTON = "短按一次云杉R8鼠标侧面的切换键即可在已配对的蓝牙设备之间切换。"
SLOTS = "云杉R8无线鼠标内置4个蓝牙记忆槽，每个记忆槽对应一台设备。"
MODE = "云杉R8鼠标在蓝牙模式下，长按滚轮前方的配对键三秒就会切换至下一台已配对的设备。"
PATH = Path(__file__).resolve().parents[3] / "research/fixtures/qa_path/devices.json"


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


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("key,parts", [
    ("i1", ("岚尾豆", "最多可记住 3 台", "短按一次底部圆键", "下一台")),
    ("j1", ("浮梭梨", "最多可记住 2 台", "长按滚轮后方的方键 2 秒", "另一台")),
])
def test_path_questions_quoted_after_development_review(key, parts, style):
    data = json.loads(PATH.read_bytes())
    row = data["pairs"][key]
    q = row[style]
    hits = [replace(fact(item["text"], item_id), kind=item["kind"], merchant_name=data["merchants"][key[0]])
            for item_id, item in data["items"].items() if item_id.startswith(key[0])]
    assert pairing.request(q) and rule_scope(q) == (q, "")
    assert all(related_clause(h.content, "", q, h.merchant_name) for h in hits)
    message, ids, reason = scoped_reply(q, list(reversed(hits)), "shop")
    assert not reason and ids == row["requires"]
    assert all(data["items"][id_]["text"] in message for id_ in ids)
    summary = message.splitlines()[0]
    assert all(part in summary for part in (*parts, "在蓝牙模式下", "已配对设备", "同时连接数"))
    assert "静音" not in message and "接收器" not in message


@pytest.mark.parametrize("gesture", ["按住", "长按"])
def test_different_memory_quantity_position_and_hold_time(gesture):
    instruction = MODE.replace("长按", gesture)
    other = "云杉R8鼠标底部的滑块可以在静音点击与有声点击之间切换。"
    q = "鼠标用蓝牙能记多少台电脑？配对后怎样从一台切换到下一台？"
    message, ids, reason = scoped_reply(q, [fact(other, "a"), fact(instruction, "s"), fact(SLOTS, "m")], "shop")
    assert not reason and ids == ["m", "s"] and SLOTS in message and instruction in message
    assert "4 台" in message and "滚轮前方的配对键 3 秒" in message and "下一台" in message


@pytest.mark.parametrize("bad", [
    MODE.replace("蓝牙模式", "无线模式"), MODE.replace("在蓝牙模式下，", ""),
    MODE.replace("三秒", ""), MODE.replace("三秒", "3.5秒"), MODE.replace("三秒", "1 3秒"),
    MODE.replace("三秒", "约三秒"), MODE.replace("长按", "短按"), MODE.replace("长按", "双击"),
    MODE.replace("下一台已配对的设备", "下一台设备"), MODE.replace("下一台已配对的设备", "静音点击"),
    MODE.replace("下一台已配对的设备", "下一台未配对设备"),
    MODE.replace("滚轮前方的", ""), MODE.replace("三秒", "三秒，短按两次"),
    MODE.replace("长按", "每短按两次").replace("三秒", ""),
    MODE + "此操作仅限新版。", MODE.replace("R8", "R9"),
    "云杉R8鼠标侧面拨杆可在有声点击和静音点击之间切换。",
])
def test_mode_and_gesture_require_complete_instructions(bad):
    text, ids, reason = scoped_reply(QUESTION, [fact(SLOTS, "m"), fact(bad, "s")], "shop")
    assert not ids and reason and "4 台" not in text


@pytest.mark.parametrize("bad", [
    SLOTS.split("，")[0] + "。", SLOTS.replace("一台", "两台"), SLOTS.replace("蓝牙", "无线"),
    SLOTS.replace("每个记忆槽", "部分记忆槽"), SLOTS.replace("每个记忆槽", "每个记忆位"),
    SLOTS.replace("一台设备", "一台同时连接的设备"), SLOTS.replace("4个", "约4个"),
    SLOTS + "需安装新驱动。", SLOTS.replace("4个", "1个"),
])
def test_each_memory_slot_must_explicitly_correspond_to_one_device(bad):
    text, ids, reason = scoped_reply(QUESTION, [fact(bad, "m"), fact(MODE, "s")], "shop")
    assert not ids and reason and "配对键" not in text


@pytest.mark.parametrize("extra", [
    MODE.replace("三秒", "4秒"), MODE.replace("前方", "后方"), MODE.replace("配对键", "切换键"),
    MODE.replace("长按", "短按一次").replace("三秒", ""), SLOTS.replace("4个", "两个"),
])
def test_conflicting_times_keys_or_gestures(extra):
    _, ids, reason = scoped_reply(QUESTION, [fact(SLOTS, "m"), fact(MODE, "s"), fact(extra, "x")], "shop")
    assert not ids and reason == "conflicting_scoped_evidence"


def test_equal_durations_are_compatible_but_mixed_exception_is_not_ignored():
    hits = [fact(SLOTS, "m"), fact(MODE, "s"), fact(MODE.replace("三秒", "3秒钟"), "t")]
    message, ids, reason = scoped_reply(QUESTION, hits, "shop")
    assert not reason and ids == ["m", "s"] and "3 秒" in message
    text = "云杉R8鼠标侧面拨杆可在有声点击和静音点击之间切换。蓝牙只能记住一台。"
    assert not scoped_reply(QUESTION, [*hits, fact(text, "x")], "shop")[1]

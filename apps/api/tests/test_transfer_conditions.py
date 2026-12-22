"""Verify under-specified product and restaurant requests in a disposable PostgreSQL catalog."""
import os
import re
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.db import SessionLocal, engine
from app.models import ChatMessage, Conversation
from app.qa.service import answer_events, message_payload
from scripts import run_qa_fresh as fresh


@pytest.fixture
def catalog():
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    assert engine.url.host == "127.0.0.1" and engine.url.username == "geo_isolated"
    with engine.connect() as conn:
        outer = conn.begin()
        try:
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
                yield db, *fresh.documents()
        finally:
            outer.rollback()


def ask(catalog, qid, kind=""):
    db, merchants, items, questions, _ = catalog
    merchant, question = questions[qid]
    ids = fresh.base.original.seed(db, merchants, items)
    cid = fresh.base.uid("conditions-" + qid)
    db.add(Conversation(id=cid, merchant_id=fresh.base.uid(merchant)))
    db.commit()
    with patch("app.qa.service._stream_visible", side_effect=AssertionError("unexpected generation")) as stream:
        model = SimpleNamespace(name="unexpected", provider="test")
        events = list(answer_events(db, cid, question, kind, False, model))
    stream.assert_not_called()
    assert events[-1][0] == "done"
    assert all(name not in {"token", "error"} and data.get("stage") != "llm" for name, data in events)
    preview = next(data["sources"] for name, data in events if name == "sources")
    assert all(not src["cited"] for src in preview)
    final = events[-1][1]
    assert final["status"] in {"completed", "no_knowledge"}
    db.expire_all()
    saved = message_payload(db.get(ChatMessage, final["id"]))
    for key in ("content", "status", "trust", "refuse_reason", "provider"):
        assert saved[key] == final[key]
    assert {s["item_id"]: s for s in saved["sources"]} == {s["item_id"]: s for s in final["sources"]}
    for sources in (preview, final["sources"], saved["sources"]):
        assert {s["item_id"] for s in sources} == {s["item_id"] for s in preview}
        assert all(ids[s["item_id"]].startswith(merchant) for s in sources)
        assert all(not kind or s["kind"] == kind for s in sources)
    return final, ids


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("pair,patterns", [
    ("c1", ("栗壳", r"86\s*克", "五号电池")),
    ("c2", ("栗壳", "电池盖内侧", "卡槽")),
    ("d1", ("浅湾", "购买", r"两年|2\s*年|24\s*个月")),
    ("d2", ("浅湾", "中键", "有声|有声音|不静音")),
    ("e2", ("周六|星期六|礼拜六", "电话")),
    ("f1", ("14:00|下午2点|下午两点", "不能|已过|超过|已超|不再|已停|不接|过了|无法|晚于")),
    ("f2", ("微信", "提前一天|前一天|提前1天|今天")),
    ("c3", ("栗壳", r"记住 2 台", "短按一次底部圆键", "不能用于推断同时连接数")),
    ("e3", ("若外送与门店标价相同", r"26 元", r"4 元", r"合计约 30 元", "实际可送情况")),
], ids=["battery", "receiver", "warranty", "middle_button", "weekend", "delivery", "group",
        "paired_switch", "distance_total"])
def test_grounded_conditions(catalog, pair, patterns, style):
    _, _, items, _, pairs = catalog
    row, ids = ask(catalog, f"{pair}-{style}")
    assert row["provider"] == "local_evidence" and row["status"] == "completed", row["content"]
    assert row["trust"] == "grounded" and not row["refuse_reason"], row["content"]
    for pattern in patterns:
        assert re.search(pattern, row["content"]), row["content"]
    # The cutoff only applies on an opening day. Check the weekday as well.
    required = {"f01", "f02"} if pair == "f1" else set(pairs[pair]["requires"])
    cited = [s for s in row["sources"] if s["cited"]]
    assert len(cited) == row["timings"]["rule_evidence_hits"] == len(required)
    assert {ids[s["item_id"]] for s in cited} == required
    for source in cited:
        text = items[ids[source["item_id"]]]["text"]
        assert source["content"] == source["evidence"] == text
        assert text in row["content"]


def assert_abstention(row):
    assert row["trust"] in {"unverified", "not_applicable"} and row["refuse_reason"], row["content"]
    assert not any(s["cited"] for s in row["sources"])


@pytest.mark.parametrize("pair,entry", [
    ("c1", "c01"), ("c2", "c04"), ("d1", "d05"), ("d2", "d06"),
    ("e2", "e06"), ("f1", "f01"), ("f1", "f02"), ("f2", "f06"),
    ("c3", "c02"), ("c3", "c03"), ("e3", "e04"), ("e3", "e05"),
])
def test_other_merchant_cannot_supply_missing_conditions(catalog, pair, entry):
    items = catalog[2]
    removed = items.pop(entry)
    items["a07"] = removed
    row, _ = ask(catalog, pair + "-casual")
    assert_abstention(row)
    assert removed["text"] not in row["content"]


@pytest.mark.parametrize("pair,entry,old,new", [
    ("c1", "c01", "86克", "77克"),
    ("c2", "c04", "电池盖内侧", "包装盒底部"),
    ("d1", "d05", "两年", "三年"),
    ("d2", "d06", "普通有声按键", "静音按键"),
    ("c3", "c02", "两台", "三台"),
    ("c3", "c03", "底部", "侧面"),
])
def test_no_silent_model_choice(catalog, pair, entry, old, new):
    items = catalog[2]
    original = items[entry]
    model = "栗壳" if pair.startswith("c") else "浅湾"
    other = original["text"].replace(model, "远峰").replace(old, new)
    assert new in other and "远峰" in other
    items[pair[0] + "07"] = dict(original, text=other)
    row, _ = ask(catalog, pair + "-short")
    assert_abstention(row)
    assert original["text"] not in row["content"] and other not in row["content"]


@pytest.mark.parametrize("pair,entry", [("e2", "e06"), ("f1", "f02"), ("f2", "f06"),
                                         ("e3", "e04"), ("e3", "e05")])
def test_branch_restrictions_are_not_universal(catalog, pair, entry):
    items = catalog[2]
    items[entry]["text"] = "仅限西街分店，" + items[entry]["text"]
    row, _ = ask(catalog, pair + "-short")
    assert_abstention(row)
    assert items[entry]["text"] not in row["content"]


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("pair,checks", [
    ("g1", ["56", "62", "6 元"]),
    ("g2", ["当天 16:00 前", "余量需另行确认"]),
    ("h1", ["135", "145", "10 元"]),
    ("g3", ["11", "20"]),
    ("h2", ["大厅", "免费"]),
    ("i1", ["蓝牙模式", "底部圆键", "短按", "3 台"]),
    ("j1", ["蓝牙", "滚轮后方", "长按", "2 秒", "2 台"]),
    ("i2", ["七十八克", "不含接收器"]),
    ("i3", ["左侧", "网页前进", "网页后退"]),
    ("j2", ["十八个月", "签收", "整机保修"]),
    ("j3", ["布质收纳袋"]),
    ("j4", ["充电线", "长度"]),
])
def test_post_observation_regression(catalog, pair, checks, style):
    from scripts.run_qa_path import corpus

    db = catalog[0]
    merchants,items,questions,pairs = corpus("new")
    row,ids = ask((db,merchants,items,questions,pairs),f"{pair}-{style}")
    assert row["provider"] == "local_evidence", row["content"]
    assert all(t in row["content"] for t in checks), row["content"]
    if not pairs[pair]["requires"]:
        assert_abstention(row)
        return
    assert row["trust"] == "grounded" and not row["refuse_reason"], row["content"]
    cited = {ids[s["item_id"]] for s in row["sources"] if s["cited"]}
    assert cited == set(pairs[pair]["requires"])
    assert all(items[k]["text"] in row["content"] for k in cited)

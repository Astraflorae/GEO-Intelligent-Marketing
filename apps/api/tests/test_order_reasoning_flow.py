"""Order calculations must use the visible originals, both live and after reloading."""
import os
import re
from unittest.mock import patch

import pytest

from app.db import SessionLocal, engine
from app.models import ChatMessage, Conversation, KnowledgeItem
from app.qa.service import answer_events, message_payload
from scripts import run_qa_transfer as trial, run_qa_fresh


@pytest.fixture
def catalog():
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    assert engine.url.host == "127.0.0.1" and engine.url.username == "geo_isolated"
    merchants, items, questions, _ = run_qa_fresh.documents()
    with engine.connect() as conn:
        outer = conn.begin()
        try:
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
                ids = trial.original.seed(db, merchants, items)
                yield db, ids, items, questions
        finally:
            outer.rollback()


def ask(catalog, qid, kind=""):
    db, ids, _, questions = catalog
    merchant, question = questions[qid]
    cid = trial.uid("order-" + qid)
    db.add(Conversation(id=cid, merchant_id=trial.uid(merchant)))
    db.commit()
    with patch("app.qa.service._stream_visible", side_effect=AssertionError("unexpected generation")) as stream:
        events = list(answer_events(db, cid, question, kind, False, None))
    stream.assert_not_called()
    assert events[-1][0] == "done"
    assert all(name not in {"token", "error"} and data.get("stage") != "llm" for name, data in events)
    preview = next(data["sources"] for name, data in events if name == "sources")
    assert all(not src["cited"] for src in preview)
    final = events[-1][1]
    db.expire_all()
    saved = message_payload(db.get(ChatMessage, final["id"]))
    for key in ("content", "status", "trust", "refuse_reason", "provider"):
        assert saved[key] == final[key]
    assert {s["item_id"]: s for s in saved["sources"]} == {s["item_id"]: s for s in final["sources"]}
    for row in (final, saved):
        assert row["provider"] == "local_evidence", row["content"]
        assert row["status"] == "completed" and not row["model_name"]
        assert not row["timings"].get("llm_prompt_hits")
        assert {s["item_id"] for s in row["sources"]} == {s["item_id"] for s in preview}
        assert all(ids[s["item_id"]].startswith(merchant) for s in row["sources"])
    return preview, final, saved


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("pair,required,values", [
    ("a1", {"a01", "a02"}, (r"20:50",)),
    ("a2", {"a03"}, ("免费",)),
    ("b1", {"b02", "b03"}, (r"(?<!\d)48\s*元", r"配送费[为是]?\s*6\s*元")),
    ("b2", {"b01"}, (r"13:45",)),
    ("b3", {"b04"}, ("仅接受电话预订", "当天中午十二点前")),
])
def test_direct_order_answers(catalog, pair, required, values, style):
    _, ids, items, _ = catalog
    _, final, saved = ask(catalog, f"{pair}-{style}")
    for row in (final, saved):
        assert row["trust"] == "grounded" and not row["refuse_reason"], row["content"]
        assert all(re.search(value, row["content"]) for value in values), row["content"]
        cited = [s for s in row["sources"] if s["cited"]]
        assert len(cited) == row["timings"]["rule_evidence_hits"] == len(required)
        assert {ids[s["item_id"]] for s in cited} == required
        for source in cited:
            text = items[ids[source["item_id"]]]["text"]
            assert source["content"] == source["evidence"] == text
            assert text in row["content"]


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("case", ["filtered", "edited"])
def test_no_price_inference_from_hidden_or_changed_entry(catalog, style, case):
    db, ids, items, _ = catalog
    if case == "edited":
        price = db.get(KnowledgeItem, trial.uid("item-b03"))
        price.content = price.content.replace("二十四元", "二十五元")
        assert price.content != price.evidence
        db.commit()
    preview, final, saved = ask(catalog, f"b1-{style}", "faq" if case == "filtered" else "")
    if case == "filtered":
        for sources in (preview, final["sources"], saved["sources"]):
            assert any(ids[s["item_id"]] == "b02" for s in sources)
            assert all(s["kind"] == "faq" and ids[s["item_id"]] != "b03" for s in sources)
            assert items["b03"]["text"] not in str(sources)
    for row in (final, saved):
        assert row["trust"] == "unverified" and row["refuse_reason"] == "insufficient_scoped_evidence"
        assert not any(s["cited"] for s in row["sources"])
        assert not re.search(r"(?:24|25|48|50|6|二十四|二十五|四十八|五十|六)\s*元", row["content"])


def test_updated_price_reaches_free_delivery_threshold(catalog):
    db, ids, _, _ = catalog
    price = db.get(KnowledgeItem, trial.uid("item-b03"))
    previous = price.content
    price.content = price.evidence = previous.replace("二十四元", "二十五元")
    updated = price.content
    db.commit()
    _, final, saved = ask(catalog, "b1-short")
    for row in (final, saved):
        assert row["trust"] == "grounded" and not row["refuse_reason"]
        assert {ids[s["item_id"]] for s in row["sources"] if s["cited"]} == {"b02", "b03"}
        assert updated in row["content"] and previous not in row["content"]
        assert re.search(r"25\s*元\s*=\s*50\s*元", row["content"])
        assert "本单免收配送费" in row["content"]


@pytest.mark.parametrize("style", ["short", "casual"])
@pytest.mark.parametrize("pair,refs,expected", [
    ("e1", {"e03"}, "提供儿童餐椅"),
    ("e4", set(), "不足以确认"),
    ("f3", {"f04", "f05"}, "24 元，已达到 20 元"),
    ("d3", {"d01", "d04"}, "无需另购电池"),
])
def test_fresh_questions_after_review(catalog, pair, refs, expected, style):
    _, ids, items, _ = catalog
    _, final, saved = ask(catalog, pair + "-" + style)
    for row in (final, saved):
        assert row["trust"] == ("grounded" if refs else "unverified")
        assert {ids[s["item_id"]] for s in row["sources"] if s["cited"]} == refs
        assert expected in row["content"]
        assert all(items[ref]["text"] in row["content"] for ref in refs)
        if not refs:
            assert "26" not in row["content"]


@pytest.mark.parametrize("pair,entry,before,after", [
    ("f3", "f04", "12元", "8元"),
    ("f3", "f05", "20元", "24元"),
    ("d3", "d04", "浅湾", "浅湾新版"),
    ("d3", "d01", "内置充电电池", "需另购电池"),
])
def test_changed_facts_take_precedence(catalog, pair, entry, before, after):
    db = catalog[0]
    fact = db.get(KnowledgeItem, trial.uid("item-" + entry))
    assert before in fact.content
    fact.content = fact.evidence = fact.content.replace(before, after)
    db.commit()
    _, row, _ = ask(catalog, pair + "-casual")
    if pair == "d3":
        assert row["trust"] == "unverified" and "无需另购" not in row["content"]
        assert not any(s["cited"] for s in row["sources"])
    else:
        assert row["trust"] == "grounded"
        assert ("16 元，未达到 20 元" if entry == "f04" else "24 元，已达到 24 元") in row["content"]

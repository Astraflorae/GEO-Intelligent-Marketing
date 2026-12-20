"""Trace product-specific replies from a disposable catalog to a saved conversation."""
import os
import re
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.db import SessionLocal, engine
from app.models import ChatMessage, Conversation
from app.qa.service import answer_events, message_payload
from scripts import run_qa_transfer as trial


@pytest.fixture
def catalog():
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    assert engine.url.host == "127.0.0.1" and engine.url.username == "geo_isolated"
    with engine.connect() as conn:
        outer = conn.begin()
        try:
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
                yield db, *trial.documents()
        finally:
            outer.rollback()


def ask(catalog, qid, kind=""):
    db, merchants, items, questions, _ = catalog
    merchant, question = questions[qid]
    ids = trial.original.seed(db, merchants, items)
    cid = trial.uid("equipment-" + qid)
    db.add(Conversation(id=cid, merchant_id=trial.uid(merchant)))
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
@pytest.mark.parametrize("pair,pattern", [
    ("x1", r"68\s*克.*未计入接收器"),
    ("x2", r"(?:两|二|2)\s*台.*短按|短按.*(?:两|二|2)\s*台"),
    ("x3", "电池盖内侧的卡槽"),
    ("y1", r"80\s*厘米"),
    ("y3", r"签收.*18\s*个月.*签收.*3\s*个月"),
], ids=["mass", "pairing", "receiver", "cable_length", "warranty"])
def test_equipment_originals(catalog, pair, pattern, style):
    _, _, items, _, pairs = catalog
    row, ids = ask(catalog, f"{pair}-{style}")
    assert row["provider"] == "local_evidence" and row["status"] == "completed"
    assert row["trust"] == "grounded" and not row["refuse_reason"], row["content"]
    assert re.search(pattern, row["content"], re.S), row["content"]
    required = set(pairs[pair]["requires"])
    cited = [s for s in row["sources"] if s["cited"]]
    assert len(cited) == row["timings"]["rule_evidence_hits"] == len(required)
    assert {ids[s["item_id"]] for s in cited} == required
    for source in cited:
        text = items[ids[source["item_id"]]]["text"]
        assert source["content"] == source["evidence"] == text
        assert text in row["content"]


@pytest.mark.parametrize("pair,entry", [
    ("x1", "x01"), ("x2", "x02"), ("x2", "x03"), ("x3", "x04"),
    ("y1", "y02"), ("y3", "y04"), ("y3", "y05"),
])
@pytest.mark.parametrize("case", ["missing", "other_model"])
def test_no_substitution_across_models_or_shops(catalog, pair, entry, case):
    items = catalog[2]
    original = items.pop(entry)
    # A different shop carries the original. The current one may have a similar model.
    items["a07"] = original
    if case == "other_model":
        name = "轻舟" if pair.startswith("x") else "小岬"
        items[entry] = dict(original, text=original["text"].replace(name, name + "升级版"))
    row, _ = ask(catalog, pair + "-casual")
    assert row["trust"] in {"unverified", "not_applicable"} and row["refuse_reason"], row["content"]
    assert not any(s["cited"] for s in row["sources"])
    assert original["text"] not in row["content"] and "升级版" not in row["content"]


@pytest.mark.parametrize("kind", ["faq", "products"])
def test_pairing_needs_both_kinds(catalog, kind):
    row, _ = ask(catalog, "x2-short", kind)
    assert row["sources"] and not any(s["cited"] for s in row["sources"])
    assert row["trust"] == "unverified" and row["refuse_reason"]
    assert not re.search(r"(?:两|二|2)\s*台|短按一次", row["content"])


@pytest.mark.parametrize("pair,entry,old,new", [
    ("x1", "x01", "68", "86"),
    ("x2", "x02", "两个", "三个"),
    ("y1", "y02", "80", "120"),
    ("y3", "y05", "3 个月", "6 个月"),
])
def test_inconsistent_same_model_evidence(catalog, pair, entry, old, new):
    items = catalog[2]
    original = items[entry]
    altered = original["text"].replace(old, new)
    assert altered != original["text"]
    items[pair[0] + "07"] = dict(original, text=altered)
    row, _ = ask(catalog, pair + "-short")
    assert row["trust"] == "unverified" and row["refuse_reason"], row["content"]
    assert original["text"] not in row["content"] and altered not in row["content"]

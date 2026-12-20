"""Local corrections after the transfer trial. No use of the old scores."""
import os
from unittest.mock import patch

import pytest

from app.db import engine, SessionLocal
from app.models import ChatMessage, Conversation
from app.qa.service import answer_events, message_payload
from scripts import run_qa_transfer as trial


def test_component_questions_abstain_and_booking_keeps_cutoff():
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    assert engine.url.host == "127.0.0.1" and engine.url.username == "geo_isolated"
    merchants, items, questions, _ = trial.documents()
    with engine.connect() as conn:
        outer = conn.begin()
        try:
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
                ids = trial.original.seed(db, merchants, items)
                for qid in ("x4-short", "x4-casual", "y4-short", "y4-casual", "b3-short"):
                    merchant, question = questions[qid]
                    cid = trial.uid("chat-" + qid)
                    db.add(Conversation(id=cid, merchant_id=trial.uid(merchant)))
                    db.commit()
                    with patch("app.qa.service._stream_visible", side_effect=AssertionError("unexpected generation")):
                        events = list(answer_events(db, cid, question, "", False, None))
                    assert events[-1][0] == "done" and all(e not in {"token", "error"} for e, _ in events)
                    final = events[-1][1]
                    db.expire_all()
                    saved = message_payload(db.get(ChatMessage, final["id"]))
                    for row in (saved, final):
                        assert row["provider"] == "local_evidence", qid
                        cited = [ids[s["item_id"]] for s in row["sources"] if s["cited"]]
                        if qid == "b3-short":
                            assert cited == ["b04"] and row["trust"] == "grounded"
                            assert items["b04"]["text"] in row["content"]
                        else:
                            assert not cited and row["trust"] == "unverified"
                            assert row["refuse_reason"] == "insufficient_scoped_evidence"
                            assert ("滚轮中键" if merchant == "x" else "边充电边使用") in row["content"]
        finally:
            outer.rollback()

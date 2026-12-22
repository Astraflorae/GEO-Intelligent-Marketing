"""Replay frozen synthetic CPU outputs through today's parser without invoking a model."""

from datetime import UTC, datetime
import os
import re
from time import perf_counter

import pytest

from app.db import SessionLocal, engine
from app.llm.base import LanguageModel
from app.models import ChatMessage, Conversation
from app.qa import grounding, service
from app.retrieval.evidence_builder import EvidenceHit, LABELS
from scripts import score_qa_generation as study


_PRIVATE = re.compile(r"CITED|引用条目|[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}", re.I)
_QUOTES = {"before/m01": {"x02", "x04"}, "before/m10": {"z03", "z05"}}


@pytest.fixture(scope="module")
def records():
    rows = study.verify()
    assert len(rows) == 48
    assert sum(bool(row["requests"]) for row in rows.values()) == 39
    assert sum(len(row["requests"]) for row in rows.values()) == 42
    assert sum("CITED:" in row["content"] for row in rows.values()) == 22
    return rows


class FrozenModel(LanguageModel):
    provider = "offline-replay"
    name = "recorded-output"

    def __init__(self, calls, split):
        self.calls = calls
        self.split = split
        self.index = 0

    def stream(self, messages):
        assert self.index < len(self.calls), "unexpected model request"
        call = self.calls[self.index]
        assert messages == call["messages"], "do not apply a recording to a different prompt"
        self.index += 1
        self.last_finish_reason = call["finish"]
        if self.split:
            yield from call["raw"]
        else:
            yield call["raw"]


def _prompt_sources(row, merchants, items):
    prompt = row["requests"][0]["messages"][1]["content"]
    uid = study.run.uid
    keys = sorted(row["sources"], key=lambda k: prompt.index(uid("item-" + k)))
    stamp = datetime.fromisoformat(row["finished_at"]).astimezone(UTC)
    hits = []
    for rank, key in enumerate(keys, 1):
        entry = items[key]
        hits.append(EvidenceHit(
            rank=rank, item_id=uid("item-" + key), merchant_id=uid(key[0]),
            merchant_name=merchants[key[0]][0], kind=entry["kind"], kind_label=LABELS[entry["kind"]],
            content=entry["text"], review_status="confirmed", trust_status="extracted",
            source_url=f"https://{key[0]}.example.test/{key}", evidence=entry["text"],
            extracted_at=stamp, updated_at=stamp, score=0, matched_terms=[], source_class="official_site",
            credibility_score=80, freshness_status="fresh",
        ))
    scope = grounding.prepare_evidence(hits)
    assert prompt.endswith(scope.text)
    return scope


@pytest.mark.parametrize("split", [False, True], ids=["whole", "character"])
def test_historical_generated_text_and_citations(records, split):
    # The earlier router sent some questions to generation that are now
    # handled directly. Replay all 39 recorded generations *after* routing.
    merchants, items, _ = study.run.replay.documents()
    for key, row in records.items():
        if not row["requests"]:
            assert not _PRIVATE.search(row["content"]), key
            continue
        scope = _prompt_sources(row, merchants, items)
        expected = row["content"] if key in _QUOTES else grounding.NO_KNOWLEDGE
        buf = service._StreamBuf()
        model = FrozenModel(row["requests"], split)
        start = perf_counter()
        visible = ""
        for call in row["requests"]:
            events = service._stream_visible(model, call["messages"], buf, start, start + 60, {})
            for event, data in events:
                assert event == "token"
                visible += data["text"]
                assert expected.startswith(visible), key
        assert model.index == len(row["requests"])
        assert buf.raw == "".join(call["raw"] for call in row["requests"])
        assert visible == expected == grounding.visible_answer(buf.raw), key
        answer, trust, cited, note, reason = grounding.finalize(buf.raw, scope)
        # The updated detector can attach a separate warning (e.g. V2 terms
        # were also in the old V5 prompt). Never discard or rewrite the body.
        assert not _PRIVATE.search(answer + note), key
        assert answer == (expected + "\n" + note if note else expected), key
        if key in _QUOTES:
            assert trust == "grounded" and not reason, key
            assert set(cited) == {study.run.uid("item-" + ref) for ref in _QUOTES[key]}, key
        else:
            assert trust == "unverified" and not cited and reason == "no_knowledge", key


@pytest.mark.parametrize("split", [False, True], ids=["whole", "character"])
def test_revised_app_replays_stream_and_saved_sources(records, split):
    """Run all 24 queries, checking changed routes independently of old outputs."""
    revised = {
        "d06": (["b05"], "免收配送费"), "d07": (["b05"], "免收配送费"),
        "d11": (["c05"], "不含饮料"), "d12": (["c04"], "电话预订"),
        "m08": (["y05"], "两台"), "m11": (["z04"], "无法向电脑传输"),
        "d01": (["a02"], "20:00"), "d03": (["a04"], "不提供"), "d09": (["c02"], "全天歇业"),
        "m01": (["x02", "x04"], "高于"), "m03": (["x03"], "低于"),
        "m04": (["x03"], "低于"), "m07": (["y04"], "高于"),
        "m10": (["z03", "z05"], "静音"), "m05": ([], "重量"), "m12": ([], "静音"),
    }
    if os.environ.get("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py and a disposable PostgreSQL")
    assert engine.url.host == "127.0.0.1" and engine.url.username == "geo_isolated"
    merchants, items, questions = study.run.replay.documents()
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
                ids = study.run.seed(db, merchants, items)
                for qid, (merchant, question) in questions.items():
                    row = records["after/" + qid]
                    cid = study.run.uid("chat-" + qid)
                    db.add(Conversation(id=cid, merchant_id=study.run.uid(merchant)))
                    db.commit()
                    model = FrozenModel(row["requests"], split)
                    events = list(service.answer_events(db, cid, question, "", False, model))
                    assert events[-1][0] == "done" and all(k != "error" for k, _ in events), qid
                    calls = [] if qid in revised else row["requests"]
                    assert model.index == len(calls), qid
                    streamed = "".join(data["text"] for event, data in events if event == "token")
                    assert streamed == (grounding.NO_KNOWLEDGE if calls else ""), qid
                    done = events[-1][1]
                    db.expire_all()
                    stored = service.message_payload(db.get(ChatMessage, done["id"]))
                    for result in (done, stored):
                        assert not _PRIVATE.search(result["content"]), qid
                        expected = row["sources"]
                        if qid == "m11":
                            # Keep the historical inputs pinned. The scoped retriever
                            # now drops both V5 leads from the V2 wired-mode question.
                            assert expected == ["z03", "z04", "z05"]
                            assert "V2" in question and "V2" in items["z04"]["text"]
                            assert all("V5" in items[k]["text"] for k in ("z03", "z05"))
                            expected = ["z04"]
                        assert sorted(ids[s["item_id"]] for s in result["sources"]) == expected, qid
                        cited = sorted(ids[s["item_id"]] for s in result["sources"] if s["cited"])
                        if qid in revised:
                            refs, term = revised[qid]
                            assert cited == refs and term in result["content"], qid
                            assert result["provider"] == "local_evidence", qid
                            assert result["timings"]["rule_evidence_hits"] == len(refs), qid
                            assert all(items[k]["text"] in result["content"] for k in refs), qid
                            assert result["trust"] == ("grounded" if refs else "unverified"), qid
                            assert result["refuse_reason"] == ("" if refs else "insufficient_scoped_evidence"), qid
                            continue
                        if row["requests"]:
                            assert result["content"] == grounding.NO_KNOWLEDGE and not cited, qid
                            assert result["refuse_reason"] == "no_knowledge", qid
                        else:
                            assert result["content"] == row["content"] and cited == row["cited"], qid
                        assert result["trust"] == ("unverified" if row["requests"] else row["trust"]), qid
        finally:
            transaction.rollback()

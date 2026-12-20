"""The source drawer may show more evidence than the model received this turn."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.db import SessionLocal, engine
from app.models import ChatMessage, Conversation, KnowledgeItem, KnowledgeLibrary, Merchant
from app.qa import grounding, service
from app.retrieval.evidence_builder import EvidenceHit


VISIBLE = "招牌甜品每日限量供应"
HIDDEN = "每周三赠送双人下午茶"


def _hit(text=VISIBLE, **overrides):
    now = datetime.now(UTC)
    return replace(EvidenceHit(
        rank=1, item_id=str(uuid4()), merchant_id="", merchant_name="测试甜品店",
        kind="faq", kind_label="常见问题", content=text, review_status="confirmed",
        trust_status="manual", source_url="https://dessert.example/", evidence=text,
        extracted_at=now, updated_at=now, score=0.9, matched_terms=[], credibility_score=90,
        freshness_status="fresh", source_class="manual",
    ), **overrides)


def _cited(payload):
    return {source["item_id"] for source in payload["sources"] if source["cited"]}


def _ask(monkeypatch, hits, *replies, history=None):
    """Replay the whole event path, including source snapshots and a fresh DB read."""
    calls = []

    class Model:
        provider = "fixture"
        name = "prompt-check"

        def stream(self, messages):
            calls.append(messages)
            self.last_finish_reason, text = replies[len(calls) - 1]
            yield text

    monkeypatch.setattr(service, "search_for_answer", lambda *args: SimpleNamespace(hits=hits, diagnostics={}))
    with engine.connect() as conn:
        outer = conn.begin()
        with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as db:
            merchant = Merchant(name="测试甜品店", city="大连", industry="餐饮", site="https://dessert.example/")
            db.add(merchant)
            db.flush()
            library = KnowledgeLibrary(merchant_id=merchant.id)
            convo = Conversation(merchant_id=merchant.id)
            db.add_all([library, convo])
            db.flush()
            for hit in hits:
                db.add(KnowledgeItem(id=hit.item_id, library_id=library.id, kind=hit.kind, content=hit.content))
            if history:
                db.add(ChatMessage(conversation_id=convo.id, role="assistant", content=history))
            db.commit()
            events = list(service.answer_events(db, convo.id, "这家店的资料怎么说？", "", False, Model()))
            assert events[-1][0] == "done"
            done = events[-1][1]
            initial = next(payload for name, payload in events if name == "sources")
            assert not _cited(initial)
            db.expire_all()
            stored = service.message_payload(db.get(ChatMessage, done["id"]))
            assert stored["trust"] == done["trust"]
            assert stored["refuse_reason"] == done["refuse_reason"]
            assert _cited(stored) == _cited(done)
            for payload in (initial, done, stored):
                assert {source["item_id"] for source in payload["sources"]} == {hit.item_id for hit in hits}
        outer.rollback()
    return done, events, calls


@pytest.mark.parametrize("explicit", [False, True])
def test_unpacked_candidate_cannot_be_cited_even_if_in_history(monkeypatch, explicit):
    hidden = _hit(HIDDEN)
    hits = [_hit(f"候选{i}") for i in range(6)] + [hidden]
    footer = f"\nCITED: {hidden.item_id}" if explicit else ""
    done, _, calls = _ask(monkeypatch, hits, ("stop", HIDDEN + footer), history=HIDDEN + hidden.item_id)
    assert HIDDEN in calls[0][0]["content"]
    assert hidden.item_id not in calls[0][1]["content"]
    assert done["trust"] == "unverified" and done["refuse_reason"] == "bad_citation"
    assert not _cited(done)


def test_character_budget_excludes_extra_source_and_its_staleness(monkeypatch):
    shown = _hit()
    stale = _hit(HIDDEN, kind="contact", freshness_status="stale")
    budget = len(grounding.prepare_evidence([shown]).text)
    monkeypatch.setattr(grounding, "QA_CONTEXT_CHARS", budget)
    done, _, calls = _ask(monkeypatch, [shown, stale], ("stop", f"{VISIBLE}\nCITED: {stale.item_id}"))
    assert calls[0][1]["content"].endswith(VISIBLE)
    assert stale.item_id not in calls[0][1]["content"]
    assert "过期" not in calls[0][1]["content"] and "过期" not in done["content"]
    assert done["timings"]["llm_prompt_hits"] == 1
    assert done["trust"] == "unverified" and not _cited(done)
    assert {source["content"] for source in done["sources"]} == {VISIBLE, HIDDEN}


def test_empty_prompt_cannot_fall_back_to_retrieval_or_history(monkeypatch):
    monkeypatch.setattr(grounding, "QA_CONTEXT_CHARS", 2)
    done, events, calls = _ask(monkeypatch, [_hit()])
    assert not calls and not _cited(done)
    assert not any(name == "token" for name, _ in events)
    assert done["trust"] == "unverified" and done["timings"]["llm_prompt_hits"] == 0


@pytest.mark.parametrize("snippet", ["", VISIBLE, VISIBLE + HIDDEN])
def test_match_only_exact_prompt_body_no_unseen_tail(monkeypatch, snippet):
    monkeypatch.setattr(grounding, "CONTEXT_SNIPPET_CHARS", len(VISIBLE))
    hit = _hit(VISIBLE + HIDDEN, snippet=snippet)
    scope = grounding.prepare_evidence([hit])
    assert scope.hits[0].content == VISIBLE and scope.hits[0].snippet == VISIBLE
    assert HIDDEN not in scope.text and HIDDEN in hit.content
    assert grounding.finalize(HIDDEN, scope)[1:3] == ("unverified", [])
    assert grounding.finalize(HIDDEN, [hit])[1:3] == ("unverified", [])
    for raw in (VISIBLE, VISIBLE + "\nCITED:", json.dumps({"answer": VISIBLE, "cited_item_ids": []})):
        assert grounding.finalize(raw, scope)[1:3] == ("grounded", [hit.item_id])
    assert grounding.finalize(VISIBLE[:7], scope)[1:3] == ("unverified", [])


@pytest.mark.parametrize("bad", ["x", None, 1, ["x"], [{}], [False], [""]])
def test_invalid_json_citation_cannot_trigger_backfill(bad):
    raw = json.dumps({"answer": VISIBLE, "cited_item_ids": bad})
    assert grounding.finalize(raw, [_hit()])[1:] == ("unverified", [], "", "bad_citation")


def test_legacy_json_answer_and_footer_validate_all_declared_ids():
    hit = _hit()
    raw = json.dumps({"answer": VISIBLE + "\nCITED: x", "cited_item_ids": []})
    assert grounding.visible_answer(raw) == VISIBLE
    assert grounding.finalize(raw, [hit])[1:3] == ("unverified", [])
    outer = json.dumps({"answer": VISIBLE, "cited_item_ids": [hit.item_id]}) + "\nCITED: x"
    assert grounding.finalize(outer, [hit])[1:3] == ("unverified", [hit.item_id])
    malformed = '{"answer": "' + VISIBLE + '", "cited_item_ids": '
    assert grounding.finalize(malformed, [hit])[1:3] == ("unverified", [])


@pytest.mark.parametrize("separator", ["。CITED: ", "！cited：", "。 引用条目：", "\nCITED: ", " CITED: "])
def test_inline_footer_never_streams_or_becomes_history_content(monkeypatch, separator):
    hit = _hit()
    raw = VISIBLE + separator + hit.item_id + "。\nCITED: " + hit.item_id
    expected = VISIBLE + separator[:1].strip()
    done, events, _ = _ask(monkeypatch, [hit], ("stop", raw))
    assert done["content"] == expected and done["trust"] == "grounded"
    assert _cited(done) == {hit.item_id}
    assert all(hit.item_id not in p.get("text", "") for event, p in events if event == "token")
    shown = ""
    for size in range(1, len(raw)+1):
        visible = grounding.visible_answer(raw[:size], streaming=True)
        assert expected.startswith(visible) and visible.startswith(shown)
        shown = visible
    assert shown == expected


def test_partial_marker_release_and_prose_are_preserved():
    for text in ("I was excited: no change.", "请检查引用条目：保修期", "Type C", "引用应注明出处。"):
        assert grounding.visible_answer(text) == text
        assert grounding.parse_output(text)["answer"] == text
    assert grounding.visible_answer("产品为 C", streaming=True) == "产品为"
    assert grounding.visible_answer("产品为 C 型", streaming=True) == "产品为 C 型"


def test_repeated_invalid_footer_and_json_ids_do_not_gain_trust():
    hit = _hit()
    good = f"CITED: {hit.item_id}。"
    for raw in (VISIBLE + "。CITED: x\n" + good, VISIBLE + "。" + good + "\nCITED: x",
                json.dumps({"answer": VISIBLE + "。" + good, "cited_item_ids": ["wrong"]}, ensure_ascii=False),
                json.dumps({"answer": VISIBLE + "。" + good, "conflict_note": "仍需核实。CITED: x"}, ensure_ascii=False)):
        content, trust, cited, note, reason = grounding.finalize(raw, [hit])
        assert trust == "unverified" and cited == [hit.item_id] and reason == "bad_citation"
        assert "CITED" not in content + note and hit.item_id not in content + note


def test_no_evidence_message_never_cites_a_real_item(monkeypatch):
    hit = _hit()
    raw = grounding.NO_KNOWLEDGE + f"CITED: {hit.item_id}。  \n\nCITED: {hit.item_id}"
    done, _, _ = _ask(monkeypatch, [hit], ("stop", raw))
    assert done["content"] == grounding.NO_KNOWLEDGE
    assert not _cited(done) and done["refuse_reason"] == "no_knowledge"
    assert done["trust"] == "unverified"


def test_mixed_ids_keep_only_resolved_links_without_granting_trust():
    hit = _hit()
    raw = f"{VISIBLE}\nCITED: {hit.item_id}，{hit.item_id},x"
    assert grounding.finalize(raw, [hit])[1:] == ("unverified", [hit.item_id], "", "bad_citation")
    assert grounding.finalize(VISIBLE + "\n引用条目：x", [hit])[1:3] == ("unverified", [])
    assert grounding.finalize(grounding.NO_KNOWLEDGE + HIDDEN, [hit])[1:3] == ("unverified", [])
    # A valid ID only indicates an association. Its wording can even contradict the text.
    result = grounding.finalize(f"甜品不限量。\nCITED: {hit.item_id}", [hit])
    assert result[1:3] == ("grounded", [hit.item_id])
    assert "已证实" not in result[0]


def test_ambiguous_id_across_item_and_passage_is_not_a_valid_link():
    hit = _hit()
    passage = replace(hit, source_kind="passage")
    scope = grounding.prepare_evidence([hit], candidates=[hit, passage])
    assert not scope.hits
    assert grounding.finalize(f"{VISIBLE}\nCITED: {hit.item_id}", scope)[1:3] == ("unverified", [])


@pytest.mark.parametrize("removed", [False, True])
def test_empty_retry_replaces_scope_and_continuation_keeps_it(monkeypatch, removed):
    hits = [_hit(f"资料{i}") for i in range(6)]
    hits[0], hits[5] = _hit(), _hit(HIDDEN)
    target = hits[5] if removed else hits[0]
    done, _, calls = _ask(monkeypatch, hits, ("length", ""), ("length", target.content),
                          ("stop", f"。\nCITED: {target.item_id}"))
    assert len(calls) == 3 and done["timings"]["llm_prompt_hits"] == 3
    assert HIDDEN in calls[0][1]["content"] and HIDDEN not in calls[1][1]["content"]
    assert calls[1] == calls[2][:2] and calls[2][2]["content"] == target.content
    assert _cited(done) == (set() if removed else {target.item_id})
    assert done["trust"] == ("unverified" if removed else "grounded")


@pytest.mark.parametrize("conflict", [False, True])
def test_dietary_lead_never_streams_an_ingredient_verdict(monkeypatch, conflict):
    hits = [_hit(trust_status="conflict" if conflict else "manual"),
            _hit("有植物饮品选项", match_method="dietary_lead", credibility_score=10)]
    done, events, calls = _ask(monkeypatch, hits)
    assert not calls and not done["model_name"] and done["trust"] == "unverified"
    assert not any(name == "token" or payload.get("stage") == "llm" for name, payload in events)
    if conflict:
        assert done["refuse_reason"] == "conflicting_evidence"
        assert "冲突" in done["content"]
    else:
        assert done["refuse_reason"] == "partial_dietary_evidence" and not _cited(done)
        assert "资料" in done["content"] and "确认全部动物性成分" in done["content"]


def test_food_content_alone_does_not_trigger_dietary_guard(monkeypatch):
    hit = _hit("有植物饮品选项")
    done, _, calls = _ask(monkeypatch, [hit], ("stop", f"有植物饮品。\nCITED: {hit.item_id}"))
    assert len(calls) == 1 and done["trust"] == "grounded"
    assert _cited(done) == {hit.item_id}


@pytest.mark.parametrize("body", ["这家店的资料怎么说？", "问题：这家店的资料怎么说?", "“这家店 的资料怎么说？”"])
def test_echo_with_real_id_is_not_an_answer(monkeypatch, body):
    hit = _hit()
    done, _, _ = _ask(monkeypatch, [hit], ("stop", body + "\nCITED: " + hit.item_id))
    assert done["trust"] == "unverified" and done["refuse_reason"] == "bad_citation"
    assert not _cited(done) and "重复了问题" in done["content"]


def test_restatement_with_answer_remains_visible(monkeypatch):
    hit = _hit()
    raw = f"这家店的资料怎么说？\n{VISIBLE}。\nCITED: {hit.item_id}"
    done, _, _ = _ask(monkeypatch, [hit], ("stop", raw))
    assert _cited(done) == {hit.item_id} and VISIBLE in done["content"]

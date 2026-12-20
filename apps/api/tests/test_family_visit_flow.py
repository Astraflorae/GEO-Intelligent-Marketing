"""A synthetic family visit requires two independent, compatible facts."""

import json
import os
import socket

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LanguageModel, ModelCallError
from app.main import app

QUESTION = "周六几点打烊，有儿童餐椅吗？"
HOURS = ("hours", "青帆面馆周六营业时间为11:00至20:00。")
NO_CHAIR = ("faq", "青帆面馆不提供儿童餐椅。")
HAS_CHAIR = ("faq", "青帆面馆提供儿童餐椅。")
SITE = "https://family-visit.example.test/"
ITEMS = "/api/knowledge/items"
CHATS = "/api/qa/conversations"


class NoGeneration(LanguageModel):
    provider = "offline-test"
    name = "generation-tripwire"
    calls = 0

    def complete(self, messages):
        self.calls += 1
        raise ModelCallError("复合题不应调用模型。")


@pytest.fixture
def restaurant(monkeypatch):
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    model = NoGeneration()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: model)

    def no_dns(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "offline fixture")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    client = TestClient(app)
    mid = client.post("/api/merchants", json={
        "name": "青帆面馆", "site": SITE, "industry": "餐饮", "city": "大连", "competitors": [],
    }).raise_for_status().json()["id"]
    try:
        yield client, mid, model
    finally:
        client.delete("/api/merchants/" + mid).raise_for_status()
        client.close()


def ask(restaurant, facts):
    client, mid, model = restaurant
    items = {}
    for index, (kind, text) in enumerate(facts):
        iid = client.post(ITEMS, json={
            "merchant_id": mid, "kind": kind, "content": text,
            "evidence": text, "source_url": SITE + str(index),
        }).raise_for_status().json()["id"]
        item = client.put(f"{ITEMS}/{iid}", json={"review_status": "confirmed"}).raise_for_status().json()
        assert item["review_status"] == "confirmed" and item["freshness_status"] == "fresh"
        items[iid] = item
    cid = client.post(CHATS, json={"merchant_id": mid}).raise_for_status().json()["id"]
    url = f"{CHATS}/{cid}"
    try:
        response = client.post(url + "/messages", json={"question": QUESTION}).raise_for_status()
        assert response.headers["content-type"].startswith("text/event-stream")
        events = []
        for block in response.text.strip().split("\n\n"):
            name, data = block.splitlines()
            events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
        assert model.calls == 0
        assert events[-1][0] == "done"
        assert all(name not in {"token", "delta", "error"} and data.get("stage") != "llm"
                   for name, data in events)
        preview = next(data["sources"] for name, data in events if name == "sources")
        assert not any(s["cited"] for s in preview)
        done = events[-1][1]
        assert not done["model_name"] and not done["timings"].get("llm_prompt_hits")
        assert {s["item_id"] for s in preview} == {s["item_id"] for s in done["sources"]}
        history = client.get(url).raise_for_status().json()["messages"]
        stored = next(m for m in history if m["id"] == done["id"])
        for key in ("content", "trust", "status", "refuse_reason", "provider"):
            assert stored[key] == done[key]
        assert {s["item_id"]: s for s in stored["sources"]} == {s["item_id"]: s for s in done["sources"]}
        return items, done
    finally:
        client.delete(url).raise_for_status()


def test_saturday_closing_and_high_chair_quote_both_originals(restaurant):
    items, done = ask(restaurant, [HOURS, NO_CHAIR])
    assert done["trust"] == "grounded" and not done["refuse_reason"]
    assert done["provider"] == "local_evidence" and done["timings"]["rule_evidence_hits"] == 2
    cited = [s for s in done["sources"] if s["cited"]]
    assert len(cited) == 2 and {s["item_id"] for s in cited} == set(items)
    for source in cited:
        item = items[source["item_id"]]
        for key in ("content", "evidence", "kind", "source_url", "review_status", "freshness_status"):
            assert source[key] == item[key]
        assert item["content"] in done["content"]


@pytest.mark.parametrize("facts", [
    pytest.param([HOURS], id="missing-chair"),
    pytest.param([NO_CHAIR], id="missing-hours"),
    pytest.param([HOURS, NO_CHAIR, HAS_CHAIR], id="contradictory-chair"),
])
def test_incomplete_or_contradictory_visit_cannot_be_quoted(restaurant, facts):
    items, done = ask(restaurant, facts)
    assert done["trust"] == "unverified" and done["refuse_reason"]
    assert not any(s["cited"] for s in done["sources"])
    assert all(item["content"] not in done["content"] for item in items.values())
    if HAS_CHAIR in facts:
        assert "conflict" in done["refuse_reason"]
        assert {s["item_id"] for s in done["sources"]} == set(items)

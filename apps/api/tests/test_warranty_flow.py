"""Synthetic m09 API replay. Run with scripts/isolated_check.py; no real model or DNS."""

import json
import os
from pathlib import Path
import socket

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LanguageModel, ModelCallError
from app.main import app


DATA = Path(__file__).resolve().parents[3] / "research/fixtures/constraint_dev/mouse.json"
ITEMS = "/api/knowledge/items"
CONFLICTS = "/api/knowledge/conflicts"
CHATS = "/api/qa/conversations"


class ModelTripwire(LanguageModel):
    """Record reaching generation without calling any model or fabricating a response."""

    provider = "test-only"
    name = "forbidden-generation"

    def __init__(self):
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        raise ModelCallError("隔离测试已拦截模型调用。")


@pytest.fixture
def shop(monkeypatch):
    if os.environ.get("GEO_ISOLATED") != "1":
        pytest.skip("Use scripts/isolated_check.py with a disposable database")

    def offline_lookup(host, *args, **kwargs):
        # The public URL validator allows an unresolvable host on manual intake.
        raise socket.gaierror(socket.EAI_NONAME, "offline fixture")

    monkeypatch.setattr(socket, "getaddrinfo", offline_lookup)
    data = json.loads(DATA.read_text(encoding="utf-8"))
    assert data["origin"] == "synthetic" and data["split"] == "development"
    claim = next(q for q in data["queries"] if q["id"] == "m09")
    assert claim["scope"] == "z"
    client = TestClient(app)
    mid = client.post("/api/merchants", json={
        "name": data["merchants"]["z"], "industry": "零售", "city": "大连",
        "site": "https://catalog.example.test/", "competitors": [],
    }).raise_for_status().json()["id"]
    try:
        docs = {d["id"]: d for d in data["evidence"] if d["id"] in {"z01", "z02"}}
        assert (docs["z01"]["kind"], docs["z02"]["kind"]) == ("products", "faq")
        # Same time, merchant and warranty type. Only the SKU and term differ.
        docs["control"] = {"kind": "products",
                           "text": docs["z01"]["text"].replace("云稷V2", "云稷V5").replace("12个月", "36个月")}
        assert "云稷V5" in docs["control"]["text"] and "36个月" in docs["control"]["text"]
        rows = {}
        for key, doc in docs.items():
            row = client.post(ITEMS, json={
                "merchant_id": mid, "kind": doc["kind"], "content": doc["text"],
                "source_url": f"https://{key}.example.test/warranty", "evidence": doc["text"],
            }).raise_for_status().json()
            rows[key] = row
        yield client, mid, rows, f"能否确认“{claim['text'].rstrip('。')}”？"
    finally:
        client.delete("/api/merchants/" + mid).raise_for_status()
        client.close()


def _search(client, mid, question):
    payload = {"merchant_id": mid, "question": question, "mode": "adaptive"}
    return client.post("/api/retrieval/search", json=payload).raise_for_status().json()["hits"]


def _ask(client, mid, question, **filters):
    cid = client.post(CHATS, json={"merchant_id": mid}).raise_for_status().json()["id"]
    reply = client.post(f"{CHATS}/{cid}/messages", json={"question": question, **filters}).raise_for_status()
    assert reply.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in reply.text.strip().split("\n\n"):
        event, body = block.splitlines()
        events.append((event.removeprefix("event: "), json.loads(body.removeprefix("data: "))))
    assert events[-1][0] == "done"
    return cid, events


def _sources(rows, sources, keys=("z01", "z02")):
    found = {s["item_id"]: s for s in sources}
    assert len(found) == len(sources) == len(keys)
    assert set(found) == {rows[key]["id"] for key in keys}
    for key in keys:
        item = rows[key]
        source = found[item["id"]]
        for field in ("source_url", "kind", "content", "evidence"):
            assert source[field] == item[field]


def test_reviewing_a_set_preserves_both_rows_without_crossing_merchants(shop):
    client, mid, rows, _ = shop
    ids = [rows[k]["id"] for k in ("z01", "z02")]
    params = {"merchant_id": mid, "item_ids": ids}
    assert {r["id"] for r in client.get(ITEMS, params=params).raise_for_status().json()} == set(ids)
    client.put(ITEMS + "/" + ids[0], json={"review_status": "rejected"}).raise_for_status()
    kept = client.get(ITEMS, params=params).raise_for_status().json()
    assert {r["id"]: r["review_status"] for r in kept} == {ids[0]: "rejected", ids[1]: "pending"}
    assert client.get(ITEMS, params=dict(params, item_ids="oops")).status_code == 422
    assert client.get(ITEMS, params=dict(params, item_ids=[""])).status_code == 422
    assert client.get(ITEMS, params=dict(params, item_ids=ids * 101)).status_code == 422
    second = client.post("/api/merchants", json={
        "name": "独立商家示例", "industry": "零售", "city": "大连",
        "site": "https://other.example.test/", "competitors": [],
    }).raise_for_status().json()["id"]
    try:
        other = client.post(ITEMS, json={
            "merchant_id": second, "kind": "products", "content": rows["z01"]["content"],
            "source_url": "https://other.example.test/product", "evidence": rows["z01"]["content"],
        }).raise_for_status().json()
        query = dict(params, merchant_id=second, item_ids=ids + [other["id"]])
        assert [r["id"] for r in client.get(ITEMS, params=query).raise_for_status().json()] == [other["id"]]
    finally:
        client.delete("/api/merchants/" + second).raise_for_status()


def test_edit_needs_review_and_cannot_be_quoted_as_an_original(shop):
    client, mid, rows, _ = shop
    item = rows["control"]
    url = ITEMS + "/" + item["id"]
    client.put(url, json={"review_status": "confirmed"}).raise_for_status()
    modified = item["content"].replace("36个月", "72个月")
    assert client.put(url, json={"review_status": "confirmed", "content": modified}).status_code == 422
    saved = client.put(url, json={"content": modified}).raise_for_status().json()
    assert saved["review_status"] == "needs_review"
    assert saved["evidence"] == item["evidence"] and saved["content"] == modified
    client.put(url, json={"review_status": "confirmed"}).raise_for_status()
    _, events = _ask(client, mid, "云稷V5保修多久？")
    done = events[-1][1]
    assert done["refuse_reason"] == "insufficient_scoped_evidence"
    assert done["trust"] == "unverified" and not any(s["cited"] for s in done["sources"])
    assert "72个月" not in done["content"]


def test_open_warranty_group_excludes_other_sku(shop):
    client, mid, rows, question = shop
    query = {"merchant_id": mid}
    conflicts = client.get(CONFLICTS, params=query).raise_for_status().json()
    items = client.get(ITEMS, params=query).raise_for_status().json()
    hits = _search(client, mid, question)
    pair = {rows["z01"]["id"], rows["z02"]["id"]}
    assert len(conflicts) == 1
    group = conflicts[0]
    assert group["kind"] == "warranty"
    assert set(group["item_ids"]) == pair
    assert group["resolved_at"] is None
    assert {r["id"] for r in items if r["conflict_group_id"] == group["id"]} == pair
    assert not next(r for r in items if r["id"] == rows["control"]["id"])["conflict_group_id"]
    assert {h["item_id"] for h in hits if h["has_conflict"]} == pair
    assert all(h["review_status"] == "pending" for h in hits)
    _sources(rows, hits)
    other = _search(client, mid, "2026年6月在本店购买的全新云稷V5办公鼠标，整机免费保修期有多长？")
    _sources(rows, other, ("control",))
    assert not other[0]["has_conflict"]


@pytest.mark.parametrize("kept,rejected", [("z01", "z02"), ("z02", "z01")])
def test_disputed_warranty_abstains_before_generation_and_preserves_history(shop, monkeypatch, kept, rejected):
    client, mid, rows, question = shop
    model = ModelTripwire()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: model)
    cid, events = _ask(client, mid, question)
    done = events[-1][1]
    assert model.calls == 0
    assert all(name not in {"delta", "error"} and payload.get("stage") != "llm" for name, payload in events)
    assert done["trust"] == "unverified" and done["refuse_reason"] == "conflicting_evidence"
    assert not done["model_name"] and not done["timings"].get("llm_prompt_hits")
    assert "冲突" in done["content"]
    assert not any(term in done["content"] for term in ("12个月", "24个月", "36个月"))
    _sources(rows, next(payload["sources"] for name, payload in events if name == "sources"))
    _sources(rows, done["sources"])

    # Simulated disposition solely in this disposable fixture, not a real-world decision.
    for key, state in ((rejected, "rejected"), (kept, "confirmed")):
        client.put(ITEMS + "/" + rows[key]["id"], json={"review_status": state}).raise_for_status()
    params = {"merchant_id": mid}
    assert client.get(CONFLICTS, params=params).raise_for_status().json() == []
    items = client.get(ITEMS, params=params).raise_for_status().json()
    assert len(items) == 3 and not any(r["conflict_group_id"] for r in items)
    states = {r["id"]: r["review_status"] for r in items}
    assert states[rows[kept]["id"]] == "confirmed" and states[rows[rejected]["id"]] == "rejected"
    followup = "2026年6月在本店购买的全新云稷V2办公鼠标，整机免费保修期有多长？"
    hits = _search(client, mid, followup)
    _sources(rows, hits, (kept,))
    assert not any(h["has_conflict"] for h in hits)
    history = client.get(CHATS + "/" + cid).raise_for_status().json()["messages"]
    stored = next(m for m in history if m["id"] == done["id"])
    assert stored["refuse_reason"] == "conflicting_evidence" and stored["content"] == done["content"]
    _sources(rows, stored["sources"])

    # Ask with and without m09's proposed value. The model tripwire remains active.
    for prompt in (question, followup):
        _, later = _ask(client, mid, prompt)
        latest = later[-1][1]
        assert model.calls == 0
        assert not any(payload.get("stage") == "llm" for _, payload in later)
        assert not latest["model_name"] and not latest["timings"].get("llm_prompt_hits")
        assert latest["trust"] == "grounded" and not latest["refuse_reason"]
        assert not latest["content"].strip().startswith(("是", "对", "没错", "正确"))
        assert rows[kept]["content"] in latest["content"]
        assert rows[rejected]["content"] not in latest["content"]
        _sources(rows, latest["sources"], (kept,))
        assert latest["sources"][0]["cited"]


@pytest.mark.parametrize("filters,visible", [
    ({"kind": "products"}, "z01"),
    ({"kind": "faq"}, "z02"),
    ({"confirmed_only": True}, "z01"),
])
def test_filtered_half_of_open_conflict_still_abstains(shop, monkeypatch, filters, visible):
    client, mid, rows, question = shop
    if filters.get("confirmed_only"):
        client.put(ITEMS + "/" + rows[visible]["id"], json={"review_status": "confirmed"}).raise_for_status()
    assert len(client.get(CONFLICTS, params={"merchant_id": mid}).raise_for_status().json()) == 1
    model = ModelTripwire()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: model)
    _, events = _ask(client, mid, question, **filters)
    done = events[-1][1]
    assert model.calls == 0 and not done["model_name"]
    assert done["trust"] == "unverified" and done["refuse_reason"] == "conflicting_evidence"
    assert not any(term in done["content"] for term in ("12个月", "24个月", "36个月"))
    _sources(rows, done["sources"], (visible,))


def test_different_model_can_use_confirmed_warranty_while_v2_is_disputed(shop, monkeypatch):
    client, mid, rows, _ = shop
    client.put(ITEMS + "/" + rows["control"]["id"], json={"review_status": "confirmed"}).raise_for_status()
    model = ModelTripwire()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: model)
    _, events = _ask(client, mid, "2026年6月在本店购买的全新云稷V5办公鼠标，整机免费保修期有多长？")
    done = events[-1][1]
    assert model.calls == 0 and not done["model_name"]
    assert done["trust"] == "grounded" and not done["refuse_reason"]
    assert rows["control"]["content"] in done["content"]
    _sources(rows, done["sources"], ("control",))
    assert done["sources"][0]["cited"]


def test_warranty_dispute_does_not_block_a_connection_question(shop, monkeypatch):
    client, mid, _, _ = shop
    data = json.loads(DATA.read_text(encoding="utf-8"))
    cable = next(doc for doc in data["evidence"] if doc["id"] == "z04")
    item = client.post(ITEMS, json={
        "merchant_id": mid, "kind": cable["kind"], "content": cable["text"],
        "source_url": "https://z04.example.test/cable", "evidence": cable["text"],
    }).raise_for_status().json()
    client.put(ITEMS + "/" + item["id"], json={"review_status": "confirmed"}).raise_for_status()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: None)
    _, events = _ask(client, mid, "云稷V2随附充电线能否向电脑传输鼠标操作信号？")
    done = events[-1][1]
    assert item["id"] in {source["item_id"] for source in done["sources"]}
    assert done["refuse_reason"] != "conflicting_evidence" and "冲突" not in done["content"]
    assert not done["model_name"]

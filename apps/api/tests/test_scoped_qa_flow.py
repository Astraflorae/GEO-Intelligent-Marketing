"""Replay d02 and m02 through the real HTTP, retrieval, SSE and history paths."""

import json
import os
from pathlib import Path
import socket

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LanguageModel, ModelCallError
from app.main import app

FIXTURES = Path(__file__).resolve().parents[3] / "research/fixtures/constraint_dev"
CHATS = "/api/qa/conversations"
ITEMS = "/api/knowledge/items"


class NoGeneration(LanguageModel):
    provider = "offline-test"
    name = "generation-tripwire"

    def __init__(self):
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        raise ModelCallError("测试不应触发模型生成。")


@pytest.fixture
def offline_api(monkeypatch):
    if os.getenv("GEO_ISOLATED") != "1":
        pytest.skip("Requires scripts/isolated_check.py")
    model = NoGeneration()
    monkeypatch.setattr("app.qa.routes.current_model", lambda: model)
    monkeypatch.setenv("GEO_SKIP_EMBED", "1")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")

    def no_dns(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "offline fixture")

    connect = socket.socket.connect

    def local_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            assert address[0] in {"127.0.0.1", "::1"}, "unexpected outbound connection"
        return connect(sock, address)

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    monkeypatch.setattr(socket.socket, "connect", local_only)
    client = TestClient(app)
    merchants = []

    def seed(qid, only=None):
        industry, tag = ("餐饮", "dining") if qid == "d02" else ("零售", "mouse")
        data = json.loads((FIXTURES / f"{tag}.json").read_text(encoding="utf-8"))
        assert data["origin"] == "synthetic" and data["split"] == "development"
        q = next(row for row in data["queries"] if row["id"] == qid)
        site = f"https://{qid}.example.test/"
        shop = client.post("/api/merchants", json={
            "name": data["merchants"][q["scope"]], "site": site, "industry": industry,
            "city": "大连", "competitors": [],
        }).raise_for_status().json()
        merchants.append(shop["id"])
        rows = {}
        for row in data["evidence"]:
            key = row["id"]
            if not key.startswith(q["scope"]) or (only and key != only):
                continue
            created = client.post(ITEMS, json={
                "merchant_id": shop["id"], "kind": row["kind"], "content": row["text"],
                "evidence": row["text"], "source_url": site + key,
            }).raise_for_status().json()
            # Review simulation is confined to these synthetic items in the temporary cluster.
            rows[key] = client.put(ITEMS + "/" + created["id"], json={
                "review_status": "confirmed",
            }).raise_for_status().json()
            assert rows[key]["review_status"] == "confirmed"
        assert len(rows) == (1 if only else 5)
        return shop["id"], rows, q["text"].rstrip("。")

    try:
        yield client, model, seed
    finally:
        for mid in merchants:
            client.delete("/api/merchants/" + mid).raise_for_status()
        client.close()


@pytest.mark.parametrize("other_kind", ["products", "faq"])
def test_negated_clause_outside_initial_matches_is_checked(offline_api, other_kind):
    client, model, seed = offline_api
    mid, _, _ = seed("m02", "x03")
    group = []
    for kind, clause in (("products", "K22支持蓝牙连接。"), (other_kind, "K22不支持蓝牙连接。")):
        item = client.post(ITEMS, json={"merchant_id": mid, "kind": kind, "content": clause,
                                       "evidence": clause, "source_url": f"https://lab{len(group)}.example.test/modes"}
                           ).raise_for_status().json()
        group.append(item["id"])
        client.put(ITEMS + "/" + item["id"], json={"review_status": "confirmed"}).raise_for_status()
    question = "K22支持蓝牙连接吗？"
    _, done = ask(client, model, mid, question)
    assert done["refuse_reason"] == "conflicting_scoped_evidence"
    assert done["trust"] == "unverified" and not any(s["cited"] for s in done["sources"])
    assert set(group) <= {s["item_id"] for s in done["sources"]}
    if other_kind == "faq":
        _, filtered = ask(client, model, mid, question, kind="products")
        assert filtered["refuse_reason"] == "insufficient_scoped_evidence"
        assert group[1] not in {s["item_id"] for s in filtered["sources"]}
    client.put(ITEMS + "/" + group[1], json={"review_status": "rejected"}).raise_for_status()
    _, later = ask(client, model, mid, question)
    assert later["trust"] == "grounded" and "K22支持蓝牙连接。" in later["content"]
    assert [s["item_id"] for s in later["sources"] if s["cited"]] == group[:1]


def ask(client, model, mid, prompt, **filters):
    hits = client.post("/api/retrieval/search", json={
        "merchant_id": mid, "question": prompt, "mode": "adaptive",
    }).raise_for_status().json()["hits"]
    cid = client.post(CHATS, json={"merchant_id": mid}).raise_for_status().json()["id"]
    url = f"{CHATS}/{cid}"
    try:
        response = client.post(url + "/messages", json={"question": prompt, **filters}).raise_for_status()
        assert response.headers["content-type"].startswith("text/event-stream")
        events = []
        for block in response.text.strip().split("\n\n"):
            name, data = block.splitlines()
            events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
        assert events[-1][0] == "done" and model.calls == 0
        assert all(name not in {"token", "delta", "error"} and data.get("stage") != "llm"
                   for name, data in events)
        done = events[-1][1]
        assert not done["model_name"] and not done["timings"].get("llm_prompt_hits")
        preview = next(data["sources"] for name, data in events if name == "sources")
        assert all(not source["cited"] for source in preview)
        assert {s["item_id"] for s in preview} == {s["item_id"] for s in done["sources"]}
        history = client.get(url).raise_for_status().json()["messages"]
        stored = next(m for m in history if m["id"] == done["id"])
        if done["trust"] == "grounded":
            assert stored["provider"] == done["provider"] == "local_evidence"
            assert stored["timings"]["rule_evidence_hits"] == done["timings"]["rule_evidence_hits"] == 1
        for key in ("content", "trust", "refuse_reason", "status"):
            assert stored[key] == done[key]
        assert {s["item_id"]: s for s in stored["sources"]} == {s["item_id"]: s for s in done["sources"]}
        return {hit["item_id"] for hit in hits}, done
    finally:
        client.delete(url).raise_for_status()


@pytest.mark.parametrize("qid,required,distractor", [("d02", "a03", "a02"), ("m02", "x01", "x02")])
def test_confirmed_five_item_shop_quotes_applicable_original(offline_api, qid, required, distractor):
    client, model, seed = offline_api
    mid, rows, claim = seed(qid)
    expected = rows[required]
    for prompt in (claim + "吗？", f"能否确认“{claim}”？"):
        retrieved, done = ask(client, model, mid, prompt)
        visible = {s["item_id"]: s for s in done["sources"]}
        assert expected["id"] in retrieved, (prompt, [k for k, r in rows.items() if r["id"] in retrieved])
        assert done["trust"] == "grounded" and not done["refuse_reason"], (prompt, done)
        assert done["timings"]["rule_evidence_hits"] == 1
        assert {k for k, s in visible.items() if s["cited"]} == {expected["id"]}
        source = visible[expected["id"]]
        for key in ("content", "source_url", "kind", "evidence", "review_status"):
            assert source[key] == expected[key]
        assert expected["content"] in done["content"] and rows[distractor]["content"] not in done["content"]
        if qid == "d02":
            assert "20:30" in done["content"] and "晚于" in done["content"]
        else:
            assert "K5" not in done["content"] and "无法通过" in done["content"]


@pytest.mark.parametrize("qid,only", [("d02", "a02"), ("m02", "x02")])
def test_opening_hours_or_other_model_alone_cannot_confirm_claim(offline_api, qid, only):
    client, model, seed = offline_api
    mid, rows, claim = seed(qid, only)
    prompts = [(claim + "吗？", qid == "m02"), (f"能否确认“{claim}”？", qid == "m02")]
    if qid == "d02":
        # The plain last-order question has zero hits with only opening hours.
        # A direct request to check opening hours retrieves the tempting distractor.
        prompts.append(("本店周五营业时间内20:40还能堂食点单吗？", True))
    for prompt, should_retrieve in prompts:
        retrieved, done = ask(client, model, mid, prompt)
        expected = {rows[only]["id"]} if should_retrieve else set()
        assert retrieved == {s["item_id"] for s in done["sources"]} == expected
        assert rows[only]["content"] not in done["content"]
        assert all(not s["cited"] for s in done["sources"])
        if should_retrieve:
            assert done["trust"] == "unverified" and done["refuse_reason"] == "insufficient_scoped_evidence"
            assert done["timings"]["rule_evidence_hits"] == 0
        else:
            assert done["status"] == "no_knowledge" and done["refuse_reason"] == "no_knowledge"

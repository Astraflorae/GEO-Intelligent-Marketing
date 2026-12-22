from copy import deepcopy
from itertools import product
import json
import re
import shutil

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.research import case_order_api as order
from app.research import cases as catalog
from app.research.evaluation_io import read_json

client = TestClient(app)


def test_replay_is_stateless_attributed_and_separates_industries():
    response = client.get("/api/research/cases")
    assert response.status_code == 200, response.text
    cases = response.json()["cases"]
    assert {row["industry"] for row in cases} == {"餐饮", "无线鼠标"}
    assert {row["action"] for row in cases} == {"keep", "edit"}
    for case in cases:
        assert "oldid=" in case["source_url"]
        assert case["source_author"] and "by-sa/4.0" in case["license_url"]
        group = {c["title"] for c in cases if c["industry"] == case["industry"]}
        path = f"/api/research/cases/{case['id']}/replay"
        before, after, restored = [client.post(path, json={"version": v}).json()
                                   for v in ("original", "candidate", "original")]
        assert before == restored
        for item in (before, after):
            assert item["pool_size"] == len(group)
            assert {r["title"] for r in item["ranking"]} <= group
            assert item["rank"] == next((r["rank"] for r in item["ranking"]
                                         if r["title"] == case["title"]), None)
        for key in ("index_hash", "page_hash"):
            assert (before[key] == after[key]) == (case["action"] == "keep")


def test_no_custom_url_or_text_is_accepted_for_case_replay():
    url = "/api/research/cases/m185/replay"
    assert client.post(url, json={"version": "live"}).status_code == 422
    assert client.post(url, json={"version": "original", "source_url": "https://example.com"}).status_code == 422
    assert client.post("/api/research/cases/unknown/replay", json={"version": "original"}).status_code == 404


def test_answer_history_matches_replay_sources_and_attribution():
    cases = client.get("/api/research/cases").json()["cases"]
    count = 0
    for case in cases:
        path = f"/api/research/cases/{case['id']}"
        packet = client.get(path + "/answers").json()
        assert packet["run_hash"] == catalog.RUN_HASH
        groups = packet["questions"]
        assert [g["kind"] for g in groups] == ["original", "paraphrase"]
        assert groups[0]["question"] == case["question"] != groups[1]["question"]
        assert "system" not in packet and "settings" not in packet
        for group in groups:
            assert group["observation"] and group["question"]
            for record in group["records"]:
                count += 1
                assert record["status"] == "succeeded" and record["answer"]
                for i, source in enumerate(record["sources"], 1):
                    assert source["citation_id"] == f"S{i}"
                    ref = next(c for c in cases if c["title"] == source["title"])
                    assert ref["industry"] == case["industry"] and ref["source_url"] == source["url"]
                    assert ref["source_author"] == source["author"]
                    assert ref["source_title"] == source["source_title"]
                    assert source["target"] == (i == record["target_rank"]) == (ref["id"] == case["id"])
        for record, v in zip(groups[0]["records"][:2], ("original", "candidate"), strict=True):
            replay = client.post(path + "/replay", json={"version": v}).json()
            assert record["target_rank"] == replay["rank"]
            assert [s["title"] for s in record["sources"]] == [s["title"] for s in replay["ranking"]]
    assert count == 24
    assert client.get("/api/research/cases/unknown/answers").status_code == 404


def test_rehashed_substitution_not_served(monkeypatch):
    catalog.recorded_answers.cache_clear()
    monkeypatch.setattr(catalog, "RUN_HASH", "0" * 64)
    response = client.get("/api/research/cases/m185/answers")
    assert response.status_code == 503 and "M185" not in response.text
    assert client.get("/api/research/cases").status_code == 200


def test_order_grid_covers_all_uniform_prompts_and_matches_each_historical_answer():
    uniform = read_json(order.BASE / "uniform.json")
    cases = catalog.cases()
    titles = {row.title: row for row in cases}
    seen = set()
    for item in cases:
        data = client.get(f"/api/research/cases/{item.id}/answers").json()
        size = sum(row.industry == item.industry for row in cases)
        versions = ["original", "candidate"] if item.action == "edit" else ["original"]
        for group in data["questions"]:
            grid = group["order"]
            assert grid["run_hash"] == uniform["run_hash"]
            cells = grid["cells"]
            assert {(c["text"], c["position"], c["number"]) for c in cells} == set(
                product(versions, range(1, size + 1), range(1, size + 1)))
            for cell in cells:
                n = cell["ordinal"]
                assert n not in seen
                seen.add(n)
                raw = uniform["responses"][n-1]
                assert all(raw[k] == cell[k] for k in ("ordinal", "prompt_hash", "answer", "reason", "status", "usage"))
                assert cell["reading"] in {"P", "E", "I", "disputed", "failed"}
                assert cell["position"] == cell["target_rank"]
                assert len(cell["sources"]) == size
                for i, source in enumerate(cell["sources"], 1):
                    case = titles[source["title"]]
                    assert case.industry == item.industry
                    assert source["url"] == case.source_url and source["author"] == case.source_author
                    assert source["source_title"] == case.source_title
                    assert source["target"] == (case.id == item.id) == (i == cell["position"])
                    if source["target"]:
                        assert source["citation_id"] == f"S{cell['number']}"
                ids = re.findall(r"\[(S[1-9][0-9]*)\]", raw["answer"])
                assert cell["target_marker"] is (f"S{cell['number']}" in ids)
            for historical in group["records"]:
                match, = (cell for cell in cells if cell["prompt_hash"] == historical["prompt_hash"])
                for k in ("answer", "sources", "target_rank", "number", "ordinal", "target_marker", "reading"):
                    assert historical[k] == match[k]
    assert seen == set(range(1, 115))


def test_same_target_marker_does_not_imply_a_correct_answer():
    first = catalog.answers("seafood-branches")["questions"][0]
    original, unchanged = first["records"]
    assert original["ordinal"] == unchanged["ordinal"] == 98
    assert original["target_marker"] and original["reading"] == "E"
    alternate, = (row for row in first["order"]["cells"] if row["ordinal"] == 114)
    assert alternate["position"] == 1 and alternate["number"] == 2
    assert not alternate["target_marker"] and alternate["reading"] == "P"
    assert alternate["sources"][0]["citation_id"] == "S2"
    assert alternate["sources"][1]["citation_id"] == "S1"


def test_changed_or_incomplete_order_release_keeps_only_original_records(tmp_path, monkeypatch):
    baseline = deepcopy(catalog.recorded_answers())
    assert "order" in catalog.answers("m185")["questions"][0]
    folder = tmp_path / "test-replay"
    shutil.copytree(order.BASE, folder)
    monkeypatch.setattr(order, "BASE", folder)
    for name in order.FILES:
        path = folder / name
        saved = path.read_bytes()
        path.unlink()
        assert catalog.answers("m185") == baseline["m185"]
        path.write_bytes(saved)
    packet = read_json(folder / "uniform.json")
    packet["responses"][0]["answer"] = "changed answer"
    packet["run_hash"] = catalog.qa.digest([packet[k] for k in ("plan_hash", "model", "responses")])
    (folder / "uniform.json").write_text(json.dumps(packet), encoding="utf8")
    for case_id, old in baseline.items():
        assert client.get(f"/api/research/cases/{case_id}/answers").json() == old
    shutil.copyfile(catalog.qa.BASE / "order/uniform.json", folder / "uniform.json")
    (folder / "summary.json").write_text("{}", encoding="utf8")
    assert catalog.answers("m185") == baseline["m185"]
    shutil.copyfile(catalog.qa.BASE / "order/summary.json", folder / "summary.json")
    assert "order" in catalog.answers("m185")["questions"][0]


@pytest.mark.parametrize("key", ["question", "kind", "prompt_hash", "answer", "citation_id", "target_rank"])
def test_mismatched_question_or_answer_never_inherits_an_ai_label(key, monkeypatch):
    original = deepcopy(catalog.recorded_answers())
    question = original["m185"]["questions"][1]
    record = question["records"][1]
    if key in ("question", "kind"):
        question[key] = "wrong"
    elif key == "citation_id":
        record["sources"][0][key] = "S2"
    else:
        record[key] = "wrong"
    monkeypatch.setattr(catalog, "recorded_answers", lambda: original)
    response = catalog.answers("m185")
    assert response == original["m185"]
    assert all("order" not in q for q in response["questions"])
    assert all("reading" not in r for q in response["questions"] for r in q["records"])


@pytest.mark.parametrize("fallback", [False, True])
def test_direct_response_edits_do_not_mutate_either_cache(tmp_path, monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(order, "BASE", tmp_path)
    packet = catalog.answers("magic-mouse-gen1")
    expected = deepcopy(packet)
    question = packet["questions"][0]
    record = question["records"][0]
    record["sources"][0]["text"] = "mutated"
    record["usage"]["input_tokens"] = -1
    if not fallback:
        grid = question["order"]["cells"]
        grid[0]["sources"][0]["text"] = "other change"
        grid[0]["usage"]["input_tokens"] = -2
        grid.pop()
    packet["questions"].pop()
    assert catalog.answers("magic-mouse-gen1") == expected

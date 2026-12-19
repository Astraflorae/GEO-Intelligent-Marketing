from fastapi.testclient import TestClient

from app.main import app
from app.research import cases as catalog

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

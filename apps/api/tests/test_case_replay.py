from fastapi.testclient import TestClient

from app.main import app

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

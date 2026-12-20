"""Reopen exported copy records through HTTP, without fetching or publishing pages."""
from copy import deepcopy
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.research import review


ROOT = "/api/research/review"
client = TestClient(app)


@pytest.fixture(scope="module")
def samples():
    return client.get(ROOT + "/samples?extended=true").raise_for_status().json()


def post(path, data):
    return client.post(ROOT + "/" + path, json=data).raise_for_status().json()


def refused(data):
    response = client.post(ROOT + "/replay", json=data)
    assert response.status_code in {409, 422}, response.text[:150]
    assert "can_undo" not in response.json()


def decide(material, preview, action, prior=None):
    payload = dict(material=material, preview_id=preview["preview_id"], action=action, reviewer="demo-02")
    if prior:
        payload.update(candidate_text=prior["after"]["text"], candidate_hash=prior["after"]["hash"],
                       acceptance_receipt=prior["acceptance_receipt"])
    return client.post(ROOT + "/decide", json=payload)


def export(material, operation="accept"):
    preview = post("preview", material)
    first = "reject" if operation == "reject" else "accept"
    record = decide(material, preview, first).raise_for_status().json()
    data = {"material": material, "records": [record]}
    if operation == "undo":
        data["records"].append(decide(material, preview, "undo", record).raise_for_status().json())
    return data


def without_receipts(records):
    return [{k: v for k, v in record.items() if k != "acceptance_receipt"} for record in records]


@pytest.mark.parametrize("index", [0, 3, 4, 5])
@pytest.mark.parametrize("operation", ["accept", "reject", "undo"])
def test_replay_round_trip(samples, index, operation):
    data = export(samples[index], operation)
    result = post("replay", data)
    assert result["mode"] == "decision" and result["reviewer"] == "demo-02"
    assert result["material"] == data["material"] and result["records"] == without_receipts(data["records"])
    assert result["preview"] == post("preview", data["material"])
    assert result["checks"] and all(isinstance(c, str) and c.strip() for c in result["checks"])
    assert result["can_undo"] is (operation == "accept")
    record = result["records"][-1]
    assert record["operation"] == operation and record["published"] is False and record["model_calls"] == 0
    if result["can_undo"]:
        undo = decide(result["material"], result["preview"], "undo", data["records"][0]).raise_for_status().json()
        assert undo["restored"] == record["before"]
        assert not post("replay", dict(material=result["material"], records=[record, undo]))["can_undo"]


@pytest.mark.parametrize("operation", ["accept", "reject", "undo"])
def test_browser_archive_without_receipt_only_replays(samples, operation):
    data = export(samples[0], operation)
    data["records"] = without_receipts(data["records"])
    result = post("replay", data)
    assert result["can_undo"] is False and result["records"] == data["records"]


@pytest.mark.parametrize("index", [1, 2, 6, 7])
def test_unmodified_diagnoses_are_read_only(samples, index):
    material = samples[index]
    preview = post("preview", material)
    data = dict(material=material, preview=preview)
    result = post("replay", data)
    assert result["mode"] == "diagnosis" and result["records"] == []
    assert result["can_undo"] is False and result["preview"] == preview
    assert result["material"] == material and not result["reviewer"]
    preview["proposal"]["reason"] = "changed"
    refused(data)


@pytest.fixture(scope="module")
def history(samples):
    return export(samples[0], "undo")


@pytest.mark.parametrize("field,value", [
    ("preview_id", "0" * 64), ("question", "另一问题"), ("operation", "reject"),
    ("current_hash", "f" * 64), ("proposal.patch.inverse_patch", {}),
    ("proposal.patch.evidence_span.quote", "另一条事实。"), ("proposal.synthetic", False),
    ("review.status", "approved"), ("review.origin", "user_attested"), ("review.reviewer_id", " "),
    ("review.proposal_id", "f" * 64), ("before.text", "删节"), ("before.hash", "0" * 64),
    ("before.terms", []), ("after.matches", []), ("after.text", "新副本"), ("after.hash", "0" * 64),
    ("after.exact_quote", False), ("after.exact_quote", 1), ("restored", {}),
    ("published", True), ("published", 0), ("model_calls", 1), ("model_calls", False),
    ("metric", "AI recommendation"), ("recorded_at", "not-a-time"), ("recorded_at", "2026-01-01"),
    ("recorded_at", "2026-01-01T10:20:30"), ("acceptance_receipt", "invalid"),
])
def test_recompute_and_compare_every_field(history, field, value):
    data = deepcopy(history)
    obj = data["records"][0]
    *parents, key = field.split(".")
    for parent in parents:
        obj = obj[parent]
    assert type(obj[key]) is not type(value) or obj[key] != value
    obj[key] = value
    refused(data)


def test_reject_ambiguous_envelopes_and_inconsistent_sequences(history):
    data = deepcopy(history)
    a, u = data["records"]
    rejected = export(data["material"], "reject")["records"][0]
    for records in ([], [u], [u, a], [a, a], [a, u, u], [rejected, u], [a, rejected],
                    [a, dict(u, restored=a["after"])], [a, dict(u, recorded_at="2000-01-01T12:00:00+00:00")],
                    [a, dict(u, review=dict(u["review"], reviewer_id="different"))],
                    [dict(a, extra=True)], [dict(a, after=dict(a["after"], extra=True))],
                    [a, dict(u, acceptance_receipt=a["acceptance_receipt"])], [None]):
        refused(dict(data, records=records))
    pending = post("preview", data["material"])
    refused(dict(data, preview=pending))
    refused(dict(material=data["material"], preview=pending))
    refused(dict(data, extra=True))
    refused(dict(material=data["material"]))
    a.pop("published")
    refused(data)


def test_material_and_source_must_still_match(history):
    for path in (("page", "text"), ("case", "evidence", "source_text"), ("question",)):
        data = deepcopy(history)
        obj = data["material"]
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] += "已修改。"
        refused(data)


@pytest.mark.parametrize("operation", ["accept", "undo"])
def test_restart_preserves_history_without_issuing_new_undo_authority(samples, monkeypatch, operation):
    data = export(samples[4], operation)
    monkeypatch.setattr(review, "_SESSION", b"new-service-instance")
    result = post("replay", data)
    assert not result["can_undo"] and result["records"] == without_receipts(data["records"])
    assert decide(result["material"], result["preview"], "undo", data["records"][0]).status_code == 409


def test_wrong_session_receipt_cannot_authorize_reversal(samples):
    data = export(samples[0])
    data["records"][0]["acceptance_receipt"] = "0" * 64
    result = post("replay", data)
    assert not result["can_undo"] and result["records"] == without_receipts(data["records"])
    assert decide(result["material"], result["preview"], "undo", data["records"][0]).status_code == 409


def test_current_review_date_and_rights_are_rechecked(samples, monkeypatch):
    # In-memory authorization contract only. Never contact the reserved example URLs.
    material = deepcopy(samples[0])
    day = date.today().isoformat()
    case = material["case"]
    rights = dict(local_retention="approved", research_use="approved", adaptation="approved")
    material["page"].update(origin="test_contract", canonical_url="https://example.org/p",
                            source_url="https://example.org/p", source_root_id="target", rights=rights.copy(),
                            product_id=case["product_id"], content_scope="full_text", fetch_status="success",
                            content_status="readable", usage_status="approved", review_status="approved")
    case["evidence"].update(origin="test_contract", source_url="https://example.org/s", rights=rights.copy(),
                            usage_status="approved", verification_status="verified", reviewer_id="fixture",
                            valid_from=day, valid_until=day)
    case.update(origin="test_contract", review_status="approved", reviewer_id="fixture", as_of=day)
    data = export(material)
    assert post("replay", data)["can_undo"]
    for source in (material["page"], case["evidence"]):
        source["rights"]["adaptation"] = "pending"
        refused(data)
        source["rights"]["adaptation"] = "approved"

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    monkeypatch.setattr(review, "date", Tomorrow)
    refused(data)

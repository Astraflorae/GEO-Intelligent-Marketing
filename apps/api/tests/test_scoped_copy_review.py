"""HTTP checks on synthetic material only. Run with scripts/isolated_check.py."""

from copy import deepcopy
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.research import review, scoped_copy


client = TestClient(app)
ROOT = "/api/research/review"


def samples():
    return client.get(ROOT + "/samples?extended=true").raise_for_status().json()


def preview(material):
    return client.post(ROOT + "/preview", json=material)


def decide(material, pid, action="accept", **kwargs):
    return client.post(ROOT + "/decide", json={
        "material": material, "preview_id": pid, "action": action, "reviewer": "demo-01", **kwargs,
    })


def test_original_list_and_extended_samples():
    old = client.get(ROOT + "/samples").raise_for_status().json()
    extended = samples()
    assert len(old) == 3 and extended[:3] == old
    assert len(extended) == len({row["page"]["document_id"] for row in extended}) == 8
    for row in extended:
        assert row["page"]["origin"] == row["case"]["origin"] == "synthetic"
        assert "rights" not in row["page"] and "reviewer_id" not in row["case"]


def test_hours_bluetooth_and_receiver_review_retest_reject_and_undo():
    counts = [(5, 13, 16), (12, 30, 33), (12, 28, 31)]
    for material, (before, after, total) in zip(samples()[3:6], counts, strict=True):
        pending = preview(material).raise_for_status().json()
        pid, proposal = pending["preview_id"], pending["proposal"]
        assert proposal["strategy"] == "scoped_copy_v1" and proposal["action"] == "edit"
        assert proposal["review_status"] == "pending"
        assert decide(material, pid, reviewer=" ").status_code == 422
        rejected = decide(material, pid, "reject").raise_for_status().json()
        assert rejected["before"] == rejected["after"] and not rejected["acceptance_receipt"]
        assert rejected["review"]["status"] == "synthetic_reject"
        record = decide(material, pid).raise_for_status().json()
        assert record["model_calls"] == 0 and not record["published"] and record["proposal"]["synthetic"]
        assert record["review"]["status"] == "synthetic_accept"
        assert record["before"]["terms"] == record["after"]["terms"]
        assert not record["before"]["exact_quote"] and record["after"]["exact_quote"]
        assert set(record["after"]["matches"]) > set(record["before"]["matches"])
        assert (len(record["before"]["matches"]), len(record["after"]["matches"]),
                len(record["after"]["terms"])) == (before, after, total)
        undo = {"candidate_hash": record["after"]["hash"], "candidate_text": record["after"]["text"],
                "acceptance_receipt": record["acceptance_receipt"]}
        assert decide(material, pid, "undo", **undo, reviewer="another").status_code == 409
        assert decide(material, pid, "undo", **{**undo, "candidate_text": undo["candidate_text"] + " "}).status_code == 409
        restored = decide(material, pid, "undo", **undo).raise_for_status().json()
        assert restored["restored"] == record["before"] and restored["review"]["status"] == "synthetic_undone"
        assert restored["current_hash"] == record["before"]["hash"]


def test_ineligible_or_cross_scope_question_cannot_be_approved():
    for material in samples()[6:]:
        checked = preview(material).raise_for_status().json()
        assert checked["proposal"]["action"] == "abstain" and checked["proposal"]["patch"] is None
        assert decide(material, checked["preview_id"]).status_code == 422
    for original in samples()[3:6]:
        pid = preview(original).raise_for_status().json()["preview_id"]
        for field, bad in (("question", "其他门店或型号：" + original["question"]), ("region", "US")):
            material = deepcopy(original)
            if field == "question":
                material[field] = bad
            else:
                material["case"]["evidence"]["copy_scope"][field] = bad
            assert preview(material).json()["proposal"]["action"] == "abstain"
            assert decide(material, pid).status_code == 409
        original["case"]["as_of"] = "2026-12-20"
        assert decide(original, pid).status_code == 409


def test_declared_rights_checked_for_imported_contract_not_inferred_from_sample():
    # In-memory schema exercise, no real data, saved permissions or identity.
    item = samples()[4]
    page, case = item["page"], item["case"]
    evidence = case["evidence"]
    page["origin"] = "fixture"
    assert preview(item).status_code == 422
    day = date.today().isoformat()
    rights = dict(local_retention="approved", research_use="approved", adaptation="approved")
    page.update(canonical_url="https://example.org/spec", source_url="https://example.org/spec",
                usage_status="approved", review_status="approved", rights=rights.copy(),
                fetch_status="success", content_status="readable")
    case.update(as_of=day, origin="fixture", review_status="approved", reviewer_id="fixture")
    evidence.update(origin="fixture", source_url="https://example.org/note", usage_status="approved",
                    reviewer_id="fixture", rights=rights.copy(), verification_status="verified",
                    valid_from=day, valid_until=day)
    pending = preview(item).raise_for_status().json()
    assert not pending["proposal"]["synthetic"]
    pid = pending["preview_id"]
    assert decide(item, pid).json()["review"]["origin"] == "user_attested"
    evidence["rights"]["adaptation"] = "pending"
    assert preview(item).json()["proposal"]["action"] == "abstain"
    assert decide(item, pid).status_code == 409
    page["rights"]["local_retention"] = "pending"
    assert preview(item).status_code == 422


def test_refused_metadata_cannot_be_approved_using_either_preview():
    item = samples()[3]
    initial = preview(item).raise_for_status().json()
    for field, bad in (("freshness_status", "stale"), ("document_id", item["page"]["document_id"]),
                       ("store_id", "west"), ("review_status", "rejected")):
        changed = deepcopy(item)
        changed["case"]["evidence"][field] = bad
        refused = preview(changed).raise_for_status().json()
        assert refused["proposal"]["action"] == "abstain" and refused["proposal"]["patch"] is None
        assert decide(changed, initial["preview_id"]).status_code == 409
        assert decide(changed, refused["preview_id"]).status_code == 422


def test_only_signed_undo_survives_a_date_change(monkeypatch):
    # In-memory fixtures at the imported protocol boundary. No real material or approvals.
    class NextDay(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    examples = samples()
    for item in (examples[0], examples[3], examples[4]):
        page, case = item["page"], item["case"]
        evidence = case["evidence"]
        day = date.today().isoformat()
        rights = dict(local_retention="approved", research_use="approved", adaptation="approved")
        page.update(origin="fixture", canonical_url="https://example.org/spec", source_url="https://example.org/spec",
                    product_id=case["product_id"], source_root_id="fixture-page", content_scope="full_text",
                    usage_status="approved", review_status="approved", rights=rights.copy(),
                    fetch_status="success", content_status="readable")
        case.update(as_of=day, origin="fixture", review_status="approved", reviewer_id="fixture")
        evidence.update(origin="fixture", source_url="https://example.org/note", usage_status="approved",
                        reviewer_id="fixture", rights=rights.copy(), verification_status="verified",
                        valid_from=day, valid_until=day)
        pid = preview(item).raise_for_status().json()["preview_id"]
        accepted = decide(item, pid).raise_for_status().json()
        undo = dict(candidate_text=accepted["after"]["text"], candidate_hash=accepted["after"]["hash"],
                    acceptance_receipt=accepted["acceptance_receipt"])
        with monkeypatch.context() as ctx:
            ctx.setattr(review, "date", NextDay)
            ctx.setattr(scoped_copy, "date", NextDay)
            assert preview(item).status_code == 422
            for action in ("accept", "reject"):
                assert decide(item, pid, action).status_code == 422
            for wrong in ({"candidate_text": undo["candidate_text"] + " "}, {"candidate_hash": "0" * 64},
                          {"reviewer": "different"}, {"acceptance_receipt": None}):
                assert decide(item, pid, "undo", **{**undo, **wrong}).status_code == 409
            drift = deepcopy(item)
            drift["case"]["evidence"]["fact_id"] += "-other"
            assert decide(drift, pid, "undo", **undo).status_code == 409
            restored = decide(item, pid, "undo", **undo).raise_for_status().json()
            assert restored["restored"] == accepted["before"] and restored["review"]["status"] == "undone"
            assert not restored["published"] and restored["acceptance_receipt"] is None
            ctx.setattr(review, "_SESSION", b"simulated new instance")
            assert decide(item, pid, "undo", **undo).status_code == 409

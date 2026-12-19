from datetime import date

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
url = "/api/research/review"


def samples():
    return client.get(f"{url}/samples").raise_for_status().json()


def preview(item):
    return client.post(f"{url}/preview", json=item)


def decide(item, pid, **changes):
    request = dict(material=item, preview_id=pid, reviewer="dev-01", action="accept")
    return client.post(f"{url}/decide", json={**request, **changes})


def test_local_copy_checks_same_question_and_rollback_identity():
    item = samples()[0]
    pending = preview(item).raise_for_status().json()
    assert pending["proposal"]["review_status"] == "pending"
    pid = pending["preview_id"]
    assert decide(item, pid, reviewer=" ").status_code == 422
    assert decide({**item, "question": "换题"}, pid).status_code == 422
    assert decide({**item, "question": "周末儿童餐椅数量是多少？"}, pid).status_code == 409
    accepted = decide(item, pid).raise_for_status().json()
    assert accepted["review"]["status"] == "synthetic_accept"
    assert accepted["model_calls"] == 0 and accepted["published"] is False
    assert not accepted["before"]["exact_quote"] and accepted["after"]["exact_quote"]
    assert accepted["after"]["terms"] == accepted["before"]["terms"]
    assert len(accepted["after"]["matches"]) > len(accepted["before"]["matches"])
    assert decide(item, pid, action="undo", candidate_hash="f" * 64).status_code == 409
    undo = dict(action="undo", candidate_hash=accepted["after"]["hash"], candidate_text=accepted["after"]["text"])
    assert decide(item, pid, **undo).status_code == 409
    undo["acceptance_receipt"] = accepted["acceptance_receipt"]
    assert decide(item, pid, reviewer="other", **undo).status_code == 409
    assert decide(item, pid, **{**undo, "candidate_text": undo["candidate_text"] + " "}).status_code == 409
    restored = decide(item, pid, **undo).json()
    assert restored["restored"] == accepted["before"]
    assert restored["review"]["status"] == "synthetic_undone" and restored["current_hash"] == accepted["before"]["hash"]
    rejected = decide(item, pid, action="reject").json()
    assert rejected["before"] == rejected["after"]
    assert rejected["review"]["status"] == "synthetic_reject"
    item["page"]["text"] += "已变更。"
    assert decide(item, pid).status_code == 422


def test_no_edit_for_internal_failure_missing_evidence_and_supported_case():
    missing, failure, supported = samples()
    missing["case"].pop("evidence")
    for item, expected in [(missing, "collect"), (failure, "internal_fix"), (supported, "noop")]:
        pending = preview(item).raise_for_status().json()
        assert pending["proposal"]["action"] == expected
        assert pending["proposal"]["patch"] is None
        assert decide(item, pending["preview_id"]).status_code == 422


def test_cannot_relabel_example_or_upload_bad_values():
    first = samples()[0]
    first["page"]["origin"] = "approved"
    assert preview(first).status_code == 422
    for material in ({"page": {}, "case": {}, "question": "Q"}, {**first, "question": "  "},
                     {**first, "extra": "x"}, {**first, "page": {"text": "大" * 180000}}):
        assert preview(material).status_code == 422
    bad = samples()[0]
    assert preview(dict(bad, question="周末几点打烊？")).status_code == 422
    assert preview(dict(bad, question="儿童餐椅数量？")).status_code == 422
    bad["case"]["evidence"]["source_url"] += "?token=example"
    assert preview(bad).status_code == 422
    bad["case"]["evidence"]["source_url"] = "file:///not-a-website"
    assert preview(bad).status_code == 422


def test_approved_input_contract_requires_current_rights_and_dated_confirmation():
    # In-memory contract fixture only. No network, rights claim or saved research sample.
    item = samples()[0]
    p, c = item["page"], item["case"]
    e = c["evidence"]
    day = date.today().isoformat()
    rights = dict(local_retention="approved", research_use="approved", adaptation="approved")
    p.update(origin="test_contract", canonical_url="https://example.org/p", source_url="https://example.org/p",
             source_root_id="page", product_id=c["product_id"], rights=rights, content_scope="full_text",
             fetch_status="success", content_status="readable", usage_status="approved", review_status="approved")
    e.update(origin="test_contract", source_url="https://example.org/s", usage_status="approved", rights=rights,
             verification_status="verified", reviewer_id="fixture", valid_from=day, valid_until=day)
    c.update(origin="test_contract", review_status="approved", reviewer_id="fixture", as_of=day)
    pid = preview(item).raise_for_status().json()["preview_id"]
    assert decide(item, pid).json()["review"]["origin"] == "user_attested"
    rights["adaptation"] = "pending"
    assert decide(item, pid).status_code == 422
    rights["adaptation"] = "approved"
    c["as_of"] = "1900-01-01"
    assert decide(item, pid).status_code == 422

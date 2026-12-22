"""Form -> review -> recheck. In-memory examples only, never a real grant."""

from copy import deepcopy
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.research import review


client = TestClient(app)
ROOT = "/api/research/review"


def post(action, body):
    return client.post(f"{ROOT}/{action}", json=body)


def form(index=3):
    sample = review.samples(True)[index]
    page, case = sample.page, sample.case
    scope, evidence = page.get("copy_scope", {}), case["evidence"]
    today = date.today().isoformat()
    return dict(practice=True, kind=scope.get("kind", "quantity"), brand=scope.get("brand", "青铃小馆"),
                page_text=page["text"], page_url=page["source_url"], anchor=case["anchor"]["text"],
                source_text=evidence["source_text"], source_url=evidence["source_url"],
                quote=evidence["evidence_span"]["quote"], valid_from=today, valid_until=today,
                site="missing", kb=True, retrieval=True, context=True, verifier="demo-01",
                page_ref="page-01", source_ref="note-01", page_confirmed=True, source_confirmed=True,
                fact_confirmed=True)


def declared():
    data = form()
    # Test the import contract without saving data, fetching URLs or asserting actual rights.
    for key in ("brand", "page_text", "source_text", "quote", "anchor"):
        data[key] = data[key].replace("晴葵茶屋", "虚构测试茶室")
    return dict(data, practice=False, page_url="https://example.org/spec", source_url="https://example.org/faq")


def prepare(data):
    return post("prepare", data).raise_for_status().json()


def decide(result, action="accept", **extra):
    return post("decide", dict(material=result["material"], preview_id=result["preview"]["preview_id"],
                               reviewer="demo-02", action=action, **extra))


def undo(result, record):
    return decide(result, "undo", candidate_text=record["after"]["text"], candidate_hash=record["after"]["hash"],
                  acceptance_receipt=record["acceptance_receipt"])


@pytest.mark.parametrize("index", [0, 3, 4, 5])
def test_practice_build_recheck_review_replay_and_undo(index):
    data = form(index)
    result = prepare(data)
    item, pending = result["material"], result["preview"]
    page, case = item["page"], item["case"]
    evidence = case["evidence"]
    assert page["origin"] == case["origin"] == evidence["origin"] == "synthetic"
    assert "rights" not in page and "rights" not in evidence and "review_status" not in case
    assert page["text"] == data["page_text"] and evidence["source_text"] == data["source_text"]
    assert case["intake"]["brand"] == data["brand"] and case["intake"]["verifier"] == "demo-01"
    assert case["atom"] == evidence["atom"] == review.samples(True)[index].case["atom"]
    assert case["atom"]["condition"] in item["question"]
    assert pending["proposal"]["action"] == "edit" and pending["proposal"]["review_status"] == "pending"
    assert post("preview", item).raise_for_status().json() == pending
    rejected = decide(result, "reject").raise_for_status().json()
    assert rejected["before"] == rejected["after"] and rejected["acceptance_receipt"] is None
    accepted = decide(result).raise_for_status().json()
    assert accepted["review"]["status"] == "synthetic_accept" and not accepted["published"]
    assert accepted["before"]["text"] == data["page_text"]
    assert accepted["after"]["text"] == data["page_text"].replace(data["anchor"], data["anchor"] + data["quote"])
    restored = undo(result, accepted).raise_for_status().json()
    assert restored["restored"] == accepted["before"]
    replayed = post("replay", dict(material=item, records=[accepted, restored])).raise_for_status().json()
    assert replayed["preview"] == pending and not replayed["can_undo"]


def test_quantity_codepoint_offsets_and_supported_parking_unit():
    data = form(0)
    quote = "节假日停车位数量为8位。"
    data.update(quote=quote, source_text="青铃小馆公告🍵。\n" + quote,
                page_text="青铃小馆🍵。\n" + data["anchor"])
    result = prepare(data)
    patch = result["preview"]["proposal"]["patch"]
    assert patch["start"] == len("青铃小馆🍵。\n")
    assert patch["evidence_span"] == dict(start=len("青铃小馆公告🍵。\n"), end=len(data["source_text"]), quote=quote)
    accepted = decide(result).raise_for_status().json()
    assert undo(result, accepted).raise_for_status().json()["restored"]["text"] == data["page_text"]


@pytest.mark.parametrize(("index", "changes", "action", "reason"), [
    (0, {"site": "unknown", "kb": None}, "collect", "site_unknown"),
    (3, {"site": "unknown", "context": None}, "collect", "site_unknown"),
    (4, {"retrieval": None}, "collect", "unobserved_layer"),
    (5, {"kb": False}, "internal_fix", "extraction_gap"),
    (3, {"retrieval": False}, "internal_fix", "retrieval_gap"),
    (0, {"context": False}, "internal_fix", "context_gap"),
    (6, {}, "abstain", "check_existing_scope"),
    (7, {}, "abstain", "noncanonical_evidence"),
    (3, {"site": "present"}, "abstain", "site_evidence_mismatch"),
])
def test_form_preserves_missing_observations_internal_failures_and_ambiguities(index, changes, action, reason):
    result = prepare(dict(form(index), **changes))
    proposal = result["preview"]["proposal"]
    assert (proposal["action"], proposal["reason"], proposal["patch"]) == (action, reason, None)
    assert decide(result).status_code == 422
    assert post("replay", result).raise_for_status().json()["mode"] == "diagnosis"


@pytest.mark.parametrize("index", [0, 3, 4])
def test_already_present(index):
    data = form(index)
    data["site"] = "present"
    data["page_text"] += data["quote"]
    result = prepare(data)
    assert result["preview"]["proposal"]["action"] == "noop"
    assert decide(result).status_code == 422


def test_declared_full_text_current_day_acceptance_and_next_day_restoration(monkeypatch):
    data = declared()
    result = prepare(data)
    item = result["material"]
    assert not result["preview"]["proposal"]["synthetic"]
    assert item["page"]["capture_method"] == "manual_paste"
    assert item["case"]["evidence"]["reviewer_id"] == data["verifier"]
    assert item["case"]["intake"]["page_ref"] == data["page_ref"]
    assert item["case"]["intake"]["source_ref"] == data["source_ref"]
    accepted = decide(result).raise_for_status().json()
    assert accepted["review"]["origin"] == "user_attested"
    assert accepted["review"]["reviewer_id"] == "demo-02"

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    monkeypatch.setattr(review, "date", Tomorrow)
    assert post("preview", item).status_code == 422
    assert decide(result).status_code == 422
    assert undo(result, accepted).raise_for_status().json()["restored"]["text"] == data["page_text"]


@pytest.mark.parametrize("source", [declared, form])
def test_declarations_and_observations_must_be_explicit_and_typed(source):
    for key in ("source_confirmed", "page_confirmed", "fact_confirmed"):
        for invalid in (False, 1, "true", None):
            assert post("prepare", dict(source(), **{key: invalid})).status_code == 422
    for key in ("source_ref", "page_ref", "verifier"):
        assert post("prepare", dict(source(), **{key: " "})).status_code == 422
    for key in source():
        data = source()
        data.pop(key)
        assert post("prepare", data).status_code == 422
    for key in ("kb", "retrieval", "context", "practice"):
        assert post("prepare", dict(source(), **{key: 1})).status_code == 422


def test_form_rejects_relabelling_unsafe_addresses_secrets_and_stale_dates_without_echoing():
    data = declared()
    earlier = (date.today() - timedelta(days=1)).isoformat()
    later = (date.today() + timedelta(days=1)).isoformat()
    for changes in (
        {"valid_until": earlier}, {"valid_from": later}, {"valid_until": "20261223"}, {"practice": True},
        {"source_url": "https://example.org/other/../SPEC/index.html"},
        {"source_url": "https://example.org/%73pec/"}, {"source_url": "https://other.example.org/faq"},
        {"page_url": "https://example.test/p", "source_url": "https://example.test/s"},
        {"page_url": "https://shop.tｅst/p", "source_url": "https://shop.tｅst/s"},
        {"page_url": "https://example.org/stores/east/a", "source_url": "https://example.org/stores/west/b"},
        {"source_url": "file:///hidden_canary"}, {"page_url": "https://example.org/spec?key=hidden_canary"},
        {"source_url": "https://hidden_canary@example.org/faq"}, {"page_url": "https://example.org/#hidden_canary"},
        {"page_url": "https://example.org/%3fhidden_canary"},
        {"page_text": data["page_text"] + ' "token": "hidden_canary"'}, {"verifier": "sk-hidden_canary"},
        {"source_text": data["source_text"] + " Bearer hidden_canary"}, {"hidden_canary": "unknown"},
        {"page_text": data["page_text"] + " hidden_canary@domain.test"},
        {"source_text": data["source_text"] + " hidden_canary 13800001234"},
    ):
        rejected = post("prepare", dict(data, **changes))
        assert rejected.status_code == 422 and "hidden_canary" not in rejected.text
    assert post("prepare", dict(form(), practice=False, page_url=data["page_url"],
                                source_url=data["source_url"])).status_code == 422
    assert post("prepare", dict(form(0), practice=False, brand="青铃", page_url=data["page_url"],
                                source_url=data["source_url"])).status_code == 422


def test_exact_complete_unique_sentence_and_visible_identity_required():
    data = form()
    for changes in (
        {"anchor": "设有靠窗座位。"}, {"page_text": data["page_text"] + data["anchor"]},
        {"source_text": data["quote"] * 2}, {"source_text": "伪造" + data["quote"]},
        {"quote": data["quote"].replace("20:00", "22:00")}, {"brand": "别家"},
        {"anchor": data["anchor"].replace("柳影店", "杏桥店"),
         "page_text": data["page_text"].replace("柳影店", "杏桥店")},
    ):
        assert post("prepare", dict(data, **changes)).status_code == 422
    for index, old, new in (
        (0, "6把", "6位"), (0, "周末儿童", "假如周末儿童"), (3, "20:00", "05:00"),
        (4, "WF31-B26", "WF31-B25"), (5, "USB-A 2.4GHz", "USB-C 2.4GHz"),
    ):
        data = form(index)
        for key in ("quote", "source_text"):
            data[key] = data[key].replace(old, new)
        assert post("prepare", data).status_code == 422
    data = form(0)
    data["page_text"] = data["page_text"].replace("小馆", "小馆（东门店）")
    data["source_text"] = data["source_text"].replace("小馆", "小馆（西门店）")
    assert post("prepare", data).status_code == 422


def test_quantity_checks_whole_source_target_and_branch_identity_beyond_immediate_context():
    data = form(0)
    for page, source in [
        ("青铃小馆(沈阳店)午间营业。", "青铃小馆(长春店)须知。"),
        ("青铃小馆各门店须知。沈阳店。", "青铃小馆各门店须知。长春店。"),
        ("青铃小馆午间营业。", "青铃小馆公告已作废。阳光露台。"),
        ("青铃小馆午间营业。", "青铃小馆周末儿童餐椅数量为10把。阳光露台。"),
        ("青铃小馆周末宝宝椅有四把。阳光露台。", "青铃小馆周末服务须知。"),
        ("青铃小馆周末无儿童餐椅。", "青铃小馆周末服务须知。"),
        ("青铃小馆周末禁止借用高脚椅。", "青铃小馆周末服务须知。"),
        ("青铃小馆午间营业。", "青铃小馆周末没有儿童椅。阳光露台。"),
    ]:
        data.update(page_text=page + data["anchor"], source_text=source + data["quote"])
        assert post("prepare", data).status_code == 422
    shared = dict(data, brand="青铃", page_text="青铃小馆午间营业。" + data["anchor"],
                  source_text="青铃面馆须知。" + data["quote"])
    assert post("prepare", shared).status_code == 422
    data.update(page_text="青铃小馆（沈阳店）午间营业。" + data["anchor"],
                source_text="青铃小馆(沈阳店)须知。" + data["quote"])
    result = prepare(data)
    assert result["preview"]["proposal"]["action"] == "edit"
    assert "沈阳店" in result["material"]["question"]
    assert result["material"]["case"]["evidence"]["source_text"] == data["source_text"]


def test_tamper_detection_applies_to_reimport_decision_and_replay():
    data = declared()
    result = prepare(data)
    accepted = decide(result).raise_for_status().json()
    for mutate in (
        lambda p, c: c.pop("intake"),
        lambda p, c: p.pop("intake_hash"),
        lambda p, c: c["intake"].update(verifier="other"),
        lambda p, c: c["intake"].update(page_ref="other"),
        lambda p, c: c["intake"].update(source_confirmed=False),
        lambda p, c: c["layers"].update(kb=1),
        lambda p, c: c["evidence"]["evidence_span"].update(start=1),
        lambda p, c: c["evidence"]["rights"].update(adaptation="pending"),
    ):
        modified = deepcopy(result)
        item = modified["material"]
        mutate(item["page"], item["case"])
        assert post("preview", item).status_code == 422
        assert decide(modified).status_code == 422
        assert post("replay", {"material": item, "records": [accepted]}).status_code == 422
    fresh = prepare(dict(data, page_ref="other"))
    assert result["preview"]["preview_id"] != fresh["preview"]["preview_id"]
    assert undo(fresh, accepted).status_code == 409

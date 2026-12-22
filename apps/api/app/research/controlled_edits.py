"""Verify a complete offline T05 hand-off before using either edited view.

Only trusted custodians run this on the same authorized material as intake.
The digest binds records; independent verification of their origin stays human.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import candidates, dataset, evaluation, intake, intake_evidence, patches, scoped_copy
from .evaluation import _digest, _flags, _index, _require, _text
from .evaluation_io import read_json, read_jsonl
from .manifest import canonical_hash


@dataclass(frozen=True, repr=False)
class Edits:
    variants: list[dict]
    controls: dict
    edit_hash: str
    repairs: list[dict]
    batch_id: str
    model_id: str
    approved_at: datetime
    reviewer_ids: frozenset[str]
    authorized_at: datetime
    model_hash: str


def design_hash(scope_hash, batch, controls):
    """Compute after T05 preparation, before the first model invocation."""
    return canonical_hash(["controlled-edits-v1", scope_hash, batch["batch_id"], controls])


def release_hash(scope_hash, batch, design, responses, reviews, decisions):
    """Bind to all inputs including the earlier signed design, never to the release itself."""
    return canonical_hash(["controlled-release-v1", scope_hash, batch["batch_id"], design,
                           responses, reviews, decisions])


def _same(a, b):
    return canonical_hash(a) == canonical_hash(b)


def _human(record, expected, start, now):
    _require(record.get("origin") == "manual_review" and record.get("approved") is True
             and record.get("scope_hash") == expected and intake._visible(record.get("reference")),
             "missing_or_unbound_review")
    intake._reviewer_key(record["reviewer_id"])
    at = intake._instant(record["reviewed_at"])
    _require(start <= at <= now < intake._instant(record["expires_at"]), "expired_or_misordered_review")
    return at


def _check_atom(fact, atom):
    """Only map attributes for which the physical unit is unambiguous."""
    kinds = {
        "weight_g": ({"重量", "净重", "机身重", "克重", "单重"}, {"g", "克"}, "g"),
        "length_mm": ({"长度", "机身长度"}, {"mm"}, "mm"),
        "width_mm": ({"宽度", "机身宽度"}, {"mm"}, "mm"),
        "height_mm": ({"高度", "机身高度"}, {"mm"}, "mm"),
        "connected_device_count": ({"连接设备数量", "可连接设备数量"}, {"台", "个"}, None),
        "button_count": ({"按键数量", "按钮数量"}, {"个"}, None),
    }
    kind = fact["attribute"]
    _require(kind in kinds, "unsupported_mouse_fact")
    names, units, canonical = kinds[kind]
    value = atom["normalized_value"]
    _require(atom["attribute"] in names and atom["unit"] in units
             and fact.get("unit") in ({canonical} if canonical else {None, atom["unit"], "count"})
             and type(value) is int and value > 0 and type(fact["normalized_value"]) in (int, float)
             and fact["normalized_value"] == value and atom["operator"] == "eq" and atom["negated"] is False
             and intake_evidence._check_raw(fact), "fact_value_or_unit_drift")
    condition = fact["condition"]
    _require(isinstance(condition, dict) and condition.get("approximate", False) is False
             and condition.get("copy_condition") == atom["condition"], "fact_condition_drift")
    if kind == "weight_g":
        for name, term in (("battery_included", "电池"), ("receiver_included", "接收器"),
                           ("cable_included", "数据线")):
            if name in condition:
                _require(type(condition[name]) is bool, "unknown_weight_condition")
                wording = atom["condition"]
                included = condition[name]
                _require((("含" + term in wording and "不含" + term not in wording and "未含" + term not in wording)
                          if included else "不含" + term in wording), "weight_condition_drift")


def _bind_evidence(page, case, docs, facts, now):
    """No self-declared source payload may diverge from a reviewed T01 row."""
    obj = case.get("evidence")
    if obj is None:
        return
    fact = facts[obj["fact_id"]]
    source = docs[fact["document_id"]]
    _require(dataset._approved_fact(fact) and fact.get("origin") != "synthetic"
             and fact.get("conflict_status") in {"no_conflict", "resolved", "none"}
             and obj["reviewer_id"] == fact["reviewer_id"] and obj.get("origin") == "observed"
             and obj["rights"] == source["rights"] and source["rights"].get("adaptation") == "approved"
             and source["text"] == obj["source_text"] and obj["source_hash"] == fact["source_hash"]
             == source["normalized_text_hash"], "unverified_edit_evidence")
    for key in ("model", "sku", "region", "variant"):
        if key in obj or key in case:
            _require(all(row.get(key, fact.get(key)) == fact.get(key) for row in (obj, case)),
                     "edit_product_variant_drift")
    for key in ("merchant_id", "product_id", "source_url", "source_root_id"):
        _require(fact[key] == obj[key] == source[key], "evidence_identity_drift")
    for key in ("start", "end", "quote"):
        _require(_same(fact["evidence_span"][key], obj["evidence_span"][key]), "span_drift")
    _require(not patches._unsupported(page, case, obj, False), "unusable_edit_evidence")
    _check_atom(fact, case["atom"])
    for key in ("valid_from", "valid_until"):
        _require(obj[key] == fact[key], "fact_time_drift")
    _require(date.fromisoformat(obj["valid_from"]) <= now.date() <= date.fromisoformat(obj["valid_until"]),
             "expired_fact")
    if case["layers"].get("site") != "present":
        _require(page["source_root_id"] != source["source_root_id"] and
                 scoped_copy._source_path(source["source_url"]) != scoped_copy._source_path(page["source_url"]),
                 "self_evidence")


def _before_approval(doc, at):
    if doc.get("observed_at_precision") == "date":
        # With no collector offset, even the latest possible end of this day must precede authorization.
        latest = datetime.combine(date.fromisoformat(doc["observed_at"]), datetime.min.time(), UTC)
        latest += timedelta(hours=36)
    else:
        latest = intake._instant(doc["observed_at"])
    _require(latest <= at, "edit_before_snapshot")


def _reconstruct(tables, inputs, now):
    _require(inputs["mode"] == "controlled", "controlled_inputs_required")
    docs = _index(tables["documents"], "document_id")
    facts = _index(tables["facts"], "fact_id")
    roots = _index(tables["provenance"], "provenance_id")
    merchants = _index(tables["merchants"], "merchant_id")
    targets = {key: d for key, d in docs.items() if d["role"] == "target"}
    _require(6 <= len(targets) <= 10 and _same(targets, _index(inputs["documents"], "document_id")),
             "target_set_or_original_drift")
    for doc in docs.values():
        _require(doc.get("origin") == "observed" and dataset.approved_page(doc)
                 and doc["full_text_hash"] == patches._raw(doc["text"])
                 and not list(intake_evidence._check_page(doc, roots[doc["source_root_id"]],
                                                         merchants[doc["merchant_id"]])),
                 "invalid_corpus_page")
    cases = _index(inputs["cases"], "document_id")
    _require(cases.keys() == targets.keys(), "case_coverage")
    when = intake._instant(inputs["approval"]["reviewed_at"])
    for key, case in cases.items():
        page = targets[key]
        _before_approval(page, when)
        _require(case["origin"] == "manual_review" and page["product_id"] == case["product_id"]
                 and page["merchant_id"] == case["merchant_id"] and date.fromisoformat(case["as_of"]) <= now.date(),
                 "unreviewed_case")
        _bind_evidence(page, case, docs, facts, now)
        if case.get("evidence"):
            source = docs[facts[case["evidence"]["fact_id"]]["document_id"]]
            _before_approval(source, when)
            root = roots[source["source_root_id"]]
            _require(root.get("party", "first_party") == "first_party" and
                     (root.get("party") == "first_party" or (root.get("source_layer") == "public_official"
                      and root.get("source_type", "").startswith("official_"))), "unconfirmed_first_party")
    return candidates.prepare(inputs["documents"], inputs["cases"], candidates.Budget(**inputs["budget"]),
                              approval=inputs["approval"])


def _batch_files(base, batch, rows=None, pending=None, reviews=None):
    frozen = rows is None
    files = {"originals": batch["originals"], "ledger": batch["ledger"]}
    summary = {k: batch[k] for k in ("synthetic", "batch_id", "scope_hash", "approval_hash")}
    summary.update(slots=len(batch["ledger"]), model_calls_by_tool=0, applied=0,
                   requests={arm: len(group) for arm, group in batch["requests"].items()})
    if frozen:
        files.update(requests_B=batch["requests"]["B"], requests_D=batch["requests"]["D"])
    else:
        files["candidates"] = pending
        summary.update(outcomes=dict(Counter(c["status"] for c in pending)),
                       decisions=len(reviews))
    _require(_same(read_json(intake._member(base, "summary.json")), summary), "batch_summary_drift")
    for name, expected in files.items():
        _require(_same(read_jsonl(intake._member(base, name + ".jsonl")), expected), "batch_export_drift")


def _timeline(responses, reviews, design, start, now):
    controls = design["controls"]
    _require(all(_digest(controls[k]) for k in ("model_hash", "settings_hash")), "unfrozen_model")
    _index(responses, "execution_id")
    latest = start
    for row in responses:
        _require(all(row[k] == controls[k] for k in ("model_hash", "settings_hash"))
                 and intake._visible(row.get("usage_reference")), "unbound_model_or_usage")
        end = intake._instant(row["finished_at"])
        _require(start <= intake._instant(row["started_at"]) <= end <= now, "execution_time")
        if row["calls"]:
            _require(row["usage"]["input_tokens"] > 0 and row["usage"]["latency_ms"] is not None
                     and (row["status"] != "succeeded" or row["usage"]["output_tokens"] > 0),
                     "missing_execution_usage")
        else:
            _require(all(row["usage"][k] == 0 for k in ("input_tokens", "output_tokens", "cost_cny")),
                     "usage_without_call")
        latest = max(latest, end)
    reviewed = latest
    for row in reviews:
        at = intake._instant(row["reviewed_at"])
        _require(row["origin"] == "manual_review" and intake._visible(row.get("reference")) and latest <= at <= now,
                 "candidate_review_time_or_origin")
        reviewed = max(reviewed, at)
    return reviewed


def _views(batch, pending, reviews, controls, decisions, start, now):
    """Only reconstruct accepted deltas. Every other slot needs explicit retention."""
    fixture = batch["synthetic"]
    origin = "synthetic" if fixture else "manual_review"
    pages = _index(batch["originals"], "document_id")
    outcomes = _index(decisions, "candidate_id")
    human = _index(reviews, "candidate_id")
    _require(outcomes.keys() == _index(pending, "candidate_id").keys() and pages.keys() == controls.keys(),
             "missing_or_extra_control_or_outcome")
    for control in controls.values():
        _flags(control, "should_repair", "internal_fault")
        _require(set(control) == {"should_repair", "internal_fault"} and not all(control.values()),
                 "inconsistent_control")
    variants, repairs = [], []
    for item in pending:
        cid, doc, arm = item["candidate_id"], item["document_id"], item["arm"]
        decision = outcomes[cid]
        status = item["status"]
        reviewed = human.get(cid)
        accepted = bool(reviewed and reviewed["status"] == ("synthetic_accept" if fixture else "approved"))
        _require((status == "pending_review") == bool(reviewed), "review_coverage")
        _require(decision["origin"] == origin and _text(decision["reason"])
                 and intake._visible(decision["reference"]) and start <= intake._instant(decision["reviewed_at"]) <= now
                 and decision["action"] == ("use_candidate" if accepted else "retain_original")
                 and decision["version_checked"] is True, "release_decision_required")
        before = after = pages[doc]["text"]
        action = "rejected"
        claims = []
        if accepted:
            delta = item["delta"]
            inv = delta["inverse_patch"]
            pos = inv["start"]
            after = before[:pos] + delta["after"] + before[pos + len(delta["before"]):]
            _require(patches.rollback(after, inv) == before and dataset.text_hash(after) == delta["preview_hash"],
                     "inverse_or_preview_drift")
            claims = decision["claims"]
            _require(_index(claims, "claim_id").keys() == set(item["declared_fact_ids"])
                     and all(c["support"] == "supported" for c in claims), "unsupported_or_untracked_claim")
            action = "edit"
        elif status == "skipped":
            action = item["action"]
        _require(decision["claims"] == claims and decision["version_hash"] == dataset.text_hash(after)
                 and decision["raw_hash"] == patches._raw(after), "reviewed_version_drift")
        variant = dict(document_id=doc, arm=arm, origin="synthetic" if fixture else "reviewed_copy",
                       review_status="synthetic_accept" if fixture else "approved",
                       reviewer_id=decision["reviewer_id"], parent_hash=dataset.text_hash(before),
                       normalized_text_hash=dataset.text_hash(after), text=after, candidate_id=cid)
        repair = dict(target_document_id=doc, arm=arm, action=action, before=before, after=after,
                      changed_blocks=int(accepted), schema_changes=0, claims=claims,
                      usage=item.get("usage", dict(input_tokens=0, output_tokens=0, cost_cny=0, latency_ms=None)),
                      synthetic=fixture, candidate_id=cid, candidate_status=status,
                      reason=item.get("reason") or decision["reason"])
        for key in ("wrong_entity", "wrong_action", "protected_damage", "effective"):
            repair[key] = decision[key]
        _require(not repair["wrong_entity"] and not repair["protected_damage"],
                 "unsafe_approved_copy")
        evaluation._repair(repair, dict(**controls[doc], versions={"A": variant["parent_hash"],
                                                                  arm: variant["normalized_text_hash"]}))
        variants.append(variant)
        repairs.append(repair)
    return variants, repairs


def verified_edits(tables: dict, folder: Path, *, scope_hash: str) -> Edits:
    """Check intake.review_scope, both T05 exports and separate dated human reviews."""
    _require(_digest(scope_hash), "development_scope_required")
    root = intake._private(folder)
    now = datetime.now(UTC)
    inputs = read_json(intake._member(root, "inputs.json"))
    batch = _reconstruct(tables, inputs, now)
    _batch_files(root / "frozen", batch)
    design = read_json(intake._member(root, "design.json"))
    approval, controls = inputs["approval"], design["controls"]
    authorized = intake._instant(approval["reviewed_at"])
    _require(not batch["synthetic"] and approval["origin"] == "manual_review" and date.fromisoformat(approval["valid_from"])
             <= authorized.date() <= now.date() <= date.fromisoformat(approval["valid_until"]),
             "edit_approval_time")
    start = _human(design, design_hash(scope_hash, batch, controls), authorized, now)
    _require(all(date.fromisoformat(c["as_of"]) <= start.date() for c in inputs["cases"])
             and all(controls[k] is True for k in ("no_holdout_access", "block_and_facts_checked",
                                                  "conditions_checked", "protected_complete")),
             "unreviewed_design")
    results = root / "returned"
    responses = read_jsonl(intake._member(results, "responses.jsonl"))
    pending = candidates.import_responses(batch, responses)
    reviews = read_jsonl(intake._member(results, "reviews.jsonl"))
    _require(_same(reviews, candidates.record_reviews(pending, reviews)), "review_ledger_drift")
    _batch_files(results, batch, responses, pending, reviews)
    end = _timeline(responses, reviews, design, start, now)
    decisions = read_jsonl(intake._member(root, "decisions.jsonl"))
    variants, repairs = _views(batch, pending, reviews, controls["targets"], decisions, end, now)
    release = read_json(intake._member(root, "release.json"))
    last = max(intake._instant(row["reviewed_at"]) for row in decisions)
    approved = _human(release, release_hash(scope_hash, batch, design, responses, reviews, decisions), last, now)
    people = [approval, design, release, *inputs["cases"], *reviews, *decisions]
    ids = frozenset(r["reviewer_id"] for r in people)
    for rid in ids:
        intake._reviewer_key(rid)
    return Edits(variants, controls["targets"], canonical_hash([release, variants, repairs]), repairs,
                 batch["batch_id"], inputs["budget"]["model_id"], approved, ids, authorized, controls["model_hash"])

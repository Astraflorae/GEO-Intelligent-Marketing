"""Custodian-only local A/B/D experiment. No transport and no approval creation."""

from datetime import datetime, UTC
import os
from pathlib import Path

from . import (answer_ledger, controlled_edits, evaluation, intake, local_answer,
               sealed_probe, trial)
from .evaluation_io import read_json, read_jsonl
from .manifest import canonical_hash as digest


ROOT = intake.ROOT
VERSION = "mouse-offline-answers-v1"
OPTIONS = dict(max_new_tokens=256, max_input_tokens=4096, threads=4, seed=1847)
ORDER_SEED = 20261219
CHARS = 2400
N = 90


class AdmissionError(ValueError):
    """Non-identifying, constant reason codes for public console output."""


def _check(condition, code):
    if not condition:
        raise AdmissionError(code)


def _codes(folder):
    rows = read_jsonl(intake._member(folder, "schedule.jsonl"))
    mapping = {(r["question_id"], r["arm"]): r["probe_id"] for r in rows}
    _check(len(mapping) == len(rows) == N, "bad_saved_blind_codes")
    return mapping


def _protocol(sealed, edits, plan, probe, identity):
    # Random blinded IDs change when the custodian moves from preflight to run.
    # Register the exact ordered inputs without relying on those IDs.
    contexts = evaluation._index(probe.contexts, "probe_id")
    ordered = []
    for cell in trial.interleave(probe.audit, ORDER_SEED):
        ctx = contexts[cell["probe_id"]]
        prompt = trial._prompt(ctx["question"], trial.pack_sources(ctx["sources"], CHARS))
        ordered.append([cell["question_id"], cell["arm"], digest(prompt)])
    _check(len(ordered) == N and len(contexts) == N, "incomplete_schedule")
    return dict(protocol=VERSION, sealed_scope=sealed.scope_hash, edit_hash=edits.edit_hash,
                plan_hash=digest(plan), ordered_prompts_hash=digest(ordered),
                trace_hash=probe.summary["trace_hash"], model_identity=identity, model_options=OPTIONS.copy(),
                source_chars=CHARS, order_seed=ORDER_SEED, api_budget_cny=0, network_allowed=False,
                max_calls=N, max_total_input_tokens=N * OPTIONS["max_input_tokens"],
                max_total_output_tokens=N * OPTIONS["max_new_tokens"], repeats=1,
                primary=evaluation.PRIMARY, comparison="D-B", unit="question", analysis="descriptive",
                failure_policy="one_attempt_keep_all_no_replacement")


def _consent(record, binding, earliest, now, *, issuing):
    required = dict(origin="manual_review", approved=True, scope_hash=binding,
                    max_calls=N, api_budget_cny=0, network_allowed=False,
                    local_inference_approved=True, temporary_copy_approved=True,
                    private_journal_approved=True, independent_review_approved=True)
    _check(digest({k: record.get(k) for k in required}) == digest(required)
           and intake._visible(record.get("reference")), "answer_approval_missing_or_changed")
    intake._reviewer_key(record["reviewer_id"])
    start, end = map(intake._instant, (record["reviewed_at"], record["expires_at"]))
    _check(earliest <= start <= now and start < end and (not issuing or now < end),
           "answer_approval_time")
    return start, end


def _reconcile(sealed, edits, bundle):
    _check(intake._reviewer_key(sealed.reviewer_id) not in {
        intake._reviewer_key(x) for x in edits.reviewer_ids}, "custodian_reviewed_edits")
    reviewed = intake._instant(read_json(intake._member(bundle, "review.json"))["reviewed_at"])
    signed = intake._instant(sealed.custody_at)
    _check(reviewed <= edits.authorized_at <= edits.approved_at <= signed, "edit_and_seal_chronology")
    return signed


def _guard_window(folder, start, end):
    path = folder / "journal.jsonl"
    if path.exists():
        events = read_jsonl(intake._member(folder, "journal.jsonl"))
        _check(all(start <= intake._instant(e["recorded_at"]) < end for e in events if e["kind"] == "claim"),
               "claim_outside_approval")


def _review_roles(sealed, release, permit, bundle, custody):
    """Private, verified roster. Never attach identifiers to a public run summary."""
    development = read_json(intake._member(bundle, "review.json"))
    receipt = read_json(intake._member(custody, "release/intake.json"))
    _check(receipt["review_hash"] == digest(development) and
           receipt["review_scope"] == sealed.review_scope == development["scope_hash"],
           "development_review_changed")
    key = intake._reviewer_key
    return dict(development_team={key(x) for x in development["development_team_ids"]},
                development_review={key(development["reviewer_id"])},
                facts_or_dev_questions=intake._development_reviewers(sealed.tables),
                edit_review={key(x) for x in release.reviewer_ids},
                holdout_custodian={key(sealed.reviewer_id)},
                inference_approval={key(permit["reviewer_id"])})


def conduct(*, bundle: Path, custody: Path, config: Path, seal: Path, edits: Path, model_dir: Path,
            action="scope", limit=None, on_verified_roles=None):
    """The sole real-data entry point. The fixed run directory is owned by the custodian."""
    _check(action in ("scope", "run", "resume", "verify"), "unknown_action")
    _check(on_verified_roles is None or (action == "verify" and callable(on_verified_roles)),
           "roles_only_after_verification")
    _check(limit is None or (action in {"run", "resume"} and type(limit) is int and 0 < limit <= N),
           "invalid_limit")
    bundle, custody, edits = map(intake._private, (bundle, custody, edits))
    _check(not edits.is_relative_to(custody) and not custody.is_relative_to(edits), "separate_edit_inputs")
    sealed = sealed_probe.load_sealed(bundle, custody, config, seal)
    release = controlled_edits.verified_edits(sealed.tables, edits, scope_hash=sealed.review_scope)
    earliest = _reconcile(sealed, release, bundle)
    folder = custody / "answers-v1"
    existing = action in ("verify", "resume")
    _check(folder.resolve() == folder and (folder.is_dir() if existing else not folder.exists()),
           "run_directory_conflict")
    plan, probe = sealed_probe.build_probe(sealed, release.variants, release.controls,
                                           probe_ids=_codes(folder) if existing else None)
    identity = local_answer.identify(model_dir, **OPTIONS)
    spec = _protocol(sealed, release, plan, probe, identity)
    spec["custody_directory"] = digest(os.path.normcase(str(custody)))
    binding = digest(spec)
    receipt = custody / "answer-reservation.json"
    # All named inputs must be verified, including T08 repairs, even to request approval.
    if action == "scope":
        _check(not receipt.exists(), "authority_already_reserved")
        answer_ledger.assemble(plan, probe, release.repairs, spec)
        return dict(state="approval_required", protocol=VERSION, scope_hash=binding, planned=N,
                    model_sha256=identity["model_sha256"], approved=False, generation_allowed=False,
                    max_total_input_tokens=spec["max_total_input_tokens"],
                    max_total_output_tokens=spec["max_total_output_tokens"], api_budget_cny=0)

    def approval():
        return read_json(intake._member(custody, "answer-approval.json"))

    permit = approval()
    start, end = _consent(permit, binding, earliest, datetime.now(UTC), issuing=action == "run")
    spec.update(approval_scope=binding, approval_digest=digest(permit))
    batch = answer_ledger.assemble(plan, probe, release.repairs, spec)
    reservation = dict(run_hash=batch.run_hash, scope=binding, approval_digest=spec["approval_digest"])
    if existing:
        _check(read_json(intake._member(custody, receipt.name)) == reservation, "reservation_mismatch")
    _guard_window(folder, start, end)

    def check_time(timestamp):
        _check(start <= timestamp < end, "answer_approval_time")
        _check(digest(approval()) == spec["approval_digest"], "answer_approval_changed")

    def access(issuing):
        # Re-check the original permission and review ledgers, not a mutable allow flag.
        sealed.revalidate()
        active = controlled_edits.verified_edits(sealed.tables, edits, scope_hash=sealed.review_scope)
        _check(active.edit_hash == release.edit_hash, "edited_material_changed")
        current = approval()
        _check(digest(current) == spec["approval_digest"], "answer_approval_changed")
        _consent(current, binding, earliest, datetime.now(UTC), issuing=issuing)

    if not existing:
        access(True)
        # Exclusive creation protects against simultaneous starts even when
        # the run subdirectory is accidentally removed or moved aside.
        with receipt.open("x", encoding="utf8", newline="\n") as stream:
            from . import trial_store
            stream.write(trial_store._line(reservation))
            trial_store._sync(stream)
    result = answer_ledger._run(batch, folder, action=action, limit=limit, verify_access=access, check_time=check_time,
                                engine_factory=lambda: local_answer.OfflineModel(model_dir, **OPTIONS))
    _guard_window(folder, start, end)
    if on_verified_roles is not None:
        on_verified_roles(_review_roles(sealed, release, permit, bundle, custody))
    return result

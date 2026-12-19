"""Evaluator-only A/A and A/B/D retrieval over a revalidated, sealed mouse corpus.

No model, transport, generation authority or writes. Public failures use constant
codes so that paths, questions, source IDs and reviewer identities stay private.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
import re
import secrets
from subprocess import SubprocessError

from . import attribution, bm25, bm25_probe, dataset, evaluation, evaluation_io, intake, manifest
from .manifest import canonical_hash


VERSION = "mouse-sealed-probe-1"
_INVALID = (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError, OverflowError,
            RecursionError, SubprocessError)


class SealedError(ValueError):
    """Public message is a non-identifying reason code."""


def _check(ok, message):
    if not ok:
        raise SealedError(message)


@dataclass(frozen=True, repr=False)
class Sealed:
    tables: dict
    questions: list
    config: dict
    manifest_hash: str
    holdout_hash: str
    reviewer_id: str
    review_scope: str
    custody_at: str
    scope_hash: str
    _paths: tuple[Path, Path, Path, Path]

    def _fresh(self):
        fresh = load_sealed(*self._paths)
        _check(fresh.scope_hash == self.scope_hash and
               canonical_hash([fresh.tables, fresh.questions, fresh.config]) ==
               canonical_hash([self.tables, self.questions, self.config]) and
               (fresh.manifest_hash, fresh.holdout_hash, fresh.reviewer_id, fresh.review_scope, fresh.custody_at) ==
               (self.manifest_hash, self.holdout_hash, self.reviewer_id, self.review_scope, self.custody_at),
               "sealed_input_drift")
        return fresh

    def revalidate(self):
        """Repeat authorization, hash, independence and worktree checks before reuse."""
        try:
            self._fresh()
        except SealedError:
            raise
        except _INVALID:
            raise SealedError("sealed_input_drift") from None


def _receipt_matches(saved, current):
    # Renewal of a still-valid check on a later UTC day does not rewrite the release.
    previous_day = date.fromisoformat(saved["as_of"])
    _check(previous_day <= date.fromisoformat(current["as_of"]) and
           canonical_hash(saved) == canonical_hash({**current, "as_of": saved["as_of"], "exported": True}),
           "intake_receipt_mismatch")


def _verify_seal(tables, questions, reviewer_id, seal):
    expected = dataset.seal_holdout(questions, tables, reviewer_id)
    expected.update(dataset_hash=manifest.dataset_hash(tables), records_hash=canonical_hash(tables))
    _check(canonical_hash(expected) == canonical_hash(seal), "seal_mismatch")


def _verify_manifest(saved, tables, config, seal, counts, custody_at):
    created_at = intake._instant(saved["created_at"])
    _check(intake._instant(custody_at) <= created_at <= datetime.now(UTC), "manifest_time")
    baseline = manifest.current_baseline(intake.ROOT)
    _check(manifest.validate_manifest(saved, tables, config, baseline), "manifest_invalid")
    # Follow prepare_geo_dataset.py / validate_geo_dataset.py, including tracked
    # deletions. Do not read private untracked material into a public report.
    expected = manifest.build_manifest(tables, config, baseline, saved["created_at"], seal)
    expected.update(approved_counts=counts, worktree=manifest.snapshot_worktree(intake.ROOT))
    _check(canonical_hash(expected) == canonical_hash(saved), "manifest_mismatch")


def _review_sequence(dev, custody, questions):
    # The private review covers the already-frozen developer review and question set.
    at = intake._instant(custody["reviewed_at"])
    _check(intake._instant(dev["reviewed_at"]) <= at and all(
        "reviewed_at" not in q or intake._instant(q["reviewed_at"]) <= at for q in questions),
        "review_order")
    _check(all(type(q.get("natural_recommendation")) is bool for q in questions),
           "recommendation_preregistration_required")


def _load(bundle, custody, config_path, seal_path):
    bundle, custody = intake._private(bundle), intake._private(custody)
    config_path = Path(config_path).resolve(strict=True)
    seal_path = Path(seal_path).absolute()
    _check(seal_path.is_relative_to(custody), "seal_outside_custody")
    seal_path = intake._member(custody, seal_path.relative_to(custody))
    raw_seal = seal_path.read_bytes()
    seal = evaluation_io._parse(raw_seal.decode("utf-8-sig"))
    _check(isinstance(seal, dict) and seal.get("status") == "sealed" and seal.get("count") == 30,
           "missing_seal")
    # Authorize snapshots using the original ledger first, including capture
    # time, expiry, proof digests, independent review and evaluation date.
    current = intake.stage(bundle, config_path, custody=custody)
    _check(current["eligible_for_seal_check"] is True and current["permissions_checked"] is True,
           "intake_not_ready")
    release = custody / "release"
    _receipt_matches(evaluation_io.read_json(intake._member(release, "intake.json")), current)
    tables = intake._tables(release)
    _check(canonical_hash(tables) == current["records_hash"], "released_tables_changed")
    config = evaluation_io.read_json(config_path)
    questions = evaluation_io.read_jsonl(intake._member(custody, "questions.jsonl"))
    competition = evaluation_io.read_jsonl(intake._member(custody, "competition.jsonl"))
    development = evaluation_io.read_json(intake._member(bundle, "review.json"))
    approval = evaluation_io.read_json(intake._member(custody, "review.json"))
    reviewer, custody_at = approval["reviewer_id"], approval["reviewed_at"]
    _check(len(questions) == len(competition) == 30 and
           canonical_hash(development) == current["review_hash"] and
           canonical_hash(approval) == current["private_review_hash"] and
           canonical_hash([current["review_hash"], questions, competition]) == current["private_scope"] and
           canonical_hash(tables["competition"][-30:]) == canonical_hash(competition), "custody_drift")
    dev_tables = {**tables, "competition": tables["competition"][:-30]}
    _check(canonical_hash([intake.scope(dev_tables, config), current["permission_hash"]]) ==
           current["review_scope"], "preparation_drift")
    _review_sequence(development, approval, questions)
    _check(all(q.get("reviewer_id") == reviewer and q.get("origin") == "independent_evaluator"
               for q in questions), "question_registration")
    _verify_seal(tables, questions, reviewer, seal)
    saved = evaluation_io.read_json(intake._member(release, "manifest.json"))
    _verify_manifest(saved, tables, config, seal, current["approved_counts"], custody_at)
    scope_hash = canonical_hash([VERSION, saved, sha256(raw_seal).hexdigest(), current["review_scope"],
                                 current["private_scope"], current["private_review_hash"],
                                 current["original_index_hash"]])
    return Sealed(tables, questions, config, canonical_hash(saved), seal["sha256"], reviewer,
                  current["review_scope"], custody_at, scope_hash, (bundle, custody, config_path, seal_path))


def load_sealed(bundle: Path, custody: Path, config: Path, seal: Path) -> Sealed:
    """Return a private snapshot only after T01, T02 and intake agree."""
    try:
        return _load(bundle, custody, config, seal)
    except SealedError:
        raise
    except intake.IntakeError as exc:
        raise SealedError("intake_" + str(exc)) from None
    except _INVALID:
        raise SealedError("invalid_sealed_input") from None


def _codes(questions, probe_ids):
    keys = [(q["question_id"], arm) for q in questions for arm in evaluation.ARMS]
    _check(len(keys) == len(set(keys)) == 90, "invalid_holdout_grid")
    codes = {key: secrets.token_hex(16) for key in keys} if probe_ids is None else probe_ids
    _check(isinstance(codes, dict) and set(codes) == set(keys) and
           all(isinstance(v, str) and re.fullmatch("[a-f0-9]{32}", v) for v in codes.values()) and
           len(set(codes.values())) == 90, "invalid_probe_codes")
    return dict(codes)


def _targets(base, edits, owners, controls):
    _check(isinstance(controls, dict) and set(controls) == set(owners), "control_scope")
    targets = []
    for doc, owner in sorted(owners.items()):
        flags = controls[doc]
        _check(isinstance(flags, dict) and set(flags) == {"should_repair", "internal_fault"}
               and all(type(v) is bool for v in flags.values()) and not all(flags.values()), "invalid_control")
        versions = {"A": base[doc].version_hash, **{a: edits[doc, a].version_hash for a in ("B", "D")}}
        targets.append(dict(target_document_id=doc, target_merchant_id=owner, versions=versions, **flags))
    return targets


def _questions(questions):
    return [dict(question_id=q["question_id"], target_document_id=q["target_document_id"],
                 target_merchant_id=q["target_merchant_id"], natural_recommendation=q["natural_recommendation"],
                 fact_ids=list(q["expected_evidence_ids"]), split=q["split"])
            for q in sorted(questions, key=lambda row: row["question_id"])]


def _retrieve(originals, edits, questions, config, codes, *, synthetic):
    """Pure T03 core used also by in-memory engineering tests. No dev split rewriting."""
    base = bm25.BM25Index(originals.values(), config)
    control = bm25.BM25Index(reversed(base.pages), config)
    backgrounds = {doc: bm25_probe._background(base, doc) for doc in sorted({d for d, _ in edits})}
    audit, contexts = [], []
    variants = {}
    for q in sorted(questions, key=lambda row: row["question_id"]):
        doc = q["target_document_id"]
        query = dataset.retrieval_input(q)
        hits = base.search(query["text"])
        _check(control.index_hash == base.index_hash and control.search(query["text"]) == hits, "aa_mismatch")
        for arm in evaluation.ARMS:
            index = base
            if arm != "A":
                key = (doc, arm)
                if key not in variants:
                    # No other merchant or target changes, even if its own B/D version exists.
                    index = bm25.BM25Index({**originals, doc: edits[key]}.values(), config)
                    _check(bm25_probe._background(index, doc) == backgrounds[doc], "background_mismatch")
                    variants[key] = index
                index = variants[key]
            ranked = hits if arm == "A" else index.search(query["text"])
            trace, ctx = bm25_probe._trace(index, ranked, q, arm, synthetic)
            trace["probe_id"] = ctx["probe_id"] = codes[query["question_id"], arm]
            trace["split"] = q["split"]
            attribution._verify_context(trace, ctx, ctx["sources"])
            audit.append(trace)
            contexts.append(ctx)
    summary = dict(scope="synthetic_engineering" if synthetic else "sealed_holdout_probe",
                   retrieval=config.specification(), original_index_hash=base.index_hash,
                   question_count=len(questions), page_count=len(originals), aa_matches=len(questions),
                   arm_units=len(audit), actual_answer_count=0, trace_hash=canonical_hash([
                       {k: v for k, v in row.items() if k != "probe_id"} for row in audit]))
    return bm25_probe.Probe(summary, audit, sorted(contexts, key=lambda row: row["probe_id"])), backgrounds


def build_probe(sealed: Sealed, variants: list[dict], controls: dict, *, probe_ids=None):
    """Recheck the private inputs, then return T07/T08 plan and T03 traces."""
    try:
        _check(type(sealed) is Sealed, "sealed_snapshot_required")
        fresh = sealed._fresh()
        docs, questions, config = fresh.tables["documents"], fresh.questions, fresh.config
        originals = bm25_probe._originals(docs, synthetic=False)
        owners = {d["document_id"]: d["merchant_id"] for d in docs if d["role"] == "target"}
        _check(isinstance(variants, list) and all(
            intake._reviewer_key(v["reviewer_id"]) != intake._reviewer_key(fresh.reviewer_id) and
            v.get("synthetic", False) is False and v.get("origin") == "reviewed_copy"
            for v in variants), "independent_variant_review")
        edits = bm25_probe._variants(variants, originals, set(owners), synthetic=False)
        targets = _targets(originals, edits, owners, controls)
        codes = _codes(questions, probe_ids)
        probe, backgrounds = _retrieve(originals, edits, questions, bm25.Config(**config["retrieval"]),
                                       codes, synthetic=False)
        for target in targets:
            target["background_hash"] = backgrounds[target["target_document_id"]]
        plan = dict(mode="controlled", experiment_id=config["experiment_id"],
                    config_hash=manifest.config_hash(config), manifest_hash=fresh.manifest_hash,
                    holdout_hash=fresh.holdout_hash, sealed_scope_hash=fresh.scope_hash,
                    variant_hash=canonical_hash(sorted(variants, key=lambda v: (v["document_id"], v["arm"]))),
                    source_urls={d["document_id"]: d["canonical_url"] for d in docs},
                    targets=targets, questions=_questions(questions))
        evaluation._validate_plan(plan)
        return plan, probe
    except SealedError:
        raise
    except _INVALID:
        raise SealedError("invalid_sealed_probe") from None

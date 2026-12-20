"""Offline intake before T01/T02 sealing. Neither permission issuer nor trial runner."""
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

from . import bm25, bm25_probe, dataset, manifest
from .evaluation_io import read_json, read_jsonl
from .intake_evidence import _check_page, evidence_issues
from .manifest import canonical_hash

VERSION = "mouse-intake-1"
ROOT = Path(__file__).resolve().parents[4]
DEFAULT = ROOT / "research/datasets/wireless_mouse_v1"
CONFIG = ROOT / "research/configs/wireless_mouse_v1.json"


class IntakeError(ValueError):
    """Only constant error codes may be returned to a public terminal."""


def _check(ok, code):
    if not ok:
        raise IntakeError(code)


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() == value


def _visible(value):
    return _text(value) and not any(unicodedata.category(c).startswith("C") for c in value)


def _instant(value):
    stamp = datetime.fromisoformat(value)
    _check(stamp.tzinfo is not None, "timezone_required")
    return stamp


def _reviewer_key(value):
    _check(_visible(value),
           "invalid_reviewer_id")
    return unicodedata.normalize("NFKC", value).casefold()


def _development_reviewers(tables):
    return {_reviewer_key(row["reviewer_id"])
            for name in ("facts", "queries_dev") for row in tables[name] if "reviewer_id" in row}


def _check_capture_time(page, start, end, now):
    observed = page["observed_at"]
    if page.get("observed_at_precision") == "date":
        # No capture offset is supplied. Bound the entire civil day across UTC+14 to UTC-12.
        midnight = datetime.combine(date.fromisoformat(observed), datetime.min.time(), UTC)
        _check(start <= midnight - timedelta(hours=14)
               and midnight + timedelta(hours=36) <= min(end, now), "capture_time_unconfirmed")
    else:
        captured = _instant(observed)
        _check(start <= captured < end and captured <= now, "capture_time_unconfirmed")


def _private(path):
    path = Path(path).resolve()
    _check(not path.is_relative_to(ROOT) or any(path.is_relative_to(ROOT / part)
           for part in ("research/local", ".local/goal")), "private_path_required")
    return path


def _member(folder, name):
    path = (folder / name).resolve(strict=True)
    _check(path == folder / name and path.is_relative_to(folder) and path.is_file(), "invalid_private_member")
    return path


def _tables(folder):
    return {name: read_jsonl(_member(folder, name + ".jsonl")) for name in dataset.TABLES}


def _counts(errors):
    return dict(sorted(Counter(errors).items()))


def scope(tables, config):
    """A batch key covers the full metadata, not just T01's non-volatile hash."""
    return canonical_hash([VERSION, config, tables])


def _goals(config):
    manifest.preparation_metadata(config)
    bm25.Config(**config["retrieval"])
    goals = config["goals"]
    _check(all(type(v) is int for v in goals.values()) and goals["merchants"] == 3 and
           6 <= goals["target_pages"] <= 10 and 30 <= goals["background_pages"] <= 50
           and goals["dev_questions"] > 0 and _text(config["region"]), "invalid_goals")
    return goals


def inspect(tables, config, private, day):
    """Read-only aggregate report. A clean structure alone cannot grant intake or seal a bank."""
    goals = _goals(config)
    checks = dataset.validate_dataset(tables, private)
    result = dict(version=VERSION, as_of=day.isoformat(), counts=checks["counts"],
                  approved_counts=checks.get("approved_counts", {}),
                  config_hash=manifest.config_hash(config), records_hash=canonical_hash(tables),
                  dataset_hash=manifest.dataset_hash(tables), holdout_count=len(private),
                  errors=_counts(code for code, _ in checks["errors"]),
                  t01_blockers=_counts(code for code, _ in checks["blockers"]),
                  actual_answer_count=0, generation_allowed=False, sealed=False)
    if checks["structurally_valid"]:
        actual = checks["approved_counts"]
        fields = {"selected_merchants": "merchants", "target": "target_pages", "background": "background_pages",
                  "dev": "dev_questions"}
        result["remaining"] = {k: goals[k] - actual[a] for a, k in fields.items()}
        result["remaining"]["holdout_questions"] = goals["holdout_questions"] - len(private)
        result["evidence_gaps"] = _counts(evidence_issues(tables, private, config, day))
    return result


def candidates():
    """Inspect only the checked-in, metadata-only inventory. No external input paths."""
    tables = _tables(DEFAULT)
    _check(all(d.get("content_scope") == "short_excerpt" and "text" not in d
               for d in tables["documents"]), "metadata_only")
    return dict(inspect(tables, read_json(CONFIG), [], datetime.now(UTC).date()),
                stage="candidate_only", permissions_checked=False, eligible_for_seal_check=False)


def _valid_digest(digest):
    return isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest) is not None


def _private_blob(folder, kind, digest, suffix):
    _check(_valid_digest(digest), "missing_blob_digest")
    path = _member(folder, kind + "/" + digest + suffix)
    data = path.read_bytes()
    _check(data and sha256(data).hexdigest() == digest, "blob_hash_mismatch")
    return data


def _check_grant(page, g, key, now):
    """Check one ledger entry without reading a proof or snapshot."""
    rights = page["rights"]
    needed = ["research_use", "local_retention"]
    if page.get("role") == "target":
        needed.append("adaptation")
    _check(g.get("scope_hash") == key and g.get("rights") == rights
           and all(rights.get(k) == "approved" for k in needed) and
           rights.get("redistribution") in {"approved", "not_authorized"} and
           g.get("capture_authorized") is True and g.get("access_method") == page.get("capture_method")
           and _text(g.get("access_method")) and _text(g.get("reviewer_id"))
           and _visible(g.get("reference")), "permission_scope")
    _reviewer_key(g["reviewer_id"])
    start, end, signed = map(_instant, (g["valid_from"], g["valid_until"], g["reviewed_at"]))
    _check(start <= now < end and signed <= now, "permission_time")
    _check_capture_time(page, start, end, now)
    _check(g.get("origin") == "documented_permission", "documented_permission_required")


def _grants(folder, tables, config, now):
    """Verify the entire permission ledger before opening the first snapshot."""
    rows = read_jsonl(_member(folder, "permissions.jsonl"))
    grants = _index(rows, "document_id", "permission_coverage")
    docs = tables["documents"]
    key = scope(tables, config)
    _check(len(grants) == len(rows) == len(docs) and set(grants) == {d["document_id"] for d in docs},
           "permission_coverage")
    for page in docs:
        g = grants[page["document_id"]]
        _check_grant(page, g, key, now)
    for g in rows:
        _check(_valid_digest(g.get("proof_hash")), "missing_blob_digest")
    for g in rows:
        _private_blob(folder, "proofs", g["proof_hash"], ".bin")
    return canonical_hash(rows)


def _index(rows, field, reason="metadata_or_source_missing"):
    """Reject shadowed or blank keys before any proof or full text is opened."""
    result = {}
    for row in rows:
        key = row.get(field)
        _check(_visible(key) and key not in result, reason)
        result[key] = row
    return result


def _product_matches(doc, products):
    product = products.get(doc.get("product_id"))
    return bool(product) and all(_visible(doc.get(k)) and doc[k] == product.get(k)
                                 for k in ("merchant_id", "region"))


def _import(folder, config, now):
    tables = _tables(folder)
    docs = tables["documents"]
    _index(docs, "document_id")
    products = _index(tables["products"], "product_id")
    _check(all(_product_matches(d, products) for d in docs), "metadata_or_source_missing")
    roots = _index(tables["provenance"], "provenance_id")
    merchants = _index(tables["merchants"], "merchant_id")
    _check(docs and all("text" not in d and d.get("content_scope") == "full_text"
                        and d.get("origin") == "observed" and d.get("role") in {"target", "background"}
                        and d.get("review_status") == d.get("usage_status") == "approved"
                        and d["capture_method"] == roots[d["source_root_id"]]["capture_method"]
                        for d in docs), "metadata_or_source_missing")
    _check(not any(r.get("origin") == "synthetic" for rows in tables.values() for r in rows),
           "synthetic_not_eligible")
    _check(not any(list(_check_page(d, roots[d["source_root_id"]], merchants[d["merchant_id"]])) for d in docs),
           "source_not_confirmed")
    permission_hash = _grants(folder, tables, config, now)
    for d in docs:
        # Byte hashes are checked on the exact buffer decoded below (including CRLF).
        d["text"] = _private_blob(folder, "snapshots", d["full_text_hash"], ".txt").decode("utf-8")
    return tables, permission_hash


def _attest(path, expected_scope, now, *, private=False, excluded=(), not_before=None):
    approval = read_json(path)
    reviewer = approval["reviewer_id"]
    _check(_text(reviewer) and approval.get("scope_hash") == expected_scope and _visible(approval.get("reference"))
           and approval.get("approved") is True and _instant(approval["reviewed_at"]) <= now,
           "review_scope")
    if private:
        _check(not_before is None or not_before <= _instant(approval["reviewed_at"]), "custody_review_order")
        _check(approval.get("independent") is True and approval.get("no_training_exposure") is True
               and approval.get("no_ranking_based_selection") is True
               and _reviewer_key(reviewer) not in excluded, "custody_not_independent")
    _check(approval.get("origin") == "manual_review", "manual_review_required")
    if private:
        return reviewer, canonical_hash(approval)
    developers = approval["development_team_ids"]
    _check(isinstance(developers, list) and developers and all(_text(x) for x in developers),
           "missing_development_team")
    return {_reviewer_key(x) for x in [reviewer, *developers]}, canonical_hash(approval)


def _eligible(result, with_bank):
    missing = result.get("remaining", {})
    return (not result["errors"] and not result.get("evidence_gaps") and
            result["t01_blockers"] == ({} if with_bank else {"holdout_unsealed": 1}) and
            all(not n for k, n in missing.items() if with_bank or k != "holdout_questions"))


def _export(out, tables, receipt):
    """Create a fresh private dataset. Keep the holdout questions with their custodian."""
    out = _private(out)
    _check(not out.exists() and out.parent.is_dir(), "fresh_output_required")
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "release"
        dest.mkdir()
        for name in dataset.TABLES:
            data = "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in tables[name])
            (dest / (name + ".jsonl")).write_bytes(data.encode("utf-8"))
        _check(canonical_hash(_tables(dest)) == receipt["records_hash"], "export_drift")
        (dest / "intake.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        dest.rename(out)


def stage(folder, config_path=CONFIG, *, custody=None, out=None, binding=None):
    """A private reviewer can attach an independently authored bank. Never seal or query it."""
    folder = _private(folder)
    config = read_json(config_path)
    now = datetime.now(UTC)
    _goals(config)
    _check(binding in (None, "permissions", "review", "custody") and not (binding and out),
           "invalid_scope")
    def key_only(key):
        return dict(binding=binding, scope_hash=key, approved=False, generation_allowed=False)
    if binding == "permissions":
        return key_only(scope(_tables(folder), config))
    tables, proof = _import(folder, config, now)
    review_key = canonical_hash([scope(tables, config), proof])
    if binding == "review":
        return key_only(review_key)
    denied, review_hash = _attest(_member(folder, "review.json"), review_key, now)
    denied.update(_development_reviewers(tables))
    qs = []
    bank_key = bank_review_hash = None
    if custody is not None:
        custody = _private(custody)
        _check(not folder.is_relative_to(custody) and not custody.is_relative_to(folder), "separate_custody")
        if out is not None:
            _check(_private(out).is_relative_to(custody), "private_custody_output_required")
        qs = read_jsonl(_member(custody, "questions.jsonl"))
        rows = read_jsonl(_member(custody, "competition.jsonl"))
        _check(len(qs) == len(rows) == 30 and {q["question_id"] for q in qs} == {r["question_id"] for r in rows}
               and len(tables["competition"]) == len(tables["queries_dev"]), "private_bank_coverage")
        bank_key = canonical_hash([review_hash, qs, rows])
        if binding == "custody":
            return key_only(bank_key)
        development = read_json(_member(folder, "review.json"))
        _check(canonical_hash(development) == review_hash, "development_review_changed")
        latest = _instant(development["reviewed_at"])
        for question in qs:
            if "reviewed_at" in question:
                latest = max(latest, _instant(question["reviewed_at"]))
        reviewer, bank_review_hash = _attest(_member(custody, "review.json"), bank_key, now,
                                            private=True, excluded=denied, not_before=latest)
        _check(all(q.get("reviewer_id") == reviewer and q.get("origin") == "independent_evaluator"
                   for q in qs), "reviewer_or_origin_mismatch")
        tables["competition"].extend(rows)
    _check(binding is None, "invalid_scope")
    report = inspect(tables, config, qs, now.date())
    report.update(stage="private_preseal" if custody else "private_development",
                  permission_hash=proof, review_scope=review_key, private_scope=bank_key,
                  review_hash=review_hash, private_review_hash=bank_review_hash,
                  permissions_checked=True, eligible_for_seal_check=False, exported=False)
    if not _eligible(report, custody is not None):
        return report
    originals = bm25_probe._originals(tables["documents"], synthetic=False)
    index = bm25.BM25Index(originals.values(), bm25.Config(**config["retrieval"]))
    report.update(original_index_hash=index.index_hash, eligible_for_seal_check=custody is not None)
    if out is not None:
        _export(out, tables, {**report, "exported": True})
        report["exported"] = True
    return report

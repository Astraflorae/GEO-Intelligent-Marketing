"""Pure standard-library helpers for reproducible research manifests."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Mapping


_VOLATILE_FIELDS = {
    "created_at",
    "observed_at",
    "absolute_path",
    "machine",
    "machine_name",
    "hostname",
    "host",
}
_CONFIG_HASH_FIELDS = _VOLATILE_FIELDS | {"config_hash", "dataset_hash", "manifest_hash"}
_STABLE_ID_FIELDS = (
    "id",
    "merchant_id",
    "product_id",
    "document_id",
    "fact_id",
    "source_id",
    "record_id",
    "key",
)
_EXCLUDED_WORKTREE_PATHS = {
    "manifest.json",
    "docs/GEO_RESEARCH_AND_DEVELOPMENT_PLAN.md",
}
_OFFLINE_SETTINGS = {
    "budget_approved": False, "generation_enabled": False,
    "external_monitoring_enabled": False, "network_allowed": False,
    "actual_answer_count": 0, "budget_cny": 0, "model": None,
}
_ARMS = {"A": "original", "B": "generic_llm_rewrite", "D": "simplified_degeo"}


def preparation_metadata(config: Mapping[str, Any]) -> dict[str, Any]:
    """Reject contradictions with the fixed, offline A/B/D preparation contract."""
    if not isinstance(config.get("dataset_version"), str) or not config["dataset_version"].strip():
        raise ValueError("dataset_version required")
    settings = {key: config[key] for key in _OFFLINE_SETTINGS if key in config}
    if canonical_hash(settings) != canonical_hash(_OFFLINE_SETTINGS):
        raise ValueError("preparation requires explicit offline flags, zero answers and budget, and no model")
    if (config.get("arms") != _ARMS or config.get("retrieval", {}).get("method") != "BM25"
            or type(config.get("repeat_count")) is not int or config["repeat_count"] != 1
            or config.get("planned_answer_count") != 90 or config.get("goals", {}).get("holdout_questions") != 30):
        raise ValueError("preparation requires BM25, A/B/D, 30 questions, one repetition and 90 planned answers")
    return {"dataset_version": config["dataset_version"], "safety": settings,
            "method": {"arms": config["arms"], "retrieval": config["retrieval"], "repeat_count": 1}}


def current_baseline(repo: str | Path) -> str:
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def canonical_hash(value: Any) -> str:
    """Return SHA-256 of canonical compact JSON."""
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_hash(path: str | Path) -> str:
    """Hash a file's exact bytes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_id(record: Mapping[str, Any]) -> tuple[str, str]:
    for field in _STABLE_ID_FIELDS:
        if field in record:
            return field, json.dumps(record[field], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    # A deterministic fallback still works for tables without a conventional ID.
    return "", json.dumps(_stable_value(record), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _stable_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _stable_value(item) for key, item in value.items() if key not in _VOLATILE_FIELDS}
    if isinstance(value, list):
        return [_stable_value(item) for item in value]
    if isinstance(value, tuple):
        return [_stable_value(item) for item in value]
    return value


def dataset_hash(tables: dict[str, list[dict]]) -> str:
    """Hash normalized table records, ignoring known provenance noise."""
    normalized: dict[str, list[Any]] = {}
    for table_name in sorted(tables):
        records = tables[table_name]
        normalized[table_name] = [
            _stable_value(record)
            for record in sorted(records, key=lambda row: (_stable_id(row), canonical_hash(_stable_value(row))))
        ]
    return canonical_hash(normalized)


def config_hash(config: Any) -> str:
    """Hash a config without host-specific metadata or embedded hashes."""
    return canonical_hash(_stable_config(config))


def _stable_config(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: _stable_config(item)
            for key, item in value.items()
            if key not in _CONFIG_HASH_FIELDS
        }
    if isinstance(value, list):
        return [_stable_config(item) for item in value]
    if isinstance(value, tuple):
        return [_stable_config(item) for item in value]
    return value


def _table_count(tables: Mapping[str, list[dict]], *names: str) -> int:
    for name in names:
        if name in tables:
            return len(tables[name])
    if names[0] in {"target", "background", "available", "observed"}:
        documents = tables.get("documents", [])
        key = names[0]
        if key in {"target", "background"}:
            return sum(d.get("role") == key for d in documents)
        if key == "available":
            return sum(d.get("rights", {}).get("research_use") == "approved" and d.get("content_status") == "readable" for d in documents)
        return sum(d.get("fetch_status") == "success" for d in documents)
    if names[0] == "dev":
        return len(tables.get("queries_dev", []))
    return 0


def build_manifest(
    tables: dict[str, list[dict]],
    config: Any,
    baseline: str,
    created_at: str,
    holdout_seal: Any = None,
) -> dict[str, Any]:
    """Build a preparing manifest with observed counts and integrity hashes."""
    counts = {
        "merchants": _table_count(tables, "merchants"),
        "products": _table_count(tables, "products"),
        "documents": _table_count(tables, "documents"),
        "target": _table_count(tables, "target"),
        "background": _table_count(tables, "background"),
        "available": _table_count(tables, "available"),
        "observed": _table_count(tables, "observed"),
        "provenance": _table_count(tables, "provenance"),
        "facts": _table_count(tables, "facts"),
        "dev": _table_count(tables, "dev"),
        "holdout": _table_count(tables, "holdout"),
    }
    sealed = holdout_seal is not None
    if sealed:
        counts["holdout"] = holdout_seal["count"]
    result = {
        "created_at": created_at,
        "baseline": baseline,
        "status": "preparing",
        "counts": counts,
        "dataset_hash": dataset_hash(tables),
        "config_hash": config_hash(config),
        "question_bank": holdout_seal if sealed else None,
        "holdout_sealed": sealed,
        "budget": {"passed": False},
        "generation": {"passed": False},
        "actual": 0,
        "bm25": {"A": 1, "B": 1, "D": 1},
        "plan": 90,
    }
    if "dataset_version" in config:
        result.update(preparation_metadata(config))
        # The historical logical hash discards timestamps. Keep a second check for
        # private inputs outside the Git snapshot, including observation metadata.
        result["records_hash"] = canonical_hash(tables)
    return result


def validate_manifest(
    manifest: Mapping[str, Any],
    tables: dict[str, list[dict]] | None = None,
    config: Any = None,
    baseline: str | None = None,
) -> bool:
    """Validate required fields, integrity hashes, baseline, and safe initial flags."""
    try:
        required = {
            "created_at", "baseline", "status", "counts", "dataset_hash", "config_hash",
            "question_bank", "holdout_sealed", "budget", "generation", "actual", "bm25", "plan",
        }
        if not required.issubset(manifest):
            return False
        if not isinstance(manifest["created_at"], str) or not manifest["created_at"]:
            return False
        baseline_value = manifest["baseline"]
        if not isinstance(baseline_value, str) or len(baseline_value) not in (40, 64) or any(c not in "0123456789abcdef" for c in baseline_value.lower()):
            return False
        if baseline is not None and manifest["baseline"] != baseline:
            return False
        for key in ("dataset_hash", "config_hash"):
            value = manifest[key]
            if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                return False
        counts = manifest["counts"]
        expected_counts = {"merchants", "products", "documents", "target", "background", "available", "observed", "provenance", "facts", "dev", "holdout"}
        if not isinstance(counts, Mapping) or not expected_counts.issubset(counts):
            return False
        if any(type(counts[key]) is not int or counts[key] < 0 for key in expected_counts):
            return False
        if manifest["status"] != "preparing" or manifest["budget"] != {"passed": False} or manifest["generation"] != {"passed": False}:
            return False
        if manifest["actual"] != 0 or manifest["bm25"] != {"A": 1, "B": 1, "D": 1} or manifest["plan"] != 90:
            return False
        if not isinstance(manifest["holdout_sealed"], bool):
            return False
        if manifest["holdout_sealed"] != (manifest["question_bank"] is not None):
            return False
        if manifest["holdout_sealed"]:
            bank = manifest["question_bank"]
            digest = bank.get("sha256")
            if (bank.get("status") != "sealed" or bank.get("count") != 30 or counts["holdout"] != 30
                    or not isinstance(bank.get("reviewer_id"), str) or not bank["reviewer_id"].strip()
                    or not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
                return False
        if tables is not None:
            if manifest["dataset_hash"] != dataset_hash(tables):
                return False
            for count_name in expected_counts:
                if count_name == "holdout" and manifest["holdout_sealed"]:
                    if counts[count_name] != manifest["question_bank"]["count"]:
                        return False
                    continue
                if counts[count_name] != _table_count(tables, count_name):
                    return False
        if config is not None:
            if manifest["config_hash"] != config_hash(config):
                return False
            if "dataset_version" in config:
                if tables is not None and canonical_hash(tables) != manifest["records_hash"]:
                    return False
                for key, value in preparation_metadata(config).items():
                    if canonical_hash(manifest[key]) != canonical_hash(value):
                        return False
            if any(config.get(key, False) is not False for key in ("budget_approved", "generation_enabled", "external_monitoring_enabled", "network_allowed")):
                return False
            if config.get("actual_answer_count", 0) != 0:
                return False
        if "worktree" in manifest:
            snapshot = manifest["worktree"]
            if snapshot.get("hash") != canonical_hash({key: value for key, value in snapshot.items() if key != "hash"}):
                return False
        return True
    except (TypeError, ValueError, KeyError, AttributeError):
        return False


def snapshot_worktree(root: str | Path) -> dict[str, Any]:
    """Hash tracked and untracked non-ignored files, recording missing tracked files."""
    root_path = Path(root).resolve()
    result = subprocess.run(
        ["git", "-C", str(root_path), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    paths = sorted({item.decode("utf-8", errors="surrogateescape") for item in result.stdout.split(b"\0") if item})
    entries: list[dict[str, Any]] = []
    for relative in paths:
        normalized = relative.replace("\\", "/")
        if normalized == ".git" or normalized.startswith(".git/"):
            continue
        name = Path(normalized).name
        if normalized in _EXCLUDED_WORKTREE_PATHS or name == "manifest.json" or name == ".env" or name.startswith(".env.") or normalized.startswith("research/reports/"):
            continue
        path = root_path / Path(relative)
        if path.is_symlink() or not path.resolve().is_relative_to(root_path):
            raise ValueError(f"worktree entry resolves outside ordinary repository files: {normalized}")
        if path.is_file():
            entries.append({"path": normalized, "sha256": file_hash(path), "deleted": False})
        else:
            entries.append({"path": normalized, "sha256": None, "deleted": True})
    exclusions = ["**/manifest.json", "research/reports/*", "docs/GEO_RESEARCH_AND_DEVELOPMENT_PLAN.md", "**/.env", "**/.env.*"]
    snapshot = {"files": entries, "excluded": exclusions}
    snapshot["hash"] = canonical_hash(snapshot)
    return snapshot

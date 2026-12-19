"""Synthetic unit tests for the standalone research manifest helpers."""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[2] / "app" / "research" / "manifest.py"
SPEC = importlib.util.spec_from_file_location("research_manifest", MODULE_PATH)
manifest = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(manifest)


class ManifestTests(unittest.TestCase):
    def test_canonical_hash_is_stable_and_rejects_nan(self):
        self.assertEqual(manifest.canonical_hash({"b": 2, "a": "中文"}), manifest.canonical_hash({"a": "中文", "b": 2}))
        with self.assertRaises(ValueError):
            manifest.canonical_hash(float("nan"))

    def test_dataset_hash_is_stable_ignoring_volatile_fields(self):
        left = {"facts": [{"id": "2", "value": 2, "created_at": "one"}, {"id": "1", "value": 1}]}
        right = {"facts": [{"id": "1", "value": 1}, {"id": "2", "value": 2, "created_at": "two"}]}
        self.assertEqual(manifest.dataset_hash(left), manifest.dataset_hash(right))

    def test_fact_changes_affect_dataset_hash_including_valid_from(self):
        left = {"facts": [{"id": "f1", "value": "x", "valid_from": "2024-01-01"}]}
        right = {"facts": [{"id": "f1", "value": "x", "valid_from": "2024-02-01"}]}
        self.assertNotEqual(manifest.dataset_hash(left), manifest.dataset_hash(right))

    def test_config_hash_ignores_creation_host_and_own_hashes(self):
        left = {"limit": 8, "created_at": "a", "absolute_path": "/one", "machine": "x", "config_hash": "old"}
        right = {"limit": 8, "created_at": "b", "absolute_path": "/two", "machine": "y", "config_hash": "new"}
        self.assertEqual(manifest.config_hash(left), manifest.config_hash(right))
        self.assertNotEqual(manifest.config_hash(left), manifest.config_hash({**right, "limit": 9}))

    def test_manifest_counts_hash_and_initial_safety_state(self):
        tables = {"merchants": [{"id": 1}], "facts": [{"id": 2, "valid_from": "2020"}], "holdout": [{"id": 3}]}
        config = {"limit": 4}
        first = manifest.build_manifest(tables, config, "a" * 40, "2025-01-01T00:00:00Z")
        second = manifest.build_manifest(tables, config, "a" * 40, "2025-02-01T00:00:00Z")
        self.assertEqual(first["dataset_hash"], second["dataset_hash"])
        self.assertEqual(first["config_hash"], second["config_hash"])
        self.assertEqual(first["counts"]["facts"], 1)
        self.assertIsNone(first["question_bank"])
        self.assertFalse(first["holdout_sealed"])
        self.assertTrue(manifest.validate_manifest(first, tables, config, "a" * 40))
        changed = {**tables, "facts": [{"id": 2, "valid_from": "2021"}]}
        self.assertFalse(manifest.validate_manifest(first, changed, config, "baseline-abc"))
        self.assertFalse(manifest.validate_manifest(first, tables, config, "b" * 40))

    def test_holdout_question_bank_only_when_sealed(self):
        seal = {"sha256": "a" * 64, "reviewer_id": "SYNTHETIC_ONLY", "count": 30, "status": "sealed"}
        sealed = manifest.build_manifest({}, {}, "c" * 40, "now", holdout_seal=seal)
        self.assertTrue(sealed["holdout_sealed"])
        self.assertEqual(sealed["question_bank"], seal)
        self.assertEqual(sealed["counts"]["holdout"], 30)
        self.assertTrue(manifest.validate_manifest(sealed, {}, {}))
        for field, bad in (("status", "draft"), ("count", 29), ("reviewer_id", " "), ("sha256", "x" * 64)):
            self.assertFalse(manifest.validate_manifest({**sealed, "question_bank": {**seal, field: bad}}))

    def test_candidate_counts_and_zero_formal_corpus(self):
        tables = {"documents": [{"role": "candidate", "fetch_status": "success", "content_status": "metadata_only", "rights": {"research_use": "pending"}}], "queries_dev": [{"question_id": "fixture-q"}]}
        saved = manifest.build_manifest(tables, {}, "a" * 40, "2026-12-15")
        self.assertEqual(saved["counts"]["documents"], 1)
        self.assertEqual(saved["counts"]["observed"], 1)
        self.assertEqual(saved["counts"]["dev"], 1)
        self.assertEqual(saved["counts"]["target"], 0)
        self.assertEqual(saved["counts"]["background"], 0)
        self.assertEqual(saved["counts"]["available"], 0)
        self.assertTrue(manifest.validate_manifest(saved, tables, {}))

    def test_unsafe_generation_config_rejected(self):
        config = {"generation_enabled": True}
        saved = manifest.build_manifest({}, config, "a" * 40, "2026-12-15")
        self.assertFalse(manifest.validate_manifest(saved, {}, config))

    def test_preparing_method_and_safety_match_config(self):
        path = MODULE_PATH.parents[4] / "research/configs/wireless_mouse_v1.json"
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        saved = manifest.build_manifest({}, config, "b" * 40, "2026-12-19")
        self.assertTrue(manifest.validate_manifest(saved, {}, config))
        self.assertIs(saved["safety"]["network_allowed"], False)
        self.assertIsNone(saved["safety"]["model"])
        self.assertEqual(saved["method"]["retrieval"]["method"], "BM25")
        for key, value in (("network_allowed", True), ("budget_cny", 1), ("model", "fixture"),
                           ("repeat_count", True), ("planned_answer_count", 91),
                           ("arms", {"A": "original"}), ("retrieval", {"method": "fixture"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                manifest.preparation_metadata({**config, key: value})
        with self.assertRaises(ValueError):
            manifest.preparation_metadata({k: v for k, v in config.items() if k != "network_allowed"})
        for key, value in (("safety", {**saved["safety"], "network_allowed": True}),
                           ("method", {}), ("dataset_version", "tampered"), ("worktree", None)):
            self.assertFalse(manifest.validate_manifest({**saved, key: value}, {}, config))

    def test_secret_env_variants_excluded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".env.local").write_text("SYNTHETIC_ONLY", encoding="utf-8")
            (root / "ordinary.py").write_text("pass", encoding="utf-8")
            saved = manifest.snapshot_worktree(root)
            self.assertEqual([row["path"] for row in saved["files"]], ["ordinary.py"])

    def test_snapshot_worktree_tracks_changes_untracked_and_deletions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "changed.py").write_text("before", encoding="utf-8")
            (root / "deleted.json").write_text("gone", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "changed.py", "deleted.json"], check=True)
            (root / "changed.py").write_text("after", encoding="utf-8")
            (root / "new.toml").write_text("key = 1", encoding="utf-8")
            (root / "deleted.json").unlink()
            first = manifest.snapshot_worktree(root)
            files = {entry["path"]: entry for entry in first["files"]}
            self.assertEqual(set(files), {"changed.py", "deleted.json", "new.toml"})
            self.assertEqual(files["changed.py"]["sha256"], manifest.file_hash(root / "changed.py"))
            self.assertTrue(files["deleted.json"]["deleted"])
            self.assertIsNone(files["deleted.json"]["sha256"])
            self.assertEqual(files["new.toml"]["sha256"], manifest.file_hash(root / "new.toml"))
            self.assertEqual(first["hash"], manifest.snapshot_worktree(root)["hash"])
            self.assertIn("research/reports/*", first["excluded"])


if __name__ == "__main__":
    unittest.main()

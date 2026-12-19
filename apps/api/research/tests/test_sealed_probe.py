"""No real seal, material, reviewer, provider or answer. Exercise T03 in memory."""

from copy import deepcopy
from datetime import datetime, UTC, timedelta
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, bm25, bm25_probe, dataset, intake, manifest, sealed_probe as sp

spec = importlib.util.spec_from_file_location("test_dataset", ROOT / "research/tests/test_dataset.py")
t01 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t01)


def fixture():
    tables, questions = t01.synthetic_release()
    for row in [r for collection in tables.values() for r in collection] + questions:
        row["origin"] = "synthetic"
    for i, q in enumerate(questions):
        q.update(natural_recommendation=i % 3 == 0, split="dev", text=f"battery alternative number {i}")
    questions[0]["text"] = "nomatchxyz"
    for doc in tables["documents"]:
        doc["source_url"] = doc["canonical_url"] = doc["canonical_url"].replace(".example/", ".test/")
    return tables, questions


class Retrieval(unittest.TestCase):
    def setUp(self):
        self.tables, self.qs = fixture()
        docs = self.tables["documents"]
        self.base = bm25_probe._originals(docs, synthetic=True)
        self.owners = {d["document_id"]: d["merchant_id"] for d in docs if d["role"] == "target"}
        self.controls = {d: dict(should_repair=i % 2 == 0, internal_fault=i % 2 != 0)
                         for i, d in enumerate(self.owners)}
        self.rows = []
        for doc in self.owners:
            for arm in ("B", "D"):
                text = self.base[doc].text
                if arm == "B" or self.controls[doc]["should_repair"]:
                    text += " alternative" if arm == "B" else " additional weight detail"
                self.rows.append(dict(document_id=doc, origin="synthetic", arm=arm, text=text,
                                      parent_hash=self.base[doc].version_hash, normalized_text_hash=dataset.text_hash(text)))
        self.edits = bm25_probe._variants(self.rows, self.base, set(self.owners), synthetic=True)
        self.codes = sp._codes(self.qs, None)

    def retrieve(self, codes=None):
        return sp._retrieve(self.base, self.edits, self.qs, bm25.Config(), self.codes if codes is None else codes,
                            synthetic=True)

    def test_same_traces_as_reference_dev_path_and_replay(self):
        probe, bg = self.retrieve()
        self.assertEqual(probe.summary["actual_answer_count"], 0)
        self.assertEqual(probe.summary["aa_matches"], 30)
        self.assertEqual(len(probe.audit), 90)
        reference = bm25_probe.run_probe(self.tables["documents"], self.qs, self.rows, {}, synthetic=True)
        self.assertEqual(len(reference.audit), len(probe.audit))
        expected = [{**r, "probe_id": self.codes[r["question_id"], r["arm"]], "split": "dev"}
                    for r in reference.audit]
        self.assertEqual(probe.audit, expected)
        self.assertEqual(set(self.owners), set(bg))
        for row in probe.audit:
            self.assertTrue(row["synthetic"])
            self.assertEqual(row["background_hash"], bg[row["target_document_id"]])
            if row["question_id"] == self.qs[0]["question_id"]:
                self.assertIsNone(row["target_rank"])
                self.assertEqual(row["pages"], [])
        recovered = {(r["question_id"], r["arm"]): r["probe_id"] for r in probe.audit}
        self.assertEqual(self.retrieve(sp._codes(self.qs, recovered))[0], probe)
        other, _ = self.retrieve(sp._codes(self.qs, None))
        self.assertNotEqual(probe.contexts, other.contexts)
        self.assertEqual(probe.summary["trace_hash"], other.summary["trace_hash"])

    def test_t07_context_projection_has_no_evaluator_metadata(self):
        probe, bg = self.retrieve()
        targets = sp._targets(self.base, self.edits, self.owners, self.controls)
        for target in targets:
            target.update(background_hash=bg[target["target_document_id"]])
        plan = dict(mode="synthetic", experiment_id="fixture", config_hash="1" * 64, targets=targets,
                    questions=sp._questions(self.qs))
        self.assertFalse(any("text" in q or "constraints" in q for q in plan["questions"]))
        self.assertTrue(all(q["fact_ids"] == [q["target_document_id"]] for q in plan["questions"]))
        self.assertEqual(sum(q["natural_recommendation"] for q in plan["questions"]), 10)
        self.assertEqual([c["probe_id"] for c in probe.contexts], sorted(self.codes.values()))
        for ctx in probe.contexts:
            self.assertEqual(set(ctx), {"probe_id", "question", "sources"})
            self.assertTrue(all(set(s) == {"citation_id", "text"} for s in ctx["sources"]))
        cells = [dict(probe_id=c["probe_id"], actual_sources=c["sources"], status="unconfigured",
                      synthetic=True, scope_hash=manifest.canonical_hash(plan), reason="fixture",
                      usage=dict(input_tokens=0, output_tokens=0, latency_ms=None, cost_cny=0))
                 for c in probe.contexts]
        self.assertEqual(attribution.build_review_tasks(plan, probe.audit, probe.contexts, cells), [])
        probe.audit[0]["background_hash"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "probe target mismatch"):
            attribution.build_review_tasks(plan, probe.audit, probe.contexts, cells)

    def test_all_originals_unchanged_except_selected_page(self):
        probe, _ = self.retrieve()
        base_index = bm25.BM25Index(self.base.values())
        for trace in probe.audit:
            doc, arm = trace["target_document_id"], trace["arm"]
            expected = self.base if arm == "A" else {**self.base, doc: self.edits[doc, arm]}
            self.assertEqual(trace["index_hash"], bm25.BM25Index(expected.values()).index_hash)
            self.assertEqual(trace["background_hash"], bm25_probe._background(base_index, doc))
            if arm == "D" and self.controls[doc]["internal_fault"]:
                self.assertEqual(trace["index_hash"], base_index.index_hash)

    def test_aa_and_background_abort(self):
        searches = iter([["corrupt"], []])
        with patch.object(bm25.BM25Index, "search", side_effect=lambda _: next(searches)):
            with self.assertRaisesRegex(sp.SealedError, "aa_mismatch"):
                self.retrieve()
        count = 0

        def changed(index, doc):
            nonlocal count
            count += 1
            return str(count)

        with patch.object(bm25_probe, "_background", changed):
            with self.assertRaisesRegex(sp.SealedError, "background_mismatch"):
                self.retrieve()

    def test_invalid_codes_reject_without_reassignment(self):
        k, k2 = list(self.codes)[:2]
        for v in ("", "abc", "A" * 32, "f" * 31, self.codes[k2], None, True):
            with self.assertRaises(sp.SealedError):
                sp._codes(self.qs, {**self.codes, k: v})
        self.codes.pop(k)
        with self.assertRaises(sp.SealedError):
            sp._codes(self.qs, self.codes)
        with self.assertRaises(sp.SealedError):
            sp._codes(self.qs[:-1], None)

    def test_control_scope_and_boolean_flags(self):
        doc = next(iter(self.controls))
        for flags in ({}, dict(should_repair=1, internal_fault=False), dict(should_repair=True, internal_fault=True),
                      dict(should_repair=False, internal_fault=False, competitor="fixture")):
            with self.assertRaises(sp.SealedError):
                sp._targets(self.base, self.edits, self.owners, {**self.controls, doc: flags})
        with self.assertRaises(sp.SealedError):
            sp._targets(self.base, self.edits, self.owners, {})

    def test_no_public_bypass_for_synthetic_input(self):
        with self.assertRaisesRegex(sp.SealedError, "sealed_snapshot_required"):
            sp.build_probe(self.tables, self.rows, self.controls)
        with self.assertRaisesRegex(ValueError, "variant review required"):
            bm25_probe._variants(self.rows, self.base, set(self.owners), synthetic=False)
        with self.assertRaises(ValueError):
            sp._verify_seal(self.tables, self.qs, "fixture-only", {})
        with self.assertRaisesRegex(ValueError, "development questions only"):
            bm25_probe.run_probe(self.tables["documents"], [dict(self.qs[0], split="holdout")],
                                 self.rows, {}, synthetic=True)


class Custody(unittest.TestCase):
    def test_bad_seal_precedes_reading_snapshots(self):
        with TemporaryDirectory() as temp, patch.object(intake, "stage") as stage:
            folder = Path(temp).resolve()
            path = folder / "private-id.json"
            for raw in (b"{}", b'{"n":0,"n":0}', b'{"name":"SECRET-ID"'):
                path.write_bytes(raw)
                with self.assertRaises(sp.SealedError) as error:
                    sp.load_sealed(folder, folder, intake.CONFIG, path)
                self.assertNotIn("private-id", str(error.exception))
                self.assertNotIn("SECRET-ID", str(error.exception))
                self.assertNotIn(str(folder), str(error.exception))
            with self.assertRaisesRegex(sp.SealedError, "seal_outside_custody"):
                sp.load_sealed(folder, folder / "custody", intake.CONFIG, path)
            stage.assert_not_called()

    def test_public_inputs_rejected(self):
        with self.assertRaisesRegex(sp.SealedError, "private_path_required"):
            sp.load_sealed(intake.DEFAULT, intake.DEFAULT, intake.CONFIG, intake.CONFIG)

    def test_question_kind_must_be_preregistered(self):
        at = dict(reviewed_at="2026-01-01T00:00:00Z")
        for q in ({"intent": "recommend"}, {"natural_recommendation": 0},
                  {"natural_recommendation": "yes"}):
            with self.assertRaisesRegex(sp.SealedError, "preregistration"):
                sp._review_sequence(at, at, [q])

    def test_review_timing_compares_offsets(self):
        before = dict(reviewed_at="2026-12-11T01:00:00+08:00")
        after = dict(reviewed_at="2026-12-10T18:00:00Z")
        q = dict(natural_recommendation=False)
        sp._review_sequence(before, after, [q])
        with self.assertRaisesRegex(sp.SealedError, "review_order"):
            sp._review_sequence(after, before, [q])
        with self.assertRaisesRegex(sp.SealedError, "review_order"):
            sp._review_sequence(before, before, [{**q, **after}])

    def test_export_receipt_previous_day_ok_but_not_drift(self):
        current = dict(as_of="2026-12-19", exported=False, proof_hash="synthetic", stage="synthetic")
        saved = dict(current, as_of="2026-12-17", exported=True)
        sp._receipt_matches(saved, current)
        for tamper in (dict(exported=False), dict(as_of="2026-12-20"), dict(proof_hash="other"),
                       dict(unknown=True)):
            with self.assertRaises(sp.SealedError):
                sp._receipt_matches({**saved, **tamper}, current)

    def test_manifest_requires_same_worktree_and_input_hashes(self):
        # Unsealed, synthetic T01 manifest. No authorization or holdout claimed.
        tables, _ = fixture()
        config = json.loads(intake.CONFIG.read_text(encoding="utf-8"))
        now = datetime.now(UTC)
        baseline = "a" * 40
        tree = dict(files=[], excluded=[])
        tree["hash"] = manifest.canonical_hash(tree)
        saved = manifest.build_manifest(tables, config, baseline, now.isoformat())
        saved.update(approved_counts={}, worktree=tree)
        before = (now - timedelta(hours=1)).isoformat()
        with patch.object(manifest, "current_baseline", return_value=baseline), \
                patch.object(manifest, "snapshot_worktree", return_value=tree):
            sp._verify_manifest(saved, tables, config, None, {}, before)
            for attr in ("baseline", "approved_counts", "counts", "records_hash", "worktree", "question_bank"):
                broken = deepcopy(saved)
                broken[attr] = None
                if attr == "question_bank":
                    broken[attr] = {"origin": "synthetic"}
                with self.assertRaises(sp.SealedError):
                    sp._verify_manifest(broken, tables, config, None, {}, before)
            with self.assertRaisesRegex(sp.SealedError, "manifest_time"):
                sp._verify_manifest(saved, tables, config, None, {}, (now + timedelta(days=1)).isoformat())

    def test_changed_in_memory_or_changed_input_distinct(self):
        from dataclasses import replace

        sample = sp.Sealed({}, [], {}, "", "", "fixture", "", "", "synthetic", ())
        with patch.object(sp, "load_sealed", return_value=sample):
            sample.revalidate()
            for key, val in (("scope_hash", "changed"), ("tables", {"text": "changed"}), ("reviewer_id", "other"),
                             ("questions", [{"text": "changed"}]), ("config", {"network": True})):
                with self.assertRaisesRegex(sp.SealedError, "sealed_input_drift"):
                    replace(sample, **{key: val}).revalidate()


if __name__ == "__main__":
    unittest.main()

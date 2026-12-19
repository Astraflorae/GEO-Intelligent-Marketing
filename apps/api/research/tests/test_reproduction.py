"""Hand-checked synthetic denominators and independent, read-only T10 replay tests."""

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import dataset, evaluation, manifest, reproduction
from app.research.evaluation_io import read_json, read_jsonl
from scripts import probe_geo_patches, reproduce_geo


class ReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name)
        cls.sample = cls.root / "first"
        cls.other = cls.root / "second"
        with patch("socket.socket.connect", side_effect=AssertionError("unexpected network call")):
            cls.spec, cls.first = reproduce_geo.build(cls.sample)
            _, cls.second = reproduce_geo.build(cls.other)
        cls.metrics = read_json(cls.sample / "metrics.json")
        cls.cases = read_jsonl(cls.sample / "cases.jsonl")

    def test_independent_rebuild_and_no_overwrite(self):
        for key in ("reproduction_hash", "run_hash", "scope_hash", "data_hash", "files_sha256"):
            self.assertEqual(self.first[key], self.second[key])
        original = reproduction.verify_packet(self.sample, self.spec, self.other)
        self.assertEqual(original, self.first)
        with self.assertRaises(FileExistsError):
            reproduce_geo.build(self.sample)

    def test_complete_matrix_with_failure_and_refusals(self):
        self.assertEqual((self.first["planned_n"], self.first["valid_n"]), (18, 17))
        self.assertEqual({(row["question_id"], row["arm"]) for row in self.cases},
                         {(f"q{n}", arm) for n in range(1, 7) for arm in "ABD"})
        self.assertEqual(Counter(row["stage"] for row in self.cases),
                         {"failed": 1, "retrieval_miss": 6, "context_miss": 2, "uncited": 7, "supported": 2})
        self.assertEqual(sum(row.get("refusal", 0) for row in self.cases), 2)
        failed = self.cases[1]
        self.assertEqual((failed["question_id"], failed["arm"], failed["reason"]),
                         ("q4", "D", "injected_simulation_failure"))
        for key in ("task_hash", "review_hash", "answer"):
            self.assertIsNone(failed[key])
        self.assertEqual(len(read_jsonl(self.sample / "results.jsonl")), 18)
        self.assertEqual(len(read_jsonl(self.sample / "evidence.jsonl")), 17)
        self.assertEqual(self.first["model_calls"], self.first["actual_answer_count"])
        self.assertEqual(self.first["actual_answer_count"], 0)
        self.assertEqual(self.metrics["resources"]["records"], 24)
        self.assertEqual(self.metrics["resources"]["cost_cny"], 0)
        self.assertIsNone(self.metrics["resources"]["p95_ms"])

    def test_hand_denominators_and_pairs(self):
        groups = {group["target_merchant_id"]: group for group in self.metrics["groups"]}
        total = groups[None]
        for arm, supported, hits, valid in (("A", 1, 4, 6), ("B", 0, 3, 6), ("D", 1, 4, 5)):
            labels = total["arms"][arm]["metrics"]
            for key, n, d in ((evaluation.PRIMARY, supported, valid), ("target_hit_at_5", hits, 6),
                              ("fact_accuracy", 5, 5), ("mention", supported, valid)):
                self.assertEqual((labels[key]["numerator"], labels[key]["denominator"]), (n, d))
            for key in ("recommendation", "fact_adoption"):
                self.assertIsNone(labels[key]["estimate"])
                self.assertEqual(labels[key]["denominator"], 0)
        self.assertEqual(total["arms"]["D"]["failures"], {"injected_simulation_failure": 1})
        for key, delta in (("D-B", 20), ("D-A", 0)):
            pair = total["pairs"][key][evaluation.PRIMARY]
            self.assertEqual((pair["difference_pp"], pair["paired_n"], pair["missing_d_only"]), (delta, 5, 1))
        for merchant, n, delta in (("jia", 2, 0), ("yi", 1, 100), ("bing", 2, 0)):
            pair = groups[merchant]["pairs"]["D-B"][evaluation.PRIMARY]
            self.assertEqual((pair["paired_n"], pair["difference_pp"]), (n, delta))

    def test_citation_spans_resolve_to_their_actual_snapshot(self):
        docs = {row["document_id"]: row["text"] for row in read_jsonl(self.sample / "inputs/documents.jsonl")}
        versions = {(row["document_id"], row["arm"]): row["text"]
                    for row in read_jsonl(self.sample / "variants.jsonl")}
        supported = []
        for row in self.cases:
            if row["stage"] == "supported":
                supported.append((row["question_id"], row["arm"]))
            for claim in row["claims"]:
                self.assertEqual(row["answer"][claim["start"]:claim["end"]], claim["claim_text"])
                for link in claim["links"]:
                    doc = link["document_id"]
                    text = versions[doc, row["arm"]] if doc == row["target_document_id"] and row["arm"] != "A" else docs[doc]
                    self.assertEqual(dataset.text_hash(text), link["version_hash"])
                    for span in link["evidence"]:
                        self.assertEqual(dataset.normalized_text(text)[span["page_start"]:span["page_end"]],
                                         span["quote"])
        self.assertCountEqual(supported, [("q2", "A"), ("q2", "D")])
        self.assertEqual(versions["yi-menu", "D"], docs["yi-menu"])
        self.assertIn("不能归因于 D 组改写", (self.sample / "report.md").read_text(encoding="utf-8"))

    def test_reversible_and_noop_controls(self):
        repairs = {(r["target_document_id"], r["arm"]): r for r in read_jsonl(self.sample / "repairs.jsonl")}
        self.assertEqual(len(repairs), 6)
        jia = repairs["jia-family", "D"]
        self.assertEqual(jia["after"], jia["before"] + "周末儿童餐椅数量为6把。")
        for doc, action in (("yi-menu", "internal_fix"), ("bing-order", "noop")):
            item = repairs[doc, "D"]
            self.assertEqual(item["action"], action)
            self.assertEqual(item["before"], item["after"])
        arms = self.metrics["groups"][0]["arms"]
        for arm, wrong, internal in (("B", 3, 1), ("D", 0, 0)):
            diagnostics = arms[arm]["diagnostics"]["metrics"]
            self.assertEqual(diagnostics["wrong_repair"]["numerator"], wrong)
            self.assertEqual(diagnostics["internal_intervention"]["numerator"], internal)

    def test_edit_review_version_and_proposal_drift(self):
        inputs = self.sample / "inputs"
        docs = read_jsonl(inputs / "documents.jsonl")
        labels = read_jsonl(inputs / "edit_reviews.jsonl")
        _, _, variants, pending = probe_geo_patches.run_demo()
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            reproduction.bind_edits(docs, variants, pending, labels[:-1])
        pending[0]["proposal_id"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "D proposal"):
            reproduction.bind_edits(docs, variants, pending, labels)
        variants[0]["text"] += "漂移"
        with self.assertRaisesRegex(ValueError, "stale synthetic"):
            reproduction.bind_edits(docs, variants, pending, labels)

    def test_edits_to_inputs_reports_or_answer_rows_are_not_replayed_as_new_observations(self):
        folder = self.root / "changed"
        shutil.copytree(self.sample, folder)
        for name in ("report.md", "results.jsonl", "inputs/reviews.jsonl", "inputs/documents.jsonl",
                     "trial/answers.jsonl", "trial/audit.jsonl", "variants.jsonl", "metrics.json"):
            with self.subTest(name=name):
                item = folder / name
                saved = item.read_bytes()
                item.write_bytes(saved[1:])
                with self.assertRaisesRegex(ValueError, "reproduction mismatch"):
                    reproduction.verify_packet(folder, self.spec, self.other)
                self.assertEqual(item.read_bytes(), saved[1:])
                item.write_bytes(saved)

    def test_volatile_files_are_checked_even_if_receipt_was_updated(self):
        for name in ("trial/summary.json", "trial/journal.jsonl"):
            with self.subTest(name=name):
                folder = self.root / Path(name).stem
                shutil.copytree(self.sample, folder)
                path = folder / name
                path.write_text(path.read_text(encoding="utf-8").replace("injected_simulation_failure", "changed"),
                                encoding="utf-8")
                receipt = copy.deepcopy(self.first)
                receipt["volatile_sha256"][name] = manifest.file_hash(path)
                (folder / "manifest.json").write_text(json.dumps(receipt), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "journal"):
                    reproduction.verify_packet(folder, self.spec, self.other)

    def test_drifted_synthetic_answer_cannot_reuse_frozen_labels(self):
        with patch("app.research.trial.simulate", return_value="不同回答"):
            with self.assertRaisesRegex(ValueError, "stale review"):
                reproduce_geo.build(self.root / "stale")
        self.assertFalse((self.root / "stale/manifest.json").exists())

    def test_cli_rejects_non_private_output_and_controlled_execution(self):
        command = [sys.executable, "-I", str(ROOT / "apps/api/scripts/reproduce_geo.py")]
        for args in (["--out-dir", str(self.root / "external")], ["--mode", "controlled"]):
            result = subprocess.run(command + args, cwd=self.root, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "external").exists())


if __name__ == "__main__":
    unittest.main()

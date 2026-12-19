"""Offline candidate packet tests, using only fictional restaurant controls."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import candidates as edits, patches
from app.research.evaluation_io import read_json, read_jsonl
from scripts import prepare_geo_candidates as cli


class CandidateTests(unittest.TestCase):
    def setUp(self):
        base = ROOT / "research/fixtures"
        self.page = read_jsonl(base / "bm25/documents.jsonl")[0]
        self.case = read_json(base / "patches/cases.json")[0]
        self.limit = edits.Budget("offline-synthetic", 1024, 128, 48, 0)

    def prepare(self):
        return edits.prepare([self.page], [self.case], self.limit, synthetic=True)

    def test_pair_identity_no_auto_apply(self):
        before = copy.deepcopy(self.page)
        batch = self.prepare()
        b, d = [batch["requests"][arm][0] for arm in ("B", "D")]
        self.assertEqual(b["limits"], d["limits"])
        self.assertEqual(b["messages"][1], d["messages"][1])
        self.assertNotEqual(b["messages"][0], d["messages"][0])
        self.assertEqual(b["limits"]["max_calls"], 1)
        result = edits.import_responses(batch, cli.demo_responses(batch))
        self.assertTrue(all(not row["applied"] and row["status"] == "pending_review" for row in result))
        self.assertEqual(self.page, before)
        self.assertEqual(batch["originals"][0]["text"], self.page["text"])
        self.assertEqual(result[0]["declared_fact_ids"], [])
        self.assertEqual(result[1]["declared_fact_ids"], ["fixture-fact-1"])

    def test_existing_t06_contract_and_exact_inverse(self):
        batch = self.prepare()
        b, d = edits.import_responses(batch, cli.demo_responses(batch))
        proposal = patches.propose(self.page, self.case, synthetic=True)
        self.assertEqual(d["t06_proposal_id"], proposal["proposal_id"])
        self.assertEqual(d["delta"]["inverse_patch"], proposal["patch"]["inverse_patch"])
        for record in (b, d):
            delta = record["delta"]
            text = self.page["text"].replace(delta["before"], delta["after"])
            self.assertEqual(patches.rollback(text, delta["inverse_patch"]), self.page["text"])

    def test_generic_arm_is_independent_of_diagnosis_and_hidden_labels(self):
        batch = self.prepare()
        self.case["layers"]["retrieval"] = False
        self.case.update(gold_answer="DO NOT SEND", diagnosis="DO NOT SEND")
        second = self.prepare()
        self.assertEqual(batch["requests"]["B"], second["requests"]["B"])
        self.assertEqual(second["requests"]["D"], [])
        self.assertEqual(second["ledger"][1]["action"], "internal_fix")
        self.assertNotIn("DO NOT SEND", json.dumps(second["requests"]["B"]))
        brief = json.loads(second["requests"]["B"][0]["messages"][1]["content"])
        self.assertEqual(set(brief), {"original", "block", "facts", "protected"})
        self.assertEqual(set(brief["facts"][0]), {"fact_id", "quote", "valid_from", "valid_until"})

    def test_unauthorized_or_unverified_source_blocks_both(self):
        for changes in ({"merchant_id": "yi"}, {"relation": "contradicts"},
                        {"party": "competitor"}, {"valid_until": "2025-01-01"}):
            with self.subTest(changes=changes):
                case = copy.deepcopy(self.case)
                case["evidence"].update(changes)
                batch = edits.prepare([self.page], [case], self.limit, synthetic=True)
                self.assertEqual(batch["requests"], {"B": [], "D": []})
                self.assertTrue(all(r["status"] == "skipped" for r in edits.import_responses(batch, [])))

    def test_input_binding_and_edited_block(self):
        del self.case["anchor"]
        with self.assertRaisesRegex(ValueError, "edit block"):
            self.prepare()
        self.case["anchor"] = {"text": "another page", "block_id": "bad"}
        with self.assertRaisesRegex(ValueError, "anchor"):
            self.prepare()
        self.page["text"] += " "
        with self.assertRaisesRegex(ValueError, "hash drift"):
            self.prepare()

    def test_slots_and_controlled_approval_binding(self):
        pages = [{**self.page, "document_id": str(i)} for i in range(11)]
        cases = [{**self.case, "document_id": str(i)} for i in range(11)]
        with self.assertRaisesRegex(ValueError, "20 slots"):
            edits.prepare(pages, cases, self.limit, synthetic=True)
        with self.assertRaisesRegex(ValueError, "12 to 20"):
            edits.prepare(pages[:5], cases[:5], self.limit)
        with self.assertRaisesRegex(ValueError, "approval required"):
            edits.prepare(pages[:6], cases[:6], self.limit)
        for attestation in ({"scope_hash": "different"}, {"origin": "synthetic"}):
            with self.assertRaisesRegex(ValueError, "approval"):
                edits.prepare(pages[:6], cases[:6], self.limit, approval=attestation)
        with self.assertRaisesRegex(ValueError, "cannot approve"):
            edits.prepare([self.page], [self.case], self.limit, synthetic=True, approval={})

    def test_preflight_reserved_cost_and_validity(self):
        # Only the approval predicate is tested, no real request is authorized.
        caps = edits.Budget("fixture", 50, 50, 20, 2500)
        record = dict(scope_hash="example", reviewer_id="unit-test", approval_reference="test",
                      research_rights=True, adaptation_rights=True, offline_model_approved=True, budget_approved=True,
                      valid_from="2000-01-01", valid_until="2099-01-01", total_micros_cny=30000)
        edits._authorize(record, "example", caps, 12)
        for change in ({"total_micros_cny": 29999}, {"valid_until": "2001-01-01"},
                       {"offline_model_approved": False}, {"adaptation_rights": 1}, {"scope_hash": "new"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                edits._authorize({**record, **change}, "example", caps, 12)

    def test_duplicate_missing_or_swapped_model_blocked(self):
        batch = self.prepare()
        rows = cli.demo_responses(batch)
        for changed in (rows[:1], rows + rows[:1], [{**rows[0], "model_id": "other"}, rows[1]],
                        [{**rows[0], "synthetic": False}, rows[1]]):
            with self.assertRaises(ValueError):
                edits.import_responses(batch, changed)
        batch["ledger"][0]["allowance"]["max_changed_chars"] = 99
        with self.assertRaisesRegex(ValueError, "drift"):
            edits.import_responses(batch, rows)

    def test_budget_violation_blocks_review(self):
        batch = self.prepare()
        for usage in ({"cost_cny": 0.01}, {"input_tokens": 1025}, {"output_tokens": 129}, {"cost_cny": None}):
            rows = cli.demo_responses(batch)
            rows[0]["usage"].update(usage)
            result = edits.import_responses(batch, rows)
            self.assertEqual(result[0]["status"], "blocked")
            with self.assertRaisesRegex(ValueError, "budget reconciliation"):
                edits.record_reviews(result, [])
        rows = cli.demo_responses(batch)
        rows[0]["calls"] = 2
        self.assertEqual(edits.import_responses(batch, rows)[0]["reason"], "budget_exceeded")

    def test_unsafe_edits_and_broken_d_boundaries(self):
        batch = self.prepare()
        for change, reason in (({"replacement": "<script>"}, "invalid_plain_text"),
                               ({"replacement": "免费提供99个席位。"}, "unverified_number"),
                               ({"replacement": self.case["protected_claims"][0]}, "protected_fact_changed"),
                               ({"replacement": "特别好" * 30}, "edit_limit_exceeded"),
                               ({"fact_ids": ["foreign"]}, "unknown_claim")):
            rows = cli.demo_responses(batch)
            rows[0].update(change)
            self.assertEqual(edits.import_responses(batch, rows)[0]["reason"], reason)
        rows = cli.demo_responses(batch)
        rows[1]["replacement"] += "特别好。"
        self.assertEqual(edits.import_responses(batch, rows)[1]["reason"], "diagnosed_patch_mismatch")

    def test_reviewer_cannot_promote_fixture_or_tamper_with_delta(self):
        batch = self.prepare()
        pending = edits.import_responses(batch, cli.demo_responses(batch))
        votes = [{"candidate_id": row["candidate_id"], "synthetic": True, "reason": "unit test",
                  "supported": True, "protected_intact": True, "status": "synthetic_accept"} for row in pending]
        self.assertTrue(all(not r["applied"] for r in edits.record_reviews(pending, votes)))
        for change in ({"status": "approved"}, {"candidate_id": "wrong"}, {"supported": False}):
            with self.assertRaises(ValueError):
                edits.record_reviews(pending, [{**votes[0], **change}, votes[1]])
        pending[0]["delta"]["after"] = "changed"
        with self.assertRaisesRegex(ValueError, "candidate drift"):
            edits.record_reviews(pending, votes)

    def test_cli_export_and_import_by_identity(self):
        batch = cli.demo_batch()
        with tempfile.TemporaryDirectory() as name, patch.object(cli, "demo_batch", return_value=batch):
            root = Path(name).resolve()
            base = root / "research/local"
            with patch.object(cli, "ROOT", root), patch("builtins.print"):
                with patch.object(sys, "argv", ["prepare", "--out-dir", str(base / "export")]):
                    cli.main()
                self.assertEqual(len(read_jsonl(base / "export/requests_B.jsonl")), 3)
                self.assertEqual(len(read_jsonl(base / "export/requests_D.jsonl")), 1)
                with patch.object(sys, "argv", ["prepare", "--replay", "--out-dir", str(base / "replay")]):
                    cli.main()
                recorded = base / "replay/responses.jsonl"
                with patch.object(sys, "argv", ["prepare", "--responses", str(recorded),
                                                "--batch-id", batch["batch_id"], "--out-dir", str(base / "import")]):
                    cli.main()
                self.assertEqual(read_jsonl(base / "import/candidates.jsonl"), read_jsonl(base / "replay/candidates.jsonl"))
                self.assertEqual(read_json(base / "import/summary.json")["outcomes"],
                                 {"pending_review": 3, "refused": 1, "skipped": 2})
                with self.assertRaises(FileExistsError):
                    cli._write(base / "import", {}, {})
                with self.assertRaisesRegex(ValueError, "private"):
                    cli._write(root / "public", {}, {})
                with self.assertRaisesRegex(ValueError, "credentials"):
                    cli._write(base / "bad", {"response": [{"headers": "dummy"}]}, {})
                self.assertFalse((base / "bad").exists())


if __name__ == "__main__":
    unittest.main()

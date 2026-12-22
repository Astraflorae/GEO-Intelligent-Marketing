"""Checks for the extra retrieval run, separate from the single-query benchmark."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import planner_transfer as p


class PlannerTransferTests(unittest.TestCase):
    def test_only_confirmed_contact_recovered(self):
        result = p.verify()
        self.assertTrue(result["posthoc"])
        self.assertEqual(len(result["changes"]), 1)
        change = result["changes"][0]
        self.assertEqual((change["case"], change["before"], change["after"]), ("d3", "retrieve_gap", "covered"))
        self.assertEqual(change["attempts"][0]["hits"], ["F02"])
        self.assertIn("F12", change["attempts"][1]["hits"])
        for version in ("before", "after"):
            totals = result["totals"][version].values()
            self.assertEqual(sum(t["retries"] for t in totals), 25)
            self.assertEqual(sum(t["proposals"] for t in totals), 24)
            self.assertEqual(sum(t["wrong_proposals"] for t in totals), 0)
            self.assertEqual(sum(t["strict"] for t in totals), 144 if version == "after" else 143)

    def test_cannot_retrieve_late_knowledge(self):
        data = p.read_json(p.trial.BASE / "planner-after.json")
        rows = deepcopy(data["results"]["a"]["rows"])
        gap = next(r for r in rows if r["expected"] == "retrieve_gap")
        gap["search"][-1]["hits"].append(gap["support"]["kb"])
        with self.assertRaisesRegex(ValueError, "unavailable hit"):
            p.grade("a", rows)

    def test_changed_record_is_not_a_new_result(self):
        data = p.read_json(p.trial.BASE / "planner-before.json")
        data["results"]["seen"]["counts"]["correct"] += 1
        with patch.object(p, "read_json", return_value=data):
            with self.assertRaisesRegex(ValueError, "unsealed"):
                p.verify()

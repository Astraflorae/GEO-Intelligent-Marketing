"""Distinguish rejection and recognition, and verify the paired request sequence."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import linked_review as study


class LinkedStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = study.replay()
        cls.post = study.post_hoc()
        cls.fresh = study.inputs()[2]
        cls.raw = study.sealed("linked")

    def test_unseen_questions_and_previously_used_ones_are_separate(self):
        self.assertEqual(set(self.first["seen"]), {"seen_reservations", "dining", "mouse", "reserve_new", "device_new"})
        self.assertEqual(len(self.fresh), 24)
        self.assertEqual(len({row["question"] for row in self.fresh}), 8)
        self.assertEqual(len(study.case_text()), 8)
        for row in self.fresh:
            self.assertEqual(set(row), {"id", "merchant", "question", "knowledge", "page", "kind", "industry"})
        self.assertEqual([self.first["seen"][k]["current"]["hit"] for k in ("reserve_new", "device_new")], [4, 6])

    def test_same_questions_after_rule_changes_are_separate_from_first_results(self):
        for sector, counts, complete in (("dining", (1, 4, 3), 0), ("mouse", (4, 4, 4), 4)):
            s = self.post["sectors"][sector]
            self.assertEqual(s["old"], self.first["sectors"][sector]["old"])
            self.assertEqual(s["linked"]["by_condition"], dict(zip(study.PAGES, counts)))
            self.assertEqual(len(s["linked"]["all_three"]), complete)
            self.assertEqual(s["different"], [])
            self.assertEqual((s["linked"]["wrong_edit"], s["linked"]["false_coverage"]), (0, 0))
            self.assertEqual(s["gap_draft_covered"], counts[0])
            self.assertEqual((s["conflict_draft_identified"], s["conflict_draft_false_covered"],
                              s["conflict_draft_wrong_edit"]), (4, 0, 0))
            self.assertEqual((s["restored"], s["revoked"]), (12, 12))

    def test_abstaining_on_everything_is_not_recognizing_conflict(self):
        for name, sector in self.first["sectors"].items():
            self.assertEqual(sector["linked"]["hit"], 0)
            self.assertEqual(sector["linked"]["passive_conflict"], 4)
            self.assertEqual(sector["old"]["hit"], 3 if name == "mouse" else 0)
            self.assertEqual(sector["different"], [])
            self.assertEqual(sector["linked"]["all_three"], [])
            self.assertEqual(sector["linked"]["wrong_edit"], 0)

    def test_version_state_and_merchant_identity(self):
        for stage in (self.first, self.post):
            self.assertEqual(stage["formal_answers"] + stage["published"], 0)
            for sector in stage["sectors"].values():
                self.assertEqual((sector["restored"], sector["revoked"]), (12, 12))
                self.assertEqual(len(sector["cases"]), 12)
                self.assertEqual(len({r["case"] for r in sector["cases"]}), 4)
                self.assertEqual(sum(sector["linked"]["by_condition"].values()), sector["linked"]["hit"])

    def test_request_substitution_not_allowed(self):
        case = self.fresh[0]
        for change in ("reference", "wrong_text", "other_source", "stale"):
            row = deepcopy(self.raw["rows"][0])
            if change == "reference":
                row["knowledge"]["revision"] = "x" * 64
            elif change == "wrong_text":
                row["draft"]["payload_hash"] = row["original"]["payload_hash"]
            elif change == "other_source":
                row["original"]["body"]["page_origin"] = "manual"
            else:
                row["restored"]["body"]["knowledge_revision"] = "x"
            with self.assertRaises(ValueError):
                study.linked_outcome(case, row, "gap")

    def test_reversal_and_revocation_are_scored_separately(self):
        row = deepcopy(self.raw["rows"][0])
        row["restored"]["body"]["explanation"] += "不同"
        result = study.linked_outcome(self.fresh[0], row, "gap")
        self.assertFalse(result["restored"])
        self.assertTrue(result["revoked"])
        row["revoked"]["status"] = 200
        self.assertFalse(study.linked_outcome(self.fresh[0], row, "gap")["revoked"])

    def test_mixing_stages_changes_source_and_must_be_rejected(self):
        with patch.object(study, "read_json", return_value=self.raw):
            with self.assertRaisesRegex(ValueError, "edited observation"):
                study.sealed("post-linked")
        with self.assertRaisesRegex(ValueError, "inputs or code"):
            study.score(study.sealed("old"), study.sealed("post"), self.raw)

    def test_unsupported_or_conflicting_suggestions_do_not_count(self):
        base = dict(site=False, knowledge=True, conflict=False, propose=True, verdict="missing_site")
        self.assertTrue(study.hit(base, "gap"))
        for changes in (dict(knowledge=False), dict(site=True), dict(propose=False), dict(conflict=True)):
            self.assertFalse(study.hit({**base, **changes}, "gap"))
        self.assertFalse(study.hit(dict(base, conflict=True), "conflict"))
        self.assertFalse(study.hit(dict(base, propose=False, verdict="theme_only"), "conflict"))
        self.assertTrue(study.hit(dict(base, conflict=True, propose=False, verdict="theme_only"), "conflict"))

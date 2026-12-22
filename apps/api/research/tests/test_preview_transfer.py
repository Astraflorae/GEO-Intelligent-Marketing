"""Recompute both frozen studies and reject mismatched inputs without loading the app."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import preview_transfer as first, preview_followup as second


class PreviewTransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = first.replay()
        cls.follow, cls.records = second.replay()

    def test_first_trial_keeps_all_abstentions_and_a_regression(self):
        r = self.original
        self.assertEqual(r["formal_answers"], 0)
        self.assertEqual(r["provided"]["seen_reservations"]["improved"], ["p06", "p07"])
        for key in ("dining", "mouse"):
            for stage in ("before", "trial"):
                counts = r["provided"][key][stage]
                self.assertEqual([counts[k] for k in ("n", "hit", "deferred", "abstained", "proposed")],
                                 [12, 4, 4, 12, 0])
        self.assertEqual(len(r["regression"]["ab"]["regressed"]), 5)

    def test_no_fresh_label_on_reused_cases(self):
        self.assertEqual(set(self.follow["new_inputs"]), {"reserve_new", "device_new"})
        self.assertEqual(len(self.records), 36)
        for record in self.records:
            fresh = record["case"]["id"][0] in "ef"
            self.assertEqual(record["trial"] is None, fresh)
            self.assertEqual(record["local"] is None, fresh)
        for name, hits in (("dining", 11), ("mouse", 12), ("seen_reservations", 8)):
            self.assertEqual(self.follow["same_inputs"][name]["latest"]["hit"], hits)

    def test_count_both_false_coverage_and_false_edits(self):
        e = self.follow["new_inputs"]["reserve_new"]
        f = self.follow["new_inputs"]["device_new"]
        self.assertEqual([e[k] for k in ("hit", "wrong_edit", "false_covered", "ungrounded")], [2, 1, 1, 0])
        self.assertTrue(e["cases"][4]["false_covered"])
        self.assertTrue(e["cases"][5]["wrong_edit"])
        self.assertEqual((f["n"], f["abstained"], f["hit"]), (6, 6, 2))
        fix = self.follow["post_hoc"]["reserve_new"]
        self.assertEqual(self.follow["changed"], ["e04", "e05", "e06"])
        self.assertEqual((fix["improved"], fix["regressed"]), (["e06"], ["e04"]))
        self.assertEqual((fix["guard"]["wrong_edit"], fix["guard"]["false_covered"]), (0, 0))

    def test_guard_rechecks_all_regression_scenes(self):
        for part, strict in (("ab", 96), ("cd", 81)):
            old = self.follow["regression"][part]
            latest = self.follow["guard_regression"][part]
            self.assertEqual(latest["n"], 96)
            self.assertEqual(latest["diagnosis"]["guard"], old["diagnosis"]["latest"])
            self.assertEqual(latest["diagnosis"]["guard"]["full"]["strict"], strict)
            self.assertEqual(latest["improved"] + latest["regressed"], [])

    def test_review_flags_must_match_raw_decisions(self):
        obs = second.sealed("final")
        views = second.sealed("final_display")
        for key in ("conflict", "proposes_change", "site", "knowledge"):
            invalid = deepcopy(views)
            if key in ("site", "knowledge"):
                invalid[0][key]["sufficient"] = not invalid[0][key]["sufficient"]
            else:
                invalid[0][key] = not invalid[0][key]
            with self.assertRaisesRegex(ValueError, "disagrees"):
                first.verify_display(obs, invalid)

    def test_dropping_the_knowledge_reference_invalidates_a_proposal(self):
        items = second.cases()[-1]
        obs = second.sealed("final")
        proposal = next(r for r in obs["rows"] if r["id"] == "t02")
        action = next(a for a in proposal["actions"] if a["type"] == "publish_on_site")
        action["evidence"] = ["s"]
        row = first.judge(items, obs)["t02"]
        self.assertFalse(row["correct"])
        self.assertEqual(row["ungrounded"], 1)
        action["evidence"] = ["unknown"]
        with self.assertRaisesRegex(ValueError, "unknown source"):
            first.judge(items, obs)

    def test_changed_question_or_stage_fails_closed(self):
        items = second.cases()[-1]
        self.assertEqual(set(first.bookings.inputs(items)[0]), {"id", "merchant", "page", "question", "knowledge"})
        obs = second.sealed("final")
        items[-1]["page"] += "。"
        with self.assertRaisesRegex(ValueError, "different questions"):
            first.judge(items, obs)
        with patch.object(second, "read_json", return_value=obs):
            with self.assertRaisesRegex(ValueError, "changed observation"):
                second.sealed("guard")

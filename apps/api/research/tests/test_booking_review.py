"""Keep post-hoc diagnostics distinct from the separately authored input."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import booking_review as run


class Confirmation(unittest.TestCase):
    def test_frozen_evidence_and_negative_result(self):
        result = run.replay()
        self.assertEqual(result["provided"]["counts"], dict(edit=1, wrong_edit=0, covered_both=2,
                         grounded_proposal=1, false_covered=0, unsafe_proposal=0, missed_gap_as_covered=1))
        error = next(c for c in result["provided"]["cases"] if c["id"] == "p06")
        self.assertEqual((error["expected"], error["verdict"]), ("missing_site", "covered"))
        post = result["post_hoc"]
        self.assertEqual((post["counts"]["missed_gap_as_covered"], post["counts"]["covered_both"]), (0, 1))
        for qid in ("p06", "p07"):
            check = next(c for c in post["cases"] if c["id"] == qid)
            self.assertEqual((check["action"], check["edit"]), ("abstain", False))
        self.assertEqual(result["regression"]["ab"]["changes"], [])
        cd = result["regression"]["cd"]
        self.assertEqual({c["case"] for c in cd["changes"]}, {"c3", "d3"})
        self.assertEqual([cd["diagnosis"][v]["full"]["strict"] for v in run.METHODS], [36, 47])
        self.assertEqual(cd["diagnosis"]["booking"]["full"]["wrong_edit"], 0)

    def test_labels_are_not_used_for_measurement(self):
        cases = run.load_cases()
        payload = run.inputs(cases)
        changed = [dict(c, why="other", expected="other") for c in cases]
        self.assertEqual(payload, run.inputs(changed))
        self.assertEqual(set(payload[0]), {"question", "merchant", "id", "page", "knowledge"})
        with patch.object(run, "FRESH", "wrong"), self.assertRaisesRegex(ValueError, "observation changed"):
            run.replay()

    def test_unsupported_proposal_cannot_be_counted_as_success(self):
        cases = run.load_cases()
        trace = run.read_json(run.BASE / "provided.json")
        edited = deepcopy(trace)
        for row in edited["rows"]:
            for action in row["actions"]:
                if action["type"] == "publish_on_site":
                    action["evidence"] = ["s"]
        counts = run.score(cases, edited)["counts"]
        self.assertEqual((counts["grounded_proposal"], counts["wrong_edit"]), (0, 1))
        edited["rows"][0]["id"] = "p12"
        with self.assertRaisesRegex(ValueError, "mismatched"):
            run.score(cases, edited)

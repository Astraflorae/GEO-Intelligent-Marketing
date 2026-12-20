"""Check descriptive bounds against exhaustive completions, including missing pairs."""
from itertools import product
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import evaluation as ev, sensitivity as s


def cell(state):
    return dict(status="failed" if state == "M" else "succeeded",
                supported_target_citation=int(state == "1"), support_unknown=int(state == "U"))


class Sensitivity(unittest.TestCase):
    def setUp(self):
        data = ROOT / "research/fixtures/evaluation"
        plan = json.loads((data / "plan.json").read_text("utf8"))
        tables = [[json.loads(line) for line in (data / name).read_text("utf8").splitlines()]
                  for name in ("results.jsonl", "repairs.jsonl")]
        self.report = ev.evaluate(plan, *tables)
        self.out = s.describe(self.report)

    def test_matched_and_common_denominators(self):
        self.assertFalse(self.out["confidence_intervals"])
        self.assertEqual(self.out["mode"], "synthetic")
        for actual, group in zip(self.out["groups"], self.report["groups"], strict=True):
            self.assertEqual(actual["target_merchant_id"], group["target_merchant_id"])
            for label, comparison in actual["comparisons"].items():
                for metric in s.BINARY:
                    row = comparison[metric]
                    ref = group["pairs"][label][metric]
                    self.assertEqual(row["paired_n"], ref["paired_n"])
                    self.assertEqual(row["paired_n"], row["gains"] + row["losses"] + row["ties"])
                    if row["paired_n"]:
                        self.assertAlmostEqual(row["paired_pp"], ref["difference_pp"])
                    else:
                        self.assertIsNone(row["paired_pp"])
                    for arm in ev.ARMS:
                        self.assertEqual(row["planned_n"], group["arms"][arm]["metrics"][metric]["planned_n"])
        both = self.out["groups"][0]["comparisons"]
        db = both["D-B"][ev.PRIMARY]
        self.assertEqual((db["paired_n"], db["paired_pp"]), (2, 50))
        self.assertEqual((db["complete_abd_n"], db["complete_abd_pp"]), (1, 100))
        self.assertEqual(db["planned_missing_bounds_pp"], [0, 100/3])
        self.assertEqual(db["planned_joint_bounds_pp"], [0, 200/3])
        self.assertEqual(both["D-A"][ev.PRIMARY]["paired_label_bounds_pp"], [0, 100])
        self.assertEqual(both["D-B"]["recommendation"]["planned_n"], 2)
        self.assertEqual(self.out["groups"][2]["comparisons"]["D-B"][ev.PRIMARY]
                         ["planned_joint_bounds_pp"], [-100, 0])

    def test_all_two_question_outcomes(self):
        # Enumerate every possible binary assignment directly, independent of the formulas.
        for states in product("01UM", repeat=4):
            rows = [dict(D=cell(d), B=cell(b), A=cell("0")) for d, b in zip(states[::2], states[1::2])]
            result = s._binary(rows, "B", ev.PRIMARY)
            for kind, free in (("missing", "M"), ("joint", "MU")):
                values = [(a - b + c - d) * 50 for a, b, c, d in product(*[
                    (0, 1) if k in free else (int(k == "1"),) for k in states])]
                self.assertEqual(result[f"planned_{kind}_bounds_pp"], [min(values), max(values)], states)

    def test_claim_totals_not_answer_totals(self):
        db = self.out["groups"][0]["comparisons"]["D-B"]["fact_accuracy"]
        self.assertEqual(db["successful_pairs"], 2)
        self.assertEqual(db["arms"]["D"]["unjudged"], 1)
        self.assertEqual(db["arms"]["B"]["total"], 1)
        self.assertEqual(db["observed_claim_bounds_pp"], [50, 100])
        self.assertEqual(s._accuracy([], "A")["observed_claim_bounds_pp"], [None, None])
        no_claim = dict(status="succeeded", correct=0, judged=0, unjudged=0)
        self.assertEqual(s._accuracy([dict(A=no_claim, D=dict(no_claim, unjudged=3))], "A")
                         ["observed_claim_bounds_pp"], [None, None])

    def test_unobserved_and_not_applicable_are_distinct(self):
        row = {a: dict(cell("M"), eligible=False) for a in ev.ARMS}
        primary = s._binary([row], "B", ev.PRIMARY)
        self.assertEqual(primary["planned_joint_bounds_pp"], [-100, 100])
        self.assertIsNone(primary["paired_pp"])
        self.assertIsNone(primary["complete_abd_pp"])
        rec = s._binary([row], "B", "recommendation")
        self.assertEqual(rec["planned_joint_bounds_pp"], [None, None])
        self.assertEqual(rec["planned_n"], 0)

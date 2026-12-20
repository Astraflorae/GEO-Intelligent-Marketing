"""Tamper, boundary and denominator checks for the frozen application follow-up."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_policy as check


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.rows = check.read_rows(check.OBS, "policy")
        self.old = check.read_rows(check.prior.OBS, "recheck")
        _, self.items, self.questions = check.trial.run.replay.documents()

    def validate(self, start):
        for i in range(start, len(self.rows)):
            row = self.rows[i]
            row["previous"] = self.rows[i-1]["sha256"] if i else check.digest(check.trial.plan()["header"])
            row["sha256"] = check.digest({k: v for k, v in row.items() if k != "sha256"})
        check.validate(check.trial.plan(), self.rows, self.old, self.questions, self.items)

    def test_scope_and_denominators(self):
        result = check.compare()
        self.assertEqual(result, check.score.read(check.SUMMARY))
        self.assertEqual([r["id"] for r in result["rows"] if r["body_changed"]],
                         ["d06", "d07", "d11", "d12", "m08", "m11"])
        self.assertTrue(all(not (r["added"] or r["removed"]) for r in result["rows"]))
        self.assertEqual([r["id"] for r in result["rows"] if r["same_model_io"]], ["d04", "d08"])
        stats = result["groups"]["policy"]["all"]
        self.assertEqual((stats["complete_refs"], stats["reference_questions"], stats["required_refs"]), (18, 18, 22))
        self.assertEqual((stats["calls"], stats["trust"]["grounded"]), (2, 16))
        self.assertEqual(len([r for r in self.rows if r["refuse_reason"] == "conflicting_evidence"]), 2)

    def test_policy_answers(self):
        answers = {r["question_id"]: r["content"].splitlines()[-1] for r in self.rows}
        for key, phrase in {"d06": "40 元时免收配送费", "d07": "40 元时免收配送费", "d11": "不含饮料",
                            "d12": "仅接受电话预订", "m08": "3 台超过上限", "m11": "不能仅靠这根线"}.items():
            self.assertIn(phrase, answers[key])

    def test_quote_removed(self):
        self.rows[5]["content"] = "本单免运费"
        with self.assertRaisesRegex(ValueError, "missing quotation"):
            self.validate(5)

    def test_outside_reference(self):
        self.rows[10]["cited"] = ["x01"]
        with self.assertRaisesRegex(ValueError, "invalid reference"):
            self.validate(10)

    def test_wrong_merchant(self):
        self.rows[10]["sources"].append("x01")
        with self.assertRaisesRegex(ValueError, "invalid sources"):
            self.validate(10)

    def test_modified_unknown(self):
        self.rows[-1]["content"] = "无需核对"
        with self.assertRaisesRegex(ValueError, "terminal"):
            self.validate(23)

    def test_invalid_token_usage(self):
        self.rows[3]["requests"][0]["usage"]["total_tokens"] = 0
        with self.assertRaisesRegex(ValueError, "invalid usage"):
            self.validate(3)


if __name__ == "__main__":
    unittest.main()

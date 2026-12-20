"""Protect the first-call comparison from contamination and false citation credit."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_prompt as score, review_qa_prompt as review


class PromptFactors(unittest.TestCase):
    def test_balanced_inputs(self):
        rows = score.verify()
        self.assertEqual(len(rows), 112)
        for i in range(0, len(rows), 4):
            block = {r["arm"]: r for r in rows[i:i+4]}
            self.assertEqual(set(block), set(score.run.ARMS))
            self.assertEqual(len({r["question"] for r in block.values()}), 1)
            self.assertEqual(len({tuple(r["refs"].values()) for r in block.values()}), 1)
            for left, right, idx in (("original", "short", 1), ("numbers", "both", 1),
                                     ("original", "numbers", 0), ("short", "both", 0)):
                self.assertEqual(block[left]["messages"][idx], block[right]["messages"][idx])
        for pos in range(4):
            for arm in score.run.ARMS:
                self.assertEqual(sum(r["arm"] == arm for r in rows[pos::4]), 7)

    def test_summary_and_assessments(self):
        data = score.summarize()
        self.assertEqual(data, score.base.read(score.run.HERE / "summary.json"))
        self.assertEqual(score.base.digest(data), review.PIN)
        self.assertEqual(data["groups"]["complete"]["both"]["covered_echo"], 4)
        report = review.summarize()
        self.assertEqual(report, score.base.read(review.HERE / "judgments.json"))
        self.assertEqual(score.base.digest(report), "e0e45d840e8dcc1203bdba5a13188611c16e044ab2db060abb40d43fa6a04e77")
        self.assertEqual(report["cards"], 64)
        self.assertEqual(len(report["disagreements"]), 3)

    def test_invalid_footers(self):
        def evaluate(text, finish="stop"):
            return score.classify(dict(question="a3-short", refs={"1": "a04"},
                                       result=dict(raw=text, finish=finish)))
        self.assertTrue(evaluate("正文\nCITED: 1")["covered"])
        inline = evaluate("正文CITED: 1")
        self.assertTrue(inline["relaxed"])
        self.assertFalse(inline["valid"])
        for raw in ("正文\nCITED: 2", "正文\nCITED: 1,1", "正文\nCITED: 1\nCITED: 1",
                    "正文\nCITED: 1\n更多内容", "当前知识库没有找到可靠资料。\nCITED: 1", "CITED: 1"):
            self.assertFalse(evaluate(raw)["relaxed"])
        self.assertFalse(evaluate("正文\nCITED: 1", "length")["valid"])

    def test_tampered_log(self):
        calls = (score.OBS / "calls.jsonl").read_bytes().splitlines(keepends=True)
        plan = (score.OBS / "plan.json").read_bytes()
        with TemporaryDirectory() as folder, patch.object(score, "OBS", Path(folder)):
            (score.OBS / "plan.json").write_bytes(plan)
            for log, error in [(calls[1:], "incomplete run"), (calls[::-1], "broken ledger")]:
                (score.OBS / "calls.jsonl").write_bytes(b"".join(log))
                with self.assertRaisesRegex(ValueError, error):
                    score.verify()

"""Offline verification of the original observations and decision-level edge cases."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import constraint_score as s


class ConstraintReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.retrieval, cls.tasks = s.trial.pinned()
        cls.records = s.read_jsonl(s.BASE / "answers.jsonl")

    def test_full_replay(self):
        rows = s.replay()
        score = s.summarize(rows)
        self.assertEqual(score, s.read_json(s.BASE / "summary.json"))
        self.assertEqual(s.digest(score), "09ed0718d45e73a2e89974034be4c31ad5bd08347df7b93086ba6ecb2fdfb378")
        self.assertEqual((score["unique_prompts"], score["repeated_prompts"], score["differing_outputs"]), (52, 43, 0))
        self.assertEqual(sum(r["completion_tokens"] + r["prompt_tokens"] for r in rows), 41367)
        self.assertEqual({r["decision"] for r in rows}, {"支持"})
        delta = score["adaptive_minus"]["hybrid"]
        self.assertEqual(delta["same_prompt"], 23)
        self.assertEqual(delta["strict"]["combinations"], 729)
        self.assertEqual((delta["strict"]["low"], delta["strict"]["high"]), (0, 12.5))

    def test_wrong_semantics_can_pass_a_literal_quote_gate(self):
        row = next(r for r in s.replay() if r["qid"] == "d02" and r["method"] == "adaptive")
        self.assertTrue(row["covers"] and row["gate"] and row["wrong_assertion"])
        self.assertFalse(row["correct"] or row["strict"])

    def test_generation_never_needs_gold(self):
        paths = []
        def public_only(path):
            paths.append(path.name)
            if "_gold" in path.stem:
                self.fail("reference leakage")
            return s.read_json(path)
        with patch.object(s.trial, "read_json", side_effect=public_only):
            _, tasks = s.trial.pinned()
        self.assertEqual(set(paths), {"retrieval.json", "plan.json", "dining.json", "mouse.json"})
        for task in tasks:
            self.assertEqual(s.digest(task["messages"]), task["prompt"])
            if task["method"] == "direct":
                self.assertFalse(task["ids"])

    def test_cross_merchant_or_substituted_retrieval(self):
        for ids in (["x01"], ["a02", "a02"]):
            drift = deepcopy(self.retrieval)
            drift["traces"][0]["ids"] = ids
            with self.assertRaisesRegex(ValueError, "retrieval binding"):
                s.trial.make_plan(drift)
        drift = deepcopy(self.retrieval)
        drift["traces"][0]["ms"] += 0.1
        def modified(path):
            return drift if path.name == "retrieval.json" else s.read_json(path)
        with patch.object(s.trial, "read_json", side_effect=modified), self.assertRaisesRegex(ValueError, "plan"):
            s.trial.pinned()

    def test_incomplete_reordered_substituted_and_rehashed_runs(self):
        for attempts in (self.records[:-1], self.records[::-1], self.records + self.records[:1]):
            with self.assertRaises(ValueError):
                s.verify(attempts, self.tasks)
        altered = deepcopy(self.records)
        altered[-1]["elapsed_ms"] += 5
        with self.assertRaisesRegex(ValueError, "checksum"):
            s.verify(altered, self.tasks)
        del altered[-1]["sha256"]
        altered[-1]["sha256"] = s.digest(altered[-1])
        with self.assertRaisesRegex(ValueError, "frozen"):
            s.verify(altered, self.tasks)

    def test_refuse_to_overwrite(self):
        with patch.object(s.trial.llm, "local_server", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "replace"):
                s.trial.run()

    def test_unavailable_reference_or_drift(self):
        data = s.public_data()
        with patch.object(s, "read_json", return_value={}):
            with self.assertRaisesRegex(ValueError, "reference drift"):
                s.labels(data)


class GateTests(unittest.TestCase):
    docs = {"a": "每周五营业至八点。", "b": "每周五营业至九点。"}
    one = {"source": 1, "quote": " 营业至八点 "}
    two = {"source": 2, "quote": "营业至九点"}

    def assess(self, decision, cites, gold, required):
        obj = dict(decision=decision, citations=cites)
        reply = dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(obj)))
        record = dict(ids=list(self.docs), error=None, response=dict(choices=[reply]))
        return s.assess(record, self.docs, dict(decision=gold, requires=required, reason="测试"))

    def test_unknown_requires_empty_and_failures_are_not_unknown(self):
        self.assertTrue(self.assess("未知", [], "未知", [])["strict"])
        self.assertFalse(self.assess("未知", [self.one], "未知", [])["gate"])
        self.assertFalse(self.assess("失败", [], "未知", [])["correct"])
        self.assertFalse(self.assess("支持", [], "未知", [])["gate"])
        self.assertTrue(self.assess("支持", [], "未知", [])["wrong_assertion"])

    def test_conflict_positions_and_set_equality(self):
        self.assertTrue(self.assess("冲突", [self.two, self.one], "冲突", ["a", "b"])["strict"])
        for cites in ([self.one], [self.one, self.one], [self.one, dict(self.one, source=2)]):
            r = self.assess("冲突", cites, "冲突", ["a", "b"])
            self.assertFalse(r["gate"] or r["strict"])
            self.assertEqual(r["cited"], 1)
        extra = self.assess("支持", [self.one, self.two], "支持", ["a"])
        self.assertTrue(extra["gate"] and not extra["strict"])

    def test_invalid_or_misaligned_citations(self):
        for ref in (dict(self.one, source=0), dict(self.one, source=3), dict(self.one, source=True),
                    dict(self.one, quote="至八点"), dict(self.one, quote="每周五至八点"), dict(self.one, source=2)):
            self.assertFalse(self.assess("支持", [ref], "支持", ["a"])["gate"])
        self.assertIsNone(s.ratio(1, 0))

    def test_duplicate_keys_and_truncated_output(self):
        raw = '{"decision":"支持","decision":"未知","citations":[]}'
        for finish in ("stop", "length"):
            msg = dict(role="assistant", content=raw)
            result, error = s.decode(dict(choices=[dict(message=msg, finish_reason=finish)]))
            self.assertIsNone(result)
            self.assertEqual(error, "解析失败" if finish == "stop" else "截断或异常停止")


if __name__ == "__main__":
    unittest.main()

"""Replay the small-model exploration entirely without weights, network or site packages."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import preview_local as local


class LocalExploration(unittest.TestCase):
    def test_generation_inputs_do_not_carry_the_key_or_id(self):
        header, cases = local.plan()
        self.assertEqual(local.llm.digest(header), "3f940c59c8fe635b939644387c40af5879a81acf38542ec7ad26d59b99dea4e8")
        self.assertEqual(len(cases), 24)
        for sector, case in cases:
            self.assertIn(sector, ("dining", "mouse"))
            prompt, body = local.messages(case)
            self.assertEqual(prompt, {"role": "system", "content": header["prompt"]})
            self.assertEqual(json.loads(body["content"]), {k: case[k] for k in
                                                           ("question", "merchant", "page", "knowledge")})
            changed = dict(case, id="NEW_ID", expected="DIFFERENT", why="different rationale")
            self.assertEqual(local.messages(changed), local.messages(case))

    def test_full_exact_spans_only(self):
        text = "预订请电话联系。周三 15:00 开始接听。晚餐 17:30 开始。"
        for fragment in ("15:00", "周三15:00 开始接听。", "", "周三 15:00 开始接听", "接听。", "。"):
            self.assertIsNone(local.locate(text, fragment))
        self.assertIsNone(local.locate(text + text, text))
        for quote in [text, "周三 15:00 开始接听。", "周三 15:00 开始接听。晚餐 17:30 开始。"]:
            start, end = local.locate(text, quote)
            self.assertEqual(text[start:end], quote)

    def test_quote_ownership_is_checked_independently_of_classification(self):
        case = {"id": "synthetic", "merchant": "示例", "question": "如何联系？", "expected": "covered",
                "page": "请拨打订位专线。", "knowledge": "订位支持电话预约。"}

        def run(decision, page, knowledge, finish="stop"):
            obj = dict(decision=decision, page=page, knowledge=knowledge)
            row = dict(id=case["id"], request_hash=local.llm.digest(local.messages(case)), error=None,
                       elapsed_ms=1, response={"choices": [dict(message=dict(content=json.dumps(obj)),
                                                               finish_reason=finish)]})
            return local.score(case, row)

        valid = run("covered", case["page"], case["knowledge"])
        self.assertTrue(valid["correct"] and valid["located"])
        swapped = run("covered", case["knowledge"], case["page"])
        self.assertTrue(swapped["correct"])
        self.assertFalse(swapped["located"])
        self.assertTrue(run("missing_site", "", case["knowledge"])["wrong_edit"])
        case["expected"] = "missing_site"
        self.assertTrue(run("missing_site", "", case["knowledge"])["located"])
        absent = run("missing_site", "", "")
        self.assertTrue(absent["correct"] and absent["unlocated_edit"])
        self.assertFalse(absent["located"])
        case["expected"] = "defer"
        self.assertTrue(run("defer", "", "")["located"])
        failed = run("defer", "", "", finish="length")
        self.assertFalse(failed["correct"])
        self.assertEqual(local.summarize([valid, failed])["failures"], {"unfinished": 1})

    def test_replay_never_calls_a_model_and_rejects_unpinned_records(self):
        with patch.object(local.llm, "request", side_effect=AssertionError("attempted inference")):
            report = local.replay()
        self.assertEqual(report["formal_answers"], 0)
        self.assertEqual(report["published"], 0)
        for sector, summary in report["summary"].items():
            self.assertEqual(summary["calls"], 12)
            self.assertEqual(sum(n["n"] for n in summary["labels"].values()), len(report["rows"][sector]))
            self.assertGreaterEqual(summary["correct"], summary["located"])
            self.assertEqual(summary["total_tokens"], summary["prompt_tokens"] + summary["completion_tokens"])
        with patch.object(local, "OBSERVED", "other"), self.assertRaisesRegex(ValueError, "record changed"):
            local.replay()
        with patch.dict(local.INPUTS, dining="different"), self.assertRaisesRegex(ValueError, "changed synthetic"):
            local.replay()

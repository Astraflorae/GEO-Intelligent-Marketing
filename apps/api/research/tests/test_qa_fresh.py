"""Check question isolation, paired denominators and blinded label joins."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_fresh as score


class FreshTrial(unittest.TestCase):
    def test_frozen_stats(self):
        data = score.summarize()
        self.assertEqual(data, score.base.read(score.run.HERE / "summary.json"))
        self.assertEqual(score.base.digest(data), "5697fd8fece8c788266d17aeb1db7c2868e004690b51abd4ee04cceb05a09f7d")
        self.assertEqual(data["disagreements"], ["d3-short"])
        self.assertEqual(data["seen"]["all"]["paired_refs"]["both"], 12)
        fresh = data["fresh"]["all"]
        self.assertEqual(fresh["paired_refs"]["both"], 0)
        self.assertEqual(fresh["paired_candidates"]["both"], 7)
        self.assertEqual(fresh["complete_refs"], 3)
        self.assertEqual(len(fresh["missing_candidates"]), 6)
        self.assertEqual(len(fresh["failed_after_retrieval"]), 15)
        self.assertEqual(fresh["unknown_with_citations"], 2)
        self.assertEqual(fresh["complete_but_unverified"], ["d2-casual"])

    def test_blind_review_is_complete_and_per_merchant(self):
        rows = score.verify()
        order = score.base.read(score.run.HERE / "order.json")
        self.assertNotEqual(order["A"], order["B"])
        self.assertEqual(len(rows), 64)
        for keys in order.values():
            cards = score.cards(rows, keys)
            for q, card in zip(keys, cards, strict=True):
                self.assertEqual(set(card), {"card", "merchant", "question", "facts", "response"})
                self.assertEqual(len(card["facts"]), 6)
                self.assertEqual(card["response"], rows[q]["content"])
            with self.assertRaisesRegex(ValueError, "bad order"):
                score.cards(rows, keys[:-1] + [keys[0]])

    def test_reject_incomplete_or_rearranged_data(self):
        lines = (score.OBS / "fresh.jsonl").read_bytes().splitlines(keepends=True)
        plan = (score.OBS / "plan.json").read_bytes()
        with TemporaryDirectory() as tmp, patch.object(score, "OBS", Path(tmp)):
            (score.OBS / "plan.json").write_bytes(plan)
            for error, content in [("incomplete run", lines[:-1]), ("broken ledger", lines[::-1])]:
                (score.OBS / "fresh.jsonl").write_bytes(b"".join(content))
                with self.assertRaisesRegex(ValueError, error):
                    score.verify()

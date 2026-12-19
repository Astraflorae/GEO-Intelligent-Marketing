"""Small offline integrity checks. Does not invoke PostgreSQL or a language model."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_generation as score


class SupplementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = score.verify()
        cls.reference = score.read(score.GOLD.parent / "scoped_qa" / "before.json")["rows"][0]
        _, cls.items, cls.questions = score.run.replay.documents()

    def check_first(self, row, rebuild=True):
        stage = "before"
        if rebuild:
            row["sha256"] = score.digest({k: v for k, v in row.items() if k != "sha256"})
        return score.verify_line(row, stage, score.digest(score.run.header(stage)), "d01",
                                 self.reference, self.questions, self.items)

    def test_no_altered_answers_or_prompts(self):
        record = deepcopy(self.rows["before/d01"])
        record["content"] += "新增"
        with self.assertRaisesRegex(ValueError, "ledger"):
            self.check_first(record, False)
        record["requests"][0]["messages"][1]["content"] = "没有题面"
        with self.assertRaisesRegex(ValueError, "question"):
            self.check_first(record)

    def test_no_rewritten_route_or_extra_citations(self):
        record = deepcopy(self.rows["before/d01"])
        record["cited"].append("x03")
        with self.assertRaisesRegex(ValueError, "references"):
            self.check_first(record)
        record["cited"] = []
        record["requests"] = []
        with self.assertRaisesRegex(ValueError, "path"):
            self.check_first(record)

    def test_bad_accounting_or_extra_retry(self):
        record = deepcopy(self.rows["before/d01"])
        record["requests"][0]["usage"]["total_tokens"] += 5
        with self.assertRaisesRegex(ValueError, "usage"):
            self.check_first(record)
        record = deepcopy(self.rows["before/d01"])
        record["requests"].append(record["requests"][0])
        with self.assertRaisesRegex(ValueError, "retry"):
            self.check_first(record)

    def test_unknown_cost_does_not_imply_zero(self):
        item = deepcopy(self.rows["before/d01"])
        del item["requests"][0]["usage"]
        stats = score.stats([item], {"d01": {"requires": ["a02"]}})
        self.assertEqual(stats["unknown_usage"], 1)
        self.assertIsNone(stats["tokens"])
        item["requests"] = []
        self.assertEqual(score.stats([item], {"d01": {"requires": []}})["tokens"]["total_tokens"], 0)

    def test_review_assignment_is_a_permutation(self):
        mapping = score.read(score.HERE / "mapping.json")
        cards = score.cards(self.rows, mapping)
        for batch in cards.values():
            self.assertEqual(len(batch), 48)
            self.assertTrue(all(set(row) == {"id", "q", "text"} for row in batch))
        mapping["A"][0] = mapping["A"][1]
        with self.assertRaises(ValueError):
            score.cards(self.rows, mapping)

    def test_reproduce_summary(self):
        observed = score.summarize()
        self.assertEqual(observed, score.read(score.HERE / "summary.json"))
        for stage in observed["versions"].values():
            for name in ("all", "dining", "mouse"):
                row = stage[name]
                for counts in row["reviews"].values():
                    self.assertEqual(sum(counts.values()), row["answers"])
        self.assertEqual(observed["agreements"] + len(observed["disagreements"]), 48)


if __name__ == "__main__":
    unittest.main()

"""Ledger, masking and within-intent denominators for the transfer study."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_transfer as score


class TransferStudy(unittest.TestCase):
    def setUp(self):
        self.rows = score.verify()
        _, self.items, self.questions, self.pairs = score.run.documents()

    def test_unchanged_ledger_and_review(self):
        result = score.summarize()
        self.assertEqual(result, score.read(score.HERE / "summary.json"))
        self.assertEqual(score.digest(result), "3fa4c477480881b12f4ab8b8053bfb6a603150bea0bc11a6ffd9941ffb1bcb73")
        self.assertEqual(len(self.rows), 64)
        self.assertEqual([r["id"] for r in result["comparisons"] if not r["same_content"]], ["b3-short"])
        self.assertTrue(all(r["same_sources"] for r in result["comparisons"]))
        self.assertEqual(result["versions"]["later"]["all"]["judgments"]["A"]["unknown"]["wrong"], 3)

    def test_masking_is_per_question_not_per_response(self):
        groups = score.distinct(self.rows)
        self.assertEqual(len(groups), 33)
        self.assertEqual(sum(len(keys) == 2 for keys in groups.values()), 31)
        for keys in groups.values():
            self.assertEqual(len({self.rows[k]["question_id"] for k in keys}), 1)
        for c in score.cards(self.rows, list(groups)):
            self.assertEqual(set(c), {"card", "merchant", "question", "facts", "response"})
            self.assertEqual(len(c["facts"]), 6)
            self.assertNotRegex(c["response"], r"[a-f0-9]{8}-[a-f0-9]{4}-")
        with self.assertRaisesRegex(ValueError, "mapping"):
            score.cards(self.rows, list(groups)[:-1])

    def test_each_pair_counts_once_and_unknowns_never_score(self):
        rows = {q: self.rows["later/" + q] for q in self.questions}
        by_pair = score.paired(self.pairs, rows, "cited")
        self.assertEqual(by_pair, {"both": 2, "neither": 5, "short_only": 3, "casual_only": 2})
        self.assertEqual(sum(by_pair.values()), 12)
        self.assertEqual(score.paired(self.pairs, rows, "sources")["both"], 8)

    def change(self, mutation, message):
        key = "a1-short"
        row = deepcopy(self.rows["earlier/" + key])
        prev = row["previous"]
        mutation(row)
        row["sha256"] = score.digest({k: v for k, v in row.items() if k != "sha256"})
        with self.assertRaisesRegex(ValueError, message):
            score.verify_row(row, "earlier", prev, key, self.questions, self.items)

    def test_foreign_source(self):
        self.change(lambda r: r["sources"].append("b01"), "foreign")

    def test_wrong_link(self):
        self.change(lambda r: r.update(cited=["b03"]), "citation")

    def test_overstated_tokens(self):
        self.change(lambda r: r["requests"][0]["usage"].update(total_tokens=0), "usage")

    def test_question_substitution(self):
        self.change(lambda r: r.update(question=self.questions["a1-casual"][1]), "version")

    def test_silent_prompt_changes(self):
        self.change(lambda r: r["requests"][0]["messages"][-1].update(content=""), "missing")

    def test_injected_history(self):
        self.change(lambda r: r["requests"][0]["messages"].append({"role":"assistant","content":"ok"}), "history")


if __name__ == "__main__":
    unittest.main()

"""No app, database, weights or network required."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_recheck as check


class Recheck(unittest.TestCase):
    def setUp(self):
        self.rows = [json.loads(line) for line in (check.OBS / "recheck.jsonl").read_bytes().splitlines()]
        self.old = {r["question_id"]: r for r in check.score.verify().values() if r["stage"] == "after"}
        self.meta = check.score.read(check.OBS / "plan.json")

    def test_coverage_and_model_limit(self):
        report = check.summarize()
        self.assertEqual(check.digest(report), check.SUMMARY)
        self.assertEqual(report, check.score.read(check.HERE / "summary.json"))
        self.assertTrue(all(r["sources_equal"] for r in report["changes"]))
        self.assertEqual([r["id"] for r in report["changes"] if set(r["required"]) - set(r["now"])],
                         ["d06", "d07", "d11", "d12", "m08", "m11"])
        self.assertEqual(sum(r["raw_equal"] is True for r in report["changes"]), 8)
        self.assertEqual(report["groups"]["recheck"]["all"]["tokens"]["total_tokens"], 4702)

    def test_missing_rows_and_protocol_changes(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check.validate(self.rows[:-1], self.old, self.meta)
        self.meta["header"]["settings"]["temperature"] = 1
        with self.assertRaisesRegex(ValueError, "setup"):
            check.validate(self.rows, self.old, self.meta)

    def rewrite(self, idx):
        for i in range(idx, len(self.rows)):
            row = self.rows[i]
            row["previous"] = self.rows[i-1]["sha256"] if i else check.digest(self.meta["header"])
            row["sha256"] = check.digest({k: v for k, v in row.items() if k != "sha256"})
        check.validate(self.rows, self.old, self.meta)

    def test_changed_text_even_with_relinked_records(self):
        self.rows[-1]["content"] += "有货"
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.rewrite(23)

    def test_direct_quote_must_match_original(self):
        self.rows[0]["content"] = "提前打烊"
        with self.assertRaisesRegex(ValueError, "quote"):
            self.rewrite(0)

    def test_unrelated_store(self):
        self.rows[0]["sources"] = ["b02"]
        with self.assertRaisesRegex(ValueError, "merchant"):
            self.rewrite(0)

    def test_changed_model_input(self):
        self.rows[3]["requests"][0]["messages"][0]["content"] += "改动"
        with self.assertRaisesRegex(ValueError, "initial prompt"):
            self.rewrite(3)

    def test_changed_usage(self):
        self.rows[3]["requests"][0]["usage"]["total_tokens"] += 1
        with self.assertRaisesRegex(ValueError, "usage"):
            self.rewrite(3)


if __name__ == "__main__":
    unittest.main()

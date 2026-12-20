"""Reproduce the development comparison without a model, browser or database."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_orders as score


class OrderRegression(unittest.TestCase):
    def test_frozen_results(self):
        data = score.summarize()
        self.assertEqual(data, score.base.read(score.run.HERE / "summary.json"))
        self.assertEqual(score.base.digest(data), "2f47cca18b7c071e17f6bae2b5c7479ee727db69896026f34891fb117daaa51d")
        self.assertEqual(list(score.base.run.REVISIONS), ["earlier", "later"])
        self.assertEqual(sum("content" in v for v in data["changes"].values()), 14)

    def test_separate_units_and_trust(self):
        data = score.summarize()
        self.assertEqual(data["before"]["all"]["paired_refs"]["both"], 2)
        for group, pairs, singles in (("dining", 6, 12), ("mouse", 1, 7), ("all", 7, 19)):
            stats = data["after"][group]
            self.assertEqual(stats["paired_refs"]["both"], pairs)
            self.assertEqual(stats["complete_refs"], singles)
            self.assertEqual(stats["unknown_with_citations"], 0)
        self.assertEqual(data["after"]["all"]["complete_but_unverified"], ["x2-casual", "y3-casual"])

    def test_detect_drift(self):
        lines = (score.OBS / "orders.jsonl").read_bytes().splitlines()
        plan = (score.OBS / "plan.json").read_bytes()
        row = json.loads(lines[0])
        row["cited"] = []
        with TemporaryDirectory() as tmp, patch.object(score, "OBS", Path(tmp)):
            for error, meta, rows in [
                ("plan mismatch", b"{}", lines),
                ("incomplete run", plan, lines[:-1]),
                ("broken ledger", plan, [json.dumps(row).encode(), *lines[1:]]),
                ("broken ledger", plan, lines[::-1]),
            ]:
                (score.OBS / "plan.json").write_bytes(meta)
                (score.OBS / "orders.jsonl").write_bytes(b"\n".join(rows))
                with self.assertRaisesRegex(ValueError, error):
                    score.verify()

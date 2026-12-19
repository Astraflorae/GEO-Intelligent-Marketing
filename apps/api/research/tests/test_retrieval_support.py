"""No PostgreSQL or model calls, replay historical retrieval rankings."""
import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import retrieval_support as rs


class SupportTests(TestCase):
    def setUp(self):
        self.labels = rs.load(rs.bench.DATA / "support_v1.json")
        self.record = rs.load(rs.bench.DATA / "result_v6.json")

    def test_v6_partial_coverage_and_conflicts(self):
        report = rs.report(self.record, self.labels)
        self.assertEqual(report["denominators"], dict(questions=24, supported=41, conflicts=3))
        self.assertEqual(report["unknown_excluded"], 10)
        self.assertEqual(report["answers_scored"], 0)
        rows = report["methods"]["adaptive"]["ranks"]
        self.assertEqual([list(row.values()) for row in rows.values()],
                         [[30, 15, 0], [37, 22, 3], [38, 23, 3]])

    def test_empty_sources_do_not_establish_unknown_or_conflict(self):
        expected = rs.checklist(self.labels)
        rows = [dict(qid=k, evidence=[]) for k in expected]
        self.assertEqual(sum(rs.measure(rows, expected, 3).values()), 0)
        found = rs.measure([dict(qid="q21", evidence=["a04"])], expected, 2)
        self.assertEqual(found, dict(supported_covered=1, all_direct_covered=0, conflict_pairs=0))

    def test_revisions_and_manipulated_traces_rejected(self):
        self.labels["questions"][0]["claims"][0]["text"] = "替换标注"
        with self.assertRaises(ValueError):
            rs.report(self.record, self.labels)
        self.record["traces"]["adaptive"][0]["evidence"] = []
        with self.assertRaisesRegex(ValueError, "trace hash"):
            rs.report(self.record, rs.load(rs.bench.DATA / "support_v1.json"))

    def test_v7_retrieved_source_does_not_count_as_an_answer(self):
        report = rs.report(rs.load(rs.bench.DATA / "result_v7.json"), self.labels)
        rows = report["methods"]["adaptive"]["ranks"]
        self.assertEqual(rows["2"], dict(supported_covered=41, all_direct_covered=24, conflict_pairs=3))
        self.assertEqual(report["unknown_excluded"], 10)
        self.assertEqual(report["answers_scored"], 0)

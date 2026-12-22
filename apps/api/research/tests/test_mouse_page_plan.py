"""Cross-check the dev-only worksheet without editing the source inventory."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import mouse_page_plan as plan


class MousePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = plan.build()
        cls.questions = cls.report["questions"]
        cls.products = cls.report["products"]
        cls.tables = plan.desk.intake._tables(plan.desk.intake.DEFAULT)

    def test_separate_revisions_do_not_replace_original_records(self):
        r = self.report
        self.assertEqual(r["source"], "cc65056465e5ed2190575a659786bb99642af620dd92ca9a083ddcb5e67113b0")
        self.assertEqual(r["source"], plan.desk.build()["digest"])
        self.assertEqual((r["scope"], r["approved"], r["formal"]), ("dev_review_only", 0, 0))
        self.assertFalse(r["generation_allowed"])
        self.assertEqual({q["id"]: q["original_id"] for q in self.questions if q["why"]},
                         {"p01": plan.desk.rules.LINK, "p02": plan.desk.rules.WEIGHT})
        self.assertEqual((len(self.questions), r["initial_pages"], r["examined"]), (18, 11, 55))
        self.assertEqual(r["brand_coverage"], {"1": 13, "2": 5, "3": 0})
        self.assertEqual(r["single_difference_questions"], 3)

    def test_independent_all_assignments_match_dynamic_program(self):
        # Exhaust all 2,160 assignments directly, without first choosing page sets.
        by_set = {}
        for assignment in product(*(q["matches"] for q in self.questions)):
            pages = tuple(sorted(set(assignment)))
            counts = Counter(self.products[p]["brand"] for p in assignment)
            if len(pages) != 9 or len(counts) != 3:
                continue
            changes = sum(p != q["initial"] for q, p in zip(self.questions, assignment, strict=True))
            by_set.setdefault(pages, []).append((changes, assignment, counts))
        self.assertEqual(sorted(map(len, by_set.values())), [54, 128])
        self.assertEqual(sorted(by_set), sorted(tuple(o["pages"]) for o in self.report["options"]))
        for o in self.report["options"]:
            candidates = by_set[tuple(o["pages"])]
            fewest = min(candidates)
            fairest = min(candidates, key=lambda c: (max(c[2].values()) - min(c[2].values()), c[:2]))
            for actual, expected in ((o, fewest), (o["balanced"], fairest)):
                self.assertEqual((actual["moves"], tuple(actual["assignments"][q["id"]] for q in self.questions),
                                  actual["brand_questions"]), expected)
            self.assertEqual((o["moves"], o["balanced"]["moves"]), (3, 6))
            for brand in o["brand_pages"]:
                counts = [c[2][brand] for c in candidates]
                self.assertEqual(o["ranges"][brand], [min(counts), max(counts)])
            self.assertEqual(o["ranges"]["罗技"], [1, 2])

    def test_no_unused_selected_page(self):
        questions = [dict(id="q1", initial="a", matches={"a": 1}), dict(id="q2", initial="a", matches={"a": 1})]
        catalog = {"a": {"brand": "X"}, "b": {"brand": "Y"}}
        self.assertEqual(plan.options(questions, catalog, 2, 2), (1, []))
        questions[1]["matches"]["b"] = 1
        self.assertEqual(plan.options(questions, catalog, 2, 2)[1][0]["moves"], 1)

    def test_every_match_and_near_miss_traceable_to_one_document(self):
        facts = {f["fact_id"]: f for f in self.tables["facts"]}
        for q in self.questions:
            self.assertFalse(q["matches"].keys() & q["counterexamples"].keys())
            for key, different in (("matches", 0), ("counterexamples", 1)):
                for pid, row in q[key].items():
                    self.assertEqual(row["document"], self.products[pid]["document"])
                    source = [facts[i] for i in row["ids"]]
                    self.assertNotIn("fact-ugreen-m520-connected_device_count", row["ids"])
                    self.assertEqual({(f["product_id"], f["document_id"]) for f in source}, {(pid, row["document"])})
                    checks = [plan.semantics.compare(need, next(f for f in source if f["attribute"] == need["attribute"]))
                              for need in q["needs"]]
                    self.assertNotIn(None, checks)
                    self.assertEqual(checks.count(False), different)
                    self.assertEqual(row["counter"], [i for i, value in enumerate(checks) if not value])

    def test_missing_ambiguous_or_conflicting_evidence_is_not_a_negative(self):
        q = next(q for q in self.questions if q["id"] == "p02")
        p = q["initial"]
        doc = self.products[p]["document"]
        rows = [f for f in self.tables["facts"] if f["fact_id"] in q["matches"][p]["ids"]]
        a, b = rows
        with self.assertRaisesRegex(ValueError, "duplicate witness"):
            plan.assess(q["needs"], [a, b, b], p, doc)
        for modified in ([a], [a, b, dict(b, fact_id="duplicate-attr")],
                         [a, dict(b, document_id="other")], [a, dict(b, product_id="other")],
                         [a, dict(b, conflict_status="conflict")], [a, dict(b, raw_value="未知")]):
            self.assertIsNone(plan.assess(q["needs"], modified, p, doc))
        old = next(r for r in self.tables["queries_dev"] if r["question_id"] == q["original_id"])
        self.assertIsNone(plan.assess(old["constraints"], rows, p, doc))

    def test_deterministic_private_export_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "review"
            self.assertEqual(plan.export(dest), self.report)
            self.assertEqual(json.loads((dest/"options.json").read_text(encoding="utf8")), self.report)
            md = (dest/"候选目标页核查.md").read_text(encoding="utf8")
            for phrase in ("罗技 1 至 2 题", "优先缩小题数差距", "不能据此开展正式生成", "不得把这些拟题"):
                self.assertIn(phrase, md)
            with self.assertRaises(FileExistsError):
                plan.export(dest)

"""Hand-calculated, explicitly synthetic data only. No app startup or network."""

import copy
import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "research/fixtures/evaluation"
SCRIPT = ROOT / "apps/api/scripts/evaluate_geo.py"
SPEC = importlib.util.spec_from_file_location("geo_eval", ROOT / "apps/api/app/research/evaluation.py")
ev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ev)


def _read(name):
    return [json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines()]


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((DATA / "plan.json").read_text(encoding="utf-8"))
        self.rows = _read("results.jsonl")
        self.repairs = _read("repairs.jsonl")

    def evaluate(self):
        return ev.evaluate(self.plan, self.rows, self.repairs)

    def test_manual_endpoints_and_denominators(self):
        report = self.evaluate()
        self.assertEqual((report["mode"], report["planned_n"], report["valid_n"]), ("synthetic", 9, 7))
        group = report["groups"][0]
        arms = group["arms"]
        # A q2 had retrieval but no successful answer. D q3 had no retrieval either.
        expected = {
            "target_hit_at_5": [(2, 3), (2, 3), (2, 2)],
            "target_mrr_at_10": [(1.5, 3), (1.5, 3), (1.5, 2)],
            "target_citation": [(1, 2), (2, 3), (2, 2)],
            "supported_target_citation": [(0, 2), (1, 3), (1, 2)],
            "fact_adoption": [(1, 4), (1, 4), (2, 4)],
            "mention": [(1, 2), (2, 3), (2, 2)],
            "recommendation": [(0, 2), (1, 2), (1, 1)],
            "fact_accuracy": [(1, 2), (1, 2), (1, 1)],
            "refusal": [(0, 2), (1, 3), (0, 2)],
        }
        for metric, pairs in expected.items():
            for arm, (n, d) in zip("ABD", pairs):
                with self.subTest(arm=arm, metric=metric):
                    item = arms[arm]["metrics"][metric]
                    self.assertEqual((item["numerator"], item["denominator"]), (n, d))
                    self.assertAlmostEqual(item["estimate"], n / d)
                    for key in ("scope_hash", "data_hash", "scoring_version"):
                        self.assertEqual(item[key], report[key])
        self.assertEqual(arms["A"]["metrics"]["target_citation"]["missing_by_reason"], {"timeout": 1})
        self.assertEqual(arms["A"]["metrics"]["target_hit_at_5"]["missing_by_reason"], {})
        self.assertEqual(arms["D"]["metrics"]["fact_accuracy"]["unjudged_claims"], 1)
        main = arms["D"]["metrics"][ev.PRIMARY]
        self.assertEqual((main["lower"], main["upper"]), (0.5, 1))
        self.assertEqual(arms["A"]["unmapped_citations"], 1)

    def test_intersections_not_marginal_differences(self):
        overall, m1, m2 = self.evaluate()["groups"]
        self.assertEqual((m1["target_merchant_id"], m2["target_merchant_id"]), ("m1", "m2"))
        db = overall["pairs"]["D-B"][ev.PRIMARY]
        self.assertEqual((db["paired_n"], db["difference_pp"], db["missing_d_only"]), (2, 50, 1))
        self.assertIsNone(db["relative_percent"])
        da = overall["pairs"]["D-A"][ev.PRIMARY]
        self.assertEqual((da["paired_n"], da["difference_pp"], da["missing_baseline_only"]), (1, 100, 1))
        self.assertEqual(m1["pairs"]["D-B"]["fact_adoption"]["d_denominator"], 3)
        self.assertEqual(m2["pairs"]["D-B"][ev.PRIMARY]["paired_n"], 0)
        self.assertIsNone(m2["pairs"]["D-B"][ev.PRIMARY]["direction"])
        self.assertIsNone(m2["pairs"]["D-B"][ev.PRIMARY]["difference_pp"])
        self.assertIsNone(m2["arms"]["D"]["metrics"]["fact_adoption"]["estimate"])

    def test_costs_include_failed_answers_and_all_edit_cases(self):
        report = self.evaluate()
        totals = report["resources"]
        self.assertEqual((totals["records"], totals["input_tokens"], totals["output_tokens"]), (13, 120, 24))
        self.assertEqual((totals["cost_cny"], totals["cost_cny_known"], totals["cost_cny_missing"]), (None, 0.13, 1))
        self.assertEqual((totals["p50_ms"], totals["p95_ms"]), (20, 80))
        arms = report["groups"][0]["arms"]
        self.assertEqual(arms["D"]["resources"]["answers"]["cost_cny"], 0.04)
        self.assertEqual(arms["D"]["resources"]["combined"]["cost_cny"], 0.05)
        self.assertEqual(arms["A"]["resources"]["edits"]["records"], 0)

    def test_wrong_union_negative_control_and_page_not_question_weighting(self):
        arms = self.evaluate()["groups"][0]["arms"]
        a, b, d = [arms[k]["diagnostics"]["metrics"] for k in "ABD"]
        self.assertEqual(a["content_modification"]["estimate"], 0)
        self.assertIsNone(a["wrong_repair"]["estimate"])
        self.assertEqual(b["wrong_repair"]["numerator"], 2)  # Four errors across two interventions.
        self.assertEqual(b["wrong_repair"]["denominator"], 2)
        for name in ("unsupported_claim", "missed_repair", "internal_intervention"):
            self.assertEqual(b[name]["estimate"], 1)
            self.assertEqual(d[name]["estimate"], 0)
        self.assertAlmostEqual(b["content_modification"]["estimate"], (1/6 + 1/8) / 2)
        self.assertAlmostEqual(d["content_modification"]["estimate"], 1/14)
        self.assertEqual(arms["D"]["diagnostics"]["effective_n"], 1)

    def test_unverified_patch_is_not_effective(self):
        patch = self.repairs[1]
        patch["claims"][0]["support"] = "unknown"
        with self.assertRaisesRegex(ValueError, "invalid effective"):
            self.evaluate()
        patch["effective"] = False
        d = self.evaluate()["groups"][0]["arms"]["D"]["diagnostics"]["metrics"]
        self.assertEqual(d["wrong_repair"]["numerator"], 1)
        self.assertEqual(d["unsupported_claim"]["estimate"], 1)
        self.assertEqual(d["missed_repair"]["estimate"], 1)

    def test_schema_only_and_empty_visible_content(self):
        self.repairs[-1].update(action="edit", schema_changes=1)
        diag = self.evaluate()["groups"][0]["arms"]["D"]["diagnostics"]
        self.assertEqual(diag["schema_changes"], 1)
        self.assertAlmostEqual(diag["metrics"]["content_modification"]["estimate"], 1/14)
        self.assertIsNone(ev._edit_ratio("", ""))
        self.assertEqual(ev._edit_ratio("", "有"), 1)
        self.assertAlmostEqual(ev._edit_ratio("kitten", "sitting"), 3/7)

    def test_unknown_does_not_override_known_support(self):
        row = self.rows[2]
        row["claims"].append(dict(row["claims"][0], claim_id="c2", citations={"S1": "unknown"}))
        main = self.evaluate()["groups"][0]["arms"]["D"]["metrics"][ev.PRIMARY]
        self.assertEqual((main["lower"], main["upper"]), (0.5, 1))
        row["claims"][0]["relevant"] = False
        main = self.evaluate()["groups"][0]["arms"]["D"]["metrics"][ev.PRIMARY]
        self.assertEqual((main["lower"], main["upper"]), (0, 1))

    def test_cites_require_actual_prompt_not_candidate_sources(self):
        row = self.rows[2]
        row["actual_context_ids"] = []
        row["sources"] = ["https://example.org/target.html"]
        d = self.evaluate()["groups"][0]["arms"]["D"]
        self.assertEqual(d["metrics"][ev.PRIMARY]["estimate"], 0)
        self.assertEqual(d["metrics"]["target_citation"]["numerator"], 1)
        self.assertEqual(d["unmapped_citations"], 1)
        row["actual_context_ids"] = ["S9"]
        with self.assertRaisesRegex(ValueError, "actual prompt"):
            self.evaluate()

    def test_ranking_limits_and_deduplication(self):
        row = self.rows[3]
        target = row["pages"][0]
        row["pages"] = [dict(target, document_id=f"other{i}", rank=i) for i in range(1, 10)]
        row["pages"].append(dict(target, rank=10))
        row["target_rank"] = 10
        a = self.evaluate()["groups"][0]["arms"]["A"]["metrics"]
        self.assertEqual(a["target_hit_at_5"]["numerator"], 1)
        self.assertAlmostEqual(a["target_mrr_at_10"]["numerator"], 0.6)
        row["pages"][1]["document_id"] = row["pages"][0]["document_id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.evaluate()

    def test_zero_run_does_not_report_generated_effect(self):
        for row in self.rows:
            row.update(status="unconfigured", reason="no_key")
        report = self.evaluate()
        self.assertEqual(report["valid_n"], 0)
        overall = report["groups"][0]
        for metric in (ev.PRIMARY, "fact_adoption", "recommendation", "mention", "fact_accuracy"):
            self.assertIsNone(overall["arms"]["A"]["metrics"][metric]["estimate"])
            self.assertIsNone(overall["pairs"]["D-B"][metric]["difference_pp"])
        self.assertEqual(overall["pairs"]["D-A"][ev.PRIMARY]["missing_both"], 3)
        self.assertEqual(overall["arms"]["A"]["metrics"]["target_hit_at_5"]["valid_n"], 3)

    def test_malformed_and_mismatched_inputs_fail_closed(self):
        for change in (
            {"scope_hash": "a" * 64}, {"target_version_hash": "a" * 64}, {"target_document_id": "other"},
            {"background_hash": "x"}, {"target_merchant_id": "other"}, {"status": "fake"},
            {"status": "failed"}, {"target_rank": 2}, {"refused": True}, {"mentioned": False},
            {"adopted_fact_ids": ["unregistered"]}, {"adopted_fact_ids": ["f1", "f1"]},
            {"usage": dict(self.rows[2]["usage"], input_tokens=True)},
            {"usage": dict(self.rows[2]["usage"], latency_ms=-1)},
            {"usage": dict(self.rows[2]["usage"], cost_cny=float("nan"))},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rows = copy.deepcopy(self.rows)
                rows[2].update(change)
                ev.evaluate(self.plan, rows, self.repairs)
        self.rows[0]["pages"][1]["version_hash"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "stale target"):
            self.evaluate()

    def test_tampering_with_labels_or_versions(self):
        for mutate in ({"action": "noop"}, {"changed_blocks": 0}, {"before": "新版"},
                       {"claims": [{"claim_id": "p", "support": "guessed"}]}):
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                proposals = copy.deepcopy(self.repairs)
                proposals[1].update(mutate)
                ev.evaluate(self.plan, self.rows, proposals)

    def test_order_invariance_duplicates_and_incomplete_ledgers(self):
        self.assertEqual(self.evaluate(), ev.evaluate(self.plan, self.rows[::-1], self.repairs[::-1]))
        for records in (self.rows, self.repairs):
            records.append(records[0])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.evaluate()
            records.pop()
            missing = records.pop()
            with self.assertRaisesRegex(ValueError, "missing or unplanned"):
                self.evaluate()
            records.append(missing)

    def test_shape_check_for_90_unconfigured_cells_only(self):
        self.plan.update(mode="controlled", manifest_hash="f"*64, holdout_hash="b"*64)
        with self.assertRaisesRegex(ValueError, "controlled design"):
            self.evaluate()
        targets, questions, repairs, results = [], [], [], []
        for i in range(6):
            doc, merchant = f"doc{i}", f"merchant{i // 2}"
            ids = dict(target_document_id=doc, target_merchant_id=merchant)
            targets.append(dict(self.plan["targets"][0], **ids))
            repairs.extend(dict(p, target_document_id=doc) for p in self.repairs[:2])
            for j in range(5):
                qid = f"q{i}_{j}"
                questions.append(dict(self.plan["questions"][0], question_id=qid, split="holdout", **ids))
                for arm in "ABD":
                    results.append(dict(self.rows[3], question_id=qid, arm=arm, **ids, pages=None, target_rank=None,
                                        target_version_hash=targets[-1]["versions"][arm], status="unconfigured"))
        self.plan.update(targets=targets, questions=questions)
        for row in results:
            row.update(scope_hash=ev.canonical_hash(self.plan), context_map=[], synthetic=False, split="holdout")
        report = ev.evaluate(self.plan, results, repairs)
        self.assertEqual((report["planned_n"], report["valid_n"], len(report["groups"])), (90, 0, 4))
        results[0]["synthetic"] = True
        with self.assertRaisesRegex(ValueError, "only non-synthetic"):
            ev.evaluate(self.plan, results, repairs)

    def test_cli_outputs_and_no_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "private"
            cmd = [sys.executable, "-I", str(SCRIPT), "--plan", str(DATA / "plan.json"),
                   "--results", str(DATA / "results.jsonl"), "--repairs", str(DATA / "repairs.jsonl"),
                   "--out-dir", str(dest)]
            run = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(run.stdout)["mode"], "synthetic")
            self.assertEqual(json.loads((dest / "evaluation.json").read_text(encoding="utf8")), self.evaluate())
            sensitivity = json.loads((dest / "sensitivity.json").read_text(encoding="utf8"))
            self.assertEqual(sensitivity["data_hash"], self.evaluate()["data_hash"])
            self.assertEqual(sensitivity["scope_hash"], self.evaluate()["scope_hash"])
            self.assertEqual(sensitivity["groups"][0]["comparisons"]["D-B"][ev.PRIMARY]["paired_pp"], 50)
            text = (dest / "sensitivity.md").read_text(encoding="utf8")
            self.assertIn("合成练习", text)
            self.assertIn("| 有支持目标页引用 | 3 | 2 | +50.00 | 1 | +100.00 |", text)
            self.assertIn("不是置信区间", text)
            with (dest / "metrics.csv").open(encoding="utf-8-sig", newline="") as stream:
                data = list(csv.DictReader(stream))
            primary = next(row for row in data if row["arm"] == "D-B" and row["metric_id"] == ev.PRIMARY)
            self.assertEqual((primary["paired_n"], primary["difference_pp"]), ("2", "50.0"))
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            bad = Path(tmp) / "bad.jsonl"
            bad.write_text('{"arm":"A","arm":"D"}', encoding="utf-8")
            cmd[cmd.index("--results") + 1] = str(bad)
            self.assertIn(b"duplicate JSON key", subprocess.run(cmd, capture_output=True).stderr)


if __name__ == "__main__":
    unittest.main()

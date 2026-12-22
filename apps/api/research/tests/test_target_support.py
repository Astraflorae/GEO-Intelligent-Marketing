"""Only synthetic fixtures. Compare the registered and supplementary definitions."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, evaluation as ev, target_support as ts
from app.research.evaluation_io import read_json, read_jsonl
from scripts.attribute_geo import demo_probe


class TargetSupportTests(unittest.TestCase):
    def setUp(self):
        source = ROOT / "research/fixtures/evaluation"
        self.plan = read_json(source / "plan.json")
        self.rows = read_jsonl(source / "results.jsonl")
        self.repairs = read_jsonl(source / "repairs.jsonl")
        self.d = next(row for row in self.rows if row["question_id"] == "q1" and row["arm"] == "D")

    def describe(self):
        report = ev.evaluate(self.plan, self.rows, self.repairs)
        return ts.describe(report, self.rows, repairs=self.repairs)

    def test_all_groups_and_denominators_match_registered_primary(self):
        report = ev.evaluate(self.plan, self.rows, self.repairs)
        result = ts.describe(report, list(reversed(self.rows)), repairs=list(reversed(self.repairs)))
        self.assertEqual(result, ts.describe(report, self.rows))
        self.assertEqual([g["merchant_index"] for g in result["groups"]], [0, 1, 2])
        for a, b in zip(result["groups"], report["groups"], strict=True):
            for key, arm in a["arms"].items():
                baseline = b["arms"][key]["metrics"][ev.PRIMARY]
                self.assertEqual(arm["valid_n"], baseline["denominator"])
                self.assertEqual(arm["primary_n"], baseline["numerator"])
                self.assertEqual(arm["primary_only_n"], 0)
                self.assertEqual(arm["failed_n"] + arm["valid_n"], arm["planned_n"])
            for key, comp in a["comparisons"].items():
                pairs = b["pairs"][key][ev.PRIMARY]
                self.assertEqual(comp["paired_n"], pairs["paired_n"])
                self.assertEqual(comp["primary"]["difference_pp"], pairs["difference_pp"])
                self.assertEqual(comp["primary"], comp["all_supported"])
        total, _, second = result["groups"]
        self.assertEqual(total["arms"]["B"]["refusal_n"], 1)
        self.assertEqual(second["arms"]["A"]["target_citation_n"], 0)  # S9 was never sent.
        self.assertEqual(second["comparisons"]["D-B"]["paired_n"], 0)
        self.assertIsNone(second["comparisons"]["D-B"]["change_pp"])

    def test_one_weak_link_can_remove_a_gain_without_changing_the_denominator(self):
        for label in ev.SUPPORT:
            with self.subTest(label=label):
                self.d["claims"][1:] = [dict(claim_id="other", citations={"S1": label},
                                             correct=None, relevant=False)]
                total = self.describe()["groups"][0]
                arm = total["arms"]["D"]
                self.assertEqual(arm["primary_n"], 1)
                self.assertEqual(arm["all_supported_n"], int(label == "supported"))
                self.assertEqual(arm["mixed_n"], int(label != "supported"))
                self.assertEqual(arm["unknown_n"], 1 + int(label == "unknown"))
                self.assertEqual(sum(arm["target_pairs"].values()), 3)
                self.assertEqual(arm["target_pairs"][label], 1 + int(label in ("supported", "unknown")))
                comp = total["comparisons"]["D-B"]
                self.assertEqual((comp["paired_n"], comp["excluded_n"]), (2, 1))
                self.assertEqual(comp["primary"]["difference_pp"], 50)
                self.assertEqual(comp["change_pp"], 0 if label == "supported" else -50)
                self.assertEqual(comp["all_supported"]["ties"], 1 if label == "supported" else 2)
                self.assertEqual(total["comparisons"]["D-A"]["paired_n"], 1)

    def test_primary_is_required_even_when_every_attached_link_is_supported(self):
        self.d["claims"][0]["relevant"] = False
        arm = self.describe()["groups"][0]["arms"]["D"]
        self.assertEqual((arm["target_citation_n"], arm["primary_n"], arm["all_supported_n"]), (2, 0, 0))

    def test_decrease_when_baseline_has_full_support_and_d_has_no_qualifying_pair(self):
        self.d["claims"][0]["citations"] = {}
        base = next(r for r in self.rows if r["arm"] == "B" and r["question_id"] == "q1")
        base["claims"][0]["citations"] = {"S1": "supported"}
        comp = self.describe()["groups"][0]["comparisons"]["D-B"]
        self.assertEqual(comp["primary"], comp["all_supported"])
        self.assertEqual(comp["primary"], dict(d_n=0, baseline_n=1, gains=0, losses=1, ties=1,
                                               difference_pp=-50))

    def test_no_pairs_or_rates_on_a_complete_failure(self):
        for row in self.rows:
            row.update(status="failed", reason="internal_failure_private")
        result = self.describe()
        self.assertEqual(result["valid_n"], 0)
        self.assertNotIn("internal_failure_private", json.dumps(result))
        self.assertNotIn("internal_failure_private", ts.markdown(result))
        for group in result["groups"]:
            for arm in group["arms"].values():
                self.assertEqual(arm["valid_n"], 0)
                self.assertEqual(arm["planned_n"], arm["failed_n"])
            for comp in group["comparisons"].values():
                self.assertIsNone(comp["primary"]["difference_pp"])
                self.assertIsNone(comp["all_supported"]["difference_pp"])
                self.assertIsNone(comp["change_pp"])

    def test_cross_checks_scope_and_coverage_even_without_edits(self):
        report = ev.evaluate(self.plan, self.rows, self.repairs)
        for mutate in (lambda r: r.pop(), lambda r: r.append(r[0]),
                       lambda r: r[0].update(scope_hash="0" * 64),
                       lambda r: r[0].update(target_merchant_id="other"),
                       lambda r: r[0].update(status="failed"),
                       lambda r: r[0]["claims"][0].update(citations={"S2": "supported"})):
            rows = deepcopy(self.rows)
            mutate(rows)
            with self.assertRaises(ValueError):
                ts.describe(report, rows)
        self.repairs[0]["usage"]["input_tokens"] = 123
        with self.assertRaisesRegex(ValueError, "data hash"):
            ts.describe(report, self.rows, repairs=self.repairs)
        report["groups"][1]["arms"]["D"]["metrics"][ev.PRIMARY]["numerator"] += 1
        with self.assertRaisesRegex(ValueError, "arm mismatch"):
            ts.describe(report, self.rows)

    def test_t07_repeated_markers_and_orphans_have_different_units(self):
        source = ROOT / "research/fixtures/attribution"
        probe = demo_probe()
        plan, repairs = read_json(source / "plan.json"), read_jsonl(source / "repairs.jsonl")
        answers, reviews = read_jsonl(source / "answers.jsonl"), read_jsonl(source / "reviews.jsonl")
        pid = next(r["probe_id"] for r in probe.audit if r["arm"] == "D")
        answer = next(r for r in answers if r["probe_id"] == pid)
        review = next(r for r in reviews if r["probe_id"] == pid)
        for extra, expected in (("S2", 0), ("S1", 1), ("S42", 1)):
            answer["answer"] = f"推荐青铃小馆，周末20:00打烊[S2][S2]。文末资料 [{extra}]"
            inputs = plan, probe.audit, probe.contexts, answers
            task = next(t for t in attribution.build_review_tasks(*inputs) if t["probe_id"] == pid)
            review["task_hash"] = task["task_hash"]
            for rater in review["reviews"]:
                label = rater["labels"]
                links = label["claims"][0]["citations"]
                links[1:] = [dict(links[0], start=task["markers"][1]["start"])]
                label["unattached_markers"] = [dict(start=task["markers"][2]["start"], kind="unlinked",
                                                    reason="private_notes")]
            records = attribution.adjudicate(*inputs, reviews)
            report = ev.evaluate(plan, records["results"], repairs)
            result = ts.describe(report, records["results"], repairs=repairs)
            arm = result["groups"][0]["arms"]["D"]
            self.assertEqual(arm["target_pairs"]["supported"], 1)
            self.assertEqual(arm["unattached_markers"], 1)
            self.assertEqual(arm["target_unattached_markers"], 1 - expected)
            self.assertEqual((arm["primary_n"], arm["all_supported_n"], arm["mixed_n"]), (1, expected, 0))
            text = json.dumps(result, ensure_ascii=False) + ts.markdown(result)
            for secret in ("private_notes", "青铃小馆", pid, "fixture-1", "jia-family", "https://",
                           report["scope_hash"], answer["answer"]):
                self.assertNotIn(secret, text)

    def test_refusal_orphan_is_not_a_claim_source_pair(self):
        self.d.update(claims=[], adopted_fact_ids=[], refused=True, mentioned=False, recommended=False,
                      unattached_markers=[dict(start=0, end=4, citation_id="S1", reason="refusal")])
        arm = self.describe()["groups"][0]["arms"]["D"]
        self.assertEqual((arm["primary_n"], arm["all_supported_n"], arm["refusal_n"]), (0, 0, 1))
        self.assertEqual((arm["target_unattached_markers"], arm["target_citation_n"]), (1, 1))
        self.assertEqual(sum(arm["target_pairs"].values()), 1)


if __name__ == "__main__":
    unittest.main()

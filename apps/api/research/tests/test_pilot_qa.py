"""Rebuild the frozen prompts and check the offline restaurant pilot without a model."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts import pilot_qa as qa, pilot_report as report


class PilotTest(unittest.TestCase):
    def test_preflight(self):
        _, tasks, full, short = qa.prepare()
        self.assertEqual(report.exposed(short), [])
        self.assertEqual(report.exposed(full), ["q1"])
        self.assertEqual(len(tasks), 54)
        for t in tasks:
            user = json.loads(t["messages"][1]["content"])
            self.assertEqual(set(user), {"question", "sources"})
            self.assertTrue(all(set(s) == {"citation_id", "text"} for s in user["sources"]))
            self.assertEqual(t["seed"], qa.SEEDS[t["repeat"] - 1])
            self.assertEqual("周末儿童餐椅数量为6把" in str(user), (t["question_id"], t["arm"]) == ("q1", "D"))

    def test_replay(self):
        result = report.verify(qa.RESULT)
        self.assertEqual([arm["valid"] for arm in result["arms"].values()], [18, 18, 18])
        self.assertEqual([arm["target_marker"] for arm in result["arms"].values()], [11, 8, 10])
        self.assertEqual(result["total_usage"]["input_tokens"], 11535)
        self.assertEqual(result["total_usage"]["output_tokens"], 6146)
        self.assertEqual(result["distinct_prompts"], 11)
        self.assertEqual(result["distinct_prompt_seeds"], 33)
        self.assertEqual(result["distinct_success_texts"], 33)
        self.assertEqual(result["comparisons"]["target_marker_D_minus_A"]["loss"], 1)
        for name in ["supported_target_citation", "positive_recommendation", "factual_accuracy"]:
            self.assertIsNone(result[name])
        lookup = {(r["q"], r["repeat"], r["arm"]): r for r in result["observations"]}
        for (q, repeat, arm), row in lookup.items():
            if q != "q1" and arm == "D":
                self.assertEqual(row["text_hash"], lookup[q, repeat, "A"]["text_hash"])
            self.assertEqual(bool(row["out_of_range"]), q == "q4")

    def changed(self, edit):
        items = [json.loads(line) for line in qa.RESULT.read_text(encoding="utf-8").splitlines()]
        edit(items)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "toy.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in items), encoding="utf-8")
            return report.verify(path)

    def test_missing_reordered_and_edited(self):
        for change in [lambda rows: rows.pop(), lambda rows: rows.append(rows[-1]),
                       lambda rows: rows.insert(1, rows.pop(2)),
                       lambda rows: rows[1].update(arm="not-an-arm"),
                       lambda rows: rows[0].update(split="holdout")]:
            with self.assertRaises(ValueError):
                self.changed(change)

    def test_wrong_seed_provider_cache_and_duplicate_id(self):
        def mutate(rows):
            change(rows)
            row = rows[1]
            del row["sha256"]
            row["sha256"] = qa.llm.digest(row)
        for change in [lambda r: r[1].update(seed=1),
                       lambda r: r[1]["response"].update(model="unexpected"),
                       lambda r: r[1]["response"]["usage"]["prompt_tokens_details"].update(cached_tokens=1),
                       lambda r: r[1]["response"].update(id=r[2]["response"]["id"])]:
            with self.assertRaises(ValueError):
                self.changed(mutate)

    def test_pairing_and_missing_denominators(self):
        def fail_a(rows):
            for row in rows[1:]:
                if row["arm"] == "A":
                    row.update(response=None, error="injected offline test")
                    del row["sha256"]
                    row["sha256"] = qa.llm.digest(row)
        result = self.changed(fail_a)
        self.assertEqual(result["arms"]["A"]["failures"], {"injected offline test": 18})
        self.assertIsNone(result["total_usage"]["input_tokens"])
        self.assertIsNone(result["comparisons"]["mention_D_minus_A"]["delta"])
        self.assertEqual(result["comparisons"]["target_marker_D_minus_B"]["paired"], 18)

    def test_leave_one_out_keeps_available_pairs_on_partially_failed_question(self):
        rows = []
        for q, repeat, effect in [("q1", 1, 1), ("q2", 1, -1), ("q2", 2, 0), ("q2", 3, 0)]:
            rows.extend(dict(q=q, repeat=repeat, status="succeeded", arm=arm, mention=hit)
                        for arm, hit in [("A", effect < 0), ("D", effect > 0)])
        result = report.contrast(rows, "mention", "A", "D")
        self.assertEqual(result["pairs_per_question"], {"q1": 1, "q2": 3})
        self.assertEqual(result["leave_one_question_out"], [-1/3, 1])

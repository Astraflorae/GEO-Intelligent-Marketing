"""MVP-T09 engineering tests. Every case uses synthetic data and no transport."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import attribution, evaluation, trial, trial_store
from app.research.evaluation_io import read_json, read_jsonl
from scripts import attribute_geo, run_geo_trial

SAMPLE = ROOT / "research/fixtures/attribution"


class TrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "run"
        self.spec = run_geo_trial.scenario("restaurant")

    def run_trial(self, **options):
        return trial_store.execute(self.spec, self.folder, **options)

    def test_seeded_balance_all_planned_units(self):
        def cell(q, arm):
            return {"question_id": q, "arm": arm, "probe_id": f"{q}-{arm}"}

        cells = [cell(str(i), a) for i in range(30) for a in "ABD"]
        schedule = list(trial.interleave(cells, 5))
        self.assertEqual(len(schedule), 90)
        self.assertEqual(len({c["probe_id"] for c in schedule}), 90)
        self.assertEqual(schedule, list(trial.interleave(list(reversed(cells)), 5)))
        self.assertNotEqual(schedule, list(trial.interleave(cells, 6)))
        for wave in range(1, 4):
            self.assertEqual(Counter(c["arm"] for c in schedule if c["wave"] == wave), {"A": 10, "B": 10, "D": 10})
        with self.assertRaisesRegex(ValueError, "matrix"):
            list(trial.interleave(cells[:-1], 5))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(trial.interleave(cells + cells[:1], 5))

    def test_plan_does_not_execute_or_leave_files(self):
        cmd = [sys.executable, "-I", str(ROOT / "apps/api/scripts/run_geo_trial.py")]
        output = json.loads(subprocess.check_output(cmd, cwd=self.folder.parent))
        self.assertEqual((output["state"], output["planned"], output["recorded"]), ("planned", 18, 0))
        self.assertEqual(output["run_hash"], self.spec.run_hash)
        self.assertFalse(list(self.folder.parent.iterdir()))
        for args, reason in ((["--mode", "controlled"], "Controlled execution disabled"),
                             (["--mode", "synthetic", "--out-dir", str(self.folder)], "private directory"),
                             (["--out-dir", str(self.folder)], "read-only")):
            process = subprocess.run(cmd + args, cwd=self.folder.parent, capture_output=True, text=True)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(reason, process.stderr)
            self.assertFalse(self.folder.exists())

    def test_controlled_refused_up_front_even_with_spurious_flags(self):
        plan = read_json(SAMPLE / "plan.json")
        probe = attribute_geo.demo_probe()
        plan.update(mode="controlled", budget_approved=True, holdout_sealed=True, model_approved=True)
        with self.assertRaisesRegex(PermissionError, "dataset authorization"):
            trial.prepare(plan, probe)
        self.spec.plan["mode"] = "controlled"
        with self.assertRaises(PermissionError):
            self.run_trial()
        self.assertFalse(self.folder.exists())

    def test_input_drift_fails_before_attempt(self):
        plan = read_json(SAMPLE / "plan.json")
        probe = attribute_geo.demo_probe()
        probe.contexts[0]["sources"][0]["text"] = "mutated"
        with self.assertRaisesRegex(ValueError, "context hash"):
            trial.prepare(plan, probe)
        probe.audit[0]["target_version_hash"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "trace drift"):
            trial.prepare(plan, probe)
        pid = self.spec.schedule[0]["probe_id"]
        self.spec.prompts[pid][1]["content"] = "altered"
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            self.run_trial()
        self.assertFalse(self.folder.exists())

    def test_prompt_records_exact_source_prefix_without_labels(self):
        report = self.run_trial()
        self.assertEqual((report["planned"], report["review_tasks"]), (18, 18))
        self.assertEqual((report["actual_answer_count"], report["model_calls"], report["cost_cny"]), (0, 0, 0))
        events = read_jsonl(self.folder / "journal.jsonl")
        rows = read_jsonl(self.folder / "answers.jsonl")
        contexts = {c["probe_id"]: c for c in self.spec.contexts}
        self.assertEqual(len(events), 37)
        truncated = 0
        for i, row in enumerate(rows):
            claim, result = events[2*i+1], events[2*i+2]
            self.assertEqual(claim["kind"], "claim")
            self.assertEqual(result["kind"], "result")
            self.assertEqual(result["data"]["response"], row)
            self.assertGreaterEqual(result["data"]["local_elapsed_ns"], 0)
            self.assertEqual(claim["data"]["attempt_id"], row["attempt_id"])
            messages = claim["data"]["messages"]
            self.assertEqual([m["role"] for m in messages], ["system", "user"])
            self.assertEqual(evaluation.canonical_hash(messages), row["prompt_hash"])
            payload = json.loads(messages[1]["content"])
            self.assertEqual(set(payload), {"question", "sources"})
            self.assertEqual(row["actual_sources"], payload["sources"])
            truncated += row["actual_sources"] != contexts[row["probe_id"]]["sources"]
            self.assertLessEqual(sum(len(src["text"]) for src in row["actual_sources"]), 96)
            self.assertTrue(all(set(src) == {"citation_id", "text"} for src in row["actual_sources"]))
        self.assertGreater(truncated, 0)
        for task in read_jsonl(self.folder / "review_tasks.jsonl"):
            self.assertFalse({"arm", "question_id", "target_document_id", "fact_ids"} & task.keys())

    def test_resume_preserves_failure_and_matches_uninterrupted_ledger(self):
        self.spec = run_geo_trial.scenario("restaurant", fail_at=2)
        partial = self.run_trial(limit=4)
        self.assertEqual(partial["state"], "partial")
        self.assertEqual(partial["statuses"], {"failed": 1, "succeeded": 3})
        self.assertFalse((self.folder / "answers.jsonl").exists())
        with patch.object(trial, "simulate", wraps=trial.simulate) as sim:
            resumed = self.run_trial(resume=True)
            self.assertEqual(sim.call_count, 14)
        self.assertEqual(resumed["review_tasks"], 17)
        self.assertEqual(resumed["failure_reasons"], {"injected_simulation_failure": 1})
        second = trial_store.execute(self.spec, self.folder.parent / "independent")
        for key in ("run_hash", "answer_ledger_hash", "review_tasks_hash"):
            self.assertEqual(resumed[key], second[key])
        with self.assertRaises(FileExistsError):
            self.run_trial()
        with patch.object(trial, "answer") as adapter:
            self.assertEqual(self.run_trial(resume=True), resumed)
            adapter.assert_not_called()

    def test_uncertain_attempt_is_not_redispatched(self):
        with patch.object(trial, "simulate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_trial()
        self.assertEqual([e["kind"] for e in read_jsonl(self.folder / "journal.jsonl")], ["created", "claim"])
        with patch.object(trial, "simulate", wraps=trial.simulate) as sim:
            report = self.run_trial(resume=True)
            self.assertEqual(sim.call_count, 17)
        self.assertEqual(report["statuses"], {"incomplete": 1, "succeeded": 17})
        first = read_jsonl(self.folder / "answers.jsonl")[0]
        self.assertEqual((first["reason"], first["actual_sources"]), ("interrupted_after_claim", []))
        self.assertNotIn("answer", first)

    def test_exceptions_and_empty_results_are_distinct(self):
        with patch.object(trial, "simulate", side_effect=[RuntimeError("private test text"), "  "]):
            summary = self.run_trial(limit=2)
        self.assertEqual(summary["statuses"], {"failed": 1, "incomplete": 1})
        self.assertNotIn("private test text", (self.folder / "journal.jsonl").read_text(encoding="utf-8"))

    def test_drifted_schedule_and_corrupt_journal_stop_resumption(self):
        self.run_trial(limit=3)
        with self.assertRaisesRegex(ValueError, "changed"):
            trial_store.execute(run_geo_trial.scenario("restaurant", seed=99), self.folder, resume=True)
        log = self.folder / "journal.jsonl"
        content = log.read_bytes()
        log.write_bytes(content.replace(b'"ordinal":1', b'"ordinal":9', 1))
        with self.assertRaisesRegex(ValueError, "journal integrity"):
            self.run_trial(resume=True)
        log.write_bytes(content[:-1])
        with self.assertRaisesRegex(ValueError, "incomplete journal"):
            self.run_trial(resume=True)

    def test_outputs_are_never_replaced(self):
        self.run_trial()
        log = self.folder / "journal.jsonl"
        answers = self.folder / "answers.jsonl"
        answers.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_trial(resume=True)
        self.assertEqual(answers.read_bytes(), b"tampered")
        log.write_bytes(log.read_bytes().splitlines(keepends=True)[0])
        with self.assertRaisesRegex(ValueError, "journal is incomplete"):
            self.run_trial(resume=True)

    def test_lock_is_exclusive_and_released(self):
        self.run_trial(limit=1)
        with trial_store._writer(self.folder, resume=True):
            with self.assertRaises(OSError):
                self.run_trial(resume=True)
        self.assertEqual(self.run_trial(resume=True)["recorded"], 18)

    def test_t07_t08_fixture_round_trip(self):
        self.spec = run_geo_trial.scenario("attribution")
        report = self.run_trial()
        self.assertEqual(report["review_tasks"], 3)
        plan = read_json(self.folder / "plan.json")
        audit, contexts, answers = [read_jsonl(self.folder / file)
                                    for file in ("audit.jsonl", "contexts.jsonl", "answers.jsonl")]
        reviewed = attribution.adjudicate(plan, audit, contexts, answers, read_jsonl(SAMPLE / "reviews.jsonl"))
        arms = evaluation.evaluate(plan, reviewed["results"], read_jsonl(SAMPLE / "repairs.jsonl"))["groups"][0]["arms"]
        self.assertEqual([arms[a]["metrics"][evaluation.PRIMARY]["numerator"] for a in "ABD"], [0, 0, 1])
        self.assertEqual(arms["A"]["unmapped_citations"], 1)

    def test_replay_rejects_paid_or_mislabeled_inputs(self):
        plan = read_json(SAMPLE / "plan.json")
        probe = attribute_geo.demo_probe()
        answers = read_jsonl(SAMPLE / "answers.jsonl")
        billed = copy.deepcopy(answers)
        billed[0]["usage"]["cost_cny"] = 1
        with self.assertRaisesRegex(ValueError, "paid"):
            trial.prepare(plan, probe, replay=billed)
        answers[0]["synthetic"] = False
        with self.assertRaisesRegex(ValueError, "mode mismatch"):
            trial.prepare(plan, probe, replay=answers)


if __name__ == "__main__":
    unittest.main()

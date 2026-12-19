"""Replay invariants on ephemeral, explicitly synthetic test ledgers."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import answer_ledger
from app.research.evaluation_io import read_json, read_jsonl
from scripts import audit_rehearsal as checker, probe_geo_patches


class RehearsalAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = probe_geo_patches.run_demo()[0]
        plan = read_json(ROOT / "research/fixtures/trial/plan.json")
        options = dict(max_new_tokens=40, max_input_tokens=1024)
        cls.spec = answer_ledger.assemble(plan, probe, [], dict(order_seed=519, source_chars=512,
            fictional_materials=True, network_allowed=False, api_budget_cny=0,
            model_options=options, model_identity={"engine": "synthetic_test_double"}))

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve() / "records"

        class Engine:
            identity = self.spec.settings["model_identity"]
            n = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def answer(self, prompt):
                self.n += 1
                if self.n == 1:
                    raise RuntimeError("test fault")
                return dict(status="succeeded", answer="合成回答 [S1][S999]", reason="",
                            usage=dict(input_tokens=50, output_tokens=9, cost_cny=0, latency_ms=2))

        answer_ledger._run(self.spec, self.folder, verify_access=lambda _: None,
                           engine_factory=Engine, action="run")

    def _check(self, reference=False):
        # Pin to this in-memory test double. It has a different hash from the real run.
        with patch.object(checker, "RUN", self.spec.run_hash):
            return checker.audit_run(self.folder, check_reference=reference)

    def test_ten_files_no_writer_lock_or_model(self):
        (self.folder / "writer.lock").unlink()
        view = self._check()
        self.assertTrue(view["verified"])
        self.assertFalse(view["matches_reference"])
        self.assertEqual(view["summary"]["formal_answer_count"], 0)
        self.assertEqual(view["summary"]["failure_reasons"], {"engine_exception": 1})
        self.assertEqual(view["summary"]["review_tasks"], 17)
        self.assertEqual(sum(v["unmapped_marker"] for v in view["arms"].values()), 17)
        self.assertEqual(view["pairs"]["AD"]["different_planned_inputs"], ["q1"])
        self.assertNotIn("合成回答", json.dumps(view, ensure_ascii=False))
        with self.assertRaises(ValueError):
            self._check(reference=True)

    def test_non_rehearsal_plan_rejected_before_journal(self):
        with patch.object(checker, "_read", return_value={"mode": "controlled"}) as load:
            with self.assertRaises(ValueError):
                checker.audit_run(self.folder)
            load.assert_called_once_with(self.folder, "plan.json")
        with self.assertRaises(ValueError):
            checker.audit_run(self.folder)  # unpinned run

    def test_independent_file_drift(self):
        for filename in ("plan.json", "trial.json", "contexts.jsonl", "schedule.jsonl", "audit.jsonl",
                         "answers.jsonl", "review_tasks.jsonl", "journal.jsonl", "repairs.jsonl", "summary.json"):
            with self.subTest(filename=filename):
                p = self.folder / filename
                original = p.read_bytes()
                if filename.endswith(".jsonl"):
                    p.write_bytes(b"{}\n" if not original else b"".join(original.splitlines(keepends=True)[:-1]))
                else:
                    p.write_bytes(b'{"mode":"synthetic","run_hash":"other"}\n')
                with self.assertRaises(ValueError):
                    self._check()
                p.write_bytes(original)

    def test_rehashed_attack_on_prompt_source_or_attempt(self):
        data = read_jsonl(self.folder / "journal.jsonl")
        for change in ("prompt", "id", "actual_sources", "split", "overspend", "unknown_usage"):
            with self.subTest(change=change):
                events = deepcopy(data)
                row = events[4]["data"]["response"]
                if change == "prompt":
                    events[3]["data"]["messages"][0]["content"] += "x"
                if change == "id":
                    row["probe_id"] = events[2]["data"]["response"]["probe_id"]
                if change == "actual_sources":
                    row["actual_sources"].append(dict(citation_id="S999", text="synthetic"))
                if change == "split":
                    row["split"] = "holdout"
                if change == "overspend":
                    row["usage"]["cost_cny"] = 0.1
                if change == "unknown_usage":
                    row["usage"]["output_tokens"] = None
                last = None
                for event in events:
                    event["previous"] = last
                    event.pop("digest")
                    last = event["digest"] = checker.digest(event)
                with patch.object(checker, "RUN", self.spec.run_hash), self.assertRaises(ValueError):
                    checker._journal(events, self.spec.schedule, self.spec.prompts, self.spec.settings["model_options"])

    def test_marker_must_have_been_sent(self):
        trace = dict(target_document_id="d", target_rank=2,
                     context_map=[dict(citation_id="S1", document_id="a"), dict(citation_id="S2", document_id="d")])
        row = dict(answer="S2 [S1] [S2]", actual_sources=[dict(citation_id="S1")])
        self.assertFalse(checker._footprint(trace, row)["target_marker"])
        self.assertTrue(checker._footprint(trace, row)["unmapped_marker"])
        row["actual_sources"].append(dict(citation_id="S2"))
        self.assertTrue(checker._footprint(trace, row)["target_marker"])
        row["answer"] = "S2"
        self.assertFalse(checker._footprint(trace, row)["target_marker"])


if __name__ == "__main__":
    unittest.main()

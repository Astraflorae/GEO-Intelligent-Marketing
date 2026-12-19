"""Real engine is never loaded in these tests. All positive ledgers are synthetic/dev."""
from datetime import datetime, timedelta, UTC
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import answer_ledger as ledger, controlled_run as gate, trial_store, trial
from app.research.evaluation_io import read_jsonl
from scripts import rehearse_local


class Echo:
    identity = {"engine": "fixture-only"}

    def __init__(self, failure=None):
        self.calls = 0
        self.failure = failure

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def answer(self, messages):
        self.calls += 1
        assert set(json.loads(messages[1]["content"])) == {"question", "sources"}
        if self.failure and self.calls == 1:
            raise self.failure
        return dict(status="succeeded", reason="", answer="仅供软件测试。",
                    usage=dict(input_tokens=220, output_tokens=10, latency_ms=12, cost_cny=0))


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "study"
        self.engine = Echo()
        self.spec = rehearse_local.build(Echo.identity, gate.OPTIONS.copy())

    def exercise(self, action="run", limit=None, check=lambda dispatch: None):
        return ledger._run(self.spec, self.root, action=action, verify_access=check, limit=limit,
                           engine_factory=lambda: self.engine)

    def test_restart_no_repeated_generation_or_label_leaks(self):
        self.assertEqual(self.exercise(limit=2)["recorded"], 2)
        self.assertFalse((self.root / "answers.jsonl").exists())
        with self.assertRaises(ValueError):
            self.exercise("verify")
        with self.assertRaises(FileExistsError):
            self.exercise()
        result = self.exercise("resume")
        self.assertEqual(result["review_tasks"], 18)
        self.assertEqual(result["formal_answer_count"], 0)
        self.assertEqual(self.exercise("verify"), result)
        self.assertEqual(self.exercise("resume"), result)
        self.assertEqual(self.engine.calls, 18)
        self.assertEqual(result["resources"]["input_tokens"], 18 * 220)
        tasks = read_jsonl(self.root / "review_tasks.jsonl")
        self.assertTrue(all(set(t) == {"probe_id", "sources", "question", "answer", "markers", "task_hash",
                                       "synthetic", "version"} and t["synthetic"] for t in tasks))

    def test_unfinished_claim_consumes_one_slot(self):
        self.engine = Echo(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.exercise()
        check = self.exercise("resume")
        self.assertEqual(check["statuses"], {"incomplete": 1, "succeeded": 17})
        self.assertEqual(self.engine.calls, 18)
        self.assertEqual(check["review_tasks"], 17)
        self.assertIsNone(check["resources"]["input_tokens"])
        self.assertEqual(check["resources"]["output_tokens_known"], 170)
        first = read_jsonl(self.root / "answers.jsonl")[0]
        self.assertEqual(first["actual_sources"], [])
        self.assertEqual(first["reason"], "interrupted_after_claim")

    def test_failure_is_kept_but_private_engine_error_is_not_logged(self):
        self.engine = Echo(OSError("secret/file.txt"))
        partial = self.exercise(limit=1)
        self.assertEqual(partial["failure_reasons"], {"engine_exception": 1})
        self.assertNotIn("secret/", (self.root / "journal.jsonl").read_text(encoding="utf8"))
        result = self.exercise("resume")
        self.assertEqual(result["review_tasks"], 17)
        self.assertEqual(self.engine.calls, 18)

    def test_revocation_before_next_claim(self):
        def check(issuing):
            if self.engine.calls and issuing:
                raise PermissionError
        with self.assertRaises(PermissionError):
            self.exercise(check=check)
        self.assertEqual(len(read_jsonl(self.root / "journal.jsonl")), 3)
        self.assertEqual(self.engine.calls, 1)
        self.assertEqual(self.exercise("resume", 1)["recorded"], 2)

    def test_changed_engine_before_claim(self):
        self.engine.identity = {"engine": "other"}
        with self.assertRaisesRegex(ValueError, "engine_changed"):
            self.exercise()
        self.assertEqual(self.engine.calls, 0)

    def test_dispatch_expiry_during_fsync_does_not_start_inference(self):
        moments = []
        def guard(at):
            moments.append(at)
            if len(moments) == 2:
                raise PermissionError
        with self.assertRaises(PermissionError):
            ledger._run(self.spec, self.root, action="run", verify_access=lambda issuing: None,
                        check_time=guard, engine_factory=lambda: self.engine)
        self.assertEqual(self.engine.calls, 0)
        self.assertEqual(read_jsonl(self.root / "journal.jsonl")[-1]["recorded_at"], moments[0].isoformat())
        result = self.exercise("resume")
        self.assertEqual(result["failure_reasons"], {"interrupted_after_claim": 1})
        self.assertEqual(self.engine.calls, 17)

    def test_no_new_approval_required_to_finish_final_pending_attempt(self):
        self.exercise(limit=17)
        self.engine = Echo(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.exercise("resume")
        def read_only(issue):
            self.assertFalse(issue)
        result = self.exercise("resume", check=read_only)
        self.assertEqual(result["recorded"], 18)
        self.assertEqual(result["statuses"]["incomplete"], 1)
        self.assertEqual(self.exercise("verify", check=read_only), result)

    def test_expired_with_remaining_work_never_loads_model(self):
        self.exercise(limit=1)
        def read_only(issue):
            if issue:
                raise PermissionError
        with self.assertRaises(PermissionError):
            ledger._run(self.spec, self.root, action="resume", verify_access=read_only,
                        engine_factory=lambda: self.fail("unexpected engine startup"))
        self.assertEqual(len(read_jsonl(self.root / "journal.jsonl")), 3)

    def test_invalid_usage_stops_execution_and_retains_the_event(self):
        def over(_):
            return dict(status="succeeded", reason="", answer="test", usage=dict(
                input_tokens=1, output_tokens=257, latency_ms=1, cost_cny=0))
        self.engine.answer = over
        for action in ("run", "resume"):
            with self.assertRaisesRegex(ValueError, "token_limit_breached"):
                self.exercise(action)
        self.assertEqual(len(read_jsonl(self.root / "journal.jsonl")), 3)

    def test_scope_change_or_torn_journal(self):
        self.exercise(limit=1)
        self.spec.settings["source_chars"] += 1
        with self.assertRaisesRegex(ValueError, "local_spec_changed"):
            self.exercise("resume")
        self.spec.settings["source_chars"] -= 1
        with (self.root / "journal.jsonl").open("ab") as out:
            out.write(b'{}')
        with self.assertRaisesRegex(ValueError, "incomplete journal"):
            self.exercise("resume")
        self.assertEqual(self.engine.calls, 1)

    def test_changed_outputs_never_overwritten(self):
        self.exercise()
        path = self.root / "answers.jsonl"
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.exercise("verify")
        self.assertEqual(path.read_bytes(), b"changed")


class PrivateInputTests(unittest.TestCase):
    def test_empty_or_candidate_folder_cannot_request_answers(self):
        command = [sys.executable, "-I", "-S", "-B", "apps/api/scripts/controlled_geo.py", "--action", "run"]
        with TemporaryDirectory() as folder:
            private = Path(folder) / "sensitive question"
            for args in ([], ["--bundle", str(private), "--custody", folder, "--edits", str(private.parent.parent),
                              "--seal", str(private / "seal.json")]):
                run = subprocess.run(command + args, cwd=ROOT, capture_output=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse(json.loads(run.stdout)["generation_allowed"])
                self.assertNotIn(b"sensitive", run.stdout + run.stderr)
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_rejects_public_approval_values_or_nonzero_cost(self):
        now = datetime.now(UTC)
        for record in ({}, {"origin": "synthetic"}, {"approved": True, "api_budget_cny": 1},
                       {"network_allowed": True}, {"max_calls": 91}, {"approved": 1}):
            with self.assertRaises(gate.AdmissionError):
                gate._consent(record, "not-a-scope", now, now, issuing=True)

    def test_claim_time_validated_before_resume(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            now = datetime.now(UTC)
            trial_store._append(folder / "journal.jsonl", None, "claim", {})
            with self.assertRaisesRegex(gate.AdmissionError, "claim_outside"):
                gate._guard_window(folder, now - timedelta(days=1), now - timedelta(seconds=1))

    def test_review_overlap_or_order_rejected(self):
        now = datetime.now(UTC)
        sealed = SimpleNamespace(reviewer_id="QA", custody_at=now.isoformat())
        edits = SimpleNamespace(reviewer_ids={"ｑＡ"}, authorized_at=now, approved_at=now + timedelta(hours=1))
        with TemporaryDirectory() as temp:
            bundle = Path(temp).resolve()
            trial_store._fixed(bundle / "review.json", dict(reviewed_at=now.isoformat()))
            with self.assertRaisesRegex(gate.AdmissionError, "custodian_reviewed"):
                gate._reconcile(sealed, edits, bundle)
            edits.reviewer_ids = {"other"}
            with self.assertRaisesRegex(gate.AdmissionError, "chronology"):
                gate._reconcile(sealed, edits, bundle)

    def test_scope_reproducible_with_new_blind_codes_but_content_bound(self):
        rows, contexts = [], []
        for q in range(30):
            for arm in trial.ARMS:
                pid = str(len(rows))
                rows.append(dict(probe_id=pid, question_id=f"mock{q}", arm=arm))
                contexts.append(dict(probe_id=pid, question=f"fixture{q}", sources=[]))
        probe = SimpleNamespace(audit=rows, contexts=contexts, summary=dict(trace_hash="fixture"))
        def protocol():
            return gate._protocol(SimpleNamespace(scope_hash="example"), SimpleNamespace(edit_hash="example"),
                                  {"mode": "synthetic"}, probe, Echo.identity)
        value = protocol()
        for row in rows + contexts:
            row["probe_id"] += "_new"
        self.assertEqual(protocol(), value)
        contexts[0]["question"] = "modified"
        self.assertNotEqual(protocol(), value)

    def test_unsealed_is_refused_before_model_or_any_generation(self):
        with TemporaryDirectory() as temp, patch.object(gate.local_answer, "identify") as identify:
            base = Path(temp)
            with self.assertRaises(gate.sealed_probe.SealedError):
                gate.conduct(bundle=base / "dev", custody=base / "custody", seal=base / "missing",
                             edits=base / "edits", config=gate.intake.CONFIG, model_dir=base, action="run")
            identify.assert_not_called()
            self.assertFalse((base / "custody").exists())

"""Offline integration. Only prewritten synthetic data; no people, approval or inference."""
from argparse import Namespace
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, controlled_edits, controlled_run, evaluation
from app.research.claim_blind import VERSION
from app.research.evaluation_io import read_json, read_jsonl
from scripts import claim_blind as cli, reproduce_geo
from scripts.attribute_geo import demo_probe

DATA = ROOT / "research/fixtures/attribution"


class ScoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source = self.base / "inputs"
        self.args = Namespace(mode="synthetic", source=self.source, batch="fixture", extra_merchants=None,
                              config=None, bundle=None, custody=None, model_dir=None, edits=None, seal=None)
        self.folder = self.base / ".local/goal/claim-blind-fixture"
        self.score = self.folder / "private/score-v1"
        self.enterContext(patch.object(cli, "ROOT", self.base))

    def execute(self, command):
        self.args.command = command
        return cli.execute(self.args)

    def inputs(self, plan, audit, contexts, answers, repairs):
        self.source.mkdir()
        tasks = attribution.build_review_tasks(plan, audit, contexts, answers)
        cli.write(self.source / "plan.json", cli.encode(plan))
        for name, rows in (("audit", audit), ("answers", answers), ("contexts", contexts),
                           ("repairs", repairs), ("review_tasks", tasks)):
            cli.write(self.source / f"{name}.jsonl", "".join(map(cli.encode, rows)))

    def small(self, failed=False):
        probe = demo_probe()
        answers = read_jsonl(DATA / "answers.jsonl")
        if failed:
            for row in answers:
                row.update(status="failed", answer="", reason="timeout")
        self.inputs(read_json(DATA / "plan.json"), probe.audit, probe.contexts, answers,
                    read_jsonl(DATA / "repairs.jsonl"))
        return {row["probe_id"]: row for row in read_jsonl(DATA / "reviews.jsonl")}

    def ballots(self, labels):
        self.execute("prepare")
        folder, study = cli.resolve(self.args)
        plans = cli.assignment(folder, study)

        def sheet(i, plan, pair=None):
            rows = []
            for entry in plan["entries"]:
                review = labels[study.tasks[entry["index"]]["probe_id"]]
                record = review["decision"] if pair else review["reviews"][i]
                label = deepcopy(record["labels"])
                label.setdefault("no_claim_reason", "")
                label.setdefault("unattached_markers", [])
                for mention in label["mentions"]:
                    if mention.get("recommendation") is None:
                        mention.pop("recommendation", None)
                for claim in label["claims"]:
                    claim.pop("claim_id")
                    for link in claim["citations"]:
                        link.setdefault("reason", "")
                rows.append(dict(code=entry["code"], label=label, reason=record.get("reason", "")))
            output = self.base / f"synthetic-{i}.json"
            cli.write(output, cli.encode(dict(version=VERSION, ticket=study.packet(plan, pair)["ticket"],
                      reviewer=f"fixture-{i}", reviewed_at=f"2025-01-01T00:00:0{i}Z",
                      rows=rows, cursor=rows[0]["code"])))
            return output

        self.args.files = [sheet(i, p) for i, p in enumerate(plans)]
        comparison = self.execute("compare")
        self.args.file = None
        if comparison["adjudication_required"]:
            pair, plan, _ = cli.initial(folder, study, plans)
            self.args.file = sheet(2, plan, pair)
        return self.execute("finalize")

    def test_disputes_receipts_tampering_and_no_overwrite(self):
        self.assertEqual(self.ballots(self.small())["disagreements"], 1)
        checked = self.execute("score")
        self.assertEqual((checked["valid_n"], checked["formal_answer_count"]), (3, 0))
        self.assertEqual(self.execute("verify-score"), dict(checked, command="verify-score"))
        with self.assertRaises(FileExistsError):
            self.execute("score")
        report = read_json(self.score / "evaluation.json")
        self.assertEqual(report, evaluation.evaluate(read_json(DATA / "plan.json"),
                         read_jsonl(self.folder / "private/final/results.jsonl"), read_jsonl(DATA / "repairs.jsonl")))
        self.assertNotIn("fixture-0", json.dumps(checked))
        for path in [*self.score.iterdir(), *(self.folder / "private/final").iterdir(),
                     self.source / "repairs.jsonl", self.folder / "private/initial.json"]:
            original = path.read_bytes()
            with self.subTest(file=path.name), self.assertRaises(ValueError):
                path.write_bytes(original + b"!")
                self.execute("verify-score")
            path.write_bytes(original)
        # An otherwise valid edit ledger with one altered usage field must not pass.
        repairs = read_jsonl(self.source / "repairs.jsonl")
        repairs[0]["usage"]["input_tokens"] = 5432
        (self.source / "repairs.jsonl").write_text("".join(map(cli.encode, repairs)), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "repairs_changed"):
            self.execute("verify-score")

    def test_unlinked_marker_review_and_verified_supplement(self):
        probe = demo_probe()
        answers = read_jsonl(DATA / "answers.jsonl")
        key = next(r["probe_id"] for r in probe.audit if r["arm"] == "D")
        answer = next(r for r in answers if r["probe_id"] == key)
        answer["answer"] += "参考资料 [S2]"
        orphan = dict(start=answer["answer"].rindex("[S2]"), reason="单独的来源列表", kind="unlinked")
        self.inputs(read_json(DATA / "plan.json"), probe.audit, probe.contexts, answers,
                    read_jsonl(DATA / "repairs.jsonl"))
        labels = {r["probe_id"]: r for r in read_jsonl(DATA / "reviews.jsonl")}
        for record in labels[key]["reviews"]:
            record["labels"]["unattached_markers"] = [orphan]
        self.ballots(labels)
        dest = self.score.parent / "support-v1"
        with self.assertRaises(FileNotFoundError):
            self.execute("support")
        self.assertFalse(dest.exists())
        self.execute("score")
        before = {p.name: p.read_bytes() for p in self.score.iterdir()}
        issued = self.execute("support")
        self.assertEqual(issued["formal_answer_count"], 0)
        self.assertTrue(issued["support_verified"])
        self.assertEqual(self.execute("verify-support"), dict(issued, command="verify-support"))
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.score.iterdir()})
        group = read_json(dest / "support.json")["groups"][0]
        arm = group["arms"]["D"]
        self.assertEqual((arm["primary_n"], arm["all_supported_n"], arm["target_unattached_markers"]), (1, 0, 1))
        self.assertEqual(group["comparisons"]["D-B"]["change_pp"], -100)
        self.assertEqual(cli.load(dest / "receipt.json")["primary_receipt_hash"],
                         cli.digest(cli.load(self.score / "receipt.json")))
        with self.assertRaises(FileExistsError):
            self.execute("support")
        for path in [*dest.iterdir(), *self.score.iterdir(), self.folder / "private/initial.json",
                     self.folder / "private/final/results.jsonl"]:
            original = path.read_bytes()
            with self.subTest(file=path.name), self.assertRaises(ValueError):
                path.write_bytes(original + b"!")
                self.execute("verify-support")
            path.write_bytes(original)
        self.assertTrue(self.execute("verify-support")["support_verified"])

    def test_no_scores_for_empty_tasks_if_successes_exist(self):
        self.small()
        with self.assertRaises(FileNotFoundError):
            self.execute("score")
        (self.source / "review_tasks.jsonl").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "stale_or_empty_tasks"):
            self.execute("score")
        self.assertFalse(self.folder.exists())

    def test_rehearsal_inputs_cannot_change_after_verification(self):
        self.small()
        rows = {k: read_jsonl(self.source / f"{k}.jsonl")
                for k in ("answers", "audit", "contexts", "review_tasks", "repairs")}
        meta = dict(scope_hash=cli.digest(read_json(self.source / "plan.json")),
                    repairs_hash=cli.digest(rows["repairs"]), trace_hash=cli.digest(rows["audit"]),
                    context_hash=cli.digest(rows["contexts"]))
        run = cli.digest(meta)
        cli.write(self.source / "trial.json", cli.encode(dict(meta, run_hash=run)))
        tail = dict(kind="result", recorded_at="2025-01-02T08:00:00+08:00")
        journal = self.source / "journal.jsonl"
        cli.write(journal, cli.encode(dict(tail, digest=cli.digest(tail))))
        provenance = dict(mode="local_development", state="awaiting_review", run_hash=run,
                          journal_tail=cli.digest(tail),
                          answer_ledger_hash=cli.digest(rows["answers"]), formal_answer_count=0,
                          review_tasks_hash=cli.digest(rows["review_tasks"]))
        study = cli.read_source(self.source, "rehearsal", provenance, [])
        self.assertEqual(study.run_hash, run)
        plan = study.assignments()[0]
        sheet = dict(version=VERSION, ticket=study.packet(plan)["ticket"], reviewer="fixture",
                     reviewed_at="2025-01-01T23:59:59Z", cursor=plan["entries"][0]["code"],
                     rows=[{}] * len(plan["entries"]))
        with self.assertRaisesRegex(ValueError, "review_before_answers"):
            study.validate(plan, sheet)
        for name in ("audit", "contexts", "repairs", "answers", "review_tasks"):
            path = self.source / f"{name}.jsonl"
            before = path.read_bytes()
            path.write_bytes(before + b'{}\n')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "changed|unverified_ledger"):
                cli.read_source(self.source, "rehearsal", provenance, [])
            path.write_bytes(before)
        with self.assertRaisesRegex(ValueError, "trial_inputs_changed"):
            cli.read_source(self.source, "rehearsal", dict(provenance, run_hash="0"*64), [])
        journal.write_text(cli.encode(dict(tail, digest=cli.digest(tail), recorded_at="2024-01-01T00:00:00Z")),
                           encoding="utf8")
        with self.assertRaisesRegex(ValueError, "changed_answer_log"):
            cli.read_source(self.source, "rehearsal", provenance, [])

    def test_entirely_failed_no_ballots_and_no_fake_zero(self):
        self.small(failed=True)
        with self.assertRaisesRegex(ValueError, "no_reviewable_answers"):
            self.execute("prepare")
        score = self.execute("score")
        self.assertEqual((score["valid_n"], score["failed_n"]), (0, 3))
        self.assertEqual(score["review_state"], "no_successful_answers")
        self.assertIsNone(cli.load(self.score / "receipt.json")["review_receipt_hash"])
        self.assertFalse((self.folder / "private/final").exists())
        for arm in read_json(self.score / "evaluation.json")["groups"][0]["arms"].values():
            self.assertEqual(arm["failures"], {"timeout": 1})
            self.assertIsNone(arm["metrics"][evaluation.PRIMARY]["estimate"])
        self.assertTrue(self.execute("verify-score")["scoring_verified"])
        self.execute("support")
        self.assertTrue(self.execute("verify-support")["support_verified"])
        comparison = read_json(self.score.parent / "support-v1/support.json")["groups"][0]["comparisons"]["D-B"]
        self.assertEqual(comparison["paired_n"], 0)
        self.assertIsNone(comparison["all_supported"]["difference_pp"])

    def test_ninety_cell_stress_repeats_six_synthetic_questions(self):
        # Repeating fixture rows is deliberately NOT a thirty-question holdout.
        replay = self.base / "reproduction"
        reproduce_geo.build(replay)
        root = replay / "trial"
        plan = read_json(root / "plan.json")
        questions = plan.pop("questions")
        repeats = dict(q1=3, q2=10, q3=5, q4=5, q5=5, q6=2)  # 10 slots per merchant
        plan["questions"] = [dict(q, question_id=f"{i}-{q['question_id']}")
                             for q in questions for i in range(repeats[q["question_id"]])]
        labels = {r["probe_id"]: r for r in read_jsonl(replay / "inputs/reviews.jsonl")}
        ctx = {r["probe_id"]: r for r in read_jsonl(root / "contexts.jsonl")}
        data = {r["probe_id"]: r for r in read_jsonl(root / "answers.jsonl")}
        copies, audit, contexts, answers = {}, [], [], []
        for row in read_jsonl(root / "audit.jsonl"):
            for i in range(repeats[row["question_id"]]):
                key = row["probe_id"]
                pid = cli.digest([i, key])[:32]
                qid = f"{i}-{row['question_id']}"
                source = ctx[key]
                trace = cli.digest([dict(question_id=qid, text=source["question"]), row["index_hash"]])
                audit.append(dict(row, probe_id=pid, question_id=qid, input_hash=trace))
                contexts.append(dict(source, probe_id=pid))
                answers.append(dict(data[key], probe_id=pid, scope_hash=cli.digest(plan)))
                if key in labels:
                    copies[pid] = labels[key]
        self.inputs(plan, audit, contexts, answers, read_jsonl(replay / "repairs.jsonl"))
        self.assertEqual(self.ballots(copies)["reviewed_n"], 85)
        self.execute("score")
        result = self.execute("verify-score")
        self.assertEqual((result["planned_n"], result["valid_n"], result["formal_answer_count"]), (90, 85, 0))
        groups = read_json(self.score / "evaluation.json")["groups"]
        self.assertEqual(len(groups), 4)
        self.assertTrue(all(a["planned_n"] == 10 for g in groups[1:] for a in g["arms"].values()))
        self.assertEqual(self.execute("support")["formal_answer_count"], 0)
        self.assertTrue(self.execute("verify-support")["support_verified"])
        strict = read_json(self.score.parent / "support-v1/support.json")
        self.assertEqual((strict["valid_n"], len(strict["groups"])), (85, 4))

    def test_approval_references_must_be_visible(self):
        now = datetime.now(UTC)
        record = dict(origin="manual_review", approved=True, scope_hash="fixture", max_calls=90,
                      api_budget_cny=0, network_allowed=False, local_inference_approved=True,
                      temporary_copy_approved=True, private_journal_approved=True, independent_review_approved=True,
                      reviewer_id="fixture", reference="\u200b", reviewed_at=now.isoformat(),
                      expires_at=(now + timedelta(hours=1)).isoformat())
        with self.assertRaisesRegex(ValueError, "missing_or_changed"):
            controlled_run._consent(record, "fixture", now, now, issuing=True)
        with self.assertRaisesRegex(ValueError, "unbound_review"):
            controlled_edits._human(record, "fixture", now, now)

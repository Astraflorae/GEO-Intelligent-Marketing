"""Post-hoc T08 checks with synthetic data only. No model, approvals or database."""
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_claim_score as fixtures
from app.research import page_sensitivity as analysis
from app.research.evaluation_io import read_json, read_jsonl
from scripts import check_page_sensitivity as cli


class PairedPageTests(unittest.TestCase):
    def test_different_weights_can_reverse_direction(self):
        # Three gains from one page. The other two pages each lose once.
        rows = [("p", "one", 1, 0)] * 3 + [("q", "one", 0, 1), ("r", "two", 0, 1)]
        totals = analysis._summarize(rows)
        self.assertEqual(totals["paired_pp"], 20)
        self.assertAlmostEqual(totals["page_equal_pp"], -100 / 3)
        self.assertEqual(totals["merchant_equal_pp"], -25)
        pages = analysis._leave_one(rows, ["p", "q", "r"], 0)
        self.assertEqual([r["remaining"]["paired_pp"] for r in pages["groups"]], [-100, 50, 50])
        shops = analysis._leave_one(rows, ["one", "two"], 1)
        self.assertEqual([r["remaining"]["paired_pp"] for r in shops["groups"]], [-100, 50])
        self.assertEqual(shops["groups"][0]["remaining"]["planned_pages"], 1)

    def test_zero_is_observed_and_missing_pairs_are_not_losses(self):
        rows = [("p", "one", 0, 0), ("q", "two", 1, None),
                ("r", "two", None, 1), ("s", "two", None, None)]
        s = analysis._summarize(rows)
        self.assertEqual([s[k] for k in ("missing_d_only", "missing_baseline_only", "missing_both")], [1, 1, 1])
        self.assertEqual((s["planned_n"], s["paired_n"], s["ties"], s["paired_pages"]), (4, 1, 1, 1))
        self.assertEqual((s["page_equal_pp"], s["merchant_equal_pp"], s["paired_pp"]), (0, 0, 0))
        merchants = analysis._leave_one(rows, ["one", "two"], 1)
        for key, values in merchants["ranges"].items():
            self.assertEqual(values, dict(valid_n=1, missing_n=1, minimum=0, maximum=0))
            self.assertIsNone(merchants["groups"][0]["remaining"][key])

    def test_no_visible_d_changes_no_repair_effect_to_estimate(self):
        targets = {"p": dict(target_merchant_id="one", versions=dict(A="v", D="v", B="other"))}
        base = dict(status="succeeded", target_merchant_id="one", target_document_id="p")
        inputs = {("q", a): {**base, analysis.ev.PRIMARY: int(a != "B")} for a in "ABD"}
        ref = dict(paired_n=1, missing_d_only=0, missing_baseline_only=0, missing_both=0, difference_pp=100)
        result = analysis._compare(inputs, targets, ["q"], "B", ref)
        self.assertEqual(result["d_text_unchanged"]["paired_pp"], 100)
        self.assertEqual(result["d_text_changed"]["paired_n"], 0)
        self.assertIsNone(result["d_text_changed"]["paired_pp"])
        self.assertFalse(result["pages"]["groups"][0]["same_text"])
        self.assertIsNone(result["pages"]["ranges"]["paired_pp"]["maximum"])
        with self.assertRaisesRegex(ValueError, "T08 paired difference mismatch"):
            analysis._compare(inputs, targets, ["q"], "B", dict(ref, difference_pp=0))

    def test_each_baseline_has_its_own_complete_pairs(self):
        targets = {"p": dict(target_merchant_id="one", versions=dict(A="a", B="b", D="a"))}
        ledger = {}
        for q, values in (("q1", dict(A=None, B=0, D=1)), ("q2", dict(A=1, B=None, D=0))):
            for arm, value in values.items():
                ledger[q, arm] = {"target_document_id": "p", "target_merchant_id": "one",
                                  "status": "succeeded" if value is not None else "failed",
                                  analysis.ev.PRIMARY: value}
        ref = dict(paired_n=1, missing_d_only=0, missing_baseline_only=1, missing_both=0)
        for arm, pp in (("B", 100), ("A", -100)):
            x = analysis._compare(ledger, targets, ["q1", "q2"], arm, dict(ref, difference_pp=pp))
            self.assertEqual(x["overall"]["paired_pp"], pp)
            self.assertEqual(x["pages"]["groups"][0]["same_text"], arm == "A")
            self.assertEqual(x["pages"]["groups"][0]["baseline_text_changed"], arm == "B")

    def test_fixed_demo_and_verified_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            location = base / "new"
            args = Namespace(mode="demo", source=None, batch=None, extra_merchants=None,
                             config=None, bundle=None, custody=None, model_dir=None, edits=None, seal=None,
                             out=location, verify=None)
            self.assertEqual(cli.execute(args)["model_calls_this_invocation"], 0)
            report = read_json(location / "pages.json")
            self.assertEqual((report["planned_answers"], report["valid_answers"]), (18, 17))
            entry = report["comparisons"]["D-B"]
            self.assertEqual(entry["overall"]["paired_pp"], 20)
            self.assertEqual(entry["overall"]["paired_n"], 5)
            self.assertAlmostEqual(entry["overall"]["page_equal_pp"], 100 / 3)
            self.assertEqual(entry["d_text_changed"]["paired_pp"], 0)
            self.assertEqual(entry["d_text_unchanged"]["gains"], 1)
            self.assertEqual(entry["pages"]["groups"][2]["remaining"]["paired_pp"], 0)
            self.assertEqual(report["comparisons"]["D-A"]["overall"]["paired_pp"], 0)
            self.assertNotIn("yi-menu", (location / "pages.json").read_text(encoding="utf8"))
            args.out, args.verify = None, location
            self.assertTrue(cli.execute(args)["verified"])
            args.batch = "unrelated"
            with self.assertRaisesRegex(ValueError, "demo_takes_no_inputs"):
                cli.execute(args)


class ArchivedScores(unittest.TestCase):
    def setUp(self):
        self.book = fixtures.ScoreTests()
        self.book.setUp()
        self.addCleanup(self.book.doCleanups)
        self.output = self.book.base / "pages"
        self.args = self.book.args
        self.args.out, self.args.verify = self.output, None

    def test_verify_original_before_new_output_and_recheck_on_replay(self):
        self.book.ballots(self.book.small())
        with self.assertRaises(FileNotFoundError):
            cli.execute(self.args)
        self.assertFalse(self.output.exists())
        self.book.execute("score")
        paths = [f for f in self.book.folder.rglob("*") if f.is_file()]
        before = {p: p.read_bytes() for p in paths}
        self.assertTrue(cli.execute(self.args)["verified"])
        with self.assertRaises(FileExistsError):
            cli.execute(self.args)
        self.args.out, self.args.verify = None, self.output
        self.assertTrue(cli.execute(self.args)["verified"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.book.folder.rglob("*") if p.is_file()})
        for p in (self.book.score / "evaluation.json", self.book.score.parent / "initial.json",
                  self.book.score.parent / "final/results.jsonl", *self.output.iterdir()):
            original = p.read_bytes()
            p.write_bytes(original + b"!")
            with self.subTest(name=p.name), self.assertRaises(ValueError):
                cli.execute(self.args)
            p.write_bytes(original)
        self.assertTrue(cli.execute(self.args)["verified"])

    def test_all_failing_archive_has_no_estimate(self):
        self.book.small(failed=True)
        self.book.execute("score")
        cli.execute(self.args)
        report = read_json(self.output / "pages.json")
        self.assertIn("没有成功回答，未进行盲审", (self.output / "pages.md").read_text(encoding="utf8"))
        for comparison in report["comparisons"].values():
            self.assertEqual(comparison["overall"]["missing_both"], 1)
            self.assertIsNone(comparison["overall"]["page_equal_pp"])
            self.assertIsNone(comparison["merchants"]["ranges"]["paired_pp"]["minimum"])

    def test_default_and_explicit_rehearsal_sources_are_read_only(self):
        self.args.mode = "rehearsal"
        default = self.book.base / ".local/goal/ledger-phase4"
        for source in (None, self.book.source):
            self.args.source = source
            self.args.out = (source or default) / "pages"
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "output_in_existing_source"):
                cli.execute(self.args)
            self.assertFalse(self.args.out.exists())

    def test_initial_and_adjudication_overlap_survive_supplement_replay(self):
        roster = dict(development_team={"fixture-0"}, development_review=set(),
                      facts_or_dev_questions=set(), edit_review=set(),
                      holdout_custodian={"fixture-2"}, inference_approval=set())
        resolve = cli.review.resolve

        def with_roles(args):
            folder, study = resolve(args)
            self.assertTrue(study.synthetic)
            study.role_check = cli.review.ReviewRoles(roster)
            return folder, study

        self.enterContext(patch.object(cli.review, "resolve", with_roles))
        expected = self.book.ballots(self.book.small())["review_roles"]
        self.book.execute("score")
        self.assertEqual((expected["initial_overlap"], expected["adjudicator_overlap"]), (1, 1))
        self.assertIs(expected["count_as_independent_blind_review"], False)
        self.assertEqual(cli.execute(self.args)["review_roles"], expected)
        self.assertEqual(read_json(self.output / "pages.json")["review_roles"], expected)
        self.assertIn("不能据此宣称独立盲审", (self.output / "pages.md").read_text(encoding="utf8"))
        for product in self.output.iterdir():
            self.assertNotIn("fixture-", product.read_text(encoding="utf8").lower())
        self.args.out, self.args.verify = None, self.output
        self.assertEqual(cli.execute(self.args)["review_roles"], expected)
        roster["holdout_custodian"].clear()
        with self.assertRaisesRegex(ValueError, "final_receipt_mismatch"):
            cli.execute(self.args)

    def test_detached_summary_or_altered_cell_cannot_substitute_for_verified_inputs(self):
        self.book.ballots(self.book.small())
        self.book.execute("score")
        plan = read_json(self.book.source / "plan.json")
        repairs = read_jsonl(self.book.source / "repairs.jsonl")
        results = read_jsonl(self.book.score.parent / "final/results.jsonl")
        verified = read_json(self.book.score / "evaluation.json")
        changed = deepcopy(verified)
        changed["cases"][0][analysis.ev.PRIMARY] ^= 1
        with self.assertRaisesRegex(ValueError, "T08 score mismatch"):
            analysis.describe(plan, results, repairs, changed)
        with self.assertRaisesRegex(ValueError, "missing or unplanned answer"):
            analysis.describe(plan, results[:-1], repairs, verified)
        self.args.out = self.book.score / "not-allowed"
        with self.assertRaisesRegex(ValueError, "output_in_existing_batch"):
            cli.execute(self.args)

"""Exercise the private role warning with synthetic T07 ballots only."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_claim_score as fixtures
from app.research import controlled_run as gate
from app.research.claim_blind import ReviewRoles
from scripts import claim_blind as cli


class RoleChecks(unittest.TestCase):
    def setUp(self):
        # Reuse the three-cell synthetic fixture with one disputed claim.
        self.runbook = fixtures.ScoreTests()
        self.runbook.setUp()
        self.addCleanup(self.runbook.doCleanups)
        self.dev = self.runbook.base / "dev"
        self.custody = self.runbook.base / "custody"
        self.dev.mkdir()
        (self.custody / "release").mkdir(parents=True)
        review = dict(scope_hash="test", reviewer_id="dev-lead", development_team_ids=["Dev-One"])
        cli.write(self.dev / "review.json", cli.encode(review))
        cli.write(self.custody / "release/intake.json", cli.encode(
            dict(review_scope="test", review_hash=cli.digest(review))))
        self.sealed = SimpleNamespace(review_scope="test", reviewer_id="Fixture-2",
                                      tables=dict(facts=[dict(reviewer_id="ＦＩＸＴＵＲＥ－０")],
                                                  queries_dev=[dict(reviewer_id="author")]))
        self.roster = self.read_roles()

    def read_roles(self):
        return gate._review_roles(self.sealed, SimpleNamespace(reviewer_ids=["Fixture-0"]),
                                  dict(reviewer_id="operator"), self.dev, self.custody)

    def with_roles(self):
        resolve = cli.resolve

        def instrument(args):
            folder, study = resolve(args)
            self.assertTrue(study.synthetic)
            study.role_check = ReviewRoles(self.roster)
            return folder, study
        self.enterContext(patch.object(cli, "resolve", instrument))

    def test_roles_bound_to_review_and_only_available_on_verify(self):
        self.assertEqual(self.roster["facts_or_dev_questions"], {"author", "fixture-0"})
        self.assertEqual(self.roster["development_team"], {"dev-one"})
        self.assertEqual(self.roster["development_review"], {"dev-lead"})
        self.assertEqual(self.roster["inference_approval"], {"operator"})
        (self.dev / "review.json").write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(gate.AdmissionError, "development_review_changed"):
            self.read_roles()
        for action in ("scope", "run", "resume"):
            with self.assertRaisesRegex(gate.AdmissionError, "roles_only_after_verification"):
                gate.conduct(bundle=None, custody=None, config=None, seal=None, edits=None,
                             model_dir=None, action=action, on_verified_roles=self.fail)

    def test_controlled_entry_uses_verified_roles_only(self):
        args = self.runbook.args
        args.mode, args.source = "controlled", None
        args.bundle, args.custody = self.dev, self.custody
        args.edits, args.seal = self.dev, self.custody

        def handoff(**options):
            self.assertEqual(options["action"], "verify")
            options["on_verified_roles"](self.roster)
            return {}

        with patch.object(gate, "conduct", side_effect=handoff), patch.object(cli, "read_source") as source:
            cli.resolve(args)
            self.assertIsInstance(source.call_args.kwargs["role_check"], ReviewRoles)
        with patch.object(gate, "conduct", return_value={}):
            with self.assertRaisesRegex(ValueError, "controlled_verification_failed"):
                cli.resolve(args)

    def test_prospective_aliases_not_authoritative(self):
        self.with_roles()
        self.runbook.small()
        proposed = self.runbook.base / "roster.json"
        self.runbook.args.file = proposed
        # Synthetic test mode cannot supply a custody directory to resolve().
        with patch.object(cli.intake, "_private", side_effect=lambda p: p or self.custody):
            with self.assertRaisesRegex(ValueError, "private_roster_required"):
                self.runbook.execute("check-roles")
            proposed = self.custody / "roster.json"
            self.runbook.args.file = proposed
            for names in (["one", "ONE"], ["bad alias", "two"], ["two", "THREE"]):
                proposed.write_text(cli.encode(dict(initial=names, adjudicator="three")), encoding="utf8")
                with self.assertRaises(ValueError):
                    self.runbook.execute("check-roles")
            proposed.write_text(cli.encode(dict(initial=["one", "two"], adjudicator=None)), encoding="utf8")
            report = self.runbook.execute("check-roles")
            self.assertTrue(report["prospective_only"])
            self.assertEqual(report["review_roles"]["status"], "manual_verification_required")
            self.assertIsNone(report["review_roles"]["count_as_independent_blind_review"])
            self.assertFalse(self.runbook.folder.exists())

    def test_recompute_from_actual_initial_and_third_on_every_replay(self):
        self.with_roles()
        responses = {}
        run = self.runbook.execute

        def capture(cmd):
            responses[cmd] = run(cmd)
            return responses[cmd]

        self.runbook.execute = capture
        self.runbook.ballots(self.runbook.small())
        self.assertEqual(responses["prepare"]["review_roles"]["status"], "no_ballots_checked")
        initial = responses["compare"]["review_roles"]
        self.assertEqual((initial["initial_checked"], initial["initial_overlap"]), (2, 1))
        self.assertEqual(initial["adjudicator_checked"], 0)
        self.assertEqual(initial["roles"], ["edit_review", "facts_or_dev_questions"])
        self.assertTrue(capture("check")["adjudication"])
        self.runbook.args.file = self.runbook.args.files[0]
        self.assertEqual(run("check")["review_roles"]["initial_overlap"], 1)
        for cmd in ("replay", "score", "verify-score", "support", "verify-support"):
            capture(cmd)
        expected = responses["finalize"]["review_roles"]
        self.assertEqual(expected["adjudicator_overlap"], 1)
        self.assertIn("holdout_custodian", expected["roles"])
        self.assertIs(expected["count_as_independent_blind_review"], False)
        for cmd in ("check", "replay", "score", "verify-score", "support", "verify-support"):
            self.assertEqual(responses[cmd]["review_roles"], expected, cmd)
        self.assertEqual(responses["score"]["valid_n"], 3)
        self.assertEqual(responses["score"]["formal_answer_count"], 0)
        self.assertNotIn("fixture-", cli.encode(responses).lower())
        for html in self.runbook.folder.glob("*.html"):
            self.assertNotIn("fixture-", html.read_text(encoding="utf8").lower())
            self.assertNotIn("holdout_custodian", html.read_text(encoding="utf8"))
        for subdir in ("final", "score-v1", "support-v1"):
            folder = self.runbook.score.parent / subdir
            for md in folder.glob("*.md"):
                self.assertIn("不得据此宣称独立盲审", md.read_text(encoding="utf8"))
            path = folder / "review-roles.json"
            self.assertEqual(cli.ballot(path), expected)
            original = path.read_bytes()
            path.write_text("{}", encoding="utf8")
            with self.subTest(folder=subdir), self.assertRaises(ValueError):
                run("verify-support")
            path.write_bytes(original)
        self.roster["edit_review"].clear()
        with self.assertRaisesRegex(ValueError, "final_receipt_mismatch"):
            run("verify-score")

    def test_all_failures_cannot_certify_review(self):
        self.with_roles()
        self.runbook.small(failed=True)
        for cmd in ("score", "verify-score", "support", "verify-support"):
            info = self.runbook.execute(cmd)["review_roles"]
            self.assertEqual(info["status"], "no_reviewable_answers")
            self.assertIsNone(info["count_as_independent_blind_review"])

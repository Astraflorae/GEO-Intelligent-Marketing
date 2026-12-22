"""Only prewritten fictional T07 labels, never the private rehearsal or a holdout."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, blind, evaluation
from app.research.claim_blind import Study, VERSION
from app.research.evaluation_io import read_json, read_jsonl
from scripts import claim_blind as cli
from scripts.attribute_geo import demo_probe


FIXTURE = ROOT / "research/fixtures/attribution"


def ballot_label(source):
    label = deepcopy(source["labels"])
    label.update(no_claim_reason="", unattached_markers=[])
    for claim in label["claims"]:
        claim.pop("claim_id")
        for link in claim["citations"]:
            link.setdefault("reason", "")
    return label


class ClaimBlindTests(unittest.TestCase):
    def setUp(self):
        probe = demo_probe()
        self.inputs = (read_json(FIXTURE / "plan.json"), probe.audit, probe.contexts,
                       read_jsonl(FIXTURE / "answers.jsonl"))
        self.reviews = {r["probe_id"]: r for r in read_jsonl(FIXTURE / "reviews.jsonl")}
        self.tasks = attribution.build_review_tasks(*self.inputs)
        self.study = Study("synthetic", self.inputs, self.tasks)
        self.plans = self.study.assignments()
        self.sheets = [self.sheet(plan, n) for n, plan in enumerate(self.plans)]
        sandbox = tempfile.TemporaryDirectory(prefix="claim-blind-")
        self.addCleanup(sandbox.cleanup)
        self.folder = Path(sandbox.name).resolve() / "batch"

    def sheet(self, plan, n, pair=None):
        packet = self.study.packet(plan, pair)
        rows = []
        for entry in plan["entries"]:
            pid = self.tasks[entry["index"]]["probe_id"]
            review = self.reviews[pid]
            record = review["decision"] if pair else review["reviews"][n]
            rows.append(dict(code=entry["code"], label=ballot_label(record), reason=record.get("reason", "")))
        return dict(version=VERSION, ticket=packet["ticket"], reviewer=f"fixture-{n+1}",
                    reviewed_at=f"2026-12-16T08:0{n}:00Z", cursor=rows[0]["code"], rows=rows)

    def adjudication(self):
        pair, disputed = self.study.compare(self.plans, self.sheets[::-1])
        plan = blind.allocation(self.study.order_data, disputed, adjudicate=True)
        return pair, plan, self.sheet(plan, 2, pair)

    def test_projection_fresh_codes_hide_all_groups_and_gold(self):
        self.study.validate_assignment(self.plans)
        tickets, codes = set(), set()
        for plan in self.plans:
            packet = self.study.packet(plan)
            self.assertEqual(set(packet), {"ticket", "version", "synthetic", "adjudicate", "tasks"})
            tickets.add(packet["ticket"])
            self.assertTrue(packet["synthetic"])
            self.assertFalse(packet["adjudicate"])
            for item in packet["tasks"]:
                self.assertEqual(set(item), {"code", "question", "answer", "sources", "markers"})
                codes.add(item["code"])
            raw = cli.encode(packet)
            for value in [self.tasks[0]["probe_id"], self.tasks[0]["task_hash"], "weekend-close",
                          "source_urls", "jia-family", "target_merchant_id", "reviewer", "arm"]:
                self.assertNotIn(value, raw)
        self.assertEqual((len(tickets), len(codes)), (2, 6))

    def test_wrong_source_mode_and_assignment_rejected(self):
        for key, value in (("synthetic", False), ("answer", "edited"), ("task_hash", "0" * 64),
                           ("target_document_id", "extra")):
            tasks = deepcopy(self.tasks)
            tasks[0][key] = value
            with self.assertRaises(ValueError):
                Study("synthetic", self.inputs, tasks)
        with self.assertRaises(ValueError):
            Study("controlled", self.inputs, self.tasks)
        with self.assertRaises(ValueError):
            Study("synthetic", self.inputs, self.tasks[:-1])
        with self.assertRaises(ValueError):
            self.study.compare(self.study.assignments(), self.sheets)
        with self.assertRaises(ValueError):
            self.study.validate_assignment([self.plans[0]] * 2)
        self.plans[0]["entries"][1]["index"] = self.plans[0]["entries"][0]["index"]
        with self.assertRaises(ValueError):
            self.study.validate_assignment(self.plans)

    def test_reject_incomplete_forms_wrong_reviewers_and_old_tickets(self):
        for modify in (lambda s: s.update(draft=True), lambda s: s.update(version="dining-review-v1"),
                       lambda s: s.update(reviewer=" "), lambda s: s.update(reviewer="FIXTURE-2"),
                       lambda s: s.update(reviewed_at="2026-12-16T08:00:00"),
                       lambda s: s.update(reviewed_at="9999-01-01T00:00:00Z"),
                       lambda s: s.update(cursor="missing"), lambda s: s["rows"].pop(),
                       lambda s: s["rows"].reverse(), lambda s: s["rows"][0].update(reason="unexpected"),
                       lambda s: s["rows"][0].update(code=s["rows"][1]["code"])):
            sheets = deepcopy(self.sheets)
            modify(sheets[0])
            with self.subTest(modify=modify), self.assertRaises(ValueError):
                self.study.compare(self.plans, sheets)
        repeated = deepcopy(self.sheets[0])
        repeated["reviewer"] = "another"
        with self.assertRaises(ValueError):
            self.study.compare(self.plans, [self.sheets[0], repeated])

    def test_enforce_t07_quotations_evidence_and_unmapped_markers(self):
        for modify in (lambda l: l["mentions"][0].update(merchant_id="not-a-participant"),
                       lambda l: l["claims"][0].update(correct=1),
                       lambda l: l["claims"][0].update(adopted_fact_ids=["extra"]),
                       lambda l: l["claims"][0].update(start=True),
                       lambda l: l["claims"][0].update(quote="unrelated"),
                       lambda l: l["claims"][0].update(citations=[]),
                       lambda l: l["claims"][0].update(reviewer="injected"),
                       lambda l: l.update(unattached_markers=[dict(start=1, reason="test")]),
                       lambda l: l.update(refused=True)):
            sheet = deepcopy(self.sheets[0])
            modify(sheet["rows"][0]["label"])
            with self.assertRaises(ValueError):
                self.study.validate(self.plans[0], sheet)
        for row in self.sheets[0]["rows"]:
            link = row["label"]["claims"][0]["citations"][0]
            saved = deepcopy(link)
            if link["support"] == "unknown":
                link["support"] = "unsupported"
            else:
                link["evidence"][0]["start"] += 1
            with self.assertRaises(ValueError):
                self.study.validate(self.plans[0], self.sheets[0])
            link.update(saved)

    def test_reasoned_refusal_preserves_all_markers(self):
        sheet = self.sheets[0]
        row = sheet["rows"][0]
        start = row["label"]["claims"][0]["citations"][0]["start"]
        row["label"] = dict(refused=True, mentions=[], claims=[], no_claim_reason="测试无主张",
                            unattached_markers=[dict(start=start, reason="测试拒答")])
        # Only exercise structural rules. The software does not infer refusal.
        self.study.validate(self.plans[0], sheet)
        row["label"]["unattached_markers"].clear()
        with self.assertRaises(ValueError):
            self.study.validate(self.plans[0], sheet)

    def test_adjudication_hides_identity_and_free_text(self):
        for sheet in self.sheets:
            for row in sheet["rows"]:
                row["label"]["claims"][0]["citations"][0]["reason"] = "private-note"
        pair, plan, _ = self.adjudication()
        packet = self.study.packet(plan, pair)
        self.assertTrue(packet["adjudicate"])
        self.assertEqual(len(packet["tasks"]), 1)
        self.assertEqual(len(packet["tasks"][0]["opinions"]), 2)
        for hidden in ("private-note", "fixture-", "reviewed_at", "claim_id", self.sheets[0]["ticket"]):
            self.assertNotIn(hidden, cli.encode(packet))

    def test_third_person_required_and_t08_round_trip(self):
        pair, plan, third = self.adjudication()
        for modify in (lambda s: s.update(reviewer="Fixture-2"),
                       lambda s: s["rows"][0].update(reason=""),
                       lambda s: s["rows"][0].update(reason="\u200b"),
                       lambda s: s.update(reviewed_at="2026-12-16T06:00:00Z")):
            wrong = deepcopy(third)
            modify(wrong)
            with self.assertRaises(ValueError):
                self.study.reconcile(pair, plan, wrong)
        with self.assertRaises(ValueError):
            self.study.reconcile(pair, plan, None)
        reviews, report = self.study.reconcile(pair, plan, third)
        self.assertTrue(all(r["kind"] == "synthetic" for r in reviews))
        self.assertEqual(report["summary"]["disagreements"], 1)
        self.assertEqual(report["summary"]["reviewed_n"], 3)
        self.assertEqual(report, attribution.adjudicate(*self.inputs, reviews))
        arms = evaluation.evaluate(self.inputs[0], report["results"], read_jsonl(FIXTURE / "repairs.jsonl"))[
            "groups"][0]["arms"]
        self.assertEqual([arms[k]["metrics"][evaluation.PRIMARY]["numerator"] for k in "ABD"], [0, 0, 1])

    def test_agreement_needs_no_adjudication(self):
        sheet = self.sheet(self.plans[1], 0)
        sheet["reviewer"] = "other"
        pair, disputed = self.study.compare(self.plans, [self.sheets[0], sheet])
        self.assertEqual(disputed, [])
        self.assertEqual(self.study.reconcile(pair, None, None)[1]["summary"]["disagreements"], 0)
        with self.assertRaises(ValueError):
            self.study.reconcile(pair, None, sheet)

    def test_cli_end_to_end_without_network_or_private_inputs(self):
        source = self.folder.parent / "source"
        source.mkdir()
        cli.write(source / "plan.json", cli.encode(self.inputs[0]))
        for key, values in zip(("audit", "contexts", "answers", "review_tasks"), (*self.inputs[1:], self.tasks)):
            cli.write(source / f"{key}.jsonl", "".join(map(cli.encode, values)))
        args = Namespace(mode="synthetic", source=source, batch="fixture", extra_merchants=None, config=None,
                         bundle=None, custody=None, model_dir=None, edits=None, seal=None, command="prepare")
        with patch.object(cli, "ROOT", self.folder.parent):
            self.assertEqual(cli.execute(args)["verified_forms"], 2)
            with self.assertRaises(FileExistsError):
                cli.execute(args)
            folder, study = cli.resolve(args)
            self.assertEqual(study.binding, self.study.binding)
            plans = cli.assignment(folder, study)
            files = []
            for n, plan in enumerate(plans):
                path = folder / f"test-{n}.json"
                cli.write(path, cli.encode(self.sheet(plan, n)))
                files.append(path)
            args.command, args.file = "check", files[0]
            self.assertEqual(cli.execute(args)["valid_rows"], 3)
            args.command, args.files = "compare", files[::-1]
            self.assertEqual(cli.execute(args)["disagreements"], 1)
            pair, plan, _ = cli.initial(folder, study, plans)
            args.file = folder / "test-arbitration.json"
            cli.write(args.file, cli.encode(self.sheet(plan, 2, pair)))
            args.command = "check"
            self.assertEqual(cli.execute(args)["valid_rows"], 1)
            args.command = "finalize"
            final = cli.execute(args)
            args.command = "replay"
            with patch.object(cli, "render", side_effect=AssertionError("changed template")):
                self.assertEqual(cli.execute(args), {**final, "command": "replay"})
            original = read_jsonl(folder / "private/final/reviews.jsonl")
            self.assertEqual(len(original), 3)
            for name in ("private/final/results.jsonl", "private/final/receipt.json", "adjudicate.html",
                         "private/initial.json", "review-1.html", "private/assignment.json"):
                path = folder / name
                raw = path.read_bytes()
                path.write_bytes(raw + b"!")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    cli.execute(args)
                path.write_bytes(raw)
            (source / "review_tasks.jsonl").write_text("", encoding="utf8")
            with self.assertRaises(ValueError):
                cli.execute(args)

    def test_reject_substituted_ledger_changed_inputs_and_unsafe_batch(self):
        args = Namespace(mode="controlled", source=None, batch="x", extra_merchants=None,
                         bundle=None, custody=None, model_dir=None, edits=None, seal=None, config=None)
        with self.assertRaisesRegex(ValueError, "controlled_inputs_required"):
            cli.resolve(args)
        args.batch = "../x"
        with self.assertRaisesRegex(ValueError, "invalid_batch"):
            cli.resolve(args)
        for key in ("bundle", "custody", "seal", "edits"):
            setattr(args, key, self.folder)
        args.batch = "safe"
        with patch("app.research.controlled_run.conduct", side_effect=ValueError("denied")) as verify:
            with self.assertRaisesRegex(ValueError, "controlled_verification_failed"):
                cli.resolve(args)
            self.assertEqual(verify.call_args.kwargs["action"], "verify")
        self.assertFalse(self.folder.exists())

    def test_reject_duplicate_json_keys_and_extra_keys(self):
        path = self.folder.parent / "bad.json"
        cli.write(path, '{"reviewer":"a","reviewer":"b"}')
        with self.assertRaises(ValueError):
            cli.ballot(path)
        plan = deepcopy(self.plans)
        plan[0]["entries"][0]["probe_id"] = "hidden"
        with self.assertRaises(ValueError):
            self.study.validate_assignment(plan)


if __name__ == "__main__":
    unittest.main()

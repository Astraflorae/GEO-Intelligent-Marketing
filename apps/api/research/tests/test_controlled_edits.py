"""Only fictional in-memory outputs. No approval or live execution fixture."""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import controlled_edits as ce, candidates as t05, dataset, patches
from scripts import prepare_geo_candidates as cli


class ControlledEditsTests(unittest.TestCase):
    def setUp(self):
        self.batch = cli.demo_batch()
        self.responses = cli.demo_responses(self.batch)
        self.pending = t05.import_responses(self.batch, self.responses)
        self.start = datetime(2026, 12, 19, tzinfo=UTC)
        self.now = self.start + timedelta(hours=1)
        originals = {r["document_id"]: r["text"] for r in self.batch["originals"]}
        self.controls = {d: dict(should_repair=d == "jia-family", internal_fault=d == "yi-menu") for d in originals}
        self.reviews, self.decisions = [], []
        for row in self.pending:
            doc = row["document_id"]
            cid = row["candidate_id"]
            yes = doc == "jia-family" and row["arm"] == "D"
            if row["status"] == "pending_review":
                self.reviews.append(dict(candidate_id=cid, synthetic=True, supported=True, protected_intact=True,
                                         status="synthetic_accept" if yes else "synthetic_reject", reason="fixture"))
            text = originals[doc]
            if yes:
                text = text.replace(row["delta"]["before"], row["delta"]["after"])
            self.decisions.append(dict(candidate_id=cid, origin="synthetic", reason="fixture", reference="fixture",
                                       reviewed_at=self.start.isoformat(), reviewer_id="fixture",
                                       action="use_candidate" if yes else "retain_original", version_checked=True,
                                       raw_hash=patches._raw(text), version_hash=dataset.text_hash(text),
                                       claims=[dict(claim_id="fixture-fact-1", support="supported")] if yes else [],
                                       effective=yes, wrong_action=False, wrong_entity=False, protected_damage=False))
        self.reviews = t05.record_reviews(self.pending, self.reviews)

    def views(self):
        return ce._views(self.batch, self.pending, self.reviews, self.controls, self.decisions, self.start, self.now)

    def test_retention_and_reverse_compatible_with_t08(self):
        variants, repairs = self.views()
        self.assertEqual(6, len(variants))
        self.assertTrue(all(v["origin"] == "synthetic" for v in variants))
        self.assertTrue(all(r["synthetic"] for r in repairs))
        self.assertEqual(Counter(r["action"] for r in repairs),
                         dict(rejected=3, edit=1, noop=1, internal_fix=1))
        self.assertTrue(all((r["before"] == r["after"]) == (r["action"] != "edit") for r in repairs))

    def test_unreviewed_noop_and_extra_decisions_rejected(self):
        saved = self.decisions.pop()
        with self.assertRaises(ValueError):
            self.views()
        self.decisions.extend([saved, saved])
        with self.assertRaises(ValueError):
            self.views()

    def test_cannot_promote_rejected_or_refused(self):
        for row in self.decisions:
            if row["action"] == "retain_original":
                row["action"] = "use_candidate"
                with self.assertRaises(ValueError):
                    self.views()
                row["action"] = "retain_original"

    def test_semantic_flags_dates_versions_and_reverted_copy(self):
        row = next(d for d in self.decisions if d["action"] == "use_candidate")
        for field, value in (("raw_hash", "0"*64), ("version_hash", "0"*64), ("claims", []),
                             ("claims", [{"claim_id":"fixture-fact-1","support":"unknown"}]),
                             ("reviewed_at", "2026-01-01T01:00:00Z"), ("protected_damage", True),
                             ("wrong_entity", True), ("version_checked", False)):
            saved = row[field]
            row[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.views()
            row[field] = saved
        next(r for r in self.pending if r["arm"] == "D" and "delta" in r)["delta"]["after"] += "!"
        with self.assertRaises(ValueError):
            self.views()

    def test_internal_fault_cannot_be_positive(self):
        self.controls["jia-family"]["internal_fault"] = True
        with self.assertRaises(ValueError):
            self.views()

    def test_frozen_ledger_and_exact_prompt_reconstruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = self.batch
            summary = {k: data[k] for k in ("synthetic", "batch_id", "scope_hash", "approval_hash")}
            summary.update(slots=6, applied=0, model_calls_by_tool=0, requests={"B": 3, "D": 1})
            (folder / "summary.json").write_text(json.dumps(summary), encoding="utf8")
            for key, rows in [("requests_B", data["requests"]["B"]), ("requests_D", data["requests"]["D"]),
                              ("originals", data["originals"]), ("ledger", data["ledger"])]:
                (folder / (key + ".jsonl")).write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
            ce._batch_files(folder, data)
            edited = deepcopy(data)
            edited["requests"]["B"][0]["messages"][0]["content"] += "gold"
            with self.assertRaises(ValueError):
                ce._batch_files(folder, edited)

    def test_fixture_cannot_enter_public_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs.json").write_text(json.dumps({"mode":"synthetic"}), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "controlled_inputs_required"):
                ce.verified_edits({}, root, scope_hash="0"*64)

    def test_execution_times_and_equal_settings(self):
        design = {"controls": {"model_hash":"a"*64, "settings_hash":"b"*64}}
        rows = [dict(r, execution_id=str(i), started_at=self.start.isoformat(), finished_at=self.now.isoformat(),
                     usage_reference="synthetic", **design["controls"]) for i, r in enumerate(self.responses)]
        for r in rows:
            r["usage"].update(input_tokens=10, output_tokens=6, latency_ms=42)
        self.assertEqual(ce._timeline(rows, [], design, self.start, self.now), self.now)
        for k, v in (("settings_hash", "c"*64), ("model_hash", "c"*64), ("execution_id", "1"),
                     ("started_at", (self.start-timedelta(hours=3)).isoformat())):
            faulty = deepcopy(rows)
            faulty[0][k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                ce._timeline(faulty, [], design, self.start, self.now)

    def test_digest_binds_development_scope_and_decision(self):
        a = ce.design_hash("0"*64, self.batch, self.controls)
        self.assertNotEqual(a, ce.design_hash("1"*64, self.batch, self.controls))
        def key():
            return ce.release_hash(a, self.batch, self.controls, self.responses, self.reviews, self.decisions)
        before = key()
        self.decisions[0]["version_hash"] = "a"*64
        self.assertNotEqual(before, key())

    def test_exact_weight_and_condition(self):
        fact = dict(attribute="weight_g", normalized_value=80, unit="g", raw_value="80g", origin="synthetic",
                    condition={"copy_condition":"含电池", "battery_included":True},
                    evidence_span=dict(quote="含电池重量为80g。", offset_unit="unicode_codepoint"))
        atom = dict(attribute="重量", unit="g", normalized_value=80, operator="eq", negated=False, condition="含电池")
        ce._check_atom(fact, atom)
        for altered in ({"condition":"不含电池"}, {"normalized_value":8}, {"unit":"mm"}, {"attribute":"宽度"}):
            with self.assertRaises(ValueError):
                ce._check_atom(fact, {**atom, **altered})
        fact["condition"]["battery_included"] = False
        with self.assertRaises(ValueError):
            ce._check_atom(fact, atom)

    def test_authorization_cannot_predate_capture_or_ambiguous_day(self):
        ce._before_approval({"observed_at": "2026-12-19T00:15:00+08:00"}, self.start)
        with self.assertRaises(ValueError):
            ce._before_approval({"observed_at": "2026-12-19T00:15:00Z"}, self.start)
        with self.assertRaises(ValueError):
            ce._before_approval({"observed_at": "2026-12-18", "observed_at_precision":"date"}, self.start)

    def test_budget_failure_never_becomes_retention(self):
        for field, value in (("input_tokens", None), ("output_tokens", 500), ("cost_cny", 0.01)):
            rows = deepcopy(self.responses)
            rows[0]["usage"][field] = value
            pending = t05.import_responses(self.batch, rows)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "budget reconciliation"):
                t05.record_reviews(pending, [])


if __name__ == "__main__":
    unittest.main()

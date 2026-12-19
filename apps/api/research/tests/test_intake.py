"""Synthetic T01 fixtures only. No real questions, permission documents or snapshots."""
from datetime import UTC, datetime
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import intake as gate, intake_evidence as evidence

spec = importlib.util.spec_from_file_location("test_dataset", ROOT / "research/tests/test_dataset.py")
t01 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t01)
TODAY = datetime(2026, 12, 19, tzinfo=UTC)


def fixture():
    tables, qs = t01.synthetic_release()
    for group in [*tables.values(), qs]:
        for r in group:
            r["origin"] = "synthetic"
    for m in tables["merchants"]:
        m.update(market_segment="fixture", region="CN", official_domains=["fixture.example"],
                 rights=dict(research_use="approved", local_retention="approved", adaptation="approved"))
    for p, d, f, root in zip(*(tables[k] for k in ("products", "documents", "facts", "provenance")), strict=True):
        p["identity_basis"] = "synthetic fixture"
        d.update(page_type="product", full_text_hash=sha256(d["text"].encode()).hexdigest(),
                 http_status=200, capture_method="fixture")
        root.update(content_scope=d["content_scope"], observed_at=d["observed_at"], http_status=200,
                    full_snapshot_stored=True, manual_confirmation="approved", capture_method="fixture",
                    full_text_hash=d["full_text_hash"])
        quote = f["evidence_span"]
        start = d["text"].index(quote)
        f.update(conflict_status="none", evidence_span={"quote": quote, "start": start,
                 "end": start + len(quote), "offset_unit": "unicode_codepoint", "scope": "full_text"})
    for q in qs + tables["queries_dev"]:
        q["constraints"][0]["unit"] = "g"
        q["usage_status"] = "approved"
    for q in qs:
        q["natural_recommendation"] = False
    config = gate.read_json(gate.CONFIG)
    config["goals"].update(target_pages=6, background_pages=30)
    return tables, qs, config


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


class CrossChecks(unittest.TestCase):
    def setUp(self):
        self.tables, self.qs, self.config = fixture()

    def gaps(self):
        return list(evidence.evidence_issues(self.tables, self.qs, self.config, TODAY.date()))

    def test_complete_synthetic_fixture_remains_ineligible_and_unsealed(self):
        self.assertEqual(self.gaps(), [])
        result = gate.inspect(self.tables, self.config, self.qs, TODAY.date())
        self.assertEqual(result["errors"], {})
        self.assertIn("synthetic_record", result["t01_blockers"])
        self.assertFalse(gate._eligible(result, True))
        self.assertFalse(result["generation_allowed"] or result["sealed"])
        self.assertNotIn("Synthetic private", json.dumps(result))

    def test_binding_detects_provenance_and_raw_value_drift(self):
        self.tables["provenance"][0]["document_id"] = self.tables["documents"][1]["document_id"]
        self.tables["provenance"][1]["full_text_hash"] = "1" * 64
        self.tables["products"][0].update(variant="left", identity_basis="")
        self.tables["facts"][0].update(normalized_value=80.01, condition={"variant": "right"},
                                      valid_until="2026-01-01")
        self.assertTrue({"source_root_binding", "snapshot_not_bound", "raw_value_or_unit_unbound",
                         "sku_or_identity_basis_missing", "fact_variant_unresolved", "fact_outside_validity"}
                        <= set(self.gaps()))

    def test_domain_source_capture_and_variant(self):
        self.tables["merchants"][0]["official_domains"] = ["other.example"]
        self.tables["merchants"][0]["rights"]["adaptation"] = "pending"
        self.tables["facts"][0].update(observed_at="2026-12-14", conflict_status="not_assessed")
        self.assertTrue({"fact_capture_mismatch", "fact_conflict_not_cleared", "domain_not_registered",
                         "merchant_rights_not_confirmed"} <= set(self.gaps()))

    def test_units_types_and_unanswerable_conditions(self):
        f = self.tables["facts"][0]
        c = self.qs[0]["constraints"][0]
        self.assertTrue(evidence.compare(c, f))
        self.assertFalse(evidence.compare(dict(c, value=80), f))
        self.assertTrue(evidence.compare(dict(c, operator="between", value=[79, 80]), f))
        for bad in [dict(c, unit="kg"), dict(c, operator="eq", value=True), dict(c, operator="unknown_scope"),
                    dict(c, condition={"receiver_included": False}), dict(c, attribute="dpi_max")]:
            self.assertIsNone(evidence.compare(bad, f))
        self.assertIsNone(evidence.compare(c, dict(f, condition={"approximate": True})))
        self.assertTrue(evidence._check_raw(dict(f, raw_value="0.08kg",
                        evidence_span={"offset_unit": "unicode_codepoint", "quote": "0.08kg"})))
        self.assertFalse(evidence._check_raw(dict(f, raw_value="80g",
                         evidence_span={"offset_unit": "unicode_codepoint", "quote": "约80g"})))

    def test_non_matching_facts_and_missing_conditions_are_not_hard_negatives(self):
        candidates = self.tables["competition"][0]["candidates"]
        self.tables["facts"][12]["normalized_value"] = 95
        self.tables["facts"][2]["condition"] = {"approximate": True}
        self.assertTrue({"satisfying_constraints_unproved", "distractor_without_counterexample"}
                        <= set(self.gaps()))
        candidates.append(dict(candidates[0]))
        self.assertIn("competition_identity_collision", self.gaps())

    def test_raw_measurement_must_be_the_only_complete_reading_in_quote(self):
        f = dict(self.tables["facts"][0], raw_value="80 g", normalized_value=80)
        for quote in ("净重180 g", "净重0.80 g", "净重80 g，毛重90 g", "净重90 g,80 g",
                      "净重1,080 g", "净重70 – 80 g", "净重−80 g"):
            with self.subTest(quote=quote):
                self.assertFalse(evidence._check_raw(dict(f, evidence_span=dict(f["evidence_span"], quote=quote))))
        self.assertTrue(evidence._check_raw(dict(f, evidence_span=dict(f["evidence_span"], quote="净重80 g（含电池）"))))

    def test_exact_capture_ahead_of_utc_calendar_is_not_a_future_day(self):
        self.tables["documents"][0]["observed_at"] = "2026-12-20T01:00:00+08:00"
        self.assertNotIn("future_capture", self.gaps())

    def test_normalized_collisions_hidden_fields_and_stale_competition(self):
        q = self.qs[0]
        q["query_family_id"] = self.tables["queries_dev"][0]["query_family_id"].replace("-", " ")
        q["text"] = "f i x t u r e － ０－０"
        q["constraints"][0]["gold_answer"] = "forbidden"
        self.tables["competition"].pop()
        self.assertTrue({"normalized_question_overlap", "question_identity_hint", "unregistered_question_field",
                         "competition_scope_mismatch"} <= set(self.gaps()))

    def test_holdout_requires_boolean_recommendation_and_zoned_review(self):
        del self.qs[0]["natural_recommendation"]
        self.qs[1].update(natural_recommendation=1, reviewed_at="2026-12-01")
        self.qs[2].update(natural_recommendation="true", reviewed_at="2026-12-01T00:00:00+08:00")
        gaps = self.gaps()
        self.assertEqual(gaps.count("recommendation_preregistration_required"), 3)
        self.assertEqual(gaps.count("question_review_time_invalid"), 1)

    def test_prompt_and_identity_whitespace_must_survive_downstream_checks(self):
        self.qs[0]["text"] += " "
        self.qs[1]["question_id"] += " "
        self.tables["facts"].append(dict(self.tables["facts"][0], fact_id="trailing-space "))
        self.assertTrue({"untrimmed_question", "untrimmed_record_id"} <= set(self.gaps()))

    def test_embedded_labels_and_long_private_identifiers(self):
        self.tables["facts"].append(dict(self.tables["facts"][0], fact_id="internal-evidence-087"))
        for clue in (self.tables["merchants"][0]["merchant_id"], "INTERNAL－evidence ０８７"):
            self.qs[0]["text"] = "需要低延迟鼠标 " + clue
            self.assertIn("question_identity_hint", self.gaps())
        for prompt in ('目标商家：乙', '[arm:D]', '{"target_document_id":"2"}', 'gold_answer = B',
                       "ｆａｃｔ＿ｉｄ：3", "是否推荐？[natural_recommendation=true]"):
            self.qs[0]["text"] = prompt
            with self.subTest(prompt=prompt):
                self.assertIn("embedded_evaluation_label", self.gaps())

    def test_short_keys_in_product_questions_do_not_imply_leak(self):
        self.tables["merchants"].append(dict(self.tables["merchants"][0], merchant_id="2", selected=False))
        self.tables["facts"].append(dict(self.tables["facts"][0], fact_id="BT"))
        self.tables["products"][0].update(model="USB", sku="3")
        self.qs[0]["text"] = "有 2 台设备，USB 3 接收器和 BT 可以共用吗？ARM：Windows 电脑支持吗？"
        self.assertFalse({"embedded_evaluation_label", "question_identity_hint"} & set(self.gaps()))

    def test_missing_target_and_extra_criterion(self):
        for q in self.qs:
            if q["target_document_id"] == "fixture-0-0":
                q["target_document_id"] = "fixture-0-1"
        self.qs[0]["constraints"].append({"attribute": "bluetooth", "operator": "eq", "value": True})
        self.assertTrue({"uncovered_target", "target_constraints_unresolved"} <= set(self.gaps()))

    def test_nested_answer_in_question_metadata_is_not_accepted(self):
        self.qs[0]["constraints"][0]["condition"] = {"Gold_Answer": "forbidden"}
        self.assertIn("unregistered_question_field", self.gaps())

    def test_versions_are_bound_even_when_logical_hash_ignores_observation_date(self):
        before = gate.scope(self.tables, self.config)
        self.tables["documents"][0]["observed_at"] = "2026-12-16T00:00:00Z"
        self.assertNotEqual(before, gate.scope(self.tables, self.config))
        self.config["generation_enabled"] = True
        with self.assertRaises(ValueError):
            gate.inspect(self.tables, self.config, self.qs, TODAY.date())


class PrivateIO(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name).resolve()
        self.t, _, self.config = fixture()

    def test_bytes_version_check_and_missing_proof(self):
        (self.dir / "snapshots").mkdir()
        data = b"synthetic\r\nfixture"
        digest = sha256(data).hexdigest()
        path = self.dir / "snapshots" / (digest + ".txt")
        path.write_bytes(data)
        self.assertEqual(gate._private_blob(self.dir, "snapshots", digest, ".txt"), data)
        path.write_bytes(data.replace(b"\r", b""))
        with self.assertRaisesRegex(ValueError, "blob_hash_mismatch"):
            gate._private_blob(self.dir, "snapshots", digest, ".txt")
        with self.assertRaises(FileNotFoundError):
            gate._private_blob(self.dir, "proofs", digest, ".bin")
        with self.assertRaises(ValueError):
            gate._private_blob(self.dir, "proofs", "../other", ".bin")

    def test_synthetic_material_cannot_enter_real_intake(self):
        for d in self.t["documents"]:
            del d["text"]
        folder = self.dir / "meta"
        gate._export(folder, self.t, {"records_hash": gate.canonical_hash(self.t), "synthetic": True})
        self.assertEqual(gate.stage(folder, binding="permissions")["approved"], False)
        with patch.object(gate, "_private_blob", side_effect=AssertionError("unexpected source read")):
            with self.assertRaises(gate.IntakeError):
                gate.stage(folder, out=self.dir / "not-created")
        self.assertFalse((self.dir / "not-created").exists())
        with self.assertRaisesRegex(ValueError, "fresh_output_required"):
            gate._export(folder, self.t, {})

    def test_seven_table_round_trip_preserves_versions_without_private_questions(self):
        out = self.dir / "staging"
        gate._export(out, self.t, {"records_hash": gate.canonical_hash(self.t), "synthetic": True})
        reread = gate.dataset.load_dataset(out)
        self.assertEqual(self.t, reread)
        self.assertEqual(len(list(out.glob("*.jsonl"))), 7)
        self.assertTrue(all("Synthetic private question" not in p.read_text(encoding="utf-8")
                            for p in out.iterdir()))
        self.assertFalse(gate.dataset.validate_dataset(reread)["research_ready"])

    def test_incomplete_ledger_blocks_without_source_reads(self):
        (self.dir / "permissions.jsonl").write_text("", encoding="utf-8")
        with patch.object(gate, "_private_blob", side_effect=AssertionError("unexpected file read")):
            with self.assertRaisesRegex(ValueError, "permission_coverage"):
                gate._grants(self.dir, self.t, self.config, TODAY)

    def test_permission_scope_and_lifetime_before_any_snapshot(self):
        doc = self.t["documents"][0]
        doc["rights"]["redistribution"] = "not_authorized"
        t = {"documents": [doc]}
        g = dict(origin="synthetic", document_id=doc["document_id"], rights=doc["rights"], reference="fixture",
                 scope_hash=gate.scope(t, self.config), capture_authorized=True, access_method="fixture",
                 reviewer_id="synthetic", valid_from="2026-01-01T00:00:00Z", valid_until="2027-01-01T00:00:00Z",
                 reviewed_at="2026-12-01T00:00:00Z")
        with patch.object(gate, "_private_blob", side_effect=AssertionError("unexpected source read")):
            for delta, code in [({"scope_hash": "0" * 64}, "permission_scope"),
                                ({"rights": {}}, "permission_scope"),
                                ({"capture_authorized": False}, "permission_scope"),
                                ({"valid_until": TODAY.isoformat()}, "permission_time"),
                                ({"valid_from": "2026-12-16T00:00:00Z"}, "capture_time_unconfirmed"),
                                ({}, "documented_permission_required")]:
                write(self.dir / "permissions.jsonl", {**g, **delta})
                with self.assertRaisesRegex(gate.IntakeError, code):
                    gate._grants(self.dir, t, self.config, TODAY)

    def test_capture_grant_boundaries_and_unknown_day_offset(self):
        start = gate._instant("2026-12-15T00:00:00Z")
        end = gate._instant("2026-12-20T00:00:00Z")
        def check(value, precision="instant"):
            gate._check_capture_time(dict(observed_at=value, observed_at_precision=precision), start, end, TODAY)
        check("2026-12-15T08:00:00+08:00")
        check("2026-12-19T00:00:00Z")
        check("2026-12-16", "date")
        for value in ("2026-12-15T07:59:59+08:00", "2026-12-19T00:00:01Z", "2026-12-20T00:00:00Z"):
            with self.assertRaisesRegex(gate.IntakeError, "capture_time_unconfirmed"):
                check(value)
        for value in ("2026-12-15", "2026-12-18", "2026-12-20"):
            with self.assertRaisesRegex(gate.IntakeError, "capture_time_unconfirmed"):
                check(value, "date")

    def test_declared_development_question_and_fact_reviewers_cannot_self_certify(self):
        self.t["queries_dev"][0]["reviewer_id"] = "Ｄｅｖ01"
        excluded = gate._development_reviewers(self.t)
        path = self.dir / "synthetic.json"
        for reviewer in ("dev01", "synthetic_only"):
            write(path, dict(origin="synthetic", scope_hash="fixture", independent=True, reviewer_id=reviewer,
                             approved=True, reference="fixture", reviewed_at="2026-12-01T00:00:00Z",
                             no_training_exposure=True, no_ranking_based_selection=True))
            with self.assertRaisesRegex(gate.IntakeError, "custody_not_independent"):
                gate._attest(path, "fixture", TODAY, private=True, excluded=excluded)
        for malformed in (" dev01 ", "de\u200bv01", None):
            self.t["facts"][0]["reviewer_id"] = malformed
            with self.assertRaisesRegex(gate.IntakeError, "invalid_reviewer_id"):
                gate._development_reviewers(self.t)

    def test_reviewer_identity_and_attestation(self):
        path = self.dir / "synthetic.json"
        fake = dict(origin="synthetic", scope_hash="fixture", independent=True, reviewer_id="Dev",
                    approved=True, reference="fixture", reviewed_at="2026-12-01T00:00:00Z",
                    no_training_exposure=True, no_ranking_based_selection=True)
        write(path, fake)
        for key, excluded, code in [("other", [], "review_scope"), ("fixture", ["dev"], "custody_not_independent"),
                                    ("fixture", [], "manual_review_required")]:
            with self.assertRaisesRegex(gate.IntakeError, code):
                gate._attest(path, key, TODAY, private=True, excluded=excluded)

    def test_custody_review_cannot_predate_development_or_questions(self):
        path = self.dir / "synthetic.json"
        write(path, dict(origin="synthetic", scope_hash="fixture", independent=True, reviewer_id="test",
                         approved=True, reference="fixture", reviewed_at="2026-12-01T00:00:00Z",
                         no_training_exposure=True, no_ranking_based_selection=True))
        with self.assertRaisesRegex(gate.IntakeError, "custody_review_order"):
            gate._attest(path, "fixture", TODAY, private=True, not_before=TODAY)

    def test_cli_uses_strict_reader_and_does_not_echo_question_or_path(self):
        (self.dir / "merchants.jsonl").write_text('{"private":1,"private":"sensitive"}', encoding="utf-8")
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(ROOT / "apps/api/scripts/intake_geo.py"),
                              "--bundle", str(self.dir), "--scope", "permissions"],
                             capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["reason"], "invalid_private_input")
        self.assertNotIn("sensitive", run.stdout + run.stderr)
        self.assertNotIn(str(self.dir), run.stdout + run.stderr)

    def test_refuse_repo_and_non_private_paths(self):
        with self.assertRaisesRegex(ValueError, "private_path_required"):
            gate._private(ROOT / "research/datasets")


if __name__ == "__main__":
    unittest.main()

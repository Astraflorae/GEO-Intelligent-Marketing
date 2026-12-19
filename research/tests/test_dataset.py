import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("dataset", ROOT / "apps/api/app/research/dataset.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def synthetic_tables():
    tables = {name: [] for name in d.TABLES}
    tables["merchants"] = [{"merchant_id": "fixture-m", "name": "Fixture", "selected": True}]
    tables["products"] = [{"product_id": "fixture-p", "merchant_id": "fixture-m", "model": "X", "region": "CN", "sku": None}]
    tables["provenance"] = [{"provenance_id": "fixture-root"}]
    tables["documents"] = [{"document_id": "fixture-d", "product_id": "fixture-p", "merchant_id": "fixture-m", "region": "CN",
        "source_url": "https://fixture.example/x", "canonical_url": "https://fixture.example/x", "source_root_id": "fixture-root",
        "observed_at": "2026-12-15T00:00:00Z", "normalized_text_hash": "fixture-hash", "role": "target", "fetch_status": "success",
        "content_status": "readable", "usage_status": "pending", "rights": {"research_use": "pending"}}]
    tables["facts"] = [{"fact_id": "fixture-f", "document_id": "fixture-d", "product_id": "fixture-p", "merchant_id": "fixture-m",
        "model": "X", "sku": None, "region": "CN", "attribute": "weight_g", "raw_value": "0.08kg", "normalized_value": 80,
        "unit": "g", "condition": {"battery_included": True, "approximate": False}, "source_url": "https://fixture.example/x",
        "source_root_id": "fixture-root", "source_hash": "fixture-hash", "evidence_span": "X weighs 80 g including battery",
        "observed_at": "2026-12-15T00:00:00Z", "verification_status": "pending", "conflict_status": "unknown", "usage_status": "pending"}]
    return tables


def synthetic_release():
    """Entirely synthetic in-memory fixtures, never usable as study records."""
    base = synthetic_tables()
    tables = {name: [] for name in d.TABLES}
    holdout = []
    for i in range(3):
        mid = f"fixture-merchant-{i}"
        tables["merchants"].append({"merchant_id": mid, "name": mid, "selected": True})
        for j in range(12):
            token = f"fixture-{i}-{j}"
            url = f"https://fixture.example/{i}/{j}"
            quote = f"{token} weighs {80 + j} g including battery"
            text = f"SYNTHETIC TEST PRODUCT {quote}."
            tables["products"].append(dict(base["products"][0], product_id=token, merchant_id=mid,
                                          identity_status="verified", model=token))
            tables["provenance"].append({"provenance_id": token, "document_id": token, "source_url": url})
            tables["documents"].append(dict(base["documents"][0], document_id=token, product_id=token,
                merchant_id=mid, source_url=url, canonical_url=url, source_root_id=token,
                role="target" if j < 2 else "background", content_scope="full_text", text=text,
                normalized_text_hash=d.text_hash(text), usage_status="approved", review_status="approved",
                rights={"research_use": "approved", "local_retention": "approved", "adaptation": "approved"}))
            tables["facts"].append(dict(base["facts"][0], fact_id=token, document_id=token, product_id=token,
                merchant_id=mid, model=token, source_url=url, source_root_id=token, source_hash=d.text_hash(text),
                evidence_span=quote, raw_value=f"{80 + j} g", normalized_value=80 + j, usage_status="approved",
                reviewer_id="SYNTHETIC_ONLY", verification_status="verified"))
        for j in range(16):
            dev = j >= 10
            target = f"fixture-{i}-{j % 2}"
            qid = f"sample-{i}-{j}"
            q = {"question_id": qid, "text": f"测试开发题{i}-{j}" if dev else f"Synthetic private question {i}-{j}",
                 "split": "dev" if dev else "holdout", "query_family_id": qid, "intent": "fixture",
                 "constraints": [{"attribute": "weight_g", "operator": "lt", "value": 82}],
                 "target_document_id": target, "target_merchant_id": mid, "expected_evidence_ids": [target],
                 "review_status": "approved"}
            (tables["queries_dev"] if dev else holdout).append(q)
            candidates = [{"product_id": f"fixture-{k}-0", "evidence_ids": [f"fixture-{k}-0"],
                           "status": "satisfies", "review_status": "approved"} for k in range(3) if k != i]
            candidates.append({"product_id": f"fixture-{i}-2", "evidence_ids": [f"fixture-{i}-2"],
                               "status": "partial", "review_status": "approved", "role": "hard_distractor"})
            tables["competition"].append({"question_id": qid, "review_status": "approved", "candidates": candidates})
    return tables, holdout


class DatasetTests(unittest.TestCase):
    def codes(self, tables):
        return {code for code, _ in d.validate_dataset(tables)["errors"]}

    def test_empty_page(self):
        self.assertEqual(d.page_status(""), "failed_empty")
        self.assertEqual(d.page_status("Loading..."), "failed_dynamic_shell")

    def test_multiple_urls_same_product(self):
        docs = [{"document_id": "fixture-a", "product_id": "fixture-p"}, {"document_id": "fixture-b", "product_id": "fixture-p"}]
        self.assertEqual(d.product_url_groups(docs), {"fixture-p": ["fixture-a", "fixture-b"]})

    def test_shared_content_keeps_provenance(self):
        docs = [{"document_id": "fixture-a", "normalized_text_hash": "x", "source_root_id": "a"},
                {"document_id": "fixture-b", "normalized_text_hash": "x", "source_root_id": "b"}]
        self.assertEqual(d.duplicate_content_groups(docs), [["fixture-a", "fixture-b"]])
        self.assertEqual(len(docs), 2)
        self.assertNotEqual(docs[0]["source_root_id"], docs[1]["source_root_id"])

    def test_weight_conversion(self):
        self.assertEqual(d.normalize_measurement("0.08", "kg", "weight_g"), 80)
        self.assertEqual(d.normalize_measurement(80000, "mg", "weight_g"), 80)
        with self.assertRaises(ValueError):
            d.normalize_measurement(1, "oz", "weight_g")

    def test_battery_condition_separate(self):
        a = synthetic_tables()["facts"][0]
        b = copy.deepcopy(a)
        b.update(fact_id="fixture-f2", normalized_value=60, condition={"battery_included": False, "approximate": False})
        self.assertEqual(d.conflicting_fact_ids([a, b]), [])
        self.assertEqual(len(d.fact_groups([a, b])), 2)

    def test_unmentioned_unknown(self):
        self.assertIsNone(d.known_value("fixture-p", "linux_support", synthetic_tables()["facts"]))

    def test_models_not_merged(self):
        a = synthetic_tables()["products"][0]
        b = dict(a, model="X2")
        self.assertNotEqual(d.product_key(a), d.product_key(b))
        t = synthetic_tables()
        t["facts"][0]["model"] = "X2"
        self.assertIn("fact_sku_region", self.codes(t))

    def test_region_not_merged(self):
        t = synthetic_tables()
        t["facts"][0]["region"] = "US"
        self.assertIn("fact_sku_region", self.codes(t))
        a = t["products"][0]
        self.assertNotEqual(d.product_key(a), d.product_key(dict(a, region="US")))

    def test_conflict_detected(self):
        t = synthetic_tables()
        b = dict(t["facts"][0], fact_id="fixture-f2", normalized_value=70)
        t["facts"].append(b)
        self.assertEqual(d.conflicting_fact_ids(t["facts"]), ["fixture-f", "fixture-f2"])
        self.assertIn("unmarked_fact_conflict", self.codes(t))

    def test_verified_needs_source(self):
        t = synthetic_tables()
        t["facts"][0].update(verification_status="verified", evidence_span="", reviewer_id=None)
        self.assertIn("unreviewed_verified_fact", self.codes(t))

    def test_question_overlap(self):
        q = {"question_id": "fixture-q", "text": "需要轻便蓝牙鼠标", "query_family_id": "fixture-family"}
        codes = {code for code, _ in d.question_issues([q], [dict(q, question_id="fixture-h")], [])}
        self.assertIn("question_exact_overlap", codes)
        self.assertIn("question_family_overlap", codes)

    def test_bad_competition(self):
        t = synthetic_tables()
        q = {"question_id": "fixture-q", "target_merchant_id": "fixture-m"}
        self.assertEqual(d.competition_issues([], [q], t["products"], t["facts"], t["merchants"]), [("competition_incomplete", "fixture-q")])

    def test_pending_rights_never_approved(self):
        t = synthetic_tables()
        t["documents"][0]["usage_status"] = "approved"
        self.assertIn("rights_false_approval", self.codes(t))
        self.assertFalse(d.validate_dataset(t)["research_ready"])

    def test_retrieval_input_no_hidden_target(self):
        q = {"question_id": "fixture-q", "text": "需要蓝牙鼠标", "target_merchant_id": "secret", "target_document_id": "secret", "gold": "secret", "expected_evidence_ids": ["secret"]}
        self.assertEqual(d.retrieval_input(q), {"question_id": "fixture-q", "text": "需要蓝牙鼠标"})

    def test_wrong_units_and_types(self):
        t = synthetic_tables()
        t["facts"][0].update(unit="kg", normalized_value=True)
        self.assertIn("fact_unit", self.codes(t))
        self.assertIn("fact_value_type", self.codes(t))

    def test_canonical_keeps_variant(self):
        self.assertEqual(d.canonical_url("https://fixture.example/x?sku=1&utm_source=a#top"), "https://fixture.example/x?sku=1")
        self.assertNotEqual(d.canonical_url("https://fixture.example/x?sku=1"), d.canonical_url("https://fixture.example/x?sku=2"))

    def test_date_precision_preserved(self):
        self.assertTrue(d._time_ok("2026-12-15", "date"))
        self.assertFalse(d._time_ok("2026-12-15"))
        self.assertFalse(d._time_ok("2026-02-30", "date"))

    def test_duplicate_question_ids(self):
        q = {"question_id": "fixture-q", "text": "蓝牙鼠标"}
        self.assertIn(("question_duplicate_id", "fixture-q"), d.question_issues([q, q], [], []))

    def test_short_excerpt_hash(self):
        t = synthetic_tables()
        t["documents"][0].update(content_scope="short_excerpt", excerpt="真实短摘录", normalized_text_hash="wrong")
        self.assertIn("excerpt_hash_mismatch", self.codes(t))
        self.assertIn("evidence_excerpt_mismatch", self.codes(t))

    def test_missing_tables_report_blockers(self):
        report = d.validate_dataset({})
        self.assertTrue(report["structurally_valid"])
        self.assertFalse(report["research_ready"])

    def test_holdout_not_forged(self):
        with self.assertRaises(ValueError):
            d.seal_holdout([], synthetic_tables(), "")

    def test_holdout_requires_reviewed_corpus_and_competition(self):
        t, questions = synthetic_release()
        seal = d.seal_holdout(questions, t, "SYNTHETIC_ONLY")
        self.assertEqual(seal["count"], 30)
        self.assertEqual(seal, d.seal_holdout(questions[::-1], t, "SYNTHETIC_ONLY"))
        for table, field, value in (("documents", "rights", {"research_use": "approved"}),
                                    ("products", "identity_status", "pending"),
                                    ("facts", "usage_status", "pending"),
                                    ("facts", "reviewer_id", " "),
                                    ("competition", "review_status", "pending"),
                                    ("queries_dev", "review_status", "pending")):
            changed = copy.deepcopy(t)
            changed[table][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                d.seal_holdout(questions, changed, "SYNTHETIC_ONLY")
        t["competition"][0]["candidates"].pop()
        with self.assertRaises(ValueError):
            d.seal_holdout(questions, t, "SYNTHETIC_ONLY")

    def test_holdout_requires_own_target_evidence_without_leakage(self):
        t, questions = synthetic_release()
        for key, value in (("expected_evidence_ids", []), ("expected_evidence_ids", ["fixture-1-0"]),
                           ("text", "ｆｉｘｔｕｒｅ-merchant-0"), ("gold", "secret"),
                           ("target_document_id", "fixture-0-2"), ("constraints", ["bad"]), ("text", None)):
            changed = [{**questions[0], key: value}, *questions[1:]]
            with self.subTest(key=key), self.assertRaises(ValueError):
                d.seal_holdout(changed, t, "SYNTHETIC_ONLY")
        with self.assertRaises(ValueError):
            d.seal_holdout(questions, t, "  ")

    def test_full_text_identity_span_and_unique_corpus_sizes(self):
        t, questions = synthetic_release()
        doc = t["documents"][2]
        self.assertTrue(d.approved_page(doc))
        self.assertFalse(d.approved_page({**doc, "content_scope": "short_excerpt"}))
        self.assertFalse(d.approved_page({**doc, "usage_status": "pending"}))
        self.assertFalse(d.approved_page({**doc, "origin": "synthetic"}))
        doc["text"] += " changed"
        self.assertIn("full_text_hash_mismatch", self.codes(t))
        t["facts"][0]["evidence_span"] = "invented"
        self.assertIn("evidence_full_text_mismatch", self.codes(t))
        for attr in ("text", "normalized_text_hash"):
            doc[attr] = t["documents"][3][attr]
        report = d.validate_dataset(t, questions)
        self.assertEqual(report["approved_counts"]["background"], 29)
        self.assertIn("corpus_size_incomplete", {code for code, _ in report["blockers"]})

    def test_private_seal_cli_isolated_and_no_overwrite(self):
        t, questions = synthetic_release()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for name, rows in {**t, "private": questions}.items():
                (path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            seal = path / "seal.json"
            cmd = [sys.executable, "-I", str(ROOT / "apps/api/scripts/seal_geo_holdout.py"),
                   "--dataset", tmp, "--input", str(path / "private.jsonl"),
                   "--reviewer-id", "SYNTHETIC_ONLY", "--seal-output", str(seal)]
            run = subprocess.run(cmd, capture_output=True, check=True, text=True)
            self.assertEqual(json.loads(run.stdout)["count"], 30)
            self.assertNotIn("Synthetic private", run.stdout + run.stderr + seal.read_text(encoding="utf-8"))
            initial = seal.read_bytes()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(seal.read_bytes(), initial)
            spec = importlib.util.spec_from_file_location("validator", ROOT / "apps/api/scripts/validate_geo_dataset.py")
            cli = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cli)
            args = SimpleNamespace(dataset=path, config=ROOT / "research/configs/wireless_mouse_v1.json",
                                   holdout=path / "private.jsonl", seal=seal)
            manifest = cli.load_module("manifest")
            self.assertTrue(cli.inspect_inputs(args, d, manifest)[3]["research_ready"])
            # Changing only observation timestamps leaves the historical dataset_hash
            # untouched; the seal must still be invalidated via records_hash.
            data = path / "facts.jsonl"
            data.write_text(data.read_text(encoding="utf-8").replace("2026-12-15", "2026-12-16"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "seal does not match"):
                cli.inspect_inputs(args, d, manifest)


if __name__ == "__main__":
    unittest.main()

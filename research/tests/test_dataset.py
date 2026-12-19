import copy
import importlib.util
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()

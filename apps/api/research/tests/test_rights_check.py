"""No private source files or real attestations are needed by these tests."""
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

API = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(API))
from app.research import intake as gate, rights_check as rights

NOW = datetime(2026, 12, 19, tzinfo=UTC)


class RightsChecks(unittest.TestCase):
    def setUp(self):
        self.tables = gate._tables(gate.DEFAULT)
        self.config = gate.read_json(gate.CONFIG)
        self.page = self.tables["documents"][0]
        self.root = self.tables["provenance"][0]
        self.merchant = self.tables["merchants"][0]

    def test_inventory_is_fixed_and_minimal(self):
        form = rights.candidates()
        self.assertEqual(form["without_pages"], ["双飞燕"])
        self.assertEqual(sum(p["missing_sku"] for p in form["pages"]), 11)
        self.assertEqual(sum(p["pending_facts"] for p in form["pages"]), 45)
        self.assertFalse(form["generation_allowed"])
        self.page["notes"] = ["unreviewed"]
        with patch.object(gate, "_tables", return_value=self.tables):
            with self.assertRaisesRegex(gate.IntakeError, "inventory_changed"):
                rights.candidates()

    def test_domain_must_be_exact_and_typed(self):
        host = "www.rapoo.cn"
        for domains in (host, host + ".example", {host: False}, None, [host + ".example"],
                        [host, 1], [host, ""], ["*.rapoo.cn"], [" " + host], [host, "a/b"]):
            with self.subTest(domains=domains):
                self.merchant["official_domains"] = domains
                self.assertIn("domain_not_registered", list(gate._check_page(self.page, self.root, self.merchant)))
        self.merchant["official_domains"] = [host]
        self.assertNotIn("domain_not_registered", list(gate._check_page(self.page, self.root, self.merchant)))

    def test_matching_but_invalid_snapshot_hash(self):
        for digest in ("bad", 10**63, "0"*64):
            doc = dict(self.page, full_text_hash=digest)
            root = dict(self.root, full_snapshot_stored=True, full_text_hash=digest)
            self.assertEqual("snapshot_not_bound" in list(gate._check_page(doc, root, self.merchant)),
                             digest != "0"*64)

    def test_duplicate_keys_before_any_files(self):
        for name, field in (("merchants", "merchant_id"), ("provenance", "provenance_id"),
                            ("products", "product_id"), ("documents", "document_id")):
            row = self.tables[name][0]
            for value in ("", "\u200b", row[field]):
                table = dict(self.tables)
                table[name] = [{**row, field: value}, *self.tables[name]]
                with self.assertRaises(gate.IntakeError):
                    gate._index(table[name], field)
                with patch.object(gate, "_tables", return_value=table), patch.object(gate, "_grants") as grants:
                    with self.assertRaisesRegex(gate.IntakeError, "metadata_or_source_missing"):
                        gate._import(None, self.config, NOW)
                    grants.assert_not_called()

    def test_product_binding_and_manual_reference(self):
        products = gate._index(self.tables["products"], "product_id")
        self.assertTrue(gate._product_matches(self.page, products))
        for field in ("product_id", "merchant_id", "region"):
            self.assertFalse(gate._product_matches({**self.page, field: "unknown"}, products))
        review = dict(scope_hash="test", reviewer_id="test", reference="\u200b", approved=True,
                      reviewed_at=NOW.isoformat(), origin="manual_review", development_team_ids=["test"])
        with patch.object(gate, "read_json", return_value=review):
            with self.assertRaisesRegex(gate.IntakeError, "review_scope"):
                gate._attest(None, "test", NOW)

    def test_permissions_checked_before_proofs(self):
        # Pure in-memory invalid ledger. No real material, proof or authority.
        docs = [dict(document_id=str(i), rights={"research_use": "approved", "local_retention": "approved",
                     "redistribution": "not_authorized"}, capture_method="test", role="background",
                     observed_at="2026-12-15T00:00:00Z") for i in range(2)]
        scope = gate.scope({"documents": docs}, self.config)
        grants = [dict(document_id=d["document_id"], rights=d["rights"], access_method="test",
                       capture_authorized=True, scope_hash=scope, origin="documented_permission",
                       valid_from="2026-12-01T00:00:00Z", valid_until="2027-01-01T00:00:00Z",
                       reviewed_at="2026-12-16T00:00:00Z", reviewer_id="test", reference="fixture",
                       proof_hash="0"*64) for d in docs]
        for changes in ({"reviewer_id": "\u200b"}, {"reference": "\u200b"}, {"capture_authorized": 1},
                        {"scope_hash": "different"}, {"document_id": "0"}, {"proof_hash": 10**63}, {"valid_until": NOW.isoformat()}):
            rows = [grants[0], {**grants[1], **changes}]
            with patch.object(gate, "read_jsonl", return_value=rows), patch.object(gate, "_member"), \
                    patch.object(gate, "_private_blob") as read:
                with self.assertRaises(gate.IntakeError):
                    gate._grants(None, {"documents": docs}, self.config, NOW)
                read.assert_not_called()

    def test_private_output_is_minimal(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.page["notes"] = ["do-not-print-this"]
            for key, rows in self.tables.items():
                (folder / (key + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows), "utf8")
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", "-S", str(API / "scripts/check_rights.py"),
                   "--bundle", temp]
            with patch.object(gate, "_private_blob", side_effect=AssertionError("no blobs")):
                result = rights.preflight(folder)
            self.assertFalse(result["generation_allowed"] or result["approved"] or result["proof_files_checked"])
            self.assertEqual(result["counts"]["missing_permission_row"], 11)
            proc = subprocess.run(cmd, capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout), result)
            for secret in (temp, "do-not-print-this", self.page["source_url"], self.page["document_id"]):
                self.assertNotIn(secret, (proc.stdout + proc.stderr).decode("utf8"))
            (folder / "permissions.jsonl").write_text('{"document_id":1,"document_id":2}', "utf8")
            proc = subprocess.run(cmd, capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(json.loads(proc.stdout)["reason"], "invalid_input")

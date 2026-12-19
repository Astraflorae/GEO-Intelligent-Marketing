"""Synthetic fixtures only. No source material, model, database or network needed."""

import copy
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import evaluation
from app.research.dataset import text_hash
from app.research.patches import apply_review, propose, rollback
from scripts.probe_geo_bm25 import read_rows
from scripts.probe_geo_patches import run_demo


class PatchTests(unittest.TestCase):
    def setUp(self):
        fixtures = ROOT / "research/fixtures"
        self.page = read_rows(fixtures / "bm25/documents.jsonl")[0]
        self.case = json.loads((fixtures / "patches/cases.json").read_text(encoding="utf-8"))[0]
        self.decision = json.loads((fixtures / "patches/decisions.json").read_text(encoding="utf-8"))[0]

    def proposed(self, case=None):
        return propose(self.page, self.case if case is None else case, synthetic=True)

    def apply(self, proposal, **decision_changes):
        return apply_review(self.page, self.case, proposal, {**self.decision, **decision_changes}, synthetic=True)

    def set_text(self, text):
        self.page["text"] = text
        self.page["normalized_text_hash"] = self.case["parent_hash"] = text_hash(text)
        self.case["raw_parent_hash"] = hashlib.sha256(text.encode()).hexdigest()

    def test_exact_insertion_and_round_trip(self):
        original = copy.deepcopy(self.page)
        proposal = self.proposed()
        self.assertEqual(proposal["action"], "edit")
        self.assertEqual(proposal["review_status"], "pending")
        variant, repair = self.apply(proposal)
        after = variant["text"]
        self.assertEqual(after, original["text"] + "周末儿童餐椅数量为6把。")
        self.assertEqual(self.page, original)
        self.assertEqual(repair["changed_blocks"], 1)
        self.assertEqual(variant["normalized_text_hash"], text_hash(after))
        self.assertEqual(rollback(after, proposal["patch"]["inverse_patch"]), original["text"])
        # Repeat against the identical original produces the same copy.
        self.assertEqual(self.apply(proposal), (variant, repair))
        # Reapplying to that copy cannot append twice.
        self.page.update(text=after, normalized_text_hash=text_hash(after))
        with self.assertRaisesRegex(ValueError, "parent hash"):
            self.apply(proposal)

    def test_rollback_rejects_drift_and_repeated_application(self):
        proposal = self.proposed()
        variant, _ = self.apply(proposal)
        inverse = proposal["patch"]["inverse_patch"]
        for bad in (variant["text"] + " ", self.page["text"]):
            with self.assertRaisesRegex(ValueError, "parent drift"):
                rollback(bad, inverse)
        with self.assertRaisesRegex(ValueError, "result drift"):
            rollback(variant["text"], {**inverse, "after": "篡改"})
        with self.assertRaisesRegex(ValueError, "anchor mismatch"):
            rollback(variant["text"], {**inverse, "start": 0})

    def test_authorization_and_review_are_separate(self):
        proposal = self.proposed()
        with self.assertRaisesRegex(ValueError, "not approved"):
            propose(self.page, self.case)
        for change in ({"status": "approved"}, {"status": "pending"}, {"proposal_id": "prior-version"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.apply(proposal, **change)
        rejected, repair = self.apply(proposal, status="synthetic_reject")
        self.assertEqual(rejected["text"], self.page["text"])
        self.assertEqual((repair["action"], repair["claims"]), ("rejected", []))

    def test_approval_does_not_survive_tampering(self):
        proposal = self.proposed()
        tampered = copy.deepcopy(proposal)
        tampered["patch"]["after"] += "全城第一。"
        with self.assertRaisesRegex(ValueError, "proposal changed"):
            self.apply(tampered)
        self.case["evidence"]["conflict_status"] = "conflict"
        with self.assertRaisesRegex(ValueError, "proposal changed"):
            self.apply(proposal)

    def test_real_mode_refuses_synthetic_approval_even_after_checks(self):
        # In-memory unit test roles only, never saved as approved records.
        rights = dict(local_retention="approved", research_use="approved", adaptation="approved")
        self.page.update(origin="unit_test", product_id="jia-family", rights=rights, content_scope="full_text",
                         fetch_status="success", content_status="readable", review_status="approved",
                         usage_status="approved")
        self.case.update(origin="unit_test", reviewer_id="fixture", review_status="approved")
        self.case["evidence"].update(origin="unit_test", reviewer_id="fixture", verification_status="verified",
                                     rights=rights, usage_status="approved")
        proposal = propose(self.page, self.case)
        self.assertEqual(proposal["action"], "edit")
        review = {**self.decision, "proposal_id": proposal["proposal_id"]}
        with self.assertRaisesRegex(ValueError, "human decision"):
            apply_review(self.page, self.case, proposal, review)
        review = dict(proposal_id=proposal["proposal_id"], status="approved", reviewer_id="unit-test")
        variant, _ = apply_review(self.page, self.case, proposal, review)
        self.assertEqual(variant["reviewer_id"], "unit-test")
        rights["adaptation"] = "withdrawn"
        with self.assertRaisesRegex(ValueError, "not approved"):
            apply_review(self.page, self.case, proposal, review)

    def test_raw_drift_invisible_to_normalization(self):
        self.page["text"] += " "
        self.assertEqual(text_hash(self.page["text"]), self.case["parent_hash"])
        with self.assertRaisesRegex(ValueError, "parent hash"):
            self.proposed()

    def test_block_ambiguity_and_protected_text(self):
        self.case["protected_claims"].append("并不存在的保护事实")
        with self.assertRaisesRegex(ValueError, "protected"):
            self.proposed()
        self.case["protected_claims"].pop()
        self.set_text(self.page["text"] + self.case["anchor"]["text"])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.proposed()

    def test_preserved_neighbors_links_and_line_breaks(self):
        tail = "\n了解更多 https://jia.test/services\n"
        self.set_text(self.page["text"] + tail)
        proposal = self.proposed()
        variant, _ = self.apply(proposal, proposal_id=proposal["proposal_id"])
        self.assertTrue(variant["text"].endswith(tail))
        self.assertEqual(rollback(variant["text"], proposal["patch"]["inverse_patch"]), self.page["text"])

    def test_cross_entity_conflict_date_or_source_drift_never_edit(self):
        changes = [
            {"product_id": "different-sku"}, {"merchant_id": "yi"}, {"party": "competitor"},
            {"conflict_status": "conflict"}, {"relation": "contradicts"}, {"source_url": "https://yi.test/"},
            {"source_url": self.page["canonical_url"]}, {"valid_from": "2027-01-01"},
            {"valid_until": "2026-12-18"}, {"valid_until": None}, {"source_text": "changed"},
            {"source_hash": "changed"}, {"source_root_id": ""}, {"origin": "unknown"},
        ]
        for change in changes:
            case = copy.deepcopy(self.case)
            case["evidence"].update(change)
            with self.subTest(change=change):
                self.assertEqual(self.proposed(case)["action"], "abstain")

    def test_atom_mismatch_negation_and_boundary(self):
        for change in ({"unit": "台"}, {"operator": "le"}, {"operator": "gt"}, {"normalized_value": True},
                       {"normalized_value": 60}, {"negated": True}, {"condition": "工作日"}, {"unit": None}):
            case = copy.deepcopy(self.case)
            case["atom"].update(change)
            with self.subTest(change=change):
                self.assertEqual(self.proposed(case)["action"], "abstain")
                case["evidence"]["atom"].update(change)
                self.assertEqual(self.proposed(case)["action"], "abstain")

    def test_full_sentence_binding_prevents_omitted_qualifier(self):
        ev = self.case["evidence"]
        quote = ev["evidence_span"]["quote"]
        ev["source_text"] = "不能保证" + quote
        ev["source_hash"] = text_hash(ev["source_text"])
        ev["evidence_span"].update(start=4, end=len(ev["source_text"]))
        self.assertEqual(self.proposed()["reason"], "invalid_span")
        ev["evidence_span"].update(start=0, quote=ev["source_text"])
        self.assertEqual(self.proposed()["action"], "abstain")

    def test_paraphrased_existing_quantity_or_discontinued_service_blocks_insert(self):
        original = self.page["text"]
        for sentence in ("周末提供2把儿童餐椅。", "周末提供６把儿童餐椅。", "周末宝宝椅有六把。",
                         "店里可借用两把高脚椅。", "周六的儿童座椅共计 3 把。",
                         "周末餐椅：六。", "高脚凳已暂停借用。", "该项服务已取消。", "非工作日有2把餐椅。"):
            with self.subTest(sentence=sentence):
                self.set_text(original + sentence)
                result = self.proposed()
                self.assertEqual((result["action"], result["reason"], result["patch"]),
                                 ("abstain", "possible_existing_claim", None))

    def test_disjoint_or_unrelated_quantity_does_not_imply_existing_weekend_count(self):
        original = self.page["text"]
        for sentence in ("工作日提供2把儿童餐椅。", "周一至周五提供六把宝宝椅。", "周末有6把遮阳伞。"):
            with self.subTest(sentence=sentence):
                self.set_text(original + sentence)
                self.assertEqual(self.proposed()["action"], "edit")

    def test_adjacent_qualification_before_or_after_a_valid_sentence(self):
        for left, right in (
            ("以下旧公告已经作废。", ""),
            ("以下仅供参考，需提前预约。\n", ""),
            ("", "以上数量为上周数据，本周维修期间全部暂停借用。"),
            ("", "\n\n仅限开业当天。"),
            ("", "周末提供2把宝宝椅。"),
        ):
            with self.subTest(left=left, right=right):
                case = copy.deepcopy(self.case)
                ev = case["evidence"]
                quote = ev["evidence_span"]["quote"]
                ev["source_text"] = left + quote + right
                ev["source_hash"] = text_hash(ev["source_text"])
                ev["evidence_span"].update(start=len(left), end=len(left) + len(quote))
                result = self.proposed(case)
                self.assertEqual((result["action"], result["reason"], result["patch"]),
                                 ("abstain", "qualified_evidence_context", None))

    def test_present_but_cancelled_site_claim_is_not_already_supported(self):
        self.case["layers"]["site"] = "present"
        quote = self.case["evidence"]["evidence_span"]["quote"]
        self.set_text(self.page["text"] + quote + "此项服务已停用。")
        result = self.proposed()
        self.assertEqual((result["action"], result["reason"]), ("abstain", "qualified_evidence_context"))

    def test_existing_weight_paraphrase_is_not_a_new_claim(self):
        atom = dict(self.case["atom"], attribute="鼠标重量", condition="裸机状态",
                    normalized_value=92, unit="g")
        self.case["atom"] = atom
        quote = f"{atom['condition']}鼠标重量为92g。"
        self.case["evidence"].update(atom=atom, source_text=quote, source_hash=text_hash(quote),
                                     evidence_span=dict(start=0, end=len(quote), quote=quote))
        self.set_text(self.page["text"] + "该型号净重为９０ 克。")
        self.assertEqual(self.proposed()["reason"], "possible_existing_claim")

    def test_missing_information_or_internal_fault(self):
        for layer, reason in (("kb", "extraction_gap"), ("retrieval", "retrieval_gap"), ("context", "context_gap")):
            case = copy.deepcopy(self.case)
            case["layers"][layer] = False
            proposal = self.proposed(case)
            self.assertEqual((proposal["action"], proposal["reason"], proposal["patch"]),
                             ("internal_fix", reason, None))
            case["layers"][layer] = None
            self.assertEqual(self.proposed(case)["action"], "collect")
        del self.case["evidence"]
        self.assertEqual(self.proposed()["action"], "collect")

    def test_demo_bm25_and_pending_evaluation_compatibility(self):
        probe, proposals, variants, pending = run_demo()
        self.assertEqual([p["action"] for p in proposals], ["edit", "internal_fix", "noop"])
        self.assertEqual([p["changed_blocks"] for p in pending], [1, 0, 0])
        self.assertEqual(probe.summary["aa_matches"], 6)
        self.assertEqual(probe.summary["actual_answer_count"], 0)
        self.assertTrue(probe.summary["review_simulated"])
        for proposal, repair in zip(proposals, pending, strict=True):
            doc = repair["target_document_id"]
            versions = {v["arm"]: v["normalized_text_hash"] for v in variants if v["document_id"] == doc}
            versions["A"] = proposal["parent_hash"]
            self.assertTrue(all(a["target_version_hash"] == versions[a["arm"]]
                                for a in probe.audit if a["target_document_id"] == doc))
            # Gold judgments enter only in this in-memory interface test.
            edited = repair["action"] == "edit"
            target = {"versions": versions, "should_repair": edited,
                      "internal_fault": repair["action"] == "internal_fix"}
            with self.assertRaises(ValueError):
                evaluation._repair(repair, target)
            labeled = {**repair, "effective": edited, "wrong_entity": False, "wrong_action": False,
                       "protected_damage": False, "claims": [{**c, "support": "supported"} for c in repair["claims"]]}
            row = evaluation._repair(labeled, target)
            self.assertEqual(row["modification"], proposal["patch"]["edit_ratio"] if edited else 0)

    def test_cli_in_isolation(self):
        raw = subprocess.check_output([sys.executable, "-I", str(ROOT / "apps/api/scripts/probe_geo_patches.py")],
                                      cwd=ROOT / "research", text=True)
        result = json.loads(raw)
        self.assertEqual(result["scope"], "synthetic_engineering")
        self.assertEqual(result["arm_units"], 18)
        self.assertEqual(result["published_pages"], 0)


if __name__ == "__main__":
    unittest.main()

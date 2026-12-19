"""Frozen development inventory and in-memory counterexamples. No model, DB or crawl."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import mouse_coverage as mc


class MouseInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = mc.intake._tables(mc.intake.DEFAULT)
        cls.config = mc.intake.read_json(mc.intake.CONFIG)
        cls.report = mc.build()
        cls.questions = {q["id"]: q for q in cls.report["questions"]}

    def test_frozen_inputs_and_no_inference_or_approval(self):
        result = self.report
        self.assertEqual(result["records_hash"], "4a851f2f1fd09a3baa4b5bd65c30ed19ad1334223f3bbd6858f86482d650f78b")
        self.assertEqual(result["config_hash"], "0dab0a3ab044d947f6f0c065f2a287ae25c73c19820239fd8999c44e06817b06")
        self.assertEqual(result, mc.calculate(self.tables, self.config))
        self.assertEqual(result["evidence"], dict(pages=11, roots=11, spans=30, facts=45))
        self.assertEqual(len(result["products"]), 11)
        self.assertEqual(len(self.questions), 6)
        self.assertEqual(result["formal_answers"], 0)
        self.assertIs(result["permissions_checked"], False)
        self.assertIs(result["generation_allowed"], False)
        self.assertEqual(result["goals"]["merchants"], 3)
        self.assertEqual(result["goals"]["holdout_questions"], 30)

    def test_evidence_or_question_changes_cannot_reuse_the_frozen_review(self):
        changes = [
            ("documents", "title", "补充产品名"),
            ("documents", "content_scope", "full_text"),
            ("facts", "normalized_value", 1),
            ("queries_dev", "split", "holdout"),
            ("queries_dev", "text", "替换问题"),
            ("competition", "candidates", []),
            ("merchants", "selected", True),
            ("products", "model", "替换型号"),
            ("provenance", "full_snapshot_stored", True),
        ]
        for name, field, replacement in changes:
            with self.subTest(table=name, field=field):
                changed = deepcopy(self.tables)
                changed[name][0][field] = replacement
                with self.assertRaisesRegex(ValueError, "candidate snapshot changed"):
                    mc.calculate(changed, self.config)

    def test_config_drift_cannot_silently_change_study_or_allow_inference(self):
        for field in ("goals", "network_allowed", "generation_enabled", "actual_answer_count"):
            with self.subTest(field=field):
                changed = deepcopy(self.config)
                if field == "goals":
                    changed[field]["merchants"] = 2
                else:
                    changed[field] = 1 if field == "actual_answer_count" else True
                with self.assertRaisesRegex(ValueError, "candidate snapshot changed"):
                    mc.calculate(self.tables, changed)

    def test_count_attributes_by_brand_without_treating_facts_as_independent_sources(self):
        matrix = self.report["matrix"]
        self.assertEqual(len(matrix), 13)
        self.assertEqual(set(matrix), set(self.report["attributes"]))
        self.assertEqual(matrix["bluetooth"], dict(rapoo=4, ugreen=0, logitech=1, a4tech=0))
        self.assertEqual(matrix["weight_g"], dict(rapoo=6, ugreen=3, logitech=0, a4tech=0))
        self.assertEqual(matrix["receiver_type"], dict(rapoo=0, ugreen=1, logitech=1, a4tech=0))
        self.assertEqual(sum(sum(row.values()) for row in matrix.values()), 45)
        for field, counts in matrix.items():
            with self.subTest(field=field):
                self.assertEqual(set(counts), {"rapoo", "ugreen", "logitech", "a4tech"})
                self.assertEqual(counts["a4tech"], 0)
                self.assertLessEqual(sum(n > 0 for n in counts.values()), 2)

    def test_targets_are_distinct_from_the_original_candidate_lists(self):
        expected = {
            "dev-bluetooth": ("rapoo-mt760pro-cn", "supported", ["logitech", "rapoo"]),
            "dev-weight-light": ("rapoo-mt550-2025-cn", "supported", ["rapoo"]),
            "dev-weight-included": ("ugreen-mu101-cn", "supported", ["ugreen"]),
            "dev-approximate-weight": ("rapoo-mt760-cn", "supported", ["rapoo"]),
            "dev-receiver-alternative": ("logitech-m650-family-cn", "supported", ["logitech", "rapoo"]),
            "dev-weight-unknown-battery": ("ugreen-mu102-cn", "unresolved", []),
        }
        self.assertEqual(set(self.questions), set(expected))
        for qid, card in self.questions.items():
            with self.subTest(question=qid):
                self.assertEqual((card["target"], card["target_state"], card["field_hits"]), expected[qid])
                self.assertNotIn(card["target"], [p["product"] for p in card["listed"]])
                self.assertEqual(set(card["products"]), set(self.report["products"]))
        light = self.questions["dev-weight-light"]
        self.assertEqual({p for p, s in light["products"].items() if s["state"] == "match"},
                         {"rapoo-mt550-2025-cn", "rapoo-mt560-cn"})
        self.assertEqual(light["listed"], [
            dict(product="rapoo-mt560-cn", ids=["fact-mt560-weight"], role="same_brand_candidate", state="supported"),
            dict(product="ugreen-mu102-cn", ids=["fact-mu102-weight-candidate"],
                 role="possible_hard_distractor", state="unresolved"),
        ])

    def test_four_brand_triples_use_only_eligible_target_questions(self):
        bt, light = "dev-bluetooth", "dev-weight-light"
        included, approx = "dev-weight-included", "dev-approximate-weight"
        scenarios = self.report["scenarios"]
        self.assertEqual(len(scenarios), 4)
        self.assertEqual({frozenset(row["brands"]): set(row["missing"]) for row in scenarios}, {
            frozenset(("rapoo", "ugreen", "logitech")): {bt, light, included, approx},
            frozenset(("rapoo", "ugreen", "a4tech")): {bt, light, included, approx},
            frozenset(("rapoo", "logitech", "a4tech")): {bt, light, approx},
            frozenset(("ugreen", "logitech", "a4tech")): {included},
        })
        for scenario in scenarios:
            self.assertEqual(scenario["fully_matched"], 0)
            for qid, missing in scenario["missing"].items():
                self.assertTrue(missing)
                self.assertEqual(set(missing), set(scenario["brands"]) - set(self.questions[qid]["field_hits"]))

    def test_title_clue_is_locatable_and_does_not_supply_bluetooth_evidence(self):
        docs = {d["document_id"]: d for d in self.tables["documents"]}
        clues = self.report["clues"]
        self.assertEqual(len(clues), 8)
        for clue in clues:
            doc = docs[clue["document_id"]]
            self.assertEqual(clue["source_root_id"], doc["source_root_id"])
            self.assertEqual(clue["product_id"], doc["product_id"])
            self.assertEqual(clue["merchant_id"], doc["merchant_id"])
        clue, = [c for c in clues if c["attribute"] == "bluetooth"]
        self.assertEqual((clue["field"], clue["product_id"]), ("title", "ugreen-mu101-cn"))
        self.assertEqual(docs[clue["document_id"]]["title"][clue["start"]:clue["end"]], "蓝牙")
        card = self.questions["dev-bluetooth"]
        self.assertEqual(card["products"][clue["product_id"]]["state"], "missing")
        self.assertNotIn("ugreen", card["field_hits"])

    def test_disjunction_and_unknown_qualification_never_enter_three_brand_comparisons(self):
        drafts = {d["question_id"]: d for d in self.tables["queries_dev"]}
        alternative = self.questions["dev-receiver-alternative"]
        self.assertIn("或专用USB接收器", alternative["prompt"])
        self.assertEqual(drafts[alternative["id"]]["constraints"], drafts["dev-bluetooth"]["constraints"])
        self.assertEqual(alternative["use"], "先改题")
        self.assertFalse(alternative["comparable"])
        unknown = self.questions["dev-weight-unknown-battery"]
        self.assertEqual(unknown["use"], "只测未知")
        self.assertFalse(unknown["comparable"])
        evidence = {f["attribute"]: f for f in self.tables["facts"] if f["product_id"] == unknown["target"]}
        self.assertEqual(evidence["weight_g"]["normalized_value"], 80)
        self.assertEqual(evidence["weight_g"]["condition"]["battery_included"], "unknown")
        self.assertEqual(evidence["battery_type"]["normalized_value"], "锂电池")
        self.assertEqual(unknown["products"][unknown["target"]]["state"], "unknown")
        self.assertEqual(unknown["listed"], [])
        self.assertEqual(sum(card["comparable"] for card in self.questions.values()), 4)


class ProductConstraintTests(unittest.TestCase):
    def setUp(self):
        tables = mc.intake._tables(mc.intake.DEFAULT)
        self.facts = {f["fact_id"]: f for f in tables["facts"]}
        self.needs = {q["question_id"]: q["constraints"] for q in tables["queries_dev"]}
        self.light = self.needs["dev-weight-light"]
        self.weight = self.facts["fact-mt560-weight"]

    def test_missing_unknown_excluded_and_approximate_are_not_interchangeable(self):
        for qid, fid, expected in [
            ("dev-weight-light", "fact-mt560-weight", "match"),
            ("dev-weight-light", "fact-mt760-mini-weight", "unknown"),
            ("dev-weight-light", "fact-mu102-weight-candidate", "unknown"),
            ("dev-weight-light", "fact-mt760nl-weight", "outside"),
            ("dev-weight-light", "fact-rapoo-mt560-bluetooth", "missing"),
            ("dev-weight-included", "fact-mu101-weight", "match"),
            ("dev-weight-included", "fact-mt760nl-weight", "unknown"),
            ("dev-approximate-weight", "fact-mt760-weight", "match"),
            ("dev-approximate-weight", "fact-mt760-mini-weight", "outside"),
            ("dev-approximate-weight", "fact-mt760nl-weight", "unknown"),
            ("dev-approximate-weight", "fact-mu101-weight", "unknown"),
        ]:
            with self.subTest(question=qid, fact=fid):
                result = mc.inspect_product(self.needs[qid], [self.facts[fid]])
                self.assertEqual(result["state"], expected)

    def test_exact_threshold_units_and_interval_endpoints(self):
        for value, expected in ((89.9, "match"), (90, "outside"), (True, "unknown"), ("unknown", "unknown")):
            sample = dict(self.weight, normalized_value=value)
            self.assertEqual(mc.inspect_product(self.light, [sample])["state"], expected)
        self.assertEqual(mc.inspect_product(self.light, [dict(self.weight, unit="mg")])["state"], "unknown")
        for value, expected in ((94.9, "outside"), (95, "match"), (110, "match"), (110.1, "outside")):
            sample = dict(self.facts["fact-mt760-weight"], normalized_value=value)
            self.assertEqual(mc.inspect_product(self.needs["dev-approximate-weight"], [sample])["state"], expected)

    def test_conflicting_comparable_values_keep_both_ids_and_uncertain_values_separate(self):
        opposite = dict(self.weight, fact_id="opposite", normalized_value=91)
        uncertain = dict(self.weight, fact_id="uncertain", condition={})
        for facts in ([self.weight, opposite, uncertain], [uncertain, opposite, self.weight]):
            result = mc.inspect_product(self.light, facts)
            self.assertEqual(result["state"], "conflict")
            self.assertEqual(result["constraints"], [
                dict(attribute="weight_g", state="conflict", yes=["fact-mt560-weight"],
                     no=["opposite"], uncertain=["uncertain"])
            ])

    def test_incomplete_conjunction_is_never_a_hard_negative(self):
        both = self.light + self.needs["dev-bluetooth"]
        self.assertEqual(mc.inspect_product(both, [])["state"], "missing")
        self.assertEqual(mc.inspect_product(both, [self.weight])["state"], "unknown")
        self.assertEqual(mc.inspect_product(both, [dict(self.weight, normalized_value=100)])["state"], "unknown")
        same_model = self.facts["fact-rapoo-mt560-bluetooth"]
        self.assertEqual(mc.inspect_product(both, [self.weight, same_model])["state"], "match")

    def test_duplicate_and_cross_product_evidence_are_rejected_even_within_one_brand(self):
        with self.assertRaisesRegex(ValueError, "duplicate witness"):
            mc.inspect_product(self.light, [self.weight, dict(self.weight)])
        for fid in ("fact-mt760pro-bluetooth", "fact-m650-bluetooth"):
            with self.subTest(second=fid), self.assertRaisesRegex(ValueError, "one product required"):
                mc.inspect_product(self.light + self.needs["dev-bluetooth"], [self.weight, self.facts[fid]])


if __name__ == "__main__":
    unittest.main()

"""Check constraint semantics against public candidate IDs, never approval or private material."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import intake, intake_evidence as evidence


class MouseConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tables = intake._tables(intake.DEFAULT)
        cls.facts = {f["fact_id"]: f for f in tables["facts"]}
        cls.drafts = {d["id"]: d for d in intake.read_json(
            intake.ROOT / "research/fixtures/mouse_dev_workshop/drafts.json")}
        cls.originals = tables["queries_dev"]

    def test_candidate_matches_are_not_approval(self):
        for q in self.drafts.values():
            with self.subTest(question=q["id"]):
                self.assertEqual(evidence.coverage(q["needs"], q["witness"], self.facts, q["target"]),
                                 "supported")
        unresolved = []
        for q in self.originals:
            ids = q["expected_evidence_ids"]
            owner = self.facts[ids[0]]["product_id"]
            if evidence.coverage(q["constraints"], ids, self.facts, owner) != "supported":
                unresolved.append(q["question_id"])
        self.assertEqual(unresolved, ["dev-weight-unknown-battery"])
        report = intake.candidates()
        self.assertEqual(report["counts"]["queries_dev"], 6)
        self.assertFalse(any(report["approved_counts"].values()))
        self.assertFalse(report["eligible_for_seal_check"] or report["generation_allowed"])

    def test_one_preset_list_may_witness_two_needs_without_claiming_exhaustiveness(self):
        q = self.drafts["n01"]
        first, last = q["needs"]
        other = "fact-rapoo-mt760nl-dpi_steps"
        fact = self.facts[other]
        self.assertTrue(evidence.compare(first, fact))
        self.assertIsNone(evidence.compare(last, fact))
        self.assertEqual(evidence.coverage(q["needs"], [other], self.facts, fact["product_id"]), "unresolved")
        self.assertEqual(evidence.coverage(q["needs"], [other, *q["witness"]], self.facts, q["target"]),
                         "unresolved")
        for f in self.facts.values():
            if f["attribute"] == "dpi_steps":
                for value in f["normalized_value"]:
                    self.assertIs(evidence.compare(dict(first, value=value), f), True)

    def test_preset_scope_and_numbers_required_on_both_sides(self):
        need = self.drafts["n01"]["needs"][0]
        fact = dict(attribute="dpi_steps", condition={"scope": "listed_steps"},
                    normalized_value=[800, 1200], unit="dpi")
        self.assertTrue(evidence.compare(need, fact))
        for change in (dict(condition={}), dict(condition={"scope": "range"}), dict(condition=None),
                       dict(unit=None), dict(unit="g"), dict(attribute="dpi_max")):
            self.assertIsNone(evidence.compare(dict(need, **change), fact))
            self.assertIsNone(evidence.compare(need, dict(fact, **change)))
        for val in (True, 800.0, -1, 0, "800", None, [800]):
            self.assertIsNone(evidence.compare(dict(need, value=val), fact))
            self.assertIsNone(evidence.compare(need, dict(fact, normalized_value=[800, val])))
        for steps in (800, [], [800, 800], "800/1200", [800, 1200.0]):
            self.assertIsNone(evidence.compare(need, dict(fact, normalized_value=steps)))
        for raw in ("800–1200 DPI", "800 / 2400 DPI", "800/1200 Hz", "800/1200", "约800/1200 DPI"):
            self.assertIsNone(evidence.compare(need, dict(fact, raw_value=raw)))
        self.assertIsNone(evidence.compare(dict(need, value=200),
                                           dict(fact, raw_value="1,200 DPI", normalized_value=[1, 200])))
        self.assertIs(evidence.compare(need, dict(fact, raw_value="DPI：800 / 1200")), True)

    def test_cropping_both_span_and_value_does_not_bypass_source_boundaries(self):
        def check(text, value="200 DPI", kind="full_text"):
            start = text.index(value)
            span = dict(offset_unit="unicode_codepoint", quote=value, start=start, end=start+len(value))
            field = "excerpt" if kind == "short_excerpt" else "text"
            fact = dict(attribute="dpi_steps", unit="dpi", condition={"scope": "listed_steps"},
                        normalized_value=[200], raw_value=value, evidence_span=span)
            return evidence._check_raw(fact, {"content_scope": kind, field: text})
        for kind in ("short_excerpt", "full_text"):
            for source in ("1200 DPI", "不支持 200 DPI", "约200 DPI", "1,200 DPI", "100–200 DPI",
                           "800/200 DPI", "200 DPI 至 400 DPI", "200 DPI（已取消）"):
                self.assertFalse(check(source, kind=kind))
            self.assertFalse(check("DPI：200/400", "DPI：200", kind))
            self.assertTrue(check("示例😀\n分辨率：200 DPI；型号待核", kind=kind))

    def test_numeric_suffix_cannot_be_registered_as_a_dpi_preset(self):
        fact = dict(attribute="dpi_steps", unit="dpi", condition={"scope":"listed_steps"},
                    normalized_value=[200], raw_value="200 DPI")
        def bound(quote):
            return evidence._check_raw(dict(fact, evidence_span=dict(offset_unit="unicode_codepoint", quote=quote)))
        self.assertTrue(bound("200 DPI"))
        for text in ("1200 DPI", "100-200 DPI", "1,200 DPI", "约200 DPI", "不支持200 DPI"):
            self.assertFalse(bound(text))
        for row in self.facts.values():
            if row["attribute"] == "dpi_steps":
                self.assertTrue(evidence._check_raw(row))

    def test_named_receiver_or_battery_system_is_not_a_hard_distractor(self):
        for qid, fid in (("n05", "fact-rapoo-mt560-battery_type"),
                         ("n07", "fact-logitech-m650-receiver_type"),
                         ("n08", "fact-ugreen-mu101-battery_type"),
                         ("n11", "fact-ugreen-mu101-battery_type")):
            with self.subTest(question=qid):
                fact = self.facts[fid]
                needs = self.drafts[qid]["needs"]
                self.assertEqual(evidence.coverage(needs, [fid], self.facts, fact["product_id"]), "unresolved")

    def test_only_specific_aliases_or_distinct_plugs_can_resolve_a_label(self):
        for attr, left, right, expected in (
                ("battery_type", "锂电", "锂电池", True),
                ("battery_type", "AA电池（5号电池）", "AA", True),
                ("battery_type", "锂电", "AA", None),
                ("receiver_type", "Type-C", "USB Type-C", True),
                ("receiver_type", "Type-C", "USB-A", False),
                ("receiver_type", "Type-C", "USB", None),
                ("receiver_type", "Type-C", "Logi Bolt USB 接收器", None)):
            for x, y in ((left, right), (right, left)):
                q = dict(attribute=attr, operator="eq", value=x)
                f = dict(attribute=attr, normalized_value=y)
                self.assertIs(evidence.compare(q, f), expected)
                self.assertIsNone(evidence.compare(q, dict(f, unit="dpi")))
                self.assertIsNone(evidence.compare(dict(q, condition={"variant": "one"}), f))
                self.assertIsNone(evidence.compare(dict(q, attribute="charging_interface"), f))

    def test_upper_limit_does_not_prove_an_actual_device_count(self):
        q = self.drafts["n04"]["needs"][1]
        f = self.facts["fact-rapoo-mt760nl-connected_device_count"]
        self.assertIs(evidence.compare(q, f), True)
        exact = dict(q, condition={"count_semantics": "switchable_devices"})
        for op, val in (("eq", 7), ("gte", 5), ("known", None), ("lt", 4)):
            self.assertIsNone(evidence.compare(dict(exact, operator=op, value=val), f))
        for op, val in (("eq", 8), ("gt", 7), ("gte", 8)):
            self.assertIs(evidence.compare(dict(exact, operator=op, value=val), f), False)
        for condition in ({}, {"count_semantics": "simultaneous_control"},
                          {"count_semantics": "switchable_devices", "bound": "at_least"}):
            self.assertIsNone(evidence.compare(dict(q, condition=condition), f))
        for invalid in (True, 7.0, -2, 0, "7"):
            self.assertIsNone(evidence.compare(dict(q, value=invalid), f))
            self.assertIsNone(evidence.compare(q, dict(f, normalized_value=invalid)))
        unbounded = dict(f, condition=exact["condition"])
        self.assertIsNone(evidence.compare(q, unbounded))
        self.assertIs(evidence.compare(exact, unbounded), True)

"""Check both counterfactuals independently of the frozen study intake."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import mouse_draft_rules as rules
from app.research.manifest import canonical_hash


def sample(key, value, fid="one", **conditions):
    return dict(product_id="test", fact_id=fid, attribute=key, normalized_value=value, condition=conditions)


def weight(flag, fid="w", value=80):
    return dict(sample("weight_g", value, fid, battery_included=flag, approximate=False, weight_basis="net"), unit="g")


class DraftSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = rules.build()
        cls.link = cls.result["snapshot"][rules.LINK]
        cls.mass = cls.result["snapshot"][rules.WEIGHT]

    def test_frozen_gate_precedes_hypotheticals_and_never_updates_inputs(self):
        source = rules.coverage.intake
        tables, config = source._tables(source.DEFAULT), source.read_json(source.CONFIG)
        original = deepcopy((tables, config))
        self.assertEqual(self.result, rules.calculate(tables, config))
        self.assertEqual((tables, config), original)
        for section, item, replacement in (("facts", "normalized_value", 80), ("queries_dev", "split", "holdout")):
            changed = deepcopy(tables)
            changed[section][0][item] = replacement
            with self.assertRaisesRegex(ValueError, "candidate snapshot changed"):
                rules.calculate(changed, config)
        with self.assertRaisesRegex(ValueError, "candidate snapshot changed"):
            rules.calculate(tables, dict(config, generation_enabled=True))

    def test_cli_only_emits_diagnostics_and_replayable_identifiers(self):
        result = json.loads(subprocess.check_output(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(Path(rules.__file__).resolve())]))
        self.assertEqual(result, self.result)
        self.assertEqual(result.pop("result_hash"), canonical_hash(result))
        self.assertTrue(result["development_only"])
        self.assertFalse(result["permissions_checked"] or result["generation_allowed"])
        self.assertEqual(result["formal_answers"], 0)
        encoded = json.dumps(result, ensure_ascii=False)
        for forbidden in ("http", "raw_value", "normalized_value", "evidence_span", "excerpt", "quote", "prompt"):
            self.assertNotIn(forbidden, encoded)
        self.assertTrue(encoded.isascii())

    def test_candidate_or_is_not_complete_enumeration(self):
        old = self.link["target"]
        self.assertEqual(old, dict(product="logitech-m650-family-cn", listed_evidence_state="supported"))
        self.assertEqual(len(self.link["rows"]), 11)
        self.assertEqual(self.link["counts"], {"old": {"match": 5, "missing": 6},
                                               "state": {"match": 5, "unknown": 6}})
        named, strict = self.link["any_supported"], self.link["explicit_boolean_only"]
        self.assertEqual(named["products"], strict["products"])
        self.assertEqual(named["brands"], ["logitech", "rapoo"])
        self.assertEqual((named["both_known"], strict["both_known"]), (1, 0))
        m650 = self.link["rows"][old["product"]]
        self.assertEqual(m650["witnesses"]["dedicated_usb"], ["fact-logitech-m650-receiver_type"])
        self.assertEqual(m650["witnesses"]["bluetooth"], ["fact-m650-bluetooth"])
        self.assertEqual(self.link["rows"][rules.M520]["leads"], ["fact-ugreen-m520-receiver_type"])
        self.assertEqual(self.link["rows"]["ugreen-mu101-cn"]["bluetooth"], "unknown")

    def test_battery_separates_absence_from_known_net_mass_and_unknown_scope(self):
        self.assertEqual(set(self.mass["rows"]), set(self.link["rows"]))
        self.assertEqual(self.mass["target"], dict(product=rules.MU102, listed_evidence_state="unresolved"))
        self.assertEqual(self.mass["counts"], {
            "old": {"missing": 1, "unknown": 10},
            "state": {"missing": 2, "other_value": 4, "unverified_measurement": 4, "unknown": 1},
        })
        target = self.mass["rows"][rules.MU102]
        self.assertEqual(target["witnesses"], ["fact-mu102-weight-candidate"])
        self.assertEqual(target["state"], "unknown")
        self.assertEqual(self.mass["rows"]["ugreen-mu101-cn"]["state"], "unverified_measurement")

    def test_hypothetical_gains_never_leak_into_the_recorded_scope(self):
        conditional = self.result["hypothetical"]
        usb = conditional["m520_dedicated_usb"]
        self.assertEqual(usb["true"]["old"], "missing")
        self.assertEqual(usb["true"]["brands"], ["logitech", "rapoo", "ugreen"])
        self.assertEqual(set(usb["true"]["products"]) - set(self.link["any_supported"]["products"]), {rules.M520})
        self.assertEqual(usb["false"]["state"], "unknown")
        self.assertEqual(self.link["rows"][rules.M520]["state"], "unknown")
        for name, expected in (("true", "included"), ("false", "excluded")):
            extra = conditional["mu102_battery_included"][name]
            self.assertEqual((extra["old"], extra["state"]), ("unknown", expected))
            self.assertEqual(extra["witnesses"], ["hypothetical-net-weight"])

    def test_old_and_new_results_on_constructed_cases(self):
        tests = self.result["synthetic"]
        self.assertEqual({key: (row["old"], row["state"]) for key, row in tests[rules.LINK].items()}, {
            "usb_only": ("outside", "match"), "both_no": ("outside", "outside"),
            "radio_only": ("outside", "unknown"), "connector_only": ("missing", "unknown"),
        })
        self.assertEqual({key: (row["old"], row["state"]) for key, row in tests[rules.WEIGHT].items()}, {
            "included": ("unknown", "included"), "excluded": ("unknown", "excluded"),
            "unspecified": ("unknown", "unknown"),
        })


class DraftLogicTests(unittest.TestCase):
    def test_all_nine_three_valued_or_cases(self):
        for bt in (True, False, None):
            for usb in (True, False, None):
                with self.subTest(bluetooth=bt, dedicated_usb=usb):
                    result = rules.connection([sample("bluetooth", bt), sample("dedicated_usb", usb, "two")])
                    expected = "match" if bt or usb else "outside" if bt is usb is False else "unknown"
                    self.assertEqual(result["state"], expected)
                    self.assertEqual(result["both_known"], bt is not None and usb is not None)

    def test_radio_connectors_and_battery_type_alone_are_inconclusive(self):
        for attr, value in (("wireless_2_4ghz", True), ("receiver_type", "Type-C"),
                            ("receiver_type", "USB"), ("dedicated_usb", 1), ("bluetooth", "false")):
            with self.subTest(attr=attr):
                self.assertEqual(rules.connection([sample(attr, value)])["state"], "unknown")
        for flag in (1, 0, None, "unknown", "true"):
            with self.subTest(flag=flag):
                rows = [weight(flag), sample("battery_type", "test", battery_included=True)]
                self.assertEqual(rules.battery(rows)["state"], "unknown")

    def test_measurements_require_applicable_scope_and_precision(self):
        for invalid in (dict(weight(True), unit="kg"), dict(weight(True), condition={"approximate": False}),
                        dict(weight(True), condition={"approximate": True, "weight_basis": "net"}),
                        dict(weight(True), condition={"approximate": False, "weight_basis": "packed"}),
                        weight(True, value=True), weight(True, value="80"), weight(True, value=float("nan"))):
            self.assertEqual(rules.battery([invalid])["state"], "unverified_measurement")
        self.assertEqual(rules.battery([weight(True, value=79.99)])["state"], "other_value")
        self.assertEqual(rules.battery([sample("battery_type", "test")])["state"], "missing")

    def test_conflicts_hold_the_decision_for_review(self):
        rows = [sample("bluetooth", True), sample("bluetooth", False, "two"), sample("dedicated_usb", True, "three")]
        self.assertEqual(rules.connection(rows)["state"], "conflict")
        self.assertEqual(rules.battery([weight(True), weight(False, "two")])["state"], "conflict")
        self.assertEqual(rules.battery([weight(True), weight(True, "two", 81)])["state"], "conflict")
        gross = dict(weight(False, "two", 95), condition={"weight_basis": "packed", "approximate": False})
        self.assertEqual(rules.battery([weight(True), gross])["state"], "included")

    def test_duplicate_or_mixed_scope_never_supplies_a_missing_branch(self):
        for evaluate in (rules.connection, rules.battery):
            first, second = sample("bluetooth", False), sample("dedicated_usb", True, "two")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                evaluate([first, first])
            for key in ("product_id", "document_id", "sku", "merchant_id", "region"):
                with self.subTest(field=key), self.assertRaisesRegex(ValueError, "mixed product"):
                    evaluate([first, dict(second, **{key: "another"})])


if __name__ == "__main__":
    unittest.main()

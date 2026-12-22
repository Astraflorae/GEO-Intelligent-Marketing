"""Independent checks of paired retrieval ranks, omissions and study separation."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import scope_search as study


class TestScopeSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.replay()

    def test_full_cohorts_recomputed_from_ids(self):
        for split, expected in (("fresh", [36, 33, 52, 39, 61]), ("seen", [36, 42, 59, 48, 71])):
            summary = self.report["summary"][split]
            rows = [row for row in self.report["rows"] if row["split"] == split]
            self.assertEqual((len(rows), len({r["case"] for r in rows})), (96, 16))
            for m, first in zip(study.METHODS, expected, strict=True):
                direct, found, lead, ambiguous = 0, 0, 0, 0
                for row in rows:
                    hits = row["methods"][m]["hits"]
                    for doc in row["documents"]:
                        if not doc["indexed"]:
                            self.assertNotIn(doc["id"], hits)
                            continue
                        if doc["role"] == "target":
                            direct += 1
                            found += doc["id"] in hits
                            lead += doc["id"] in hits[:1]
                        elif doc["role"] == "foil":
                            ambiguous += doc["id"] in hits[:1]
                item = summary["search"][m]
                self.assertEqual((lead, direct, item["visible"], item["absent"]), (first, 96, 80, 16))
                self.assertEqual((lead, direct, found, ambiguous),
                                 (item["first"], item["available"], item["recovered"], item["foil_first"]))

    def test_negative_control_and_misses_remain_in_denominators(self):
        group = self.report["summary"]["fresh"]
        old, new = [group["search"][m] for m in study.VERSIONS]
        for qid in ("c1", "c3", "d1", "d3"):
            self.assertEqual(old["per_case"][qid], new["per_case"][qid])
        self.assertEqual((new["returned_when_absent"], new["foil_first"]), (5, 15))
        self.assertEqual((new["recovered"], group["search"]["hybrid"]["recovered"]), (68, 86))
        self.assertEqual([group["diagnosis"][v]["full"]["strict"] for v in study.VERSIONS], [36, 36])
        self.assertEqual(group["comparison"]["hybrid"]["losses"], 3)
        self.assertEqual(group["comparison"]["prev"]["omitted_one"], [18, 22])
        self.assertEqual(self.report["formal_answers"], 0)

    def test_wrong_owner_late_item_and_changed_fixed_method_rejected(self):
        pair = {v: study.read_json(study.ROOT / "observed" / ("c-" + v + ".json")) for v in study.VERSIONS}
        _, data, _ = study.build("c")
        late = next(k["id"] for k in data["kb"] if k["id"] not in data["index_snapshot"])
        for same_owner in (True, False):
            altered = copy.deepcopy(pair)
            i = next(i for i, q in enumerate(data["questions"]) if (q["merchant"] == late[0]) == same_owner)
            altered["trial"]["search"]["adaptive"][i].update(hits=[late], scores=[1], match_methods=["keyword"])
            with self.assertRaisesRegex(ValueError, "invalid item"):
                study.pair("c", altered)
        for field in ("reason", "scores"):
            altered = copy.deepcopy(pair)
            row = next(r for r in altered["trial"]["search"]["hybrid"] if r["hits"])
            if field == "scores":
                row["scores"][0] += .01
            else:
                row[field] = "changed"
            with self.assertRaisesRegex(ValueError, "fixed rankings"):
                study.pair("c", altered)

    def test_guard_versions_and_evidence_availability(self):
        pair = {v: study.read_json(study.ROOT / "observed" / ("d-" + v + ".json")) for v in study.VERSIONS}
        for field, value in (("sources", {}), ("vector_floor", 0.1), ("vectors_hash", "other"), ("llm_calls", 1)):
            altered = copy.deepcopy(pair)
            altered["trial"]["meta"][field] = value
            with self.assertRaises(ValueError):
                study.pair("d", altered)
        with patch.dict(study.OBSERVED, {"d-trial": "changed"}), self.assertRaisesRegex(ValueError, "saved record"):
            study.replay()
        with self.assertRaisesRegex(ValueError, "incomplete scene"):
            study.summarize(self.report["rows"][:-1])

    def test_post_hoc_does_not_change_or_relabel_the_frozen_result(self):
        new = study.replay(post_check=True)
        self.assertTrue(new["post_check"])
        self.assertFalse(self.report["post_check"])
        for split in ("seen", "fresh"):
            report = new["summary"][split]
            metrics = report["search"]
            self.assertNotIn("prev", metrics)
            self.assertEqual(self.report["summary"][split]["search"]["trial"], metrics["trial"])
            self.assertEqual((metrics["post"]["first"], metrics["post"]["visible"]), (80, 80))
        s = new["summary"]["fresh"]
        self.assertEqual((s["search"]["post"]["recovered"], s["diagnosis"]["post"]["full"]["strict"]), (83, 36))
        self.assertEqual({r["case"] for r in new["rows"] if r["split"] == "fresh"
                          and r["scene"] == "insufficient" and r["methods"]["post"]["hits"]}, {"c4", "d4"})
        with patch.dict(study.OBSERVED, {"d-post": "changed"}), self.assertRaisesRegex(ValueError, "saved record"):
            study.replay(post_check=True)

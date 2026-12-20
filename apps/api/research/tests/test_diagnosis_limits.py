"""Standard-library checks for the post-hoc diagnosis prefix study."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import diagnosis_limits as study


def record():
    return json.loads((study.FIXTURE / "observed.json").read_text(encoding="utf-8"))


class DiagnosisLimitsTest(unittest.TestCase):
    def test_frozen_counts(self):
        results = study.replay(record())
        for k, group in results.items():
            correct = {"1": [27, 25, 22, 19], "2": [28, 27, 24, 20],
                       "3": [28, 27, 24, 20], "8": [28, 28, 24, 20]}
            for m, n in zip(study.bench.METHODS, correct[k], strict=True):
                self.assertEqual(group[m]["diagnosis_accuracy"], study.bench.ratio(n, 28))
                self.assertEqual(group[m]["internal_intervention"], study.bench.ratio(0, 8))
                if k == "8":
                    self.assertFalse(any(group[m]["vs_archive"].values()))
            self.assertEqual(group["no_fact_check"]["wrong_ids"], ["d05", "d09", "d10", "d25", "d28"])
            self.assertEqual(group["no_route"]["missed_ids"], ["d24"] if k == "1" else [])
        self.assertEqual(results["1"]["no_route"]["vs_full"]["verdict"], ["d07", "d24"])
        self.assertEqual(results["8"]["no_route"]["current_drift"]["retrieved"], ["d21"])

    def test_projection_has_no_labels_or_late_rows(self):
        data = study.bench.load_inputs()
        ranking = json.loads((study.FIXTURE / "ranking.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ranking), {"full", "no_graph", "no_route"})
        for rows in ranking.values():
            self.assertTrue(all(set(row) == {"id", "retrieved", "channel"} for row in rows))
        with patch.object(study.bench, "gold_for", side_effect=AssertionError):
            hits = study.frozen(data)
        self.assertEqual(len(hits), 84)
        for _, items in hits.values():
            for h in items:
                self.assertNotIn(h.item_id, {study.bench.uid("c15"), study.bench.uid("b12")})
        self.assertEqual([h.source_kind for h in hits["no_graph", "d02"][1][:2]], ["passage", "item"])

    def test_invalid_resealed_records(self):
        def broken(change, reason):
            r = record()
            change(r)
            r["record_hash"] = study.bench.digest({k: v for k, v in r.items() if k != "record_hash"})
            with self.assertRaisesRegex(ValueError, reason):
                study.replay(r)

        broken(lambda r: r["runs"].pop("2"), "cutoff")
        broken(lambda r: r["runs"]["1"]["no_route"][6].update(retrieved=["b13", "b11"]), "prefix mismatch")
        broken(lambda r: r["current"]["full"][7].update(retrieved=["b12"]), "current ranking")
        broken(lambda r: r["runs"]["1"]["no_graph"][0].update(conflict=True), "supply scan changed")
        broken(lambda r: r["summary"]["1"]["no_route"].update(missed_ids=[]), "summary mismatch")

    def test_avoid_business_db_and_overwrite(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ValueError, "disposable"):
            study.measure()
        with self.assertRaises(FileExistsError):
            study.run_new(study.FIXTURE / "observed.json")

    def test_small_replay_package_both_line_endings(self):
        files = [study.SCRIPT, Path(study.bench.__file__)]
        files.extend(study.FIXTURE / n for n in ("protocol.md", "amendment.md", "ranking.json", "observed.json"))
        files.extend(study.bench.FIXTURE / n for n in ("inputs.json", "gold.json", "combined.json"))
        root = study.SCRIPT.parents[3]
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline), tempfile.TemporaryDirectory() as folder:
                for path in files:
                    dst = Path(folder) / path.relative_to(root)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_text(path.read_text(encoding="utf-8"), encoding="utf-8", newline=newline)
                proc = subprocess.run([sys.executable, "-I", "-B", "-S", "apps/api/scripts/diagnosis_limits.py",
                                       "--replay"], cwd=folder, capture_output=True, text=True, check=True)
                self.assertIn(record()["record_hash"], proc.stdout)
                self.assertIn("1 no_route 25/28", proc.stdout)


if __name__ == "__main__":
    unittest.main()

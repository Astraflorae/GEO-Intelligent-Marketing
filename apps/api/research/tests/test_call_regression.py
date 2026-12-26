"""Do not conflate page-level, question-level, historical or post-hoc outcomes."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import call_regression as cr, call_transfer as ct


class RegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = cr.load()

    def run_folder(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        for name in ("trial", "linked", "wording"):
            ct.save(folder / (name + ".json"), ct.sealed(name))
        ct.save(folder / "scores.json", ct.replay(folder))
        return folder

    def test_replay_cli_and_no_overwrite(self):
        folder = self.run_folder()
        out = folder / "report.md"
        with patch.object(sys, "argv", ["compare", "--run", str(folder), "--out", str(out)]):
            cr.main()
            with self.assertRaises(FileExistsError):
                cr.main()
        report = out.read_text(encoding="utf8")
        self.assertEqual(report, cr.render(self.first, self.first))
        self.assertIn("已见合成开发题回归", report)
        self.assertNotIn("QKP", report)
        self.assertIn("|复测|手填|0|0|0|0|8|0|0|0|0|", report)
        self.assertIn("|复测|0|0|0|32|32|", report)
        self.assertIn("|B03·冲突 u27|检查抽取 → 检查抽取|", report)
        self.assertEqual(sum(map(len, self.first["history"].values())), 72)
        self.assertIn("u01", self.first["history"]["U"])
        self.assertIn(" u01|", report)

    def test_gains_and_losses_can_cancel(self):
        run = deepcopy(self.first)
        conflict = run["rows"][0]
        self.assertEqual(conflict["condition"], "conflict")
        conflict["trial"].update(conflict=True, correct=True)
        conflict["revoked"] = False
        conflict["restored"] = False
        uncertain = next(r for r in run["rows"] if r["condition"] == "ambiguous")
        uncertain["trial"].update(correct=False, propose=True, verdict="missing_site")
        uncertain["hints"]["trial"] = "同源<script>\n|[x](link)"
        report = cr.render(self.first, run)
        self.assertIn("|A01|手填|0 → 1|1 → 0|冲突|存疑|", report)
        self.assertIn("|A01|选取来源|0 → 0|1 → 1|—|—|", report)
        self.assertIn("|复测|手填|1|0|0|1|7|0|0|1|1|", report)
        self.assertIn("|复测|2|0|0|31|31|", report)
        self.assertIn("未达标·误提/达标", report)
        self.assertIn("同源&lt;script&gt;", report)
        self.assertNotIn("[x](link)", report)

    def test_lost_history_and_id_collision(self):
        run = deepcopy(self.first)
        run["history"]["U"]["u01"] = False
        report = cr.render(self.first, run)
        self.assertIn("|U|12|12 → 11|—|u01|", report)
        self.assertIn("|A01|手填|0 → 0|1 → 1|—|—|", report)
        run["rows"].reverse()
        with self.assertRaisesRegex(ValueError, "changed order"):
            cr.render(self.first, run)

    def test_raw_records_and_saved_scores_must_agree(self):
        folder = self.run_folder()
        (folder / "scores.json").write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "saved scores"):
            cr.load(folder)
        (folder / "linked.json").write_text('{"inputs":"tampered"}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "unpaired"):
            cr.load(folder)

"""Reproduce the original negative result, keep the wording probes separate."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.call_view import render
from scripts import call_transfer as ct, call_wording as cw


class CallTransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = ct.replay()
        cls.used, cls.cases, cls.fresh, cls.key = ct.inputs()
        cls.trials = cw.plan()[0]

    def test_original_and_recovery(self):
        r = self.report
        self.assertEqual(r["formal_answers"], 0)
        self.assertEqual((r["changed"], r["manual_diff"]), ([], []))
        self.assertEqual((r["restored"], r["revoked"]), (32, 32))
        self.assertEqual((r["gap_draft_covered"], r["conflict_retained"]), (0, 0))
        self.assertEqual((r["paired"]["win"], r["paired"]["tie"], r["paired"]["loss"]), (0, 8, 0))
        for g in ("a", "b"):
            for row in r["groups"][g].values():
                self.assertEqual(row["by_kind"], dict(gap=0, covered=0, conflict=0, ambiguous=4))
        for row in r["overall"].values():
            self.assertEqual(row["wrong_edit_by_kind"], dict(covered=0, conflict=0, ambiguous=0))
            self.assertEqual((row["plain_holds"], row["knowledge"], row["site"]), (31, 4, 1))
            self.assertEqual((row["clear_complete"], row["complete"]), ([], []))
        self.assertEqual(r["regression"]["known"], dict(dining=12, mouse=12))

    def test_abstention_not_conflict_and_no_credit_for_unsupported_gaps(self):
        d = self.report["cases"][0]["trial"]
        self.assertTrue(ct.correct(d, "ambiguous"))
        self.assertFalse(ct.correct(d, "conflict"))
        self.assertFalse(ct.correct(dict(d, conflict=True, propose=True), "conflict"))
        self.assertFalse(ct.correct(dict(d, verdict="missing_site", knowledge=True), "gap"))
        rows = deepcopy(self.report["cases"])
        for row in rows:
            if row["case"] == "a01" and row["condition"] == "ambiguous":
                row["trial"].update(propose=True, correct=False)
            if row["case"] == "a02" and row["condition"] == "conflict":
                row["trial"].update(conflict=True, correct=True)
        self.assertEqual(ct.summarize(rows, "trial")["wrong_edit_by_kind"]["ambiguous"], 1)
        self.assertEqual(ct.paired(rows)["questions"]["a02"]["gained"], ["conflict"])
        self.assertEqual(ct.paired(rows)["loss"], 1)
        with self.assertRaises(ValueError):
            ct.summarize(rows[:-1], "trial")

    def test_short_id_collision_and_order(self):
        trial = ct.sealed("trial")
        items = self.used + self.fresh
        rows = ct.validate(trial, items, ct.SOURCES[1], prior_count=len(self.used))
        self.assertEqual(len(rows), 104)
        self.assertIn("prior/u01", rows)
        self.assertIn("u01", rows)
        with self.assertRaisesRegex(ValueError, "unexpected item"):
            ct.validate(trial, items, ct.SOURCES[1])
        trial["views"][-1], trial["views"][-2] = trial["views"][-2], trial["views"][-1]
        with self.assertRaises(ValueError):
            ct.validate(trial, items, ct.SOURCES[1], prior_count=len(self.used))

    def test_linked_input_and_source_changes(self):
        for fault in ("revision", "hash", "order"):
            saved = ct.sealed("linked")
            rows = saved["rows"]
            if fault == "revision":
                rows[0]["knowledge"]["revision"] = "wrong"
            elif fault == "hash":
                rows[0]["draft"]["payload_hash"] = rows[0]["original"]["payload_hash"]
            else:
                rows.reverse()
            with self.assertRaises(ValueError):
                ct.linked(saved, self.cases, self.fresh, self.key, saved["sources"])

    def test_probe_counts_and_controls(self):
        probe = self.report["wording"]
        self.assertTrue(probe["post_hoc"])
        self.assertEqual(len(probe["rows"]), 224)
        self.assertEqual([probe["modes"][m]["clear_hits"] for m in cw.MODES], [0, 0, 1, 3, 0, 0, 12, 16])
        self.assertEqual(probe["modes"]["QKP"]["gap_held_overlap"], 8)
        for m, stats in probe["modes"].items():
            self.assertEqual(stats["n_by_kind"]["ambiguous"], 0 if "P" in m else 8)
            self.assertEqual(stats["by_kind"]["ambiguous"], None if "P" in m else 8)
        packet = ct.sealed("wording")
        packet["views"][0]["next_step"] = "changed"
        with self.assertRaisesRegex(ValueError, "control"):
            ct.wording(packet, ct.sealed("trial"))

    def test_safe_standalone_view(self):
        cases = deepcopy(self.cases)
        cases["a01"]["why"] = "</p><script>alert(1)</script>"
        html = render(self.report, cases, self.trials)
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertEqual(html.count("<article "), 8)
        self.assertEqual(html.count("<blockquote>"), 32)
        self.assertEqual(html.count("<td>—</td>"), 4)
        self.assertIn("16/24", html)
        with self.assertRaises(ValueError):
            render(dict(self.report, split="formal"), cases, self.trials[:-1])
        with self.assertRaises(ValueError):
            render(self.report, cases, self.trials[:-1])

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "optional offline browser")
    def test_browser(self):
        from playwright.sync_api import sync_playwright
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        for width in (390, 1440):
            page = browser.new_page(viewport=dict(width=width, height=870))
            page.context.set_offline(True)
            page.set_default_timeout(5000)
            page.set_content(render(self.report, self.cases, self.trials))
            page.locator('nav a[href="#cases"]').click()
            page.locator("#b03 > details > summary").click()
            self.assertEqual(page.locator("blockquote:visible").count(), 4)
            page.locator("#b03 .variants summary").first.click()
            self.assertEqual(page.locator(".variants div:visible p b").count(), 7)
            page.locator('nav a[href="#words"]').click()
            self.assertEqual(page.locator("tbody tr:last-child td:last-child").inner_text(), "16/24")
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.close()

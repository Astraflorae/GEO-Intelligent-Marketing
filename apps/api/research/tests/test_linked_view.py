"""The linked-source viewer consumes verified scores and runs offline."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.linked_view import render
from scripts import linked_review as study


class LinkedViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = study.replay()
        cls.cases = study.case_text()

    def test_raw_material_and_distinct_outcomes(self):
        # Use the same packet twice to test rendering without assuming any gains.
        html = render(self.first, self.first, self.cases)
        self.assertEqual(html.count("<article "), 2)
        self.assertEqual(html.count("<blockquote>"), 24)
        self.assertEqual(html.count("还原 / 撤回审核"), 48)
        self.assertIn("只暂缓、没有指出冲突", html)
        self.assertEqual(html.count("原页仅暂缓 <b>12/12</b>"), 4)
        self.assertIn("首次测试 · 选取", html)
        self.assertIn("看题后复测 · 选取", html)
        for case in self.cases.values():
            for field in ("question", "knowledge", "covered", "gap", "conflict"):
                self.assertIn(case[field], html)

    def test_reject_mixed_groups_and_versions(self):
        for mutation in ("baseline", "id", "condition", "split"):
            changed = deepcopy(self.first)
            row = changed["sectors"]["dining"]["cases"][0]
            if mutation == "baseline":
                row["old"]["correct"] = not row["old"]["correct"]
            elif mutation == "id":
                row["id"] = "other"
            elif mutation == "condition":
                row["condition"] = "unknown"
            else:
                changed["split"] = "formal"
            with self.assertRaises(ValueError):
                render(self.first, changed, self.cases)

    def test_untrusted_text_has_no_markup(self):
        cases = deepcopy(self.cases)
        cases["g01"]["gap"] = "</blockquote><script>alert(1)</script>"
        html = render(self.first, self.first, cases)
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;", html)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "optional offline browser")
    def test_offline_layout_and_opening_questions(self):
        from playwright.sync_api import sync_playwright
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        for width in (390, 1440):
            page = browser.new_page(viewport=dict(width=width, height=844))
            page.context.set_offline(True)
            page.set_content(render(self.first, study.post_hoc(), self.cases))
            self.assertEqual(page.locator("article tbody tr:last-child td:first-of-type").all_text_contents(),
                             ["8 / 12", "12 / 12"])
            for sector in ("dining", "mouse"):
                page.locator(f'nav a[href="#{sector}"]').click()
                summaries = page.locator(f"#{sector} details:not([open]) summary")
                for _ in range(3):
                    summaries.first.click()
                self.assertEqual(page.locator(f"#{sector} blockquote:visible").count(), 12)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.close()

from pathlib import Path
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts import build_pilot_view as view


class TestViewer(unittest.TestCase):
    def test_read_only_document(self):
        source = view.render()
        self.assertIn(view.PIN, source)
        self.assertIn("default-src 'none'", source)
        self.assertNotIn("fetch(", source)
        self.assertEqual(source.count("<article "), 54)
        self.assertEqual(source.count("<section "), 18)
        self.assertEqual(view.highlight("<em>[S2]</em>", {}, set()),
                         '&lt;em&gt;<mark class="miss">[S2]</mark>&lt;/em&gt;')

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt in for real browser verification")
    def test_replay_all_pages(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as driver:
            path = Path(directory) / "test.html"
            path.write_text(view.render(), encoding="utf-8")
            browser = driver.chromium.launch(headless=True, channel="msedge" if os.name == "nt" else None)
            for width in (1440, 390):
                errors = []
                page = browser.new_page(viewport={"width": width, "height": 880})
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
                page.goto(path.as_uri())
                page.set_default_timeout(2500)
                self.assertIn("6把", page.locator("section:visible [data-arm=D] .answer").inner_text())
                for q in view.GUIDE:
                    page.select_option("#question", q)
                    for rep in "123":
                        page.select_option("#repeat", rep)
                        selected = page.locator("section:visible")
                        self.assertEqual(selected.get_attribute("id"), q + "-" + rep)
                        self.assertEqual(selected.locator("article").count(), 3)
                        self.assertEqual(selected.locator("mark.miss").count() > 0, q == "q4")
                        page.click("#toggle")
                        self.assertEqual(selected.locator("details[open]").count(), 3)
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                        page.click("#toggle")
                        self.assertEqual(selected.locator("details[open]").count(), 0)
                self.assertFalse(errors)
                page.close()
            browser.close()

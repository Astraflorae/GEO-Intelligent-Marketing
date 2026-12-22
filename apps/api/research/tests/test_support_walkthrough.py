"""Standalone, entirely synthetic explanation of two citation criteria."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import support_walkthrough as demo


class WalkthroughTests(unittest.TestCase):
    def test_variants_replay_from_one_question(self):
        data = demo.build()
        self.assertEqual((data["mode"], data["formal_answer_count"]), ("synthetic", 0))
        rows = data["cases"]
        self.assertEqual(len({c["scoring_digest"] for c in rows}), 6)
        self.assertEqual([(c["counts"]["primary_n"], c["counts"]["all_supported_n"]) for c in rows],
                         [(1, 1), (1, 1), (1, 0), (1, 0), (0, 0), (1, 1)])
        self.assertEqual([c["counts"]["target_unattached_markers"] for c in rows], [0, 0, 1, 0, 1, 0])
        self.assertEqual([c["unmapped"] for c in rows], [0, 0, 0, 0, 0, 1])
        self.assertEqual(rows[1]["markers"], 2)
        self.assertEqual(rows[1]["counts"]["target_pairs"]["supported"], 1)
        self.assertEqual(rows[3]["counts"]["target_pairs"]["contradicted"], 1)
        self.assertEqual(rows[3]["counts"]["mixed_n"], 1)

    def test_no_overwrite_or_active_content(self):
        dest = Path(self.enterContext(TemporaryDirectory())) / "demo"
        data = demo.export(dest)
        self.assertEqual(json.loads((dest/"counts.json").read_text(encoding="utf8")), demo.build())
        with self.assertRaises(FileExistsError):
            demo.export(dest)
        data["cases"][0]["answer"] = "<script>test()</script>[S2]"
        html = demo.render(data)
        self.assertIn("&lt;script&gt;test()", html)
        self.assertIn("正式样本为 0", html)
        for key in ("<script", "https:", "probe_id", "reviewer_id", "task_hash"):
            self.assertNotIn(key, html)

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "opt-in offline browser test")
    def test_offline_mobile_and_desktop(self):
        from playwright.sync_api import sync_playwright

        dest = Path(self.enterContext(TemporaryDirectory())) / "demo"
        data = demo.export(dest)
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        requests = []
        for width in (390, 1440):
            page = browser.new_page(offline=True, viewport={"width": width, "height": 870}, java_script_enabled=False)
            page.set_default_timeout(3000)
            page.on("request", lambda req: requests.append(req.url) if not req.url.startswith("file:") else None)
            page.goto((dest/"引用核查演示.html").as_uri())
            for i, case in enumerate(data["cases"]):
                page.locator("label span").nth(i).click()
                shown = page.locator("article:visible")
                self.assertEqual(shown.count(), 1)
                self.assertEqual(shown.locator(".answer").text_content(), case["answer"])
                self.assertEqual(shown.locator(".v1").count(),
                                 case["counts"]["primary_n"] + case["counts"]["all_supported_n"])
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.emulate_media(media="print")
            self.assertEqual(page.locator("article:visible").count(), 6)
            page.close()
        self.assertEqual(requests, [])

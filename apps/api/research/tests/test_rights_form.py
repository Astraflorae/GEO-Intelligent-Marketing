"""Check the offline intake task sheet without real reviewer or permission data."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import rights_check, rights_form


class RightsSheet(unittest.TestCase):
    def test_render_offline_metadata_only(self):
        data = rights_check.candidates()
        original = deepcopy(data)
        html = rights_form.render(data)
        self.assertEqual(data, original)
        self.assertEqual(html, rights_form.render(data))
        self.assertIs(data["generation_allowed"], False)
        self.assertEqual(len(data["pages"]), 11)
        self.assertEqual(sum(row["pending_facts"] for row in data["pages"]), 45)
        self.assertIn("connect-src 'none'", html)
        for private in ("excerpt", "raw_value", "reviewer_id", "proof_hash", "holdout_text"):
            self.assertNotIn(f'"{private}"', html)


@unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser test")
class RightsSheetBrowser(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.data = rights_check.candidates()
        path = root / "准入清单.html"
        path.write_bytes(rights_form.render(self.data).encode("utf-8"))
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        self.page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
        self.loc = self.page.locator
        self.page.set_default_timeout(4500)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda msg: self.errors.append(msg.text) if msg.type == "error" else None)
        self.page.on("request", lambda req: self.errors.append(req.url)
                     if not req.url.startswith(("file:", "blob:")) else None)
        self.page.goto(path.as_uri())
        self.page.wait_for_selector("#model option", state="attached")

    def download(self):
        with self.page.expect_download() as event:
            self.loc("#save").click()
        return json.loads(event.value.path().read_bytes())

    def upload(self, data):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        self.loc("#file").set_input_files(dict(name="draft.json", mimeType="application/json",
                                               buffer=raw))

    def test_brands_layout_and_print(self):
        rows = self.data["pages"]
        loc = self.loc
        brands = {row["merchant"] for row in rows}
        self.assertEqual(loc("#brand option").count(), len(brands))
        self.page.evaluate("window.print = () => { window.printRequested = true; }")
        for width, height in [(390, 844), (1440, 960)]:
            self.page.set_viewport_size(dict(width=width, height=height))
            for i in range(len(brands)):
                loc("#brand").select_option(index=i)
                label = loc("#brand option:checked").text_content()
                merchant, = [m for m in brands if m in label]
                selected = [row for row in rows if row["merchant"] == merchant]
                self.assertEqual(set(loc("#model option").evaluate_all("opts => opts.map(o=>Number(o.value))")),
                                 {row["row"] for row in selected})
                for row in selected:
                    loc("#model").select_option(str(row["row"]))
                    self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
                loc("#owner").fill("Demo-23")
                self.page.evaluate("window.printRequested = false")
                loc("#print").click()
                self.page.wait_for_function("window.printRequested === true")
                self.page.emulate_media(media="print")
                self.assertTrue(loc("#brief").is_visible())
                printed = self.page.locator("body").inner_text()
                self.assertIn(merchant, printed)
                self.assertNotIn("Demo-23", printed)
                for other in brands - {merchant}:
                    self.assertNotIn(other, printed)
                for row in selected:
                    self.assertIn(row["model"], printed)
                self.page.emulate_media(media="screen")
        self.assertFalse(self.errors)

    def test_draft_roundtrip_and_bad_import_keeps_edits(self):
        from playwright.sync_api import expect

        loc = self.loc
        row = int(loc("#model").input_value())
        loc("#owner").fill("demo@example")
        loc("#save").click()
        expect(loc("#status")).to_contain_text("代号")
        loc("#owner").fill("Demo-23")
        loc("#next").select_option("identity")
        loc("#pause").check()
        loc("#brand").select_option(index=1)
        expect(loc("#owner")).to_have_value("")
        expect(loc("#pause")).not_to_be_checked()
        raw = self.download()
        self.assertEqual(set(raw), {"scope_hash", "version", "pages"})
        self.assertEqual(raw["scope_hash"], self.data["scope_hash"])
        self.assertEqual(raw["version"], "rights-draft-1")
        self.assertEqual([r["row"] for r in raw["pages"]], [r["row"] for r in self.data["pages"]])
        self.assertIn(dict(row=row, owner="Demo-23", next="identity", paused=True), raw["pages"])
        self.page.reload()
        expect(loc("#owner")).to_have_value("")
        self.upload(raw)
        expect(loc("#status")).to_contain_text("已载入同版草稿")
        expect(loc("#owner")).to_have_value("Demo-23")
        expect(loc("#next")).to_have_value("identity")
        expect(loc("#pause")).to_be_checked()
        loc("#owner").fill("Local-7")
        first, *rest = raw["pages"]
        encoded = json.dumps(raw).encode("utf-8")
        invalid = [dict(raw, scope_hash="0" * 64), dict(raw, version="other"), dict(raw, approved=True),
                   dict(raw, pages=rest), dict(raw, pages=raw["pages"][::-1]), b"not JSON",
                   b'{"version":"fake",' + encoded[1:], b" " * 65536 + encoded]
        for change in [dict(row=rest[0]["row"]), dict(owner="user@invalid.example"),
                       dict(next="approved"), dict(paused=1), dict(rights="approved")]:
            invalid.append(dict(raw, pages=[dict(first, **change), *rest]))
        for obj in invalid:
            self.page.evaluate("document.getElementById('status').textContent = ''")
            self.upload(obj)
            expect(loc("#status")).to_contain_text("草稿无效或版本不匹配")
            expect(loc("#owner")).to_have_value("Local-7")
            expect(loc("#pause")).to_be_checked()
        self.page.once("dialog", lambda dlg: dlg.dismiss())
        self.page.evaluate("document.getElementById('status').textContent = ''")
        self.upload(raw)
        expect(loc("#status")).to_contain_text("已取消")
        expect(loc("#owner")).to_have_value("Local-7")
        self.page.once("dialog", lambda dlg: dlg.accept())
        self.upload(raw)
        expect(loc("#owner")).to_have_value("Demo-23")
        self.assertEqual(raw, self.download())
        self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()

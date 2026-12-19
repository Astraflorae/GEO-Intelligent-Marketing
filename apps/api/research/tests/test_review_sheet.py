"""Offline worksheet checks. Set GEO_REVIEW_BROWSER=1 for the installed Edge/Playwright test."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_review_sheet.py"
SPEC = importlib.util.spec_from_file_location("build_review_sheet", SCRIPT)
sheet = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(sheet)


class SheetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = self.root / "research/datasets/wireless_mouse_v1"
        self.data.mkdir(parents=True)
        for name in sheet.TABLES:
            source = sheet.ROOT / "research/datasets/wireless_mouse_v1" / (name + ".jsonl")
            shutil.copyfile(source, self.data / source.name)
        mocked = patch.object(sheet, "ROOT", self.root)
        mocked.start()
        self.addCleanup(mocked.stop)

    def test_pinned_projection_covers_each_fact_once(self):
        pages = sheet.pages()
        rows = sheet._tables()["facts"]
        facts = {f["id"]: f for p in pages for f in p["facts"]}
        self.assertEqual((len(pages), len(facts)), (11, 45))
        self.assertEqual(len(facts), sum(len(p["facts"]) for p in pages))
        for row in rows:
            fact = facts[row["fact_id"]]
            self.assertEqual(fact["quote"], row["evidence_span"]["quote"])
            self.assertEqual(len(fact["conditions"]), len(row["condition"]))
        self.assertIn("含电池：未知", facts["fact-mt550-weight"]["conditions"])
        self.assertTrue(all(p["license"] and p["risks"] and p["excerpt"] for p in pages))
        self.assertIn("95225", " ".join(next(p["risks"] for p in pages if p["model"] == "M520")))
        self.assertTrue(any(f["value"] == "约 105 g" for f in facts.values()))
        self.assertTrue(any(f["value"] == "至多 7 台" for f in facts.values()))

    def test_changed_table_or_additional_private_text_is_rejected(self):
        path = self.data / "documents.jsonl"
        docs = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
        docs[0]["text"] = "PRIVATE SENTINEL"
        path.write_text("\n".join(map(json.dumps, docs)), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "公开快照"):
            sheet.write_sheet()
        self.assertFalse((self.root / ".local").exists())

    def test_fixed_paths_reproducible_and_no_overwrites(self):
        (self.data / "other.json").write_text("PRIVATE SENTINEL")
        source = {p: p.read_bytes() for p in self.data.iterdir()}
        out = sheet.write_sheet()
        self.assertEqual(out, self.root / ".local/goal/review/wireless_mouse_review.html")
        self.assertEqual(sheet.write_sheet(), out)
        self.assertNotIn("PRIVATE SENTINEL", out.read_text(encoding="utf-8"))
        self.assertEqual(out.read_bytes(), sheet.render().encode())
        self.assertEqual(source, {p: p.read_bytes() for p in self.data.iterdir()})
        out.write_bytes(b"existing file")
        with self.assertRaises(FileExistsError):
            sheet.write_sheet()
        self.assertEqual(out.read_bytes(), b"existing file")
        with self.assertRaises(ValueError):
            sheet._local(self.root / "sub/../outside")

    def test_cli_rejects_arbitrary_input_and_output(self):
        for option in ("--dataset", "--output"):
            result = subprocess.run([sys.executable, "-I", str(SCRIPT), option, str(self.root)],
                                    cwd=self.root, capture_output=True)
            self.assertEqual(result.returncode, 2)

    def test_escape_json_and_only_expected_https_hosts(self):
        attack = {"note": "</script><script>alert(1)</script>& \u2028"}
        safe = sheet._json_script(attack)
        self.assertNotIn("<", safe)
        self.assertEqual(json.loads(safe), attack)
        for url in ("javascript:alert(1)", "https://www.rapoo.cn.attacker.test/",
                    "https://www.rapoo.cn@attacker.test", "http://www.rapoo.cn",
                    "https://www.logitech.com/product", "https://www.rapoo.cn/\n"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                sheet._source("rapoo", url)
        html = sheet.render()
        self.assertIn("connect-src 'none'", html)
        self.assertIn("script-src 'sha256-", html)
        for token in ("innerHTML", "eval(", "localStorage", "fetch(", "XMLHttpRequest", "sendBeacon"):
            self.assertNotIn(token, html)


# Keep the standard-library test suite usable without a browser or third-party packages.
if os.environ.get("GEO_REVIEW_BROWSER") == "1":
    class BrowserTests(unittest.TestCase):
        def test_offline_progress_export_resume_and_validation(self):
            from playwright.sync_api import expect, sync_playwright
            with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
                source = Path(tmp).resolve() / "sheet.html"
                source.write_bytes(sheet.render().encode())
                browser = pw.chromium.launch(channel="msedge", headless=True)
                context = browser.new_context(offline=True, viewport={"width": 1440, "height": 960})
                requests, errors = [], []
                context.on("request", lambda req: requests.append(req.url))
                page = context.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                page.set_default_timeout(3500)
                page.goto(source.as_uri())
                loc = page.locator
                expect(loc("#nav button")).to_have_count(11)
                expect(loc("#count0")).to_have_text("45")
                loc("#save").click()
                expect(loc("#message")).to_contain_text("请填写复核人代号")
                loc("#reviewer").fill("demo-01")
                loc("#facts label").get_by_text("核对过", exact=True).first.click()
                attack = '"><img src=x onerror=alert(1)></script>'
                loc(".comment").first.fill(attack)
                loc("#jump").click()
                expect(loc(".fact").nth(1)).to_be_focused()
                loc("#nav button").nth(7).click()
                expect(loc("#risks")).to_contain_text("95225")
                loc("#facts label").get_by_text("退回", exact=True).first.click()
                loc(".comment").first.fill("核对编码")
                expect(loc("#count0")).to_have_text("43")
                with page.expect_download() as result:
                    loc("#save").click()
                raw = result.value.path().read_bytes()
                saved = json.loads(raw)
                self.assertEqual(set(saved), {"format", "snapshot", "reviewer", "page", "notes"})
                self.assertEqual(saved["snapshot"], sheet.SNAPSHOT)
                self.assertEqual(len(saved["notes"]), 45)
                self.assertTrue(all(set(n) == {"fact_id", "status", "note"} for n in saved["notes"]))
                self.assertNotIn(b"https://", raw)
                page.reload()
                expect(loc("#count0")).to_have_text("45")

                def upload(content):
                    with page.expect_file_chooser() as chooser:
                        loc("#load").click()
                    chooser.value.set_files({"name": "resume.json", "mimeType": "application/json",
                                             "buffer": content})
                    expect(loc("#app")).not_to_have_attribute("inert", "")

                upload(raw)
                expect(loc("#message")).to_contain_text("已载入复核笔记")
                expect(loc("#reviewer")).to_have_value("demo-01")
                expect(loc("#model")).to_contain_text("M520")
                expect(loc(".comment").first).to_have_value("核对编码")
                expect(loc("#count1")).to_have_text("1")
                expect(loc("#count2")).to_have_text("1")
                page.set_viewport_size({"width": 390, "height": 844})
                for idx in range(11):
                    loc("#mobile").select_option(index=idx)
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                loc("#mobile").select_option(index=0)
                expect(loc(".comment").first).to_have_value(attack)
                expect(loc("img")).to_have_count(0)
                notes = saved["notes"]
                invalid = [b"{}", b"x" * 131073, b"not JSON", b"\xff"]
                for change in ({"snapshot": "0" * 64}, {"reviewer": ""}, {"page": "private"},
                               {"approved": True}, {"notes": notes[:-1]}, {"notes": [notes[1], *notes[1:]]}):
                    invalid.append(json.dumps({**saved, **change}).encode())
                for change in ({"status": "approved"}, {"rights": {}}, {"note": "x" * 281}):
                    invalid.append(json.dumps({**saved, "notes": [{**notes[0], **change}, *notes[1:]]}).encode())
                for content in invalid:
                    upload(content)
                    expect(loc("#message")).to_contain_text("无法载入")
                    expect(loc("#count0")).to_have_text("43")
                    expect(loc(".comment").first).to_have_value(attack)
                loc(".comment").first.fill("保留未保存内容")
                page.once("dialog", lambda d: d.dismiss())
                upload(raw)
                expect(loc(".comment").first).to_have_value("保留未保存内容")
                self.assertFalse(errors)
                # Edge also opens its own local downloads UI on Blob exports.
                self.assertIn(source.as_uri(), requests)
                self.assertFalse([url for url in requests if url != source.as_uri() and not url.startswith("edge://")])
                browser.close()


if __name__ == "__main__":
    unittest.main()

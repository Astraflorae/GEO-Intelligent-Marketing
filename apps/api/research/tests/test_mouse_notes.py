"""Only temporary, fictional review opinions over the pinned candidate projection."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

API = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(API))
from app.research import mouse_notes as notes
from scripts import build_review_sheet as sheet


class MouseNotes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        pages = sheet.pages()
        self.ids = [f["id"] for doc in pages for f in doc["facts"]]
        self.lines = [f["fact_id"] for f in sheet._tables()["facts"]]
        self.one = dict(format=notes.FORMAT, snapshot=sheet.SNAPSHOT, page=pages[0]["id"],
                        reviewer="虚构-A", notes=[dict(fact_id=k, status="待核", note=f"甲_{k}") for k in self.ids])
        self.two = dict(self.one, reviewer="虚构-B",
                        notes=[dict(fact_id=k, status="核对过", note=f"乙_{k}") for k in self.ids])
        self.one["notes"][0].update(status="核对过")
        self.one["notes"][1].update(status="退回", note=" ")
        self.one["notes"][2].update(status="退回", note="需要核对范围")
        self.two["notes"][2].update(status="退回", note="")
        self.write("a.json", self.one)
        self.write("b.json", self.two)

    def write(self, file, data):
        path = self.folder / file
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_pair(self, output="check.html"):
        return notes.compare("a.json", "b.json", output, folder=self.folder)

    def html(self):
        return (self.folder / "check.html").read_text(encoding="utf-8")

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                               str(API / "scripts/compare_mouse_notes.py"),
                               "--private-dir", str(self.folder), *args], capture_output=True,
                              encoding="utf-8", timeout=15)

    def test_all_45_join_by_id_and_30_original_spans(self):
        self.assertEqual(sum(a != b for a, b in zip(self.ids, self.lines, strict=True)), 43)
        left = (self.folder / "a.json").read_bytes()
        out = self.run_pair()
        self.assertEqual(out, dict(facts=45, spans=30, documents=11, pending=42, disputed=1,
                                   missing=0, checked=1, returned=1, returns_without_reason=2,
                                   nonstandard_files=0))
        self.assertEqual((self.folder / "a.json").read_bytes(), left)
        html = self.html()
        self.assertEqual(html.count("<article "), 45)
        self.assertEqual(html.count("<blockquote>"), 30)
        self.assertIn("退回未写理由", html)
        self.assertIn("均核对过", html)
        self.assertIn("同一来源", html)
        for i, fid in enumerate(self.lines, 1):
            article = html.split(f'<article id="item-{i}">')[1].split("</article>")[0]
            self.assertIn(f"<code>{fid}</code>", article)
            for source in (self.one, self.two):
                item = source["notes"][self.ids.index(fid)]
                self.assertIn(item["note"], article)
                self.assertIn(item["status"], article)
        self.assertNotIn("https://", html)
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)

    def test_nonstandard_order_or_missing_records_are_for_diagnosis(self):
        self.one["notes"].reverse()
        self.two["notes"].pop()
        self.write("a.json", self.one)
        self.write("b.json", self.two)
        result = self.cli("a.json", "b.json", "--out", "check.html")
        self.assertEqual(result.returncode, 1, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual((summary["nonstandard_files"], summary["missing"], summary["pending"]), (2, 1, 41))
        html = self.html()
        self.assertEqual(html.count("无法按原表直接续填"), 2)
        last = html.split('<article id="item-45">')[1].split("</article>")[0]
        self.assertIn("缺行", last)
        self.assertIn("甲_" + self.ids[-1], last)
        self.assertNotIn("乙_", last)
        self.assertEqual(summary["disputed"], 1)

    def test_different_comments_do_not_change_status_or_introduce_markup(self):
        self.one["notes"][0]["note"] = '</p><img src="x">💕' + "β" * 30
        self.write("a.json", self.one)
        self.assertEqual(self.run_pair()["checked"], 1)
        self.assertIn("&lt;img src=&quot;x&quot;&gt;💕", self.html())
        self.assertNotIn("<img", self.html())

    def test_reject_invalid_or_same_reviewer_and_incompatible_inputs(self):
        first = self.one["notes"][0]
        invalid = [dict(format="v0"), dict(page="other"), dict(snapshot="0" * 64),
                   dict(reviewer="虚构-ｂ"), dict(reviewer="x y"), dict(reviewer="x" * 33),
                   dict(approved=True), dict(notes=[]), dict(notes=[first, first])]
        for change in (dict(fact_id="new"), dict(note="🚲" * 141), dict(note="bad\u202e"),
                       dict(note="a\n"), dict(status="已批准"), dict(status=True), dict(rights={})):
            invalid.append(dict(notes=[dict(first, **change)]))
        for change in invalid:
            with self.subTest(change=change):
                self.write("a.json", dict(self.one, **change))
                with self.assertRaises(notes.NotesError):
                    self.run_pair()
        self.assertFalse((self.folder / "check.html").exists())

    def test_strict_bytes_and_browser_utf16_limit(self):
        for raw in (b"", b"\xff", b"{" * 10000, b"x" * (notes.LIMIT+1),
                    json.dumps(self.one).replace("{", '{"format":"other",', 1).encode()):
            self.write("a.json", raw)
            with self.assertRaises(notes.NotesError):
                self.run_pair()
        self.one["notes"][0]["note"] = "🚲" * 140
        self.write("a.json", self.one)
        self.assertEqual(self.run_pair()["checked"], 1)

    def test_private_scope_and_fresh_output(self):
        with patch.object(notes, "ROOT", self.folder):
            public = self.folder / "docs"
            public.mkdir()
            with self.assertRaises(notes.NotesError):
                notes.compare("a.json", "b.json", "check.html", folder=public)
            default = self.folder / ".local/goal/review"
            default.mkdir(parents=True)
            self.assertEqual(notes._directory(None), default)
            for bad in ("../a.json", public / "a.json", "a.json:stream.json", "a.html"):
                with self.assertRaises(notes.NotesError):
                    notes.compare(bad, "b.json", "out.html")
        for bad in ("../out.html", "a.json", "out.html:stream.html", "out.htm"):
            with self.assertRaises(notes.NotesError):
                self.run_pair(bad)
        self.write("check.html", b"untouched")
        with self.assertRaises(notes.NotesError):
            self.run_pair()
        self.assertEqual(self.html(), "untouched")

    def test_hardlinks(self):
        try:
            (self.folder / "second.json").hardlink_to(self.folder / "a.json")
        except OSError:
            self.skipTest("No hard link support")
        with self.assertRaises(notes.NotesError):
            self.run_pair()
        self.assertFalse((self.folder / "check.html").exists())

    def test_rejected_directory_and_file_redirects(self):
        with patch.object(notes, "_linked", return_value=True):
            with self.assertRaises(notes.NotesError):
                notes._directory(self.folder)
            with self.assertRaises(notes.NotesError):
                notes._read(self.folder / "a.json")
        if os.name == "nt":
            for rejected in ("C:/Users/Public", "//example.invalid/share/private"):
                with self.assertRaises(notes.NotesError):
                    notes._directory(rejected)
        else:
            alias = self.folder / "alias"
            alias.symlink_to(self.folder, target_is_directory=True)
            with self.assertRaises(notes.NotesError):
                notes._directory(alias)
            shared = self.folder / "shared"
            shared.mkdir()
            shared.chmod(0o755)
            with self.assertRaises(notes.NotesError):
                notes._directory(shared)
        self.assertFalse((self.folder / "check.html").exists())

    def test_cli_prints_only_counts_and_constant_errors(self):
        ok = self.cli("a.json", "b.json", "--out", "check.html")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["facts"], 45)
        for failed in (self.cli("secret-test.json", "b.json", "--out", "new.html"),
                       self.cli("a.json", "b.json", "--out", "check.html"),
                       self.cli("a.json", "b.json", "--out", "new.html", "--secret-test")):
            self.assertEqual(failed.returncode, 2)
            self.assertTrue(failed.stderr)
            for value in ("虚构", "甲_", "secret-test", str(self.folder), "Traceback"):
                self.assertNotIn(value, ok.stdout + ok.stderr + failed.stdout + failed.stderr)

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "optional offline Edge check")
    def test_browser_roundtrip_and_responsive_report(self):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(offline=True)
            errors, external = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("request", lambda req: external.append(req.url) if req.url.startswith(("http:", "https:")) else None)
            page.set_default_timeout(3500)
            page.set_content(sheet.render())
            for file, source in (("a.json", self.one), ("b.json", self.two)):
                source["notes"][0]["note"] = "<img src=x>原样显示"
                page.locator("#file").set_input_files(dict(name=file, mimeType="application/json",
                                                            buffer=json.dumps(source).encode()))
                expect(page.locator("#reviewer")).to_have_value(source["reviewer"])
                with page.expect_download() as download:
                    page.locator("#save").click()
                self.write(file, download.value.path().read_bytes())
            self.assertEqual(self.run_pair()["disputed"], 1)
            page.goto((self.folder / "check.html").as_uri())
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 840})
                expect(page.locator("article")).to_have_count(45)
                expect(page.locator("article .pair > div")).to_have_count(90)
                expect(page.locator("img")).to_have_count(0)
                expect(page.locator("#item-1")).to_contain_text("<img src=x>原样显示")
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.locator("#queue a").first.click()
                expect(page.locator("#item-12")).to_be_in_viewport()
            self.assertEqual((errors, external), ([], []))
            browser.close()


if __name__ == "__main__":
    unittest.main()

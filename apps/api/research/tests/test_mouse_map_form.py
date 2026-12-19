"""Offline development inventory only. Never enter real contact information in these tests."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import mouse_map_form, mouse_coverage
from scripts import build_mouse_map


INERT = '</script><span id="fixture">标记🌱</span>'


class MapFilesTests(unittest.TestCase):
    def test_frozen_outputs_check_both_and_refuse_replacement(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(build_mouse_map, "ROOT", root))
        with self.assertRaises(FileNotFoundError):
            build_mouse_map.generate(check=True)
        self.assertFalse(any(root.iterdir()))
        out = build_mouse_map.generate()
        self.assertEqual(out, build_mouse_map.generate(check=True))
        self.assertEqual(out, build_mouse_map.generate())
        self.assertEqual(out["matched"], [[0, 4], [0, 4], [0, 3], [0, 1]])
        self.assertIs(out["generation_allowed"], False)
        path = root / ".local/goal/review/无线鼠标选材.json"
        original = path.read_bytes()
        self.assertEqual(json.loads(original), mouse_coverage.build())
        path.write_bytes(b"!" + original[1:])
        for check in (False, True):
            with self.assertRaises(ValueError):
                build_mouse_map.generate(check=check)
            self.assertEqual(path.read_bytes(), b"!" + original[1:])
        path.with_suffix(".html").unlink()
        with self.assertRaises(ValueError):
            build_mouse_map.generate()
        self.assertFalse(path.with_suffix(".html").exists())

    def test_only_projected_data_and_inert_labels(self):
        data = mouse_coverage.build()
        data["questions"][0]["prompt"] += INERT
        html = mouse_map_form.render(data)
        wire = html.split('id="packet">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(data, json.loads(wire))
        self.assertNotIn(INERT, html)
        for private in ('"quote"', '"excerpt":', '"reviewer_id"', '"url"', '"full_text"', '"answer"'):
            self.assertNotIn(private, wire)
        for key in ("formal_answers", "permissions_checked", "generation_allowed"):
            with self.assertRaises(ValueError):
                mouse_map_form.render(dict(data, **{key: True}))


@unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "opt-in offline browser test")
class MouseMapBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        self.page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
        self.loc = self.page.locator
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        self.page.on("request", lambda r: self.errors.append(r.url) if not r.url.startswith("file:") else None)
        path = self.root / "本地选材.html"
        path.write_bytes(mouse_map_form.render(mouse_coverage.build()).encode())
        self.page.goto(path.as_uri())
        self.assertIn("connect-src 'none'", self.page.content())
        self.assertIn("MU101", self.loc("#brief").text_content())
        self.assertEqual(self.loc("#owner").input_value(), "ugreen")

    def download(self, button):
        with self.page.expect_download() as item:
            self.loc(button).click()
        return item.value.path().read_bytes()

    def test_all_groups_questions_and_mobile(self):
        loc = self.loc
        self.assertEqual(loc("#leads li").count(), 8)
        self.assertIn("仅有标题", loc(".lead").text_content())
        loc("article summary").first.click()
        self.assertEqual(loc("article").first.locator(".record").count(), 7)
        loc("article button").last.click()
        self.assertEqual(loc("#owner").input_value(), "logitech")
        loc("details.panel summary").first.click()
        for group, total in enumerate([4, 4, 3, 1]):
            loc("#brands").select_option(str(group))
            self.assertEqual(loc("#coverage").inner_text(), f"0 / {total}")
            self.assertEqual(loc("#matrixBody tr").count(), 13)
            self.assertEqual(loc("article").count(), 3)
            self.assertEqual(loc("#matrixHead th").all_text_contents()[1:], loc("article h3").all_text_contents())
            for n in range(6):
                loc("#question").select_option(str(n))
                self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                if n >= 4:
                    self.assertEqual(loc("#stage").inner_text(), ["先改题", "只测未知"][n-4])
                    self.assertEqual(loc("article .bar").count(), 0)
        loc("#question").select_option("0")
        self.assertIn("原目标不在组合内", loc("#stage").inner_text())
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        self.assertEqual(len({node.bounding_box()["y"] for node in loc("article").all()}), 1)
        self.assertFalse(self.errors)

    def test_notes_separate_from_brief_and_reject_wrong_file(self):
        from playwright.sync_api import expect

        loc = self.loc
        memo = "仅用于测试\n" + INERT
        loc("#stageNote").select_option("需核对型号或条件")
        loc("#memo").fill(memo)
        brief = self.download("#exportBrief").decode("utf-8-sig")
        self.assertIn("MU101", brief)
        self.assertNotIn("仅用于测试", brief)
        loc("#question").select_option("1")
        expect(loc("#memo")).to_have_value("")
        loc("#memo").fill("单独的笔记")
        loc("#saved").click()
        loc("#tasks button").first.click()
        expect(loc("#memo")).to_have_value(memo)
        raw = json.loads(self.download("#save"))
        self.assertEqual(len(raw["notes"]), 2)
        self.page.reload()
        expect(loc("#memo")).to_have_value("")

        def upload(obj):
            loc("#file").set_input_files(dict(name="notes.json", mimeType="application/json",
                                              buffer=json.dumps(obj).encode()))

        upload(raw)
        expect(loc("#memo")).to_have_value(memo)
        self.assertEqual(loc("#fixture").count(), 0)
        expect(loc("#stageNote")).to_have_value("需核对型号或条件")
        loc("#memo").fill("不可覆盖")
        k = next(iter(raw["notes"]))
        for update in [dict(snapshot="changed"), dict(config="changed"), dict(format="jianyin-mouse-notes/v1"),
                       dict(notes={"__proto__": raw["notes"][k]}), dict(approved=True),
                       dict(notes={k: dict(memo="a" * 281, stage="尚未开始")}),
                       dict(notes={k: dict(memo="\u202e", stage="尚未开始")}),
                       dict(notes={k: dict(memo="示例", stage="已批准")})]:
            loc("#stageNote").select_option("暂不使用")
            upload(dict(raw, **update))
            expect(loc("#status")).to_contain_text("保持不变")
            expect(loc("#memo")).to_have_value("不可覆盖")
        self.page.once("dialog", lambda d: d.dismiss())
        upload(raw)
        expect(loc("#status")).to_contain_text("已取消")
        expect(loc("#memo")).to_have_value("不可覆盖")
        self.page.once("dialog", lambda d: d.accept())
        upload(raw)
        expect(loc("#memo")).to_have_value(memo)
        self.assertEqual(self.download("#save"), json.dumps(raw, ensure_ascii=False, indent=2).encode())
        self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()

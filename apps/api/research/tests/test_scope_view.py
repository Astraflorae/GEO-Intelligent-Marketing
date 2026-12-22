"""Verify local inspection against small, artificial rankings, without a database."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.scope_view import render


def _scene(case, scene, old, new):
    def method(ids):
        return dict(hits=ids, elapsed_ms=3.45, reason="限定分店", route="hybrid",
                    attempts=["graph", "hybrid"], scores=[0.52] * len(ids),
                    match_methods=["keyword"] * len(ids), internal="not-displayed")
    docs = [
        dict(id="f", role="foil", layer="kb", text="溪石路店位于米巷6号。", indexed=True),
        dict(id="u", role="unrelated", layer="site", text="有空调。", indexed=True),
    ]
    if scene != "insufficient":
        docs.append(dict(id="s", role="target", layer="site", text="柏影店位于云巷6号。", indexed=True))
        docs.append(dict(id="k", role="target", layer="kb", text="云巷6号是柏影店。", indexed=scene == "covered"))
    return dict(split="seen" if case == "r1" else "fresh", case=case, group=case[0], sector="dining",
                scene=scene, merchant="街角茶社", question=case + " 柏影店怎么走？", check="看清分店和门牌",
                documents=docs, methods=dict(keyword=method(["f"]), vector=method([]),
                                             hybrid=method(["u"]), prev=method(old), trial=method(new)))


def _fixture():
    rows = [_scene("r1", "covered", ["s"], ["k"]), _scene("c1", "insufficient", ["f"], []),
            _scene("c1", "covered", ["s"], ["u"]), _scene("c1", "retrieve_gap", ["f"], ["s", "u"]),
            _scene("c2", "covered", [], ["s", "k"])]
    return {"rows": rows, "secret": "not-displayed"}


class ScopeViewTest(unittest.TestCase):
    def test_text_is_not_executable_or_interpreted_as_markup(self):
        report = _fixture()
        attack = '</script><script>alert("wrong")</script><em> &'
        report["rows"][0]["question"] = attack
        page = render(report)
        self.assertNotIn(attack, page)
        self.assertNotIn("not-displayed", page)
        self.assertNotIn("innerHTML", page)
        self.assertIn("default-src 'none'", page)
        payload = page.split('id="data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload)[0]["question"], attack)
        self.assertEqual(render(report), page)

    def test_invalid_observations_fail_instead_of_becoming_misses(self):
        for ids in (["k"], ["s", "s"], ["missing"]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                render({"rows": [_scene("c1", "retrieve_gap", [], ids)]})
        row = _fixture()["rows"][0]
        with self.assertRaises(ValueError):
            render({"rows": [row, row]})
        row["methods"]["prev"]["scores"] = []
        with self.assertRaises(ValueError):
            render({"rows": [row]})

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_both_layouts_switch_conditions_and_show_actual_observations(self):
        from playwright.sync_api import sync_playwright

        folder = self.enterContext(tempfile.TemporaryDirectory())
        source = Path(folder) / "review.html"
        source.write_text(render(_fixture()), encoding="utf-8")
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        for width in (390, 1440):
            page = browser.new_page(offline=True, viewport={"width": width, "height": 900})
            errors = []
            page.on("request", lambda req: None if req.url.startswith("file:") else errors.append(req.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(2500)
            page.goto(source.as_uri())
            self.assertEqual(errors, [])
            self.assertEqual(page.input_value("#split"), "fresh")
            self.assertEqual(page.input_value("#scene"), "retrieve_gap")
            self.assertIn("共 4 个场景", page.inner_text("#population"))
            self.assertIn("首条错取相近条件", page.inner_text("#leftResult"))
            self.assertIn("柏影店位于云巷6号", page.inner_text("#rightResult"))
            self.assertIn("3.45 ms", page.inner_text("#rightTime"))
            page.click("#summary summary")
            self.assertIn("2 / 3", page.inner_text("#details"))
            self.assertIn("3 / 5", page.inner_text("#details"))
            page.click("#inventory summary")
            self.assertIn("未入索引，不可检索", page.inner_text("#inventory"))
            page.click("#rightResult summary")
            self.assertIn("其他属性", page.inner_text("#rightResult"))
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            page.click("#loss")
            self.assertEqual(page.input_value("#scene"), "covered")
            page.select_option("#scene", "insufficient")
            self.assertIn("不可作答", page.inner_text("#state"))
            self.assertIn("未返回资料", page.inner_text("#rightResult"))
            page.select_option("#left", "trial")
            self.assertEqual(page.input_value("#right"), "prev")
            page.select_option("#case", "c2")
            self.assertEqual(page.input_value("#scene"), "covered")
            for method in ("keyword", "hybrid", "vector", "prev", "trial"):
                page.select_option("#right", method)
                self.assertEqual(page.input_value("#right"), method)
            page.select_option("#split", "seen")
            self.assertIn("r1", page.inner_text("#question"))
            self.assertIn("共 1 个场景", page.inner_text("#summary"))
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            self.assertNotIn("未入索引", page.inner_text("#inventory"))
            page.close()
            self.assertEqual(errors, [])

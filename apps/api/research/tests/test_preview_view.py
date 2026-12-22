"""Check the standalone preview review using artificial records only."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.preview_view import render


def _rows():
    result = []
    for key in ("t01", "u01", "e04", "e05", "e06", "f01"):
        paired = key[0] in "tu"
        expected = {"e05": "missing_site", "e06": "defer"}.get(key, "covered")
        case = dict(id=key, expected=expected, question="哪天开放？", merchant="虚构商家",
                    page="原文。", knowledge="知识。", why="题设依据。")
        held = dict(id=key, expected=expected, verdict="theme_only", edit=False, action="abstain",
                    correct=expected == "defer")
        latest = dict(held, verdict="covered", action="diagnose", correct=expected == "covered")
        if key == "e06":
            latest.update(verdict="missing_site", edit=True, action="act")
        if key == "f01":
            latest = held
        local = dict(id=key, expected=expected, predicted="covered", correct=True,
                     located=True, offsets={"page": [0, 3], "knowledge": [0, 3]})
        layer = dict(sufficient=False, checks=[dict(ok=False, label="日期", value="待核对")], reasons=["没有日期"])
        display = dict(id=key, verdict=latest["verdict"], proposes_change=latest["edit"], site=layer,
                       knowledge=layer, title="预览", explanation="解释。", next_step="下一步。")
        result.append(dict(case=case, display=display, latest=latest, trial=held if paired else None,
                           local=local if paired else None, guard=held if key.startswith("e") else latest))
    return result


class PreviewViewTest(unittest.TestCase):
    def test_escape_and_isolation(self):
        rows = _rows()
        attack = '</script><script>alert("bad")</script><img src=x> &'
        rows[0]["case"]["knowledge"] = attack
        rows[0]["display"]["site"]["reasons"] = [attack]
        rows[0]["display"]["internal"] = "private-metadata"
        page = render(rows)
        self.assertEqual(page, render(rows))
        self.assertIn("&lt;/script&gt;", page)
        self.assertIn("default-src 'none'", page)
        for fragment in (attack, "<img", "private-metadata", "innerHTML", "fetch(", "http://", "https://"):
            self.assertNotIn(fragment, page)

    def test_stages_and_denominators(self):
        rows = _rows()
        page = render(rows)
        self.assertIn("首轮命中 0 / 1 · 暂缓 1 题", page)
        self.assertIn("新题命中 <strong>1 / 3", page)
        self.assertIn("误提修改 1 / 2", page)
        self.assertEqual(page.count("本地模型事后探索"), 2)
        self.assertEqual(page.count("首轮判断"), 2)
        self.assertIn("原先命中，加保护后漏判", page)
        self.assertIn("原先误提修改，加保护后正确暂缓", page)
        self.assertIn("判断改变，仍未命中", page)
        self.assertIn("本组转为命中　e06　·　转为失误　e04", page)
        self.assertIn("正式回答 0 条", page)
        for row in rows:
            del row["guard"]
        self.assertNotIn("追加保护", render(rows))

    def test_mismatches_are_not_silently_counted(self):
        rows = _rows()
        for bad in ([], rows + rows[:1], [dict(rows[-1], trial=rows[0]["trial"])],
                    [dict(rows[0], display=rows[1]["display"])], [dict(rows[0], local=None)],
                    [dict(rows[0], latest=rows[1]["latest"])], [dict(rows[0], guard=None), rows[1]]):
            with self.assertRaises(ValueError):
                render(bad)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_offline_controls_and_layout(self):
        from playwright.sync_api import sync_playwright

        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        for width in (390, 1440):
            page = browser.new_page(offline=True, viewport={"width": width, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: errors.append(req.url))
            page.set_default_timeout(2500)
            page.set_content(render(_rows()))
            article = page.locator("article:visible")
            self.assertEqual(article.get_attribute("data-id"), "e06")
            self.assertIn("误提修改", article.inner_text())
            page.click("#prev")
            self.assertIn("误判已覆盖", article.inner_text())
            page.select_option("#filter", "held")
            self.assertTrue(page.is_visible("#empty"))
            page.click("#clear")
            self.assertEqual(article.get_attribute("data-id"), "e04")
            page.click('[data-group="u"]')
            page.select_option("#filter", "trial")
            page.click("article:visible summary")
            self.assertIn("知识引文", article.inner_text())
            page.click('[data-group="f"]')
            self.assertIn("过度暂缓", article.inner_text())
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            self.assertEqual(errors, [])
            page.close()


if __name__ == "__main__":
    unittest.main()

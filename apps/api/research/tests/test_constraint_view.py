"""Offline viewer checks. Only invented miniatures, never the actual replay."""

from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import constraint_view as view


INERT = '</script><img src="https://example.invalid/a" onerror="window.injected=1">&🟢'


def toy():
    common = dict(
        qid="toy1", sector="dining", merchant="虚构试验柜", scope="a", claim="展示盘是紫色。",
        gold="支持", reason="资料写明颜色。" + INERT, requires=["r2"],
        docs={"r1": "展示盘放在架子上。", "r2": "展示盘是紫色。", "r3": INERT},
        ids=["r2", "r1"], decision="支持", citations=[dict(source=1, quote="展示盘是紫色")],
        gate=True, correct=True, strict=True, wrong_assertion=False, error=None,
        prompt_tokens=0, completion_tokens=None, elapsed_ms=37, prompt="a" * 64, channel="虚构通道",
    )
    unknown = dict(
        common, qid="toy2", sector="mouse", merchant="测试盒", scope="z", claim="包装是方形。",
        gold="未知", requires=[], reason="没有描述形状。", docs={"z1": "包装印有小花。"},
        ids=["z1"], decision="未知", citations=[],
    )
    return [
        dict(common, method="keyword"),
        dict(common, method="direct", gate=False, strict=False, error="编号越界",
             citations=[dict(source=7, quote=INERT)]),
        dict(common, method="vector", strict=False, citations=[dict(source=2, quote="放在架子上")]),
        dict(common, method="adaptive", decision="反驳", correct=False, strict=False, wrong_assertion=True),
        dict(common, method="hybrid", decision="失败", error="示例失败", correct=False,
             gate=False, strict=False, citations=[]),
        dict(unknown, method="adaptive_no_graph"),
    ]


class ConstraintViewTest(unittest.TestCase):
    def test_payload_is_inert_and_lossless(self):
        html = view.render(iter(toy()))
        self.assertNotIn(INERT, html)
        data = html.split('id="payload">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", data)
        self.assertEqual(json.loads(data), toy())
        self.assertNotIn("innerHTML", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("unsafe-inline", html)
        self.assertIsNone(re.search(r"<(?:script|link)\b[^>]*\b(?:src|href)=", html))
        self.assertIn("合成开发集", html)
        self.assertIn("无法证明语义支持", html)
        self.assertIn("待核与执行失败均计 0 分", html)

    def test_cli_uses_supplied_replay_once_and_never_overwrites(self):
        replay = Mock(return_value=toy())
        fake = SimpleNamespace(replay=replay)
        with TemporaryDirectory() as tmp, patch.dict(sys.modules, {"scripts.constraint_score": fake}):
            out = Path(tmp) / "mini.html"
            with patch.object(sys, "argv", ["constraint_view", "--output", str(out)]):
                with redirect_stdout(io.StringIO()):
                    view.main()
                self.assertEqual(out.read_bytes(), view.render(toy()).encode("utf-8"))
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    view.main()
                replay.assert_called_once_with()
                self.assertEqual(out.read_bytes(), view.render(toy()).encode("utf-8"))

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "optional local Edge check")
    def test_local_browser(self):
        from playwright.sync_api import sync_playwright

        with TemporaryDirectory() as tmp, sync_playwright() as pw:
            page_file = Path(tmp) / "mini.html"
            page_file.write_text(view.render(toy()), encoding="utf-8")
            browser = pw.chromium.launch(channel="msedge", headless=True,
                args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
            for width in (390, 1440):
                with self.subTest(width=width):
                    ctx = browser.new_context(offline=True, service_workers="block",
                        viewport={"width": width, "height": 900})
                    page = ctx.new_page()
                    errors, remote = [], []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                    page.on("request", lambda req: remote.append(req.url) if not req.url.startswith("file:") else None)
                    page.goto(page_file.as_uri())
                    self._check_actions(page)
                    self.assertFalse(errors)
                    self.assertFalse(remote)
                    ctx.close()
            browser.close()

    def _check_actions(self, page):
        page.set_default_timeout(3500)
        get = page.locator
        self.assertTrue(get("#detail").is_visible())
        self.assertEqual(get("#question option").count(), 2)
        self.assertEqual(get("#comparison .method").count(), 5)
        self.assertEqual(get("#status").inner_text(), "待核 · 0 分")
        self.assertEqual(get("#error").inner_text(), "编号越界")
        self.assertIn("一致", get('[data-method="direct"]').inner_text())
        self.assertIn("编号未匹配", get("#citations").inner_text())
        self.assertIn(INERT, get("#citations").inner_text())
        self.assertEqual(get("img").count(), 0)
        self.assertFalse(page.evaluate("Boolean(window.injected)"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), page.viewport_size["width"])
        get("#method").select_option("keyword")
        self.assertIn("匹配 1 条", get("#count").inner_text())
        self.assertEqual(get("#comparison .method").count(), 5)
        self.assertEqual(get("#status").inner_text(), "严格得 1 分")
        self.assertEqual(get("#sources article").evaluate_all("cards => cards.map(c=>c.dataset.doc)"),
                         ["r2", "r1", "r3"])
        self.assertIn("参考所需", get('[data-doc="r2"]').inner_text())
        self.assertIn("未送入", get('[data-doc="r3"]').inner_text())
        get('#citations [data-source="1"]').click()
        self.assertEqual(page.evaluate("document.activeElement.dataset.doc"), "r2")
        get("#runInfo summary").click()
        self.assertIn("输入 token 0 · 输出 token —", get("#run").inner_text())
        self.assertIn("a" * 64, get("#run").inner_text())
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), page.viewport_size["width"])
        get('[data-method="vector"]').click()
        self.assertIn("集合不符", get("#explain").inner_text())
        self.assertIn("r1", get("#citations").inner_text())
        get("#reset").click()
        for option, method in (("pending", "direct"), ("evidence", "vector"),
                               ("wrong", "adaptive"), ("failure", "hybrid")):
            get("#outcome").select_option(option)
            self.assertEqual(get('.method[aria-pressed="true"]').get_attribute("data-method"), method)
        self.assertEqual(get("#error").inner_text(), "示例失败")
        get("#sector").select_option("mouse")
        self.assertTrue(get("#empty").is_visible())
        self.assertTrue(get("#detail").is_hidden())
        get("#reset").click()
        get("#next").click()
        self.assertIn("未知", get("#goldLabel").inner_text())
        self.assertIn("没有引文", get("#citations").inner_text())
        self.assertEqual(get("#status").inner_text(), "严格得 1 分")
        get("#prev").click()
        get("#gold").select_option("未知")
        self.assertIn("toy2", get("#identity").inner_text())
        get("#reset").click()
        get("#search").fill("TOY1")
        self.assertEqual(get("#question option").count(), 1)
        self.assertIn("toy1", get("#identity").inner_text())
        page.goto("about:blank")
        page.set_content(view.render([]))
        self.assertTrue(get("#empty").is_visible())
        self.assertTrue(get("#prev").is_disabled())
        self.assertTrue(get("#next").is_disabled())


if __name__ == "__main__":
    unittest.main()

"""Synthetic view checks. No project records are imported into these tests."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.mouse_workshop_view import render


def sample():
    questions = []
    for i in range(3):
        rows = []
        for brand, state in (("云角", "match"), ("花树", "unknown")):
            check = dict(state=state, value="五号" if state == "match" else "未记录",
                         reason="待核", ids=["f-1"] if state == "match" else [])
            rows.append(dict(name=brand + "X" + str(i), product=brand + str(i), brand=brand,
                             state=state, checks=[check], caution="复核版本"))
        questions.append(dict(id="q" + str(i), text="假设问句" + str(i), family="family-" + str(i),
                              source="draft" if i else "original", gap=2 if i else None,
                              target=rows[0]["product"], needs=["电池规格"], boundary="仅开发",
                              matched_brands=["云角"], rows=rows))
    return dict(questions=questions, approved=0, formal=0, version="v", digest="b"*64,
                priorities=[dict(attribute="电池规格", questions=2, products=3, brand="花树")])


class WorkshopViewTest(unittest.TestCase):
    def test_only_development(self):
        for changes in (dict(formal=1), dict(approved=1), dict(digest=""), dict(questions=[])):
            with self.assertRaises(ValueError):
                render(dict(sample(), **changes))
        case = sample()
        case["questions"].append(case["questions"][0])
        with self.assertRaises(ValueError):
            render(case)

    def test_inert_markup(self):
        case = sample()
        case["questions"][0]["text"] += "</script><img src=x>"
        html = render(case)
        self.assertEqual(html.count("</script>"), 2)
        for banned in ("<img src=x>", "innerHTML", "localStorage", "sessionStorage"):
            self.assertNotIn(banned, html)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_local_notes_and_filters(self):
        from playwright.sync_api import sync_playwright, expect
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "test.html"
        path.write_text(render(sample()), encoding="utf8")
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(offline=True, locale="zh-CN")
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: None if r.url.startswith(("file:", "blob:")) else errors.append(r.url))
        el = page.locator
        for width in [390, 1440]:
            page.set_viewport_size(dict(width=width, height=900))
            page.goto(path.as_uri())
            expect(el("#outcome")).to_contain_text("仅核口径")
            el("#source").select_option("draft")
            expect(el("#pick option")).to_have_count(2)
            el("#filter").fill("云角X2")
            expect(el("#pick")).to_have_value("q2")
            el("#state").select_option("unknown")
            expect(el("#rows details")).to_have_count(1)
            el("#brand").select_option("云角")
            expect(el("#rows details")).to_have_count(0)
            el("#reset").click()
            el("#memo").fill("检查 </script><img src=x>")
            el("#checked").check()
            el("#next").click()
            expect(el("#pick")).to_have_value("q0")
            expect(el("#progress")).to_contain_text("1 / 3")
            with page.expect_download() as event:
                el("#save").click()
            data = json.loads(event.value.path().read_bytes())
            self.assertEqual(data["notes"], [dict(id="q2", checked=True, note="检查 </script><img src=x>")])
            page.reload()
            expect(el("#progress")).to_contain_text("0 / 3")

            def upload(packet):
                el("#file").set_input_files(dict(name="notes.json", mimeType="application/json",
                                                 buffer=json.dumps(packet).encode()))
            upload(data)
            expect(el("#io")).to_contain_text("已导入")
            el("#pick").select_option("q2")
            expect(el("#memo")).to_have_value(data["notes"][0]["note"])
            el("#memo").fill("新笔记")
            upload(dict(data, notes=[dict(id="q0", checked=True, note=""), *data["notes"]]))
            expect(el("#io")).to_contain_text("不同的笔记")
            expect(el("#progress")).to_contain_text("1 / 3")
            upload(dict(data, digest="wrong"))
            expect(el("#io")).to_contain_text("不符")
            el("#memo").fill("保留")
            upload(dict(data, notes=[dict(id="q0", checked=True, note="", approved=True)]))
            expect(el("#io")).to_contain_text("不符")
            expect(el("#memo")).to_have_value("保留")
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            self.assertFalse(errors)

"""Exercise the public reader with generated fixture text, no recorded answers."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import case_order as study, case_order_report as report, case_order_view as view


INERT = '</script><img src="https://invalid.test/never" onerror=alert(1)>'


def fixture():
    rows = []
    for uniform in (False, True):
        for n, job in enumerate(study.inputs(uniform)["jobs"], 1):
            failed = job["case_id"] == "seafood-branches" and job["position"] == job["number"] == 2
            answer = f"测试 {n}。 [S1][S99] {INERT}"
            result = dict(ordinal=n, answer="" if failed else answer, status="failed" if failed else "succeeded",
                          reason="fixture_timeout" if failed else "",
                          usage=dict(input_tokens=None if failed else 12, output_tokens=0 if failed else 8,
                                     cost_cny=0, latency_ms=1200))
            rows.append(dict(report.cell(job, result, uniform), reading=dict(a="P", b="I", state="disputed")))
    return dict(cases=study.qa.corpus(), cells=rows, hashes=["a"*64, "b"*64])


class ReaderTests(unittest.TestCase):
    def test_no_executable_answer_or_remote_asset(self):
        data = fixture()
        html = view.render(data)
        self.assertEqual(view.render(data), html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn(INERT, html)
        self.assertIn("CC BY-SA 4.0", html)
        self.assertEqual(html.count("</script>"), 2)
        content = html.split('id="packet">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(content), data)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in offline browser test")
    def test_all_cells_and_marker_to_source_in_both_layouts(self):
        from playwright.sync_api import sync_playwright

        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        path = root / "位置与编号.html"
        path.write_bytes(view.render(fixture()).encode("utf8"))
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(offline=True)
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
        loc = page.locator
        for w, h in ((390, 844), (1440, 960)):
            page.set_viewport_size(dict(width=w, height=h))
            page.goto(path.as_uri())
            self.assertEqual(loc("#case").input_value(), "seafood-branches")
            self.assertEqual(loc("#round").input_value(), "uniform")
            self.assertTrue(loc("#version").is_disabled())
            self.assertEqual(loc("#grid button").count(), 4)
            loc("#grid button").nth(1).click()
            self.assertIn("分歧", loc("#judgment").inner_text())
            loc("#reading summary").click()
            self.assertIn("核心回答不完整", loc("#opinions").inner_text())
            self.assertIn(INERT, loc("#answer").text_content())
            self.assertIn("S99", loc("#unmapped").inner_text())
            self.assertEqual(loc("img,a,iframe").count(), 0)
            loc("#answer button").click()
            self.assertEqual(loc("#sources li:focus").count(), 1)
            self.assertIn("[S1] 大清花饺子", loc("#sources li:focus").inner_text())
            self.assertIn("oldid=5457003", loc("#sources li:focus").inner_text())
            loc("#grid button").last.click()
            self.assertFalse(loc("#reading").is_visible())
            self.assertIn("fixture_timeout", loc("#answer").inner_text())
            self.assertFalse(loc("#unmapped").is_visible())
            self.assertEqual(loc("#answer button").count(), 0)
            loc("#case").select_option("magic-mouse-gen1")
            loc("#kind").select_option("paraphrase")
            loc("#grid button").nth(7).click()
            loc("#version").select_option("candidate")
            loc("#round").select_option("mixed")
            self.assertEqual(loc("#picked").inner_text(), "第 3 位 · 目标编号 S2")
            self.assertIn("两节 AA", loc("#sources .target p").inner_text())
            self.assertIn("，", loc("#sources .target p").inner_text())
            loc("#round").select_option("uniform")
            self.assertIn(",", loc("#sources .target p").inner_text())
            result = page.evaluate("""() => {
                const {cells, cases} = JSON.parse(document.getElementById("packet").textContent);
                function pick(id, value) {
                    const x=document.getElementById(id);
                    if (x.value !== value) {x.value=value;x.dispatchEvent(new Event("change"));}
                }
                for (const r of cells) {
                    pick("case",r.case_id);pick("kind",r.kind);
                    pick("version",r.text);pick("round",r.uniform?"uniform":"mixed");
                    const key=(r.position-1)*r.sources.length+r.number-1;
                    document.querySelectorAll("#grid button")[key].click();
                    const current=document.querySelector("#grid [aria-pressed=true]");
                    if (current.textContent !== (r.target_marker===null?"失败":r.target_marker?"含目标":"无目标")
                        || document.getElementById("question").textContent!==r.question
                        || (r.status==="succeeded" && document.getElementById("answer").textContent!==r.answer)
                        || document.documentElement.scrollWidth > innerWidth) return r.ordinal;
                    const list=document.querySelectorAll("#sources li");
                    for (const [i,s] of r.sources.entries()) {
                        const c=cases.find(x=>x.id===s.id);
                        if (list[i].querySelector("p").textContent!==s.text ||
                            list[i].querySelector("code").textContent!==c.source_url ||
                            !list[i].querySelector("summary").textContent.includes(c.source_author) ||
                            !list[i].querySelector("strong").textContent.includes("["+s.citation_id+"]") ||
                            list[i].classList.contains("target")!==(s.id===r.case_id)) return r.ordinal;
                    }
                }
                return cells.length;
            }""")
            self.assertEqual(result, 228)
        self.assertEqual(errors, [])

"""Verify each comparison from its original supplies and sealed rules, offline."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import transfer_score as s
from app.research.transfer_view import render


class TransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = s.replay()

    def test_separate_development_only(self):
        r = self.report
        self.assertEqual(s.digest(r), "1c9c5e3be3892aa75c9f3aea29e29032bf8d05144451cf8a15b7d5e0f0a9ca05")
        self.assertEqual(r["posthoc"], "review")
        self.assertTrue(all(r[k] == 0 for k in ("llm_calls", "human_reviews", "formal_answers", "published")))
        self.assertEqual(len({c["merchant"] for c in r["cases"]}), 24)
        self.assertEqual(len({(c["batch"], x["qid"]) for c in r["cases"] for x in c["scenes"]}), 144)
        for c in r["cases"]:
            self.assertEqual([x["expected"] for x in c["scenes"]], list(s.SCENES))

    def test_effect_by_original_problem(self):
        e = self.report["effects"]["fresh"]
        self.assertEqual([e[k] for k in ("cases", "better", "tie", "worse", "net")], [16, 6, 9, 1, 13])
        self.assertEqual((e["omitted_one"], e["denominator"]), ([8, 17], 90))
        self.assertEqual(e["delta"]["r7"], -4)
        self.assertEqual(self.report["effects"]["b"]["net"], -2)

    def test_intervention_and_proposal_counts(self):
        totals = self.report["totals"]["fresh"]["full"]
        for key, values in (("correct", [44,57,96]), ("strict", [31,47,96]), ("extra", [4,0,0]),
                            ("accepted", [25,48,112]), ("supported_edits", [4,5,16]), ("wrong_edits", [1,0,0])):
            self.assertEqual([totals[v][key] for v in s.VERSIONS], values)
        for v in s.VERSIONS:
            self.assertEqual([totals[v][k] for k in ("internal_edits","internal","needed_valid")], [0,48,16])

    def test_incomplete_or_duplicate_case_rejected(self):
        rows = [dict(case=c["id"], expected=x["expected"], **x["methods"]["full"])
                for c in self.report["cases"] for x in c["scenes"]]
        for corrupt in [rows[:-1], rows + rows[:1]]:
            with self.assertRaises(ValueError):
                s.sensitivity(corrupt, "after")

    def test_changed_input_or_wrong_version(self):
        _, data, key = s.obs.build("b")
        record = s.load("b-before")
        with self.assertRaises(ValueError):
            s.grade(data, key, record, "after")
        data["questions"][0]["text"] += "追加"
        with self.assertRaises(ValueError):
            s.grade(data, key, record, "before")

    def test_changed_retrieval_or_unavailable_item(self):
        _, data, key = s.obs.build("a")
        baseline = s.load("a-before")
        record = s.load("a-after")
        record["search"]["adaptive"][0]["hits"] = ["unknown"]
        with self.assertRaises(ValueError):
            s.align(baseline, record)
        with self.assertRaises(ValueError):
            s.grade(data, key, record, "after")

    def test_unsealed_verdict_rejected(self):
        trace = s.load("b-after")
        trace["rules"]["full"][0]["verdict"] = "changed"
        with patch.object(s, "read_json", return_value=trace):
            with self.assertRaisesRegex(ValueError, "trace drift"):
                s.load("b-after")

    def test_html_safe(self):
        record = deepcopy(self.report)
        record["cases"][0]["question"] = "</script><img src=x>"
        page = render(record)
        self.assertNotIn("<img src=x>", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn(".innerHTML", page)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_replay_browser(self):
        from playwright.sync_api import sync_playwright
        temp = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(temp) / "index.html"
        path.write_text(render(self.report), encoding="utf8")
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(offline=True, locale="zh-CN")
        errors = []
        page.on("request", lambda r: None if r.url.startswith("file:") else errors.append(r.url))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(5000)
        for width in [390, 1440]:
            page.set_viewport_size({"width": width, "height": 960})
            page.goto(path.as_uri())
            self.assertEqual(page.locator("#case").input_value(), "r7")
            self.assertIn("诊断未命中", page.locator(".card").nth(1).inner_text())
            self.assertIn("严格命中", page.locator(".card").last.inner_text())
            page.locator("article summary").first.click()
            page.locator("#next").click()
            self.assertNotEqual(page.locator("#state").input_value(), "covered")
            page.locator("#group").select_option("mouse")
            self.assertEqual(page.locator("#case option").count(), 8)
            page.locator("#regress").click()
            self.assertEqual(page.locator("#case").input_value(), "r7")
            # Exercise every DOM control combination for the two disjoint cohorts.
            checked = page.evaluate("""() => {
                let n=0;
                for (const cohort of ['fresh','seen']) {
                    g.value=cohort; g.onchange();
                    for (const c of group()) for (const x of c.scenes) for (const method of Object.keys(x.methods)) {
                        q.value=c.id; s.value=x.expected; m.value=method; m.onchange();
                        if ($('question').textContent!==c.question || $('docs').children.length!==x.documents.length ||
                            versions.some((v,i)=>$('comparison').children[i].dataset.grade!==(
                                x.methods[method][v].correct?'correct':'miss')) ||
                            document.documentElement.scrollWidth>innerWidth) throw Error(c.id+' '+method);
                        n++;
                    }
                }
                return n;
            }""")
            self.assertEqual(checked, 576)
            self.assertEqual(errors, [])

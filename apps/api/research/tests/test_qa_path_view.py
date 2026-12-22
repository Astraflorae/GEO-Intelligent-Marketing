"""Recompute the repeat independently and visit all questions with no network."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts import qa_path_view as view


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen, cls.repeat, cls.cards = view.build()

    def test_does_not_merge_post_observation_and_new_results(self):
        self.assertEqual(view.audit.digest(self.repeat),"d2e6b261e7dc3e723b6d09cbed234fd7b6104ed93f33526ad61ce158d6e22f2a")
        self.assertEqual(self.repeat["known"]["changed_text"],[])
        self.assertEqual(len(self.repeat["new"]["changed_text"]),24)
        self.assertEqual(self.frozen["new"]["all"]["after"]["both"],1)
        self.assertEqual(self.repeat["new"]["metrics"]["both"],12)
        self.assertEqual(self.repeat["formal_answer_count"],0)
        self.assertEqual(len(self.cards),96)
        for k,c in self.cards.items():
            self.assertEqual(len(c["panels"]),3)
            for i,p in enumerate(c["panels"]):
                self.assertTrue(set(p["cited"]) <= set(c["facts"]))
                self.assertEqual(bool(p["judgment"]),i!=2 and c["group"]=="new")
        self.assertIn("底部圆键",self.cards["i1-casual"]["panels"][2]["answer"])
        self.assertEqual(self.cards["j3-casual"]["panels"][1]["cited"],["j01"])
        self.assertEqual(self.cards["j3-casual"]["panels"][2]["cited"],["j04"])

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1","offline browser test")
    def test_full_browser_replay(self):
        from playwright.sync_api import sync_playwright
        path = Path(self.enterContext(TemporaryDirectory()))/"看证据.html"
        path.write_text(view.render(self.frozen,self.repeat,self.cards),encoding="utf8")
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(channel="msedge" if os.name == "nt" else None,headless=True)
        self.addCleanup(browser.close)
        issues = []
        for width in (390,1440):
            page=browser.new_page(offline=True,viewport=dict(width=width,height=850))
            page.set_default_timeout(3000)
            page.on("pageerror",lambda e:issues.append(str(e)))
            page.on("request",lambda req:issues.append(req.url) if not req.url.startswith("file:") else None)
            page.goto(path.as_uri())
            self.assertEqual(page.locator("article:visible").get_attribute("id"),"i1-casual")
            for key in view.NOTES:
                page.locator(f'[data-case="{key}"]').click()
                self.assertEqual(page.locator("article:visible").get_attribute("id"),key)
            actual = page.evaluate("""() => {
                const picker=document.querySelector('#question'), result={};
                for (let n=0;n<picker.length;n++){
                    picker.selectedIndex=n;picker.dispatchEvent(new Event("change"));
                    const all=document.querySelectorAll('article:not([hidden])');
                    if(all.length!==1 || all[0].id!==picker.value ||
                       document.documentElement.scrollWidth>innerWidth)throw Error(picker.value);
                    result[picker.value]=[...all[0].querySelectorAll('.answer')].map(e=>e.textContent);
                }
                return result;
            }""")
            self.assertEqual(actual,{q:[p["answer"] for p in row["panels"]] for q,row in self.cards.items()})
            page.locator("#next").click()
            self.assertEqual(page.locator("#question").input_value(),next(iter(self.cards)))
            page.locator("#back").click()
            self.assertEqual(page.locator("#question").input_value(),next(reversed(self.cards)))
            page.close()
        self.assertFalse(issues)

"""Offline tests for marker-to-sentence support, separate from body correctness."""
import csv
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import case_links as links, case_links_view as view, case_questions as qa
from app.research.evaluation_io import read_json
from scripts import replay_case_links as run


class LinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.bundle = run.replay()

    def test_sentence_offsets_with_clusters_prefixes_and_inline_labels(self):
        answer = "🙂第一句。[S1] [S2] 后一问？\n[S3] 另一句。它 [S2] 用蓝牙。"
        spans = [links.adjacent(answer, m) for m in qa.MARKER.finditer(answer)]
        self.assertEqual([s for _, _, s in spans], ["🙂第一句。", "🙂第一句。", "另一句。", "它  用蓝牙。"])
        for a, b, text in spans:
            self.assertEqual(qa.MARKER.sub("", answer[a:b]).strip(), text)

    def test_phantom_citation_and_wrong_id(self):
        row = deepcopy(self.bundle["cells"][0])
        row["answer"] = "S1: S3] [S00] [S]"
        self.assertEqual(links.occurrences(row), [])
        row["answer"] = "测试 [S9]"
        with self.assertRaisesRegex(ValueError, "unmapped"):
            links.occurrences(row)
        row["status"] = "failed"
        self.assertEqual(links.occurrences(row), [])

    def test_no_vacuous_pass_and_no_failure_in_denominator(self):
        self.assertFalse(any(links.flags([], "P").values()))
        self.assertFalse(any(links.flags([dict(state="full", target=False)], "P").values()))
        rows = [dict(status="failed", reason="timeout", flags=None),
                dict(status="succeeded", flags=links.flags([], "P"), links=[])]
        result = links.describe(rows)
        self.assertEqual((result["valid"], result["no_marker"], result["failures"]), (1, 1, {"timeout": 1}))

    def test_disagreements_are_preserved_in_upper_bounds_only(self):
        task, _ = links.prepare(self.bundle)
        a, b = [read_json(qa.BASE / "links" / f"reader-{k}.json") for k in "ab"]
        key = next(k for k, vote in b["votes"].items() if vote == "full")
        b["votes"][key] = "other"
        summary, rows = links.review(self.bundle, a, b)
        self.assertEqual(summary["disputed_ids"], [key])
        self.assertTrue(all(m["state"] == "disputed" for r in rows["cells"] for m in r["links"] if m["id"] == key))
        for state in ("unclear", "disputed"):
            flags = links.flags([dict(target=True, state=state)], "P")
            self.assertTrue(flags["any_upper"] and flags["all_upper"])
            self.assertFalse(flags["any_full"] or flags["all_full"] or flags["core_and_all"])
        for bad in ({**a, "reader": "b"}, {**a, "origin": "human"}, {**a, "tasks_hash": "0"*64},
                    {**a, "votes": {}}, {**a, "votes": {**a["votes"], key: "bad"}}):
            with self.assertRaises(ValueError):
                links.validate(bad, "a", task)
        with patch.object(run, "read_json", side_effect=[a, b]), self.assertRaisesRegex(ValueError, "changed developer"):
            run.replay()

    def test_source_identity_checks(self):
        _, original = run.replay_case_order.replay()
        cell = original["cells"][0]
        cell["target_marker"] = not cell["target_marker"]
        with self.assertRaisesRegex(ValueError, "target mapping"):
            links.prepare(original)
        cell["sources"].append(cell["sources"][0])
        with self.assertRaisesRegex(ValueError, "duplicate source"):
            links.occurrences(cell)

    def test_release_direct_recount(self):
        events = []
        for row in self.bundle["cells"]:
            original = row["answer"]
            ids = {s["citation_id"]: s for s in row["sources"]}
            markers = list(qa.MARKER.finditer(original))
            for m, link in zip(markers, row["links"], strict=True):
                self.assertEqual((link["start"], link["end"]), m.span())
                self.assertEqual(link["evidence"], ids[m[1]]["text"])
                self.assertEqual(link["target"], ids[m[1]]["id"] == row["case_id"])
                events.append(link)
        self.assertEqual(len(events), 245)
        self.assertEqual(len({link["id"] for link in events}), 131)
        self.assertEqual(sum(m["target"] for m in events), 174)
        self.assertEqual(sum(m["target"] and m["a"] == m["b"] == "full" for m in events), 143)
        self.assertEqual(self.summary["combined"]["answers"], dict(
            marker=154, any_full=132, all_full=123, core_and_all=109, any_upper=139, all_upper=130))
        self.assertEqual((self.summary["formal_answers"], self.summary["human_reviews"]), (0, 0))
        self.assertEqual(sum(r["flags"]["core_and_all"] and all(m["state"] == "full" for m in r["links"])
                             for r in self.bundle["cells"]), 105)
        for key, rnd in self.summary["rounds"].items():
            for case, report in rnd["cases"].items():
                if case in {"m185", "seafood-branches"}:
                    self.assertIsNone(report["paired"])
                else:
                    for measure, stats in report["paired"].items():
                        self.assertEqual(stats["valid"], report["valid"] // 2)
                        t = report["by_text"]
                        self.assertEqual(stats["gain"] - stats["loss"],
                                         t["candidate"]["answers"][measure] - t["original"]["answers"][measure])

    def test_repeated_target_and_other_source_do_not_mask_errors(self):
        rows = {r["ordinal"]: r for r in self.bundle["cells"] if r["uniform"]}
        self.assertEqual([(m["citation"], m["state"]) for m in rows[66]["links"]],
                         [("S2", "contradicts"), ("S2", "full")])
        self.assertTrue(rows[66]["flags"]["any_full"])
        self.assertFalse(rows[66]["flags"]["all_full"])
        self.assertTrue(rows[103]["flags"]["core_and_all"])
        self.assertEqual(rows[103]["links"][0]["state"], "other")
        self.assertEqual(rows[98]["links"][0]["state"], "partial")
        self.assertEqual(rows[114]["links"][0]["state"], "unclear")
        self.assertFalse(rows[114]["flags"]["marker"])

    def test_exports_and_inert_data(self):
        stream = io.StringIO(run.table(self.bundle).lstrip("\ufeff"))
        records = list(csv.DictReader(stream))
        self.assertEqual(len(records), 245)
        self.assertEqual(len({(r["round"], r["ordinal"], r["occurrence"]) for r in records}), len(records))
        edited = deepcopy(self.bundle)
        edited["cells"][0]["answer"] = "</script><img src=x onerror=alert(1)>"
        html = view.render(self.summary, edited)
        self.assertNotIn("<img", html)
        self.assertIn("connect-src 'none'", html)
        self.assertIn("CC BY-SA 4.0", html)
        self.assertEqual(html.count("</script>"), 2)
        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "links"
        run.export(root, self.summary, self.bundle)
        self.assertEqual(read_json(root / "answers.json"), self.bundle)
        with self.assertRaises(FileExistsError):
            run.export(root, self.summary, self.bundle)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_all_answers_and_all_citations_on_desktop_and_mobile(self):
        from playwright.sync_api import sync_playwright

        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "viewer"
        run.export(root, self.summary, self.bundle)
        uri = (root / "见引-逐句查引用.html").as_uri()
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        errors = []
        page = browser.new_page(offline=True, service_workers="block")
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
        for w, h in [(390, 844), (1440, 960)]:
            page.set_viewport_size({"width": w, "height": h})
            page.goto(uri)
            self.assertEqual(page.locator("#record").input_value(), "66")
            page.locator("#answer button").nth(1).click()
            self.assertEqual(page.locator("#badge").get_attribute("data-state"), "full")
            for k, expected in [("hours", "98"), ("address", "114"), ("wrong", "103")]:
                page.locator("#" + k).click()
                self.assertEqual(page.locator("#record").input_value(), expected)
            page.locator("#filter").select_option("off")
            self.assertEqual(page.locator("#record option").count(), 2)
            page.locator("#case").select_option("seafood-branches")
            self.assertTrue(page.locator("#detail").is_hidden())
            page.locator("#battery").click()
            page.locator("#next").click()
            self.assertEqual(page.locator("#record").input_value(), "67")
            page.locator("#prev").click()
            self.assertEqual(page.locator("#record").input_value(), "66")
            counts = page.evaluate("""() => {
              const el = k => document.getElementById(k);
              const set = (k,v) => {el(k).value=v; el(k).dispatchEvent(new Event('change'));};
              const check = ok => {if(!ok) throw Error('wrong rendered answer or link');};
              let n=0, total=0;
              for(const r of JSON.parse(el('packet').textContent).cells) {
                const trial=r.uniform?'uniform':'mixed';
                if(el('trial').value!==trial) set('trial',trial);
                set('record',String(r.ordinal));
                check(el('question').textContent===r.question && el('meta').textContent.includes('第 '+r.ordinal+' 次'));
                const buttons=el('answer').querySelectorAll('button');
                check(buttons.length===r.links.length && el('judge').hidden===!r.links.length);
                check(document.documentElement.scrollWidth<=innerWidth);
                n++;
                r.links.forEach((m,i)=>{
                  buttons[i].click();
                  check(el('sentence').textContent===m.sentence && el('evidence').textContent===m.evidence &&
                    el('badge').dataset.state===m.state && el('source').textContent.includes('['+m.citation+']') &&
                    buttons[i].getAttribute('aria-pressed')==='true' && document.documentElement.scrollWidth<=innerWidth);
                  total++;
                });
              }
              return [n,total];
            }""")
            self.assertEqual(counts, [228, 245])
            self.assertEqual(errors, [])

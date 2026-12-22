"""Rebuild all 48 synthetic conditions without a service or a database."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import twin_score as s, twin_run as t
from app.research.evaluation_io import read_json, read_jsonl


class TwinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.key, cls.traces, cls.tasks = t.locked(s.OBS, s.PLAN)
        cls.rows = read_jsonl(s.OBS / "answers.jsonl")
        cls.report = s.replay()

    def test_binding_and_design(self):
        self.assertEqual(t.digest(self.key), s.KEY)
        self.assertEqual(len(self.key), 48)
        self.assertEqual(Counter(x["case"] for x in self.key.values()), {c["id"]: 6 for c in t.cases()})
        self.assertEqual(Counter(x["expected"] for x in self.key.values()), {k: 8 for k in t.SCENES})
        self.assertEqual(len(self.data["site"]), 104)
        self.assertEqual(len(self.data["kb"]), 128)
        self.assertEqual(len(self.data["index_snapshot"]), 120)
        self.assertEqual(sum(len(x["support"]) for x in self.key.values()), 56)
        self.assertEqual(len(self.tasks), 288)
        self.assertEqual(len({r["prompt_hash"] for r in self.tasks}), 127)
        for slot in range(6):
            self.assertEqual(Counter(x["method"] for x in self.tasks[slot::6]), {m: 8 for m in t.METHODS})
        for case in self.report["cases"]:
            by = {x["scene"]: x for x in case["scenes"]}
            self.assertEqual(set(by), t.SCENES.keys())
            for name, (crawl, site, kb, indexed) in t.SCENES.items():
                docs = by[name]["documents"]
                self.assertIs(any(d["layer"] == "site" for d in docs), crawl)
                self.assertEqual({d["layer"] for d in docs if d["required"]},
                                 ({"site"} if site else set()) | ({"kb"} if kb else set()))
                self.assertIs(any(d["required"] and d["layer"] == "kb" and d["indexed"] for d in docs), indexed)
            self.assertEqual([d["text"] for d in by["covered"]["documents"]],
                             [d["text"] for d in by["retrieve_gap"]["documents"]])

    def test_no_reference_fields_and_no_cross_merchant_leakage(self):
        for task in self.tasks:
            truth = self.key[task["qid"]]
            text = task["messages"][1]["content"]
            self.assertNotIn(truth["expected"], text)
            self.assertNotIn(task["qid"], text)
            if task["method"] == "direct":
                self.assertEqual(task["ids"], [])
            if task["method"] in t.SEARCH and truth["expected"] == "retrieve_gap":
                self.assertNotIn(truth["support"]["kb"], task["ids"])
            for code in task["ids"]:
                self.assertIn(t.documents(self.data)[code]["text"], text)
            self.assertEqual(t.digest(task["messages"]), task["prompt_hash"])
        traces = deepcopy(self.traces)
        traces["search"]["adaptive"][0]["hits"] = [self.data["kb"][-1]["id"]]
        with self.assertRaises(ValueError):
            t.plan(self.data, traces)
        with patch.object(t, "cases", return_value=[{**c, "check": "核对文字替换"} for c in t.cases()]):
            self.assertEqual(t.build()[0], self.data)

    def test_ledger_rejects_drift(self):
        for row in (self.rows[:-1], list(reversed(self.rows)), [{**self.rows[0], "elapsed_ms": -1}, *self.rows[1:]],
                    [{**self.rows[0], "method": "new"}, *self.rows[1:]]):
            with self.assertRaises(ValueError):
                s.decode(self.tasks, row, s.PLAN, s.TERMINAL)
        with self.assertRaises(ValueError):
            s.decode(self.tasks, self.rows, s.PLAN, "0" * 64)

    def test_scoring_failures_wrong_sources_and_repeated_prompts(self):
        d = {"D": dict(layer="site", text="甲"), "K": dict(layer="kb", text="乙")}
        truth = dict(support={"kb": "K"}, expected="missing_site", case="toy", sector="mouse")
        base = dict(error=None, ids=["D", "K"], ms=2, prompt="same", index=1, usage=None)
        def score(kb, fact, site=0):
            return s.score(s.prediction(dict(base, answer=dict(decision="缺网页", kb=kb, fact=fact, site=site)),
                                        d, truth), truth)
        self.assertTrue(score(2, "乙")["strict"])
        for i in (1, 3, -1):
            wrong = score(i, "乙")
            self.assertTrue(wrong["correct"] and wrong["wrong_edit"])
            self.assertFalse(wrong["strict"])
            self.assertEqual(wrong["invalid_refs"], 1)
        self.assertTrue(score(2, "甲", 1)["wrong_edit"])
        self.assertFalse(score(2, "乙", 1)["strict"])
        failed = s.score(s.prediction(dict(base, answer=None, error="请求失败"), d, truth), truth)
        counts = s.profiles([failed, score(2, "乙")], True)
        self.assertEqual((counts["n"], counts["valid"], counts["correct"], counts["needed_valid"]), (2, 1, 1, 1))
        self.assertIsNone(counts["total_tokens"])
        self.assertEqual(s.collisions([failed, score(2, "乙"), dict(failed, expected="covered")])["best_constant_per_prompt"], 2)

    def test_recount_from_source(self):
        self.assertEqual(self.report["formal_answers"], 0)
        self.assertEqual(self.report["human_reviews"], 0)
        cases = self.report["cases"]
        for m, stats in self.report["methods"].items():
            items = [scene for case in cases for scene in case["scenes"]]
            results = [item["results"][m] for item in items]
            self.assertEqual(stats["correct"], sum(item["results"][m]["predicted"] == item["scene"] for item in items))
            self.assertEqual(stats["internal"], 24)
            self.assertEqual(stats["required"], 56)
            self.assertEqual(stats["wrong_edits"] + stats["supported_edits"], stats["proposals"])
            self.assertEqual(stats["accepted"], sum(len(set(item["results"][m]["selected"]) &
                                                       {d["id"] for d in item["documents"] if d["required"]}) for item in items))
            if m in t.METHODS:
                self.assertEqual(stats["total_tokens"], sum(r["tokens"] for r in results if r["tokens"] is not None))
                self.assertEqual(sum(self.report["readings"]["methods"][m][k] for k in
                                     (*s.SIX, "empty", "failed", "disputed")), 48)
        for m, row in self.report["search"].items():
            self.assertEqual((row["indexed"], row["all_required"], row["questions"]), (48, 56, 40))
        self.assertEqual(self.report["methods"]["direct"]["prompt_groups"]["best_constant_per_prompt"], 8)

    def test_posthoc_interventions_remain_separate(self):
        new = self.report["recheck"]
        self.assertTrue(new["posthoc"])
        self.assertEqual(set(new["methods"]), set(t.RULES))
        self.assertEqual(new["new_model_calls"], 0)
        old = {row["qid"]: row["results"]["full"] for c in self.report["cases"] for row in c["scenes"]}
        self.assertEqual(set(new["rows"]), set(old))
        fixed, lost = [], []
        for qid, group in new["rows"].items():
            after, before = group["full"], old[qid]
            self.assertEqual(before["retrieved"], after["retrieved"])
            if after["correct"] and not before["correct"]:
                fixed.append(self.key[qid]["case"])
            if before["correct"] and not after["correct"]:
                lost.append(qid)
        self.assertEqual(Counter(fixed), {"d2": 4, "m2": 3})
        self.assertFalse(lost)
        self.assertEqual(new["methods"]["full"]["correct"], 25)
        self.assertEqual(new["methods"]["full"]["supported_edits"], 2)
        self.assertEqual(new["methods"]["full"]["internal_edits"], 0)
        self.assertEqual(self.report["methods"]["full"]["correct"], 18)
        self.assertEqual(t.digest(self.report), "06f107563f415249773b90634671f81ffb8d9c8c762f8b60c74c52838f8978e4")

    def test_readings_and_output_files(self):
        packets = [read_json(s.OBS / f"reader-{k}.json") for k in "ab"]
        packets[1]["labels"].pop(next(iter(packets[1]["labels"])))
        with self.assertRaises(ValueError):
            s.grade(self.report, packets)
        dest = Path(self.enterContext(tempfile.TemporaryDirectory())) / "new"
        s.export(self.report, dest)
        self.assertEqual(read_json(dest / "report.json"), self.report)
        with self.assertRaises(FileExistsError):
            s.export(self.report, dest)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_all_evidence_panels(self):
        from playwright.sync_api import sync_playwright
        dest = Path(self.enterContext(tempfile.TemporaryDirectory())) / "new"
        s.export(self.report, dest)
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        errors = []
        page = browser.new_page(offline=True, service_workers="block")
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: None if req.url.startswith("file:") else errors.append(req.url))
        page.goto((dest / "见引-同题故障对照.html").as_uri())
        self.assertIn('未采集、漏抽取和索引滞后', page.locator('body').inner_text())
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            result = page.evaluate("""cases => {
                const $=s=>document.querySelector(s);
                const choose=(selector,k)=>{ $(selector).value=k; $(selector).dispatchEvent(new Event('change')); };
                let count = 0;
                for (const c of cases) {
                    choose('#merchant', c.id);
                    if ($('#question').textContent!==c.question) throw Error(c.id);
                    for (const s of c.scenes) {
                        $('#scenes button[data-scene="'+s.scene+'"]').click();
                        for(const [key,r] of Object.entries(s.results)){
                            choose('#method',key);
                            const rows=Array.from(document.querySelectorAll('#documents [data-id]'));
                            if(rows.length!==s.documents.length) throw Error('documents');
                            for(const row of rows){
                                const d=row.dataset, doc=s.documents.find(x=>x.id===d.id);
                                if(!doc || !row.textContent.includes(doc.text) ||
                                  String(doc.required)!==d.required || String(doc.indexed)!==d.indexed ||
                                  String(r.selected.includes(d.id))!==d.selected ||
                                  String(r.retrieved.includes(d.id))!==d.retrieved) throw Error('reference '+key);
                            }
                            if (document.documentElement.scrollWidth>innerWidth+1) throw Error('overflow '+key);
                            count++;
                        }
                    }
                }
                return count;
            }""", self.report["cases"])
            self.assertEqual(result, 480)
            page.locator("#merchant").select_option("d2")
            page.locator("#method").select_option("full")
            page.locator('button[data-scene="retrieve_gap"]').click()
            self.assertIn("诊断未命中", page.locator("#prediction").inner_text())
            page.locator("#after").click()
            self.assertIn("诊断命中", page.locator("#prediction").inner_text())
            self.assertEqual(page.locator("#score [data-metric=correct] dd").inner_text(), "25")
            self.assertEqual(page.locator("#merchant").input_value(), "d2")
            page.locator("#before").click()
            self.assertIn("诊断未命中", page.locator("#prediction").inner_text())
        self.assertEqual(errors, [])

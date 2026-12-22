"""The new drafts are a separate design file, never approvals or held questions."""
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
from scripts import mouse_workshop as w


class WorkshopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = w.build()
        cls.questions = {q["id"]: q for q in cls.matrix["questions"]}
        cls.drafts = w.intake.read_json(w.DRAFTS)
        cls.source = w.intake._tables(w.intake.DEFAULT)

    def test_source_inventory_is_unchanged(self):
        self.assertEqual(w.canonical_hash(self.source), w.corpus.RECORDS)
        self.assertEqual(len(self.source["queries_dev"]), 6)
        self.assertEqual(self.matrix["drafts"], "65aa3bdbade778b49a53884aa820623ac72d76d0dcd68de07f63b5d0591632d4")
        self.assertEqual(self.matrix["split"], "dev_draft_only")
        self.assertFalse(any(self.matrix[k] for k in ("approved","formal","generation_allowed")))
        self.assertEqual(self.matrix["absent_brands"], ["双飞燕"])
        self.assertEqual(Counter(q["source"] for q in self.questions.values()), {"original":6, "draft":12})

    def test_per_product_references_and_counts(self):
        products = {p["product_id"] for p in self.source["products"]}
        owners = {f["fact_id"]:f["product_id"] for f in self.source["facts"]}
        counts = Counter()
        for q in self.questions.values():
            self.assertEqual(q["rows"][0]["product"], q["target"])
            self.assertEqual({r["product"] for r in q["rows"]}, products)
            for row in q["rows"]:
                counts[row["state"]] += 1
                self.assertEqual(len(row["checks"]), len(q["needs"]))
                for check in row["checks"]:
                    self.assertTrue(all(owners[fid] == row["product"] for fid in check["ids"]))
        self.assertEqual(counts, {"match":35, "different":29, "unknown":133, "conflict":1})
        self.assertEqual(Counter(q["gap"] for q in self.questions.values()), {1:6, 2:11, None:1})
        self.assertEqual(sum(q["rows"][0]["state"]=="match" for q in self.questions.values()), 17)

    def test_draft_cannot_assign_an_approval_or_foreign_witness(self):
        read_json = w.intake.read_json
        for field, val in [("approved", True), ("split","holdout"), ("witness",["fact-m650-bluetooth"]),
                           ("target","unknown"), ("family","dev-excluded-accessories-weight")]:
            cases = deepcopy(self.drafts)
            cases[0][field] = val
            with patch.object(w.intake, "read_json") as reader:
                reader.side_effect = lambda path: cases if path == w.DRAFTS else read_json(path)
                with self.assertRaises(ValueError):
                    w.build()

    def test_dpi_range_does_not_supply_explicit_steps(self):
        q = self.questions["n01"]
        self.assertEqual(len(q["rows"][0]["checks"]), 2)
        self.assertEqual(len({fid for x in q["rows"][0]["checks"] for fid in x["ids"]}), 1)
        endpoint = next(r for r in q["rows"] if r["name"] == "雷柏 MT750 2025版")
        self.assertEqual(endpoint["state"], "unknown")
        for value in ([800,True], [800,4000.0], [], 800):
            self.assertIsNone(w.vote(self.drafts[0]["needs"][0], dict(attribute="dpi_steps",unit="dpi",
                                  condition={"scope":"listed_steps"}, normalized_value=value)))

    def test_bound_is_only_evidence_for_an_explicit_bound_question(self):
        q = self.questions["n04"]
        fact = next(f for f in self.source["facts"] if f["attribute"]=="connected_device_count"
                    and f["product_id"]==q["target"])
        need = self.drafts[3]["needs"][1]
        self.assertIs(w.vote(need, fact), True)
        self.assertIsNone(w.vote(dict(need, condition={"count_semantics":"switchable_devices"}), fact))
        self.assertIsNone(w.vote(dict(need, condition={"count_semantics":"simultaneous_control"}), fact))
        self.assertEqual(next(r for r in q["rows"] if r["name"]=="绿联 M520")["state"], "conflict")

    def test_battery_and_receiver_are_distinct(self):
        self.assertEqual(self.questions[w.rules.WEIGHT]["rows"][0]["state"], "unknown")
        self.assertIsNone(self.questions[w.rules.WEIGHT]["gap"])
        self.assertEqual(self.questions[w.rules.LINK]["matched_brands"], ["罗技","雷柏"])
        q = self.questions["n06"]
        self.assertEqual(next(r for r in q["rows"] if r["name"]=="雷柏 MT560")["state"], "unknown")
        self.assertEqual(q["rows"][0]["state"], "match")
        self.assertEqual(self.questions["n11"]["matched_brands"], ["绿联","雷柏"])

    def test_cell_size_is_independent_of_chemistry(self):
        for qid, name in (("n05","雷柏 MT560"), ("n08","绿联 MU101")):
            row = next(r for r in self.questions[qid]["rows"] if r["name"] == name)
            self.assertEqual(row["state"], "unknown")
            check = row["checks"][self.questions[qid]["fields"].index("电池类型")]
            self.assertEqual(check["state"], "unknown")
            self.assertIn("电池尺寸", check["reason"])

    def test_receiver_name_cannot_resolve_the_connector(self):
        need = self.drafts[6]["needs"][0]
        row = next(r for r in self.questions["n07"]["rows"] if r["brand"] == "罗技")
        self.assertEqual(row["state"], "unknown")
        self.assertEqual(row["checks"][0]["ids"], ["fact-logitech-m650-receiver_type"])
        for label, expected in (("Type-A",False), ("USB-C",True), ("USB",None), ("Logi Bolt",None)):
            self.assertIs(w.vote(need, dict(attribute="receiver_type", normalized_value=label, condition={})), expected)

    def test_explicit_qualifier_differs_from_missing_weight_conditions(self):
        for qid in ("n09", "n11"):
            check = next(r for r in self.questions[qid]["rows"] if r["name"] == "雷柏 MT760")["checks"][-1]
            self.assertEqual(check["state"], "different")
            self.assertIn("约值", check["reason"])
        self.assertIsNone(w.vote(self.drafts[10]["needs"][1], dict(attribute="weight_g",
                                  normalized_value=81, unit="g", condition={})))
        self.assertIn("是否必需待核", self.questions["n02"]["rows"][0]["checks"][0]["value"])

    def test_no_fusion_across_models_or_snapshots(self):
        facts = self.source["facts"]
        for pair in [[facts[0],facts[1]], [facts[0],dict(facts[0],fact_id="another",sku="different")]]:
            with self.assertRaises(ValueError):
                w.assess("n09", self.drafts[8]["needs"], pair)
        bad = deepcopy(self.source)
        bad["facts"][0]["verification_status"] = "approved"
        with patch.object(w.intake, "_tables", return_value=bad):
            with self.assertRaises(ValueError):
                w.build()

    def test_ranking_counts_distinct_questions_and_products(self):
        by = {(x["brand"],x["attribute"]):x for x in self.matrix["priorities"]}
        self.assertEqual(by["罗技","DPI 档位"]["question_ids"], ["n01","n05","n07","n09","n12"])
        self.assertEqual(by["罗技","DPI 档位"]["products"], 1)
        self.assertEqual(by["绿联","蓝牙连接"]["questions"], 3)
        for p in self.matrix["priorities"]:
            self.assertEqual(p["questions"],len(set(p["question_ids"])))
            self.assertEqual(p["products"],len(set(p["product_ids"])))
            self.assertNotIn(w.rules.WEIGHT,p["question_ids"])

    def test_rebuild_without_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = (Path(folder)/k for k in "ab")
            self.assertEqual(w.export(first), w.export(second))
            self.assertEqual(json.loads((first/"matrix.json").read_bytes()), self.matrix)
            self.assertEqual((first/"无线鼠标开发题核查.html").read_bytes(), (second/"无线鼠标开发题核查.html").read_bytes())
            with self.assertRaises(FileExistsError):
                w.export(first)

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER")=="1", "local Edge")
    def test_all_real_candidate_combinations_offline(self):
        from playwright.sync_api import sync_playwright, expect
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))/"desk"
        w.export(temp)
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name=="nt" else None, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(offline=True)
        errors = []
        page.on("pageerror",lambda exc: errors.append(str(exc)))
        page.on("request",lambda req: None if req.url.startswith("file:") else errors.append(req.url))
        for width in (390,1440):
            page.set_viewport_size(dict(width=width,height=900))
            page.goto((temp/"无线鼠标开发题核查.html").as_uri())
            expect(page.locator("#progress")).to_contain_text("0 / 18")
            page.locator("#near").click()
            expect(page.locator("#pick option")).to_have_count(6)
            page.locator("#source").select_option("draft")
            expect(page.locator("#pick option")).to_have_count(4)
            page.locator("#priority button").first.click()
            expect(page.locator("#brand")).to_have_value("罗技")
            expect(page.locator("#rows details")).to_have_count(1)
            page.locator("#reset").click()
            self.assertEqual(page.evaluate("""() => {
                let count=0;
                for (const q of qs) {
                    $('pick').value=q.id;show();
                    const elements=Array.from(document.querySelectorAll('#rows details'));
                    if(elements.length!==q.rows.length) throw Error('missing product');
                    elements.forEach((el,i)=>{
                        el.open=true;
                        const checks=el.querySelectorAll('.check');
                        if(checks.length!==q.needs.length || !el.textContent.includes(q.rows[i].name)) throw Error('row mismatch');
                        count++;
                    });
                    if(document.documentElement.scrollWidth>innerWidth) throw Error('overflow');
                }
                return count;
            }"""),198)
            self.assertFalse(errors)

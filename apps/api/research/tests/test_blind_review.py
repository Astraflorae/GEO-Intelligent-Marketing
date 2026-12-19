"""Only the blank projection uses the frozen run. All filled answers are temporary toy fixtures."""

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import blind, blind_form
from scripts import blind_review as cli


def toy():
    return {"texts": ["测试店甲有三张桌子。", "测试店乙有两张桌子。"], "items": [
        {"qid": str(i), "method": method, "public": {
            "question": "测试问题" + str(i), "scope": "", "answer": "三张桌子" if i else "无资料",
            "references": {"2": "测试店甲有三张桌子。"} if i in (1, 2) else {},
        }} for i, method in enumerate(blind.METHODS)
    ]}


def sample_label(task):
    if task["answer"] == "无资料":
        return {"response": "明确拒答", "coverage": "不适用", "condition": "不涉及",
                "conflict": "无相关冲突", "note": "仅供单测", "claims": []}
    return {"response": "具体作答", "coverage": "完整", "condition": "保留条件",
            "conflict": "无相关冲突", "note": "仅供单测",
            "claims": [{"quote": task["answer"], "fact": "充分支持",
                        "refs": {key: "充分支持" for key in task["references"]}}]}


def submission(packet, name):
    assert len(packet["tasks"]) <= 4 and all(t["question"].startswith("测试问题") for t in packet["tasks"])
    return {"version": blind.VERSION, "ticket": packet["ticket"], "reviewer": name,
            "cursor": packet["tasks"][0]["code"],
            "rows": [{"code": t["code"], "label": sample_label(t)} for t in packet["tasks"]]}


class BlindReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "test"
        self.data = toy()
        cli.prepare(self.folder, self.data)
        self.plans = cli._plans(self.folder, self.data)
        self.packets = [blind.project(self.data, p) for p in self.plans]
        self.sheets = [submission(p, f"test-{i}") for i, p in enumerate(self.packets)]

    def dump(self, *sheets):
        out = []
        for i, sheet in enumerate(sheets):
            path = self.root / f"test-{i}.json"
            path.write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
            out.append(path)
        return out

    def test_real_run_only_export_blank_order_scope_and_exact_quotations(self):
        data = blind.source()
        raw = blind.read_jsonl(blind.FIXTURES / "local_llm_dev/result.jsonl")[1:]
        self.assertEqual((len(data["items"]), len(data["texts"])), (96, 27))
        plans = blind.assignments(data)
        blind.check_allocations(data, plans)
        for plan in plans:
            public = blind.project(data, plan)
            html = blind_form.render(public)
            for forbidden in ("Qwen", "qwen", "prompt_tokens", "elapsed_ms", "relevance", "judgements",
                              "Q8_0", "hybrid", "adaptive", "direct", "vector", "a-location", "q01", "qid"):
                self.assertNotIn(forbidden, html)
            self.assertIn("connect-src 'none'", html)
            self.assertNotIn("innerHTML", html)
            count = 0
            for entry, task in zip(plan["entries"], public["tasks"]):
                self.assertEqual(set(task), {"code", "question", "scope", "answer", "references"})
                row = raw[entry["index"]]
                reply = json.loads(row["response"]["choices"][0]["message"]["content"])
                self.assertEqual(task["answer"], reply["answer"])
                prompt = row["messages"][1]["content"]
                self.assertIn(task["question"], prompt)
                self.assertIn(task["scope"], prompt)
                self.assertEqual(list(task["references"]), list(map(str, reply["sources"])))
                for k, text in task["references"].items():
                    self.assertIn(f"{k}. {text}", prompt)
                    count += 1
            self.assertEqual(count, 74)

    def test_integrity_private_records_version_and_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            cli.prepare(self.folder, self.data)
        with patch.object(blind, "read_jsonl", return_value=[]), self.assertRaises(ValueError):
            blind.source()
        self.assertEqual(cli.verify(self.folder, self.data)["verified_forms"], 2)
        (self.folder / "review-1.html").write_text("other")
        with self.assertRaises(ValueError):
            cli.verify(self.folder, self.data)
        with self.assertRaises(ValueError):
            blind.check_allocations(self.data, [self.plans[0]] * 2)

    def test_pair_ignores_filename_order_rejects_duplicate_alias_or_duplicate_packet(self):
        files = self.dump(*self.sheets)
        self.assertEqual(cli.check(self.folder, self.data, files[0])["valid_rows"], 4)
        stats = cli.compare(self.folder, self.data, files[::-1])
        self.assertEqual(stats["disputed"], 0)
        with self.assertRaises(ValueError):
            cli.finalize(self.folder, self.data, files[0])
        report = cli.finalize(self.folder, self.data, None)
        self.assertEqual(report["all"]["refusal"], blind.rate(1, 4))
        self.assertEqual(report["all"]["claim_with_supporting_reference"], blind.rate(2, 3))
        self.assertEqual(report["all"]["supporting_references"], blind.rate(2, 2))
        self.assertIsNone(report["methods"]["direct"]["claim_supported"]["rate"])
        with self.assertRaises(FileExistsError):
            cli.finalize(self.folder, self.data, None)
        self.sheets[1]["reviewer"] = "ＴＥＳＴ-0"
        for bad in (self.sheets, [self.sheets[0]] * 2):
            with self.assertRaises(ValueError):
                blind.import_pair(self.data, self.plans, bad)

    def test_label_import_strict_schema_and_binding(self):
        task = next(t for t in self.packets[0]["tasks"] if t["references"])
        label = sample_label(task)
        claim = label["claims"][0]
        for bad in ({"response": "明确拒答"}, {"coverage": "不适用"}, {"extra": True},
                    {"condition": ""}, {"claims": []}, {"claims": [claim, claim]},
                    {"claims": [{**claim, "quote": "新写的主张"}]}, {"claims": [{**claim, "refs": {}}]},
                    {"claims": [{**claim, "refs": {"1": "矛盾"}}]}, {"claims": [{**claim, "fact": ""}]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                blind.validate_label(task, {**label, **bad})
        sheet = self.sheets[0]
        rows = sheet["rows"]
        for bad in ({"ticket": "x"}, {"rows": rows[:-1]}, {"rows": rows[::-1]}, {"rows": [rows[0]] * 4},
                    {"rows": [{**rows[0], "label": None}, *rows[1:]]}, {"reviewer": ""}):
            with self.assertRaises(ValueError):
                blind.validate_sheet({**sheet, **bad}, self.plans[0], self.packets[0])
        invalid = self.root / "duplicate.json"
        invalid.write_text('{"version":1,"version":2}')
        with self.assertRaises(ValueError):
            cli.check(self.folder, self.data, invalid)

    def test_arbitration_is_required_blinded_and_bound_to_ratings(self):
        second = self.sheets[1]["rows"]
        i = next(i for i, entry in enumerate(self.plans[1]["entries"]) if entry["index"] == 1)
        second[i]["label"]["claims"][0]["refs"]["2"] = "矛盾"
        second[i]["label"]["note"] = "此处备注不可进入仲裁包"
        files = self.dump(*self.sheets)
        stats = cli.compare(self.folder, self.data, files)
        self.assertEqual(stats["disputed"], 1)
        self.assertEqual(stats["agreement"]["matched_claim_reference"]["rate"], 0.5)
        self.assertEqual(stats["agreement"]["all_labels_equal"], blind.rate(3, 4))
        path = self.folder / "comparison"
        html = (path / "adjudicate.html").read_text(encoding="utf-8")
        for hidden in ["test-0", "test-1", second[i]["code"], "此处备注不可进入仲裁包"]:
            self.assertNotIn(json.dumps(hidden)[1:-1], html)
        pair = blind.import_pair(self.data, self.plans, self.sheets)
        plan = cli._load(path / "private/initial.json")["plan"]
        third = submission(blind.project(self.data, plan, pair), "test-2")
        wrong = copy.deepcopy(third)
        wrong["rows"][0]["label"]["note"] = ""
        for invalid in (None, {**third, "reviewer": "test-0"}, wrong, {**third, "ticket": "other"}):
            with self.assertRaises(ValueError):
                cli.finalize(self.folder, self.data, self.dump(invalid)[0] if invalid else None)
        self.assertFalse((path / "private/final.json").exists())
        report = cli.finalize(self.folder, self.data, self.dump(third)[0])
        self.assertEqual(report["all"]["claim_reference_pairs_supported"], blind.rate(2, 2))
        self.assertEqual(report, cli.replay(self.folder, self.data))
        final = path / "private/final.json"
        changed = cli._load(final)
        self.assertEqual(len(changed["labels"]), 4)
        changed["summary"]["all"]["n"] = 3
        final.unlink()
        cli._save(final, changed)
        with self.assertRaises(ValueError):
            cli.replay(self.folder, self.data)

    def test_exact_span_matching_and_undefined_agreement(self):
        pair = blind.import_pair(self.data, self.plans, self.sheets)
        pair[1][1]["claims"][0]["quote"] = "桌子"
        self.assertEqual(blind.disputes(pair), [1])
        stats = blind.agreement(pair)
        self.assertEqual(stats["claim_exact_match_f1"], blind.rate(4, 6))
        self.assertEqual(stats["matched_claim_fact"]["denominator"], 2)
        self.assertIsNone(stats["matched_claim_fact"]["kappa"])
        self.assertIsNone(blind.kappa([])["rate"])
        self.assertEqual(blind.kappa([("x", "y"), ("y", "x")])["kappa"], -1)
        self.assertEqual(blind.kappa([("x", "x"), ("y", "y")])["kappa"], 1)
        graded = blind._support_agreement([("难判", "无依据"), ("充分支持", "充分支持"), ("无依据", "矛盾")])
        self.assertEqual(graded["graded_n"], 2)
        self.assertEqual(graded["excluded_unknown_n"], 1)
        self.assertEqual(graded["linear_weighted_kappa"], 1)
        self.assertEqual(graded["denominator"], 3)


if os.environ.get("GEO_BLIND_BROWSER") == "1":
    class BrowserTests(unittest.TestCase):
        def test_temporary_toy_offline_download_and_resume(self):
            from playwright.sync_api import expect, sync_playwright
            with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
                folder = Path(tmp) / "sample"
                data = toy()
                cli.prepare(folder, data)
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
                page.set_default_timeout(3000)
                loc = page.locator

                def fill(review):
                    loc("#alias").fill(review["reviewer"])
                    for i, row in enumerate(review["rows"]):
                        loc("#page").select_option(index=i)
                        label = row["label"]
                        for j, key in enumerate(blind.FIELDS):
                            s = loc("#decisions select").nth(j)
                            if not s.is_disabled():
                                s.select_option(label[key])
                        for j in range(loc("#claims select").count()):
                            loc("#claims select").nth(j).select_option("充分支持")
                        loc("#note").fill(label["note"])
                    expect(loc("#save")).to_have_text("导出完整答卷")
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                    with page.expect_download() as exported:
                        loc("#save").click()
                    return exported.value.path()

                files = []
                for i, plan in enumerate(cli._plans(folder, data), 1):
                    page.goto((folder / f"review-{i}.html").as_uri())
                    packet = blind.project(data, plan)
                    sheet = submission(packet, f"toy{i}")
                    if i == 2:
                        sheet["rows"][0]["label"]["conflict"] = "难判"
                    out = Path(tmp) / f"out{i}.json"
                    out.write_bytes(fill(sheet).read_bytes())
                    files.append(out)
                    page.reload()
                    expect(loc("#progress")).to_have_text("已填 0 / 4")
                    loc("#file").set_input_files(out)
                    expect(loc("#progress")).to_have_text("已填 4 / 4")
                self.assertEqual(cli.compare(folder, data, files)["disputed"], 1)
                page.goto((folder / "comparison/adjudicate.html").as_uri())
                packet = json.loads(loc("#input").text_content())
                out = Path(tmp) / "third.json"
                out.write_bytes(fill(submission(packet, "toy3")).read_bytes())
                self.assertEqual(cli.finalize(folder, data, out)["all"]["n"], 4)
                self.assertFalse(errors)
                browser.close()


if __name__ == "__main__":
    unittest.main()

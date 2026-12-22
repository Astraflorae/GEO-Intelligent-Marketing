"""Synthetic returns exist in test memory only. Never use test output as a human judgment."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import case_links as links, link_review as study
from scripts import replay_case_order, review_case_links as cli


def mock_return(packet, person="TEST-A", label="full"):
    return dict(protocol=packet["protocol"], form=packet["form"], binding=packet["binding"], reviewer=person,
                entries=[dict(code=r["code"], label=label, note="虚构测试专用") for r in packet["tasks"]])


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = replay_case_order.replay()[1]
        cls.tasks, cls.events = study.source(cls.bundle)

    def setUp(self):
        self.host, self.packets = study.issue(self.bundle)
        self.a = mock_return(self.packets[0])
        self.b = mock_return(self.packets[1], "TEST-B")

    def test_independent_order_identical_inputs_no_answer_fields(self):
        orders = []
        for p in self.packets:
            self.assertEqual(set(p), {"protocol", "form", "binding", "tasks"})
            self.assertEqual(len(p["tasks"]), 131)
            self.assertTrue(all(set(t) == {"question", "evidence", "sentence", "code"} for t in p["tasks"]))
            orders.append([{k: v for k, v in row.items() if k != "code"} for row in p["tasks"]])
            self.assertCountEqual(orders[-1], list(self.tasks.values()))
        self.assertNotEqual(*orders)
        self.assertFalse({r["code"] for r in self.packets[0]["tasks"]} & {r["code"] for r in self.packets[1]["tasks"]})
        self.assertEqual(self.packets, [p for p, _ in study.forms(self.tasks, self.host["batch"])])
        self.assertNotEqual(self.host, study.issue(self.bundle)[0])
        broken = deepcopy(self.bundle)
        broken["cells"][0]["answer"] = "篡改[ S1 ]"
        broken["cells"][0]["question"] += "?"
        with self.assertRaises(ValueError):
            study.source(broken)

    def test_wrong_batch_role_structure_and_incomplete_votes(self):
        host2, _ = study.issue(self.bundle)
        for host, a, b in [(host2, self.a, self.b), (self.host, self.b, self.a),
                           (self.host, self.a, self.a), ({**self.host, "bindings": []}, self.a, self.b),
                           ({**self.host, "batch": 0}, self.a, self.b)]:
            with self.assertRaises(ValueError):
                study.compare(self.bundle, host, a, b)
        for change in (dict(entries=[]), dict(entries=self.b["entries"][:-1]), dict(reviewer="test-a"),
                       dict(binding=self.a["binding"]), dict(origin="human"), dict(reviewer=""), dict(reviewer="A B"),
                       dict(reviewer="X" * 17), dict(reviewer=True), dict(protocol="open-case-links-dev-1")):
            with self.subTest(fields=change.keys()), self.assertRaises(ValueError):
                study.compare(self.bundle, self.host, self.a, {**self.b, **change})
        for changes in (dict(code=self.b["entries"][1]["code"]), dict(code="unknown"), dict(note="123"),
                        dict(label=""), dict(label="supported"), dict(note="\0invalid"), dict(note="bad\ud800"),
                        dict(note="三" * 241), dict(note=None), dict(note="   x    "), dict(score=True)):
            b = deepcopy(self.b)
            b["entries"][0].update(changes)
            with self.subTest(fields=changes.keys()), self.assertRaises(ValueError):
                study.compare(self.bundle, self.host, self.a, b)

    def test_confusion_macro_and_zero_variance(self):
        pairs = [("full", "full"), ("partial", "partial"), ("partial", "full"), ("full", "full")]
        result = study.agreement(pairs, links.LABELS)
        self.assertEqual(result["observed"], .75)
        self.assertEqual(result["expected"], .5)
        self.assertEqual(result["kappa"], .5)
        self.assertEqual(result["matrix"]["partial"]["full"], 1)
        self.assertEqual(result["matrix"]["full"]["partial"], 0)
        self.assertEqual(study.agreement([("x", "y"), ("y", "x")], ("x", "y"))["kappa"], -1)
        self.assertIsNone(study.agreement([], links.LABELS)["kappa"])
        self.b["entries"].reverse()
        result = study.compare(self.bundle, self.host, self.a, self.b)
        self.assertIsNone(result["six_labels"]["kappa"])
        self.assertEqual(result["six_labels"]["matched"], 131)
        self.assertEqual(result["combined"]["answers"]["all_full"], 154)
        self.assertEqual(result["combined"]["all_links"]["full"], 245)
        self.assertEqual(result["combined"]["target_links"]["full"], 174)
        self.assertEqual(result["disagreements"], [])
        self.assertFalse(result["identity_verified"])
        self.assertEqual(result["formal_answers"], 0)
        raw = json.dumps(result, ensure_ascii=False)
        for token in ("TEST-A", "TEST-B", "虚构测试专用"):
            self.assertNotIn(token, raw)

    def test_disputed_is_not_a_vote_and_does_not_collapse_positions(self):
        issued = study.forms(self.tasks, self.host["batch"])
        counts = Counter(item["id"] for row in self.events for item in row)
        key, frequency = counts.most_common(1)[0]
        for data, (_, mapping), vote in zip((self.a, self.b), issued, ("absent", "other")):
            for entry in data["entries"]:
                entry["label"] = vote if mapping[entry["code"]] == key else "unclear"
        result = study.compare(self.bundle, self.host, self.a, self.b)
        self.assertEqual(result["six_labels"]["matched"], 130)
        self.assertEqual(result["full_vs_rest"]["matched"], 131)
        self.assertIsNone(result["full_vs_rest"]["kappa"])
        self.assertEqual(len(result["disagreements"]), 1)
        item, = result["disagreements"]
        self.assertEqual(item["task"], key)
        self.assertEqual(len(item["positions"]), frequency)
        self.assertEqual(frequency, 9)
        self.assertEqual(result["combined"]["all_links"]["disputed"], frequency)
        self.assertEqual(result["combined"]["answers"]["all_upper"], 154)
        self.assertEqual(result["combined"]["answers"]["any_full"], 0)
        self.assertEqual(sum(d["all_links"]["total"] for d in result["rounds"].values()), 245)
        for loc in item["positions"]:
            row, = [c for c in self.bundle["cells"] if c["ordinal"] == loc["ordinal"]
                    and c["uniform"] == (loc["round"] == "uniform")]
            self.assertEqual(links.occurrences(row)[loc["occurrence"] - 1]["id"], key)

    def test_strict_file_and_no_overwrite(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        f = folder / "bad.json"
        for data in (b'{"note":"1","note":"2"}', b'{"x":NaN}', b"2" * 1_048_577, b"\xff"):
            f.write_bytes(data)
            with self.assertRaises(ValueError):
                study.load(f)
        cli.write(folder / "return.json", self.a)
        with self.assertRaises(FileExistsError):
            cli.write(folder / "return.json", self.b)
        self.assertEqual(study.load(folder / "return.json"), self.a)

    def test_portable_issuance(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sheets"
        self.assertEqual(cli.issue(self.bundle, folder)["returns"], 0)
        with self.assertRaises(FileExistsError):
            cli.issue(self.bundle, folder)
        host = study.load(folder / "host.json")
        self.assertEqual(set(p.name for p in folder.iterdir()), {"host.json", "review-a.html", "review-b.html"})
        for i, side in enumerate("ab"):
            text = (folder / f"review-{side}.html").read_text("utf-8")
            for marker in (host["batch"], host["bindings"][1-i], "reader-a", "ai_development_only", "prompt_hash",
                           "case_id", "target_marker", "developer_checks", "localStorage", "sessionStorage"):
                self.assertNotIn(marker, text)
            for marker in (host["bindings"][i], "CC BY-SA 4.0", "5457003", "1336537962", "1371314094", "1384625181"):
                self.assertIn(marker, text)

    @unittest.skipUnless(os.getenv("GEO_REVIEW_BROWSER") == "1", "opt-in local browser")
    def test_browser_local_return_and_restore(self):
        from playwright.sync_api import expect, sync_playwright
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cli.issue(self.bundle, base / "forms")
        host = study.load(base / "forms/host.json")
        issued = study.forms(self.tasks, host["batch"])
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        returns, errors = [], []
        for i, width in enumerate((390, 1440)):
            side = "ab"[i]
            packet = issued[i][0]
            page = browser.new_page(viewport={"width": width, "height": 880}, offline=True, service_workers="block")
            page.set_default_timeout(5000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("request", lambda req: None if req.url.startswith("file:") else errors.append(req.url))
            page.goto((base / f"forms/review-{side}.html").as_uri())
            element = page.locator
            expect(element("#progress")).to_have_text("已完成 0 / 131")
            self.assertEqual(element("#packet").evaluate("el => JSON.parse(el.textContent)"), packet)
            self.assertEqual(element("input[name=label]").count(), 6)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
            expect(element("#export")).to_be_disabled()
            element("#reviewer").fill(f"TEST-{side}")
            element('input[value="partial"]').check()
            element("#note").fill("  练习数据🧪  ")
            expect(element("#progress")).to_have_text("已完成 1 / 131")
            with page.expect_download() as download:
                element("#save").click()
            draft = base / f"draft-{side}.json"
            download.value.save_as(draft)
            self.assertEqual(study.load(draft)["entries"],
                             [dict(code=packet["tasks"][0]["code"], label="partial", note="练习数据🧪")])
            element("#next").click()
            expect(element("#jump")).to_have_value("2")
            element("#file").set_input_files(str(draft))
            element("#cancel").click()
            expect(element("#jump")).to_have_value("2")
            page.reload()
            expect(element("#progress")).to_have_text("已完成 0 / 131")
            element("#file").set_input_files(str(draft))
            expect(element("#progress")).to_have_text("已完成 1 / 131")
            element("#prev").click()
            expect(element("#note")).to_have_value("练习数据🧪")
            other = base / f"foreign-{side}.json"
            cli.write(other, mock_return(issued[1-i][0]))
            element("#file").set_input_files(str(other))
            expect(element("#notice")).to_contain_text("无法恢复")
            expect(element("#note")).to_have_value("练习数据🧪")
            filled = base / f"fixture-{side}.json"
            cli.write(filled, mock_return(packet, f"TEST-{side}"))
            element("#file").set_input_files(str(filled))
            element("#replace").click()
            expect(element("#progress")).to_have_text("已完成 131 / 131")
            with page.expect_download() as download:
                element("#export").click()
            out = base / f"fixture-return-{side}.json"
            download.value.save_as(out)
            returns.append(study.load(out))
            self.assertEqual(returns[-1], study.load(filled))
            page.close()
        self.assertEqual(study.compare(self.bundle, host, *returns)["six_labels"]["matched"], 131)
        self.assertEqual(errors, [])

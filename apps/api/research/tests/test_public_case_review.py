"""Use the real release for empty projections only. All completed ballots use invented tasks."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import case_questions as qa, public_case_review as core
from scripts import public_case_review as cli


def fake():
    tasks, keys = [], []
    for i in range(2):
        answer = f"🍎 测试物品 {i} 是红色 [S1]。另有蓝色 [S1]。"
        task = dict(question=f"虚构问题 {i}", answer=answer, sources=[
            dict(citation_id="S1", text="虚构物品有红色和蓝色。", credit=1),
            dict(citation_id="S2", text="另一个虚构物品有黑色。", credit=1)],
            markers=[dict(citation_id=m[1], start=m.start(), end=m.end()) for m in qa.MARKER.finditer(answer)])
        tasks.append(task)
        keys.append(dict(ordinal=i+1, case_id=f"fiction-{i}", prompt_hash=str(i), kind="fiction",
                         arm="fiction", sources=["fixture", "other"]))
    return tasks, keys, [["虚构作者", "虚构资料", "https://fixture.invalid/"]]


def packet(path):
    html = path.read_text(encoding="utf-8")
    return json.loads(re.search(r'<script type="application/json" id="packet">(.*?)</script>', html)[1])


def fictional_ballot(path, alias):
    data = packet(path)
    rows = []
    for task in data["tasks"]:
        assert task["question"].startswith("虚构问题")
        label = {k: choices[0] for k, choices in data["fields"].items()}
        label.update(note="私下说明-" + alias, links=[
            dict(start=m["start"], support="充分支持", quote="红色和蓝色") for m in task["markers"]])
        rows.append(dict(code=task["code"], label=label))
    return dict(version=data["version"], ticket=data["ticket"], reviewer=alias, cursor=rows[0]["code"],
                reviewed_at="2026-12-19T10:30:00+08:00", rows=rows)


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.enterContext(patch.object(cli, "ROOT", root))
        self.folder = root / ".local/goal/public-review-a"
        self.first = self.folder / "review-1.html"
        self.second = self.folder / "review-2.html"
        self.third = self.folder / "adjudicate.html"

    def run_cli(self, *args, fail=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--batch", "a", *args])
        self.assertEqual(code, 2 if fail else 0, err.getvalue())
        for secret in ("fiction", "私下说明", "alias", "secret", str(self.folder)):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())
        return err.getvalue().strip() if fail else json.loads(out.getvalue())

    def submit(self, name, sheet):
        (self.folder / "returns" / name).write_text(json.dumps(sheet), encoding="utf-8")

    def practice(self):
        self.enterContext(patch.object(core, "_release", side_effect=fake))
        self.run_cli("prepare")
        a = fictional_ballot(self.first, "alias-1")
        b = fictional_ballot(self.second, "alias-2")
        self.submit("A.json", a)
        self.submit("B.json", b)
        return a, b

    def test_empty_forms_exact_public_release_only(self):
        result = self.run_cli("prepare")
        self.assertEqual((result["tasks_per_review"], result["marker_occurrences"]), (24, 30))
        self.assertEqual(self.run_cli("verify")["formal_answer_count"], 0)
        plans = cli.archive.load(self.folder / "private/assignment.json")["plans"]
        run = qa.verify(core.read_json(qa.BASE / "case_answers.json"))
        codes = set()
        for file, plan in zip([self.first, self.second], plans, strict=True):
            data = packet(file)
            self.assertEqual(set(data), {"version", "ticket", "credits", "adjudicate", "tasks",
                                         "fields", "support", "quote_required"})
            self.assertEqual(len(data["credits"]), 4)
            html = file.read_text(encoding="utf-8")
            self.assertIn("CC BY-SA 4.0", html)
            self.assertIn("connect-src 'none'", html)
            self.assertNotIn(qa.RUN_HASH, html)
            self.assertNotIn("研发观察", html)
            previous = None
            for task, entry in zip(data["tasks"], plan["entries"], strict=True):
                i = entry["index"]
                job = run["plan"]["jobs"][i]
                self.assertEqual(set(task), {"question", "answer", "code", "sources", "markers"})
                self.assertEqual(task["answer"], run["responses"][i]["answer"])
                self.assertEqual(task["question"], job["question"])
                self.assertNotEqual(previous, job["case_id"])
                previous = job["case_id"]
                codes.add(task["code"])
                for n, (actual, original) in enumerate(zip(task["sources"], job["inputs"], strict=True), 1):
                    self.assertEqual(set(actual), {"text", "citation_id", "credit"})
                    self.assertEqual((actual["text"], actual["citation_id"]), (original["text"], f"S{n}"))
                    ref = next(case for case in qa.corpus() if case["id"] == original["id"])
                    self.assertEqual(data["credits"][actual["credit"] - 1],
                                     [ref["source_author"], ref["source_title"], ref["source_url"]])
                for marker in task["markers"]:
                    self.assertEqual(task["answer"][marker["start"]:marker["end"]], "[" + marker["citation_id"] + "]")
        self.assertEqual(len(codes), 48)
        self.run_cli("prepare", fail=True)
        self.first.write_bytes(b"changed")
        self.run_cli("verify", fail=True)

    def test_source_drift_refused_before_preparation(self):
        with patch.object(qa, "RUN_HASH", "0"*64):
            self.run_cli("prepare", fail=True)
        self.assertFalse(self.folder.exists())

    def test_consensus_and_receipt_replay(self):
        self.practice()
        result = self.run_cli("compare", "B.json", "A.json")
        self.assertFalse(result["adjudication_required"])
        self.assertFalse(self.third.exists())
        self.run_cli("finalize", "B.json", fail=True)
        self.assertEqual(self.run_cli("finalize")["reviewed_n"], 2)
        final = self.folder / "private/final"
        self.assertFalse((final / "review-roles.json").exists())
        self.assertNotIn("review_roles_hash", cli.archive.load(final / "receipt.json"))
        self.assertEqual(self.run_cli("replay")["formal_answer_count"], 0)
        self.run_cli("finalize", fail=True)
        report = self.folder / "private/final/summary.json"
        summary = core.read_json(report)
        self.assertEqual(summary["agreement"]["links"]["denominator"], 4)
        self.assertIsNone(summary["agreement"]["links"]["kappa"])
        self.assertEqual(summary["outcomes"]["basis"], {"充分支持": 2})
        report.write_text("{}", encoding="utf-8")
        self.run_cli("replay", fail=True)

    def test_disputes_only_and_no_reviewer_leak_to_adjudicator(self):
        a, b = self.practice()
        b["rows"][0]["label"]["links"][1].update(support="无依据", quote="")
        self.submit("B.json", b)
        self.assertEqual(self.run_cli("compare", "A.json", "B.json")["disagreements"], 1)
        self.run_cli("compare", "A.json", "B.json", fail=True)
        self.run_cli("finalize", fail=True)
        third = packet(self.third)
        self.assertEqual(len(third["tasks"]), 1)
        opinions = third["tasks"][0]["opinions"]
        self.assertCountEqual([o["links"][1] for o in opinions], ["无依据", "充分支持"])
        raw = json.dumps(third, ensure_ascii=False)
        for secret in ("私下说明", "alias", a["ticket"], b["rows"][0]["code"]):
            self.assertNotIn(secret, raw)
        c = fictional_ballot(self.third, "alias-3")
        for bad in (dict(c, reviewer="ALIAS-1"), dict(c, reviewed_at="2020-01-01T00:00:00Z")):
            self.submit("C.json", bad)
            self.run_cli("finalize", "C.json", fail=True)
        self.submit("C.json", c)
        self.assertTrue(self.run_cli("check", "C.json")["adjudication"])
        self.run_cli("finalize", "C.json")
        self.assertEqual(self.run_cli("replay")["disagreements"], 1)
        self.third.write_bytes(b"edited")
        self.run_cli("replay", fail=True)

    def test_reject_drafts_unknown_fields_order_and_identity(self):
        a, b = self.practice()
        for invalid in [dict(a, draft=True), dict(a, version="claim-review-v1"),
                        dict(a, ticket=b["ticket"]), dict(a, reviewed_at="2026-12-01T10:00:00"),
                        dict(a, rows=a["rows"][:1]), dict(a, rows=a["rows"][::-1])]:
            self.submit("bad.json", invalid)
            self.run_cli("check", "bad.json", fail=True)
        self.submit("B.json", dict(b, reviewer="ALIAS-1"))
        self.run_cli("compare", "A.json", "B.json", fail=True)
        self.run_cli("compare", "A.json", "A.json", fail=True)
        self.run_cli("check", "../secret.json", fail=True)
        self.run_cli("check", "secret.json", fail=True)
        self.assertFalse((self.folder / "private/initial.json").exists())

    def test_every_marker_occurrence_and_actual_input_quote_checked(self):
        a, _ = self.practice()
        self.assertEqual(self.run_cli("check", "A.json")["valid_rows"], 2)
        for change in (dict(start=True), dict(start=0), dict(quote="黑色"), dict(support="矛盾", quote=""),
                       dict(support="无依据"), dict(support="unknown")):
            altered = deepcopy(a)
            altered["rows"][0]["label"]["links"][0].update(change)
            self.submit("bad.json", altered)
            self.run_cli("check", "bad.json", fail=True)
        links = a["rows"][0]["label"]["links"]
        for change in (dict(links=links[:1]), dict(links=links[::-1]), dict(note="  "),
                       dict(coverage=""), dict(basis=True), dict(target=True)):
            altered = deepcopy(a)
            altered["rows"][0]["label"].update(change)
            self.submit("bad.json", altered)
            self.run_cli("check", "bad.json", fail=True)

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "optional offline browser")
    def test_empty_public_forms_two_widths(self):
        from playwright.sync_api import sync_playwright, expect
        self.run_cli("prepare")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("request", lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None)
            page.set_default_timeout(3000)
            for width, file in ((390, self.first), (1440, self.second)):
                page.set_viewport_size(dict(width=width, height=850))
                page.goto(file.as_uri())
                expect(page.locator("#progress")).to_contain_text("0 / 24")
                page.locator("#credits summary").click()
                expect(page.locator("#credits")).to_contain_text("Wikivoyage 贡献者")
                markers = 0
                for i, task in enumerate(packet(file)["tasks"]):
                    page.locator("#page").select_option(index=i)
                    self.assertEqual(page.locator("#answer").text_content(), task["answer"])
                    markers += page.locator("mark").count()
                    self.assertEqual(page.locator("#links select").count(), len(task["markers"]))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                self.assertEqual(markers, 30)
                expect(page.locator("#progress")).to_contain_text("0 / 24")
            self.assertEqual(errors, [])
            browser.close()

    @unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "optional offline browser")
    def test_fictional_browser_draft_resume_and_complete(self):
        from playwright.sync_api import sync_playwright, expect
        self.enterContext(patch.object(core, "_release", side_effect=fake))
        self.run_cli("prepare")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(offline=True, viewport=dict(width=390, height=850))
            page.set_default_timeout(3000)
            page.goto(self.first.as_uri())
            loc = page.locator
            expect(loc("#question")).to_contain_text("虚构问题")
            loc("#reviewer").fill("alias-test")
            loc("#save").click()
            expect(loc("#info")).to_contain_text("尚未填完")
            loc("#note").fill("虚构理由 <img src=x>")
            with page.expect_download() as draft:
                loc("#draft").click()
            page.reload()
            loc("#file").set_input_files(draft.value.path())
            expect(loc("#info")).to_contain_text("已恢复本表草稿")
            expect(loc("#note")).to_have_value("虚构理由 <img src=x>")
            expect(loc("img")).to_have_count(0)
            for i in range(2):
                loc("#page").select_option(index=i)
                for box in loc("#decisions select").all():
                    box.select_option(index=1)
                for box in loc("#links select").all():
                    box.select_option("充分支持")
                for box in loc(".quote").all():
                    box.fill("红色和蓝色")
                loc("#note").fill("虚构理由")
            expect(loc("#progress")).to_contain_text("2 / 2")
            with page.expect_download() as saved:
                loc("#save").click()
            saved.value.save_as(self.folder / "returns/browser.json")
            self.assertEqual(self.run_cli("check", "browser.json")["valid_rows"], 2)
            browser.close()


if __name__ == "__main__":
    unittest.main()

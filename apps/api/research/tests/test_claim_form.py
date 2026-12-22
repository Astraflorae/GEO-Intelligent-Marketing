"""Exercise the offline claim form with temporary synthetic ballots only."""

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import attribution, claim_blind
from app.research.evaluation import ARMS, canonical_hash as digest


INERT = '</script><b id="fixture-tag">纯文本</b>'
CLAIM = "周末供应🍵绿茶"
ANSWER = f"🌿 推荐青杏茶社。{CLAIM}[S1][S99]。"
SOURCE = f"🍃 摘要：{CLAIM}。原文：青杏茶社{CLAIM}。{INERT}"
REFUSAL = "🗒️ 暂时无法确定。[S1][S99]"
EMPTY = "请补充问题。"


def study(first_answer=ANSWER, *, third_answer=EMPTY):
    """Three possible responses to one question, bound to a test-only T07 ledger."""
    question = "周末喝茶去哪里？" + INERT
    target = dict(target_document_id="page", target_merchant_id="tea")
    versions = {arm: digest([arm, SOURCE]) for arm in ARMS}
    plan = dict(mode="synthetic", experiment_id="claim-form-test", config_hash=digest("toy"),
                targets=[dict(**target, versions=versions, background_hash=digest([]),
                              internal_fault=False, should_repair=False)],
                questions=[dict(**target, question_id="q", natural_recommendation=True, fact_ids=["f1"])])
    sources = [dict(citation_id="S1", text=SOURCE)]
    audit, contexts, answers = [], [], []
    for arm, answer in zip(ARMS, (first_answer, REFUSAL, third_answer), strict=True):
        page = dict(rank=1, document_id="page", version_hash=versions[arm], start=0, end=len(SOURCE))
        audit.append(dict(**target, probe_id=arm, arm=arm, question_id="q", synthetic=True,
                          target_version_hash=versions[arm], background_hash=digest([]), target_rank=1,
                          input_hash=digest([dict(question_id="q", text=question), None]),
                          context_hash=digest([question, sources]), pages=[page],
                          context_map=[dict(**page, citation_id="S1")]))
        contexts.append(dict(probe_id=arm, question=question, sources=sources))
        answers.append(dict(probe_id=arm, synthetic=True, scope_hash=digest(plan), status="succeeded",
                            actual_sources=sources, answer=answer,
                            usage=dict(input_tokens=None, output_tokens=None, latency_ms=None, cost_cny=None)))
    inputs = plan, audit, contexts, answers
    return claim_blind.Study("synthetic", inputs, attribution.build_review_tasks(*inputs))


def assignment(indices, adjudicate=False):
    return dict(adjudicate=adjudicate, entries=[
        dict(code=f"{i + (10 if adjudicate else 0):020x}", index=i, swap=False) for i in indices
    ])


def highlight(node, quote):
    from playwright.sync_api import expect

    # Select the last occurrence in DOM UTF-16 units. The exported span must use Python code points.
    selected = node.evaluate("""(root, quote) => {
        const all = root.textContent, start = all.lastIndexOf(quote), end = start + quote.length;
        if (start < 0) throw Error("missing fixture quote");
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        const range = document.createRange();
        let offset = 0;
        for (let text = walker.nextNode(); text; text = walker.nextNode()) {
            const next = offset + text.length;
            if (offset <= start && start < next) range.setStart(text, start - offset);
            if (offset < end && end <= next) { range.setEnd(text, end - offset); break; }
            offset = next;
        }
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        return String(selection);
    }""", quote)
    if selected != quote:
        raise AssertionError("fixture selection failed")
    origin = node.get_attribute("id")
    expect(node.page.locator("#selection")).to_have_text(
        f"已选 {'回答' if origin == 'answer' else origin.removeprefix('source-')} · {quote}")


@unittest.skipUnless(os.environ.get("GEO_REVIEW_BROWSER") == "1", "opt-in offline browser test")
class ClaimFormBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        self.folder = Path(self.enterContext(TemporaryDirectory()))
        driver = self.enterContext(sync_playwright())
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        self.addCleanup(browser.close)
        self.page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
        self.page.set_default_timeout(3500)
        self.loc = self.page.locator
        self.errors = []
        self.downloads = []
        self.page.on("download", lambda event: self.downloads.append(event))
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on("request", lambda req: self.errors.append(req.url) if not req.url.startswith("file:") else None)
        self.study = study()

    def render(self, packet):
        from app.research import claim_form

        path = self.folder / "toy.html"
        path.write_bytes(claim_form.render(packet).encode("utf-8"))
        self.page.goto(path.as_uri())
        self.assertIn(INERT, self.loc("#question").text_content())
        self.assertIn(INERT, self.loc("#source-S1").text_content())
        self.assertEqual(self.loc("#fixture-tag").count(), 0)
        self.assertIn("connect-src 'none'", self.page.content())

    def blocked(self):
        if self.loc("#save").is_enabled():
            self.loc("#save").click()

    def download(self, button, name):
        with self.page.expect_download() as exported:
            self.loc(button).click()
        out = self.folder / name
        exported.value.save_as(out)
        return out

    def test_repeated_citation_needs_two_consistent_reviews(self):
        from playwright.sync_api import expect

        example = study(ANSWER.replace("[S99]", "[S1]"))
        plan = assignment(range(3))
        self.render(example.packet(plan))
        loc = self.loc
        loc("#reviewer").fill("fixture_1")
        loc("#mode").select_option("answer")
        highlight(loc("#answer"), CLAIM)
        loc("#addClaim").click()
        loc(".claim .relevant").select_option("true")
        loc(".claim .correct").select_option("true")
        cards = loc(".citation")
        expect(cards).to_have_count(2)
        self.assertNotEqual(cards.first.locator("b").inner_text(), cards.last.locator("b").inner_text())
        for index, card in enumerate((cards.first, cards.last)):
            card.locator("select.support").select_option("supported" if not index else "partial")
            if index:
                expect(loc("#warning")).to_contain_text("保持支持判断一致")
                card.locator("select.support").select_option("supported")
            highlight(loc("#source-S1"), CLAIM)
            card.locator(".addEvidence").click()
        loc("#next").click()
        loc("#mode").select_option("refusal")
        loc("#noClaim").fill("未给出事实主张")
        for reason in loc(".orphan").all():
            reason.fill("拒答后未关联主张")
        loc("#next").click()
        loc("#mode").select_option("empty")
        loc("#noClaim").fill("\u200b")
        self.blocked()
        expect(loc("#warning")).to_contain_text("解释没有主张")
        loc("#noClaim").fill("仅澄清")
        sheet = json.loads(self.download("#save", "repeated.json").read_bytes())
        records = example.validate(plan, sheet)
        links = records[0]["labels"]["claims"][0]["citations"]
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["start"] + 4, links[1]["start"])
        self.assertTrue(all(link["evidence"][0]["quote"] == CLAIM for link in links))
        self.assertFalse(self.errors)

    def test_spans_draft_refusal_and_complete_import(self):
        from playwright.sync_api import expect

        plan = assignment(range(3))
        packet = self.study.packet(plan)
        self.render(packet)
        loc = self.loc
        self.blocked()
        expect(loc("#info")).to_contain_text("本人代号")
        loc("#reviewer").fill("fixture_1")
        self.blocked()
        expect(loc("#warning")).to_contain_text("回答方式")
        loc("#mode").select_option("answer")
        highlight(loc("#answer"), "青杏茶社")
        loc("#addMention").click()
        loc(".merchant").fill("tea")
        highlight(loc("#answer"), "推荐青杏茶社")
        loc(".addRecommendation").click()
        highlight(loc("#answer"), CLAIM)
        loc("#addClaim").click()
        loc(".claim .relevant").select_option("true")
        loc(".claim .correct").select_option("true")
        loc(".claim .facts").fill("f1")
        support = loc(".citation select.support")
        expect(support).to_have_count(2)
        support.first.select_option("supported")
        expect(loc("#warning")).to_contain_text("划选证据")
        highlight(loc("#source-S1"), CLAIM)
        loc(".citation .addEvidence").click()
        self.assertEqual(support.last.locator("option").evaluate_all("rows=>rows.map(r=>r.value)"),
                         ["", "unknown"])
        support.last.select_option("unknown")
        expect(loc("#warning")).to_contain_text("判定原因")
        loc(".citation .why").fill("本次来源没有该编号")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        loc("#next").click()
        loc("#mode").select_option("refusal")
        loc("#noClaim").fill("没有给出具体答案")
        draft = self.download("#draft", "draft.json")
        with self.assertRaises(ValueError):
            self.study.validate(plan, json.loads(draft.read_bytes()))
        self.page.reload()
        expect(loc("#reviewer")).to_have_value("")
        loc("#loadFile").set_input_files(draft)
        expect(loc("#reviewer")).to_have_value("fixture_1")
        expect(loc("#answer")).to_have_text(REFUSAL)
        expect(loc("#noClaim")).to_have_value("没有给出具体答案")
        loc("#prev").click()
        expect(loc("#answer")).to_have_text(ANSWER)
        expect(loc(".claim .facts")).to_have_value("f1")
        loc("#next").click()
        reasons = loc(".orphan")
        expect(reasons).to_have_count(2)
        reasons.first.fill("拒答后未关联主张")
        loc("#next").click()
        loc("#mode").select_option("empty")
        loc("#noClaim").fill("仅请求澄清")
        loc("#prev").click()
        self.blocked()
        expect(loc("#warning")).to_contain_text("拒答角标")
        reasons.last.fill("拒答且角标无对应来源")
        sheet = json.loads(self.download("#save", "complete.json").read_text(encoding="utf-8"))
        self.assertEqual(len(self.downloads), 2, "incomplete ballots must not be exported as complete")
        records = self.study.validate(plan, sheet)
        labels = records[0]["labels"]
        mention, = labels["mentions"]
        self.assertEqual(mention["start"], ANSWER.index("青杏茶社"))
        self.assertEqual(mention["recommendation"]["quote"], "推荐青杏茶社")
        claim, = labels["claims"]
        self.assertEqual((claim["start"], claim["quote"], claim["adopted_fact_ids"]),
                         (ANSWER.index(CLAIM), CLAIM, ["f1"]))
        self.assertIs(claim["relevant"], True)
        self.assertIs(claim["correct"], True)
        link, absent = claim["citations"]
        self.assertEqual((link["start"], link["support"]), (ANSWER.index("[S1]"), "supported"))
        self.assertEqual(link["evidence"][0]["start"], SOURCE.rindex(CLAIM))
        self.assertEqual(absent, dict(start=ANSWER.index("[S99]"), support="unknown", evidence=[],
                                     reason="本次来源没有该编号"))
        self.assertTrue(records[1]["labels"]["refused"])
        self.assertEqual([e["start"] for e in records[1]["labels"]["unattached_markers"]],
                         [REFUSAL.index("[S1]"), REFUSAL.index("[S99]")])
        self.assertFalse(records[2]["labels"]["refused"])
        self.assertFalse(self.errors)

    def test_manual_location_reject_bad_drafts_and_keep_unsaved_work(self):
        from playwright.sync_api import expect

        self.render(self.study.packet(assignment(range(3))))
        loc = self.loc
        loc("#reviewer").fill("fixture_2")
        loc("#mode").select_option("answer")
        loc("details").filter(has=loc("#find")).locator("summary").click()

        def find(where, quote, occurrence=1):
            loc("#where").select_option(where)
            loc("#excerpt").fill(quote)
            loc("#occurrence").fill(str(occurrence))
            loc("#find").click()

        find("answer", CLAIM + "[S1]")
        loc("#addClaim").click()
        expect(loc("#claims .claim")).to_have_count(0)
        # A failed second lookup must not annotate the previous successful selection.
        find("answer", "青杏茶社")
        find("answer", "青杏茶社", 2)
        expect(loc("#info")).to_contain_text("未找到")
        loc("#addMention").click()
        expect(loc(".mention")).to_have_count(0)
        find("answer", CLAIM)
        loc("#addClaim").click()
        loc("#addClaim").click()
        expect(loc("#claims .claim")).to_have_count(1)
        loc("select.support").first.select_option("partial")
        loc(".addEvidence").click()
        expect(loc(".citation .quote")).to_have_count(0)
        find("source-S1", CLAIM)
        find("source-S1", CLAIM, 3)
        loc(".addEvidence").click()
        expect(loc(".citation .quote")).to_have_count(0)
        find("source-S1", CLAIM, 2)
        loc(".addEvidence").click()
        loc("#next").click()
        loc("#mode").select_option("refusal")
        loc("#noClaim").fill(INERT)
        raw = json.loads(self.download("#draft", "resume.json").read_bytes())
        self.assertEqual(raw["drafts"][0]["claims"][0]["links"][0]["evidence"][0]["start"], SOURCE.rindex(CLAIM))
        self.page.reload()
        loc("#reviewer").fill("keep_me")
        loc("#mode").select_option("empty")
        loc("#noClaim").fill("未保存的内容")

        def upload(obj):
            loc("#loadFile").set_input_files(dict(name="resume.json", mimeType="application/json",
                                                   buffer=json.dumps(obj, ensure_ascii=False).encode("utf8")))

        for mutation in (lambda x: x.update(ticket="wrong"),
                         lambda x: x["drafts"].pop(),
                         lambda x: x["drafts"][0]["claims"][0].update(start=0),
                         lambda x: x["drafts"][0]["claims"][0]["links"][0]["evidence"][0].update(quote="不符"),
                         lambda x: x["drafts"][0]["claims"][0]["links"][1].update(support="supported"),
                         lambda x: x["drafts"][0]["claims"][0]["links"].pop(),
                         lambda x: x["drafts"][0]["answerOrphans"].clear(),
                         lambda x: x["drafts"][0]["answerOrphans"][1].update(start=ANSWER.index("[S1]")),
                         lambda x: x["drafts"][0]["answerOrphans"][0].update(support="supported"),
                         lambda x: x["drafts"][1]["orphans"][0].update(start=1)):
            loc("#missing").click()
            wrong = deepcopy(raw)
            mutation(wrong)
            upload(wrong)
            expect(loc("#info")).to_contain_text("当前进度未被替换")
            expect(loc("#reviewer")).to_have_value("keep_me")
            expect(loc("#noClaim")).to_have_value("未保存的内容")
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        with self.page.expect_event("dialog"):
            upload(raw)
        expect(loc("#noClaim")).to_have_value("未保存的内容")
        # Older drafts predate non-refusal notes. Keep the original claim links and refusal fields.
        for d in raw["drafts"]:
            del d["answerOrphans"], d["emptyOrphans"]
        self.page.once("dialog", lambda dialog: dialog.accept())
        upload(raw)
        expect(loc("#noClaim")).to_have_value(INERT)
        expect(loc("#fixture-tag")).to_have_count(0)
        loc("#prev").click()
        expect(loc(".citation")).to_have_count(2)
        expect(loc(".orphan")).to_have_count(0)
        self.assertFalse(self.errors)

    def test_unlinked_positions_survive_mode_changes_claim_edits_and_draft_reload(self):
        from playwright.sync_api import expect

        answer = f"🌿[S1] 供应热饮。{CLAIM}[S1]。参考资料 [S99]"
        empty = "请补充问题。[S99]"
        example = study(answer, third_answer=empty)
        plan = assignment(range(3))
        self.render(example.packet(plan))
        loc = self.loc
        loc("#reviewer").fill("fixture_1")
        loc("#mode").select_option("answer")
        highlight(loc("#answer"), "S1] 供应热饮")
        loc("#addClaim").click()
        expect(loc("#claims .claim")).to_have_count(0)
        expect(loc("#info")).to_contain_text("排除方括号角标")
        highlight(loc("#answer"), "供应热饮")
        loc("#addClaim").click()
        loc(".relevant").select_option("true")
        loc(".correct").select_option("unknown")
        reasons = loc(".orphan")
        expect(reasons).to_have_count(3)
        reasons.first.fill("角标位于主张之前")
        reasons.nth(1).fill("稍后补标相邻主张")
        reasons.last.fill("\u200b")
        self.blocked()
        expect(loc("#warning")).to_contain_text("为何无法挂接")
        reasons.last.fill("另列来源，前面没有紧邻主张")
        highlight(loc("#answer"), CLAIM)
        loc("#addClaim").click()
        expect(reasons).to_have_count(2)
        expect(reasons.last).to_have_value("另列来源，前面没有紧邻主张")
        loc("#claims .claim").last.locator(".compact").click()
        expect(reasons.nth(1)).to_have_value("稍后补标相邻主张")
        highlight(loc("#answer"), CLAIM)
        loc("#addClaim").click()
        loc(".relevant").last.select_option("true")
        loc(".correct").last.select_option("true")
        loc(".support").select_option("supported")
        highlight(loc("#source-S1"), CLAIM)
        loc(".addEvidence").click()
        for mode, note in (("refusal", "拒答方式暂记"), ("empty", "无主张方式暂记")):
            loc("#mode").select_option(mode)
            expect(reasons).to_have_count(3)
            expect(reasons.first).to_have_value("")
            reasons.first.fill(note)
        loc("#mode").select_option("answer")
        expect(reasons).to_have_count(2)
        draft = self.download("#draft", "orphan-draft.json")
        self.page.reload()
        loc("#loadFile").set_input_files(draft)
        expect(loc("#reviewer")).to_have_value("fixture_1")
        expect(loc(".support")).to_have_value("supported")
        expect(reasons.first).to_have_value("角标位于主张之前")
        expect(reasons.last).to_have_value("另列来源，前面没有紧邻主张")
        loc("#mode").select_option("refusal")
        expect(reasons.first).to_have_value("拒答方式暂记")
        loc("#mode").select_option("answer")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        loc("#next").click()
        loc("#mode").select_option("refusal")
        loc("#noClaim").fill("明确表示无法确定")
        for reason in reasons.all():
            reason.fill("拒答没有主张")
        loc("#next").click()
        loc("#mode").select_option("empty")
        loc("#noClaim").fill("仅请求澄清")
        expect(reasons).to_have_count(1)
        self.blocked()
        expect(loc("#warning")).to_contain_text("为何无法挂接")
        reasons.first.fill("只有提问")
        sheet = json.loads(self.download("#save", "orphan-answer.json").read_bytes())
        self.assertEqual(len(self.downloads), 2)
        self.assertNotIn("暂记", json.dumps(sheet, ensure_ascii=False))
        self.assertNotIn("稍后补标", json.dumps(sheet, ensure_ascii=False))
        labels = example.validate(plan, sheet)
        answer_label = labels[0]["labels"]
        self.assertEqual(answer_label["unattached_markers"], [
            dict(kind="unlinked", start=answer.index("[S1]"), reason="角标位于主张之前"),
            dict(kind="unlinked", start=answer.index("[S99]"), reason="另列来源，前面没有紧邻主张"),
        ])
        self.assertEqual(answer_label["claims"][1]["citations"][0]["start"], answer.rindex("[S1]"))
        self.assertEqual(labels[1]["labels"]["unattached_markers"], [
            dict(start=REFUSAL.index(marker), reason="拒答没有主张") for marker in ("[S1]", "[S99]")])
        self.assertEqual(labels[2]["labels"]["unattached_markers"], [
            dict(kind="unlinked", start=empty.index("[S99]"), reason="只有提问")])
        self.assertFalse(self.errors)

    def test_adjudication_shows_unlinked_positions_without_private_notes(self):
        from playwright.sync_api import expect

        answer = f"🌿[S1] {CLAIM}。"
        example = study(answer)
        start = answer.index(CLAIM)
        claim = dict(claim_id="c1", start=start, end=start+len(CLAIM), quote=CLAIM,
                     relevant=True, correct=True, adopted_fact_ids=[], citations=[])
        label = dict(refused=False, mentions=[], claims=[claim], no_claim_reason="",
                     unattached_markers=[dict(kind="unlinked", start=answer.index("[S1]"), reason="private_note_a")])
        other = deepcopy(label)
        other["claims"][0]["correct"] = None
        other["unattached_markers"][0]["reason"] = "private_note_b"
        pair = [{0: dict(labels=opinion)} for opinion in (label, other)]
        plan = assignment([0], adjudicate=True)
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.render(example.packet(plan, pair))
        self.assertNotIn("private_note_", self.page.content())
        loc = self.loc
        for item in loc("#opinions details").all():
            item.locator("summary").click()
            expect(item).to_contain_text("[S1] 第 2 字处未挂接，不计支持")
        loc("#reviewer").fill("fixture_3")
        loc("#mode").select_option("answer")
        highlight(loc("#answer"), CLAIM)
        loc("#addClaim").click()
        loc(".relevant").select_option("true")
        loc(".correct").select_option("true")
        loc("#decision").fill("依据独立核验资料判定")
        self.blocked()
        expect(loc("#warning")).to_contain_text("为何无法挂接")
        loc(".orphan").fill("角标在前")
        sheet = json.loads(self.download("#save", "unlinked-adjudication.json").read_bytes())
        self.assertEqual(len(self.downloads), 1)
        result = example.validate(plan, sheet, pair)
        self.assertEqual(result[0]["labels"]["unattached_markers"], [
            dict(kind="unlinked", start=answer.index("[S1]"), reason="角标在前")])
        self.assertFalse(self.errors)

    def test_adjudication_requires_own_reason(self):
        label = dict(refused=False, mentions=[], claims=[], no_claim_reason="private_note_a", unattached_markers=[])
        other = deepcopy(label)
        other.update(refused=True, no_claim_reason="private_note_b")
        pair = [{2: dict(labels=opinion)} for opinion in (label, other)]
        plan = assignment([2], adjudicate=True)
        packet = self.study.packet(plan, pair)
        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.render(packet)
        self.assertNotIn("private_note_", self.page.content())
        self.assertEqual(self.loc("#opinions details").count(), 2)
        self.loc("#reviewer").fill("fixture_3")
        self.loc("#mode").select_option("empty")
        self.loc("#noClaim").fill("仅请求澄清")
        self.blocked()
        self.assertIn("裁决理由", self.loc("#warning").text_content())
        self.loc("#decision").fill("要求补充信息，未明确拒答")
        sheet = json.loads(self.download("#save", "decision.json").read_text(encoding="utf-8"))
        self.assertEqual(len(self.downloads), 1)
        result = self.study.validate(plan, sheet, pair)
        self.assertEqual(result[2]["reason"], "要求补充信息，未明确拒答")
        self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()

"""Browser verification for export-open-cases.mjs --check, with all external requests blocked."""

from collections import Counter
import json
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright


ARMS = {"before": "原版", "after": "候选副本", "text_only": "仅换文字", "order_only": "仅换顺序"}
MARKER = re.compile(r"\[(S[1-9]\d*)\]")


def button(node, name):
    return node.get_by_role("button", name=name, exact=True)


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
    assert not page.locator("a[href],script[src],link[href],iframe,form,[role=alert]").count()
    assert not page.evaluate("window.cspFailures")


def ranking(page, label, source):
    panel = page.get_by_role("region", name=label, exact=True)
    expected = "未命中" if source["rank"] is None else f"第 {source['rank']} 名"
    expect(panel).to_contain_text(expected)
    panel.locator("summary").click()
    assert panel.locator("code").all_text_contents() == [source["page_hash"], source["index_hash"]]
    assert panel.locator("li").all_text_contents() == [
        f"{row['rank']}. {row['title']}" for row in source["ranking"]]
    layout(page)
    panel.locator("summary").click()


def answer(page, record, counts):
    card = page.get_by_role("region", name=ARMS[record["arm"]] + "回答", exact=True)
    expect(card).to_be_visible()
    assert record["status"] == "succeeded"
    assert card.locator("p.whitespace-pre-wrap").text_content() == record["answer"]
    sources = {s["citation_id"]: s for s in record["sources"]}
    markers = MARKER.findall(record["answer"])
    toggles = card.locator('button[aria-label^="查看来源 "]')
    assert toggles.count() == len(markers)
    view = card.locator('[aria-label="引用来源"]')
    if not markers:
        expect(card).to_contain_text("回答中没有可识别的来源角标")
        counts["no_marker"] += 1
    for i, marker in enumerate(markers):
        trigger = toggles.nth(i)
        assert trigger.get_attribute("aria-label") == "查看来源 " + marker
        trigger.click()
        expect(view).to_be_visible()
        if marker in sources:
            assert view.locator("blockquote").text_content() == sources[marker]["text"]
        else:
            expect(view).to_contain_text("未匹配到本次输入")
            counts["unmapped"] += 1
        trigger.click()
        expect(view).to_be_hidden()
        counts["citation_clicks"] += 1
    card.locator("summary").click()
    assert card.locator("details blockquote").all_text_contents() == [s["text"] for s in record["sources"]]
    assert card.locator("details code").text_content() == record["prompt_hash"]
    layout(page)
    card.locator("summary").click()
    counts["answers"] += 1


def compare_one_factor(page, questions, group, counts):
    panel = questions.get_by_role("region", name="同题单项对照")
    toggle = panel.get_by_role("button", name="只改一项")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    cells = group["order"]["cells"]
    versions = sorted({c["text"] for c in cells})
    expect(button(panel, "只改摘要文字")).to_have_count(int(len(versions) == 2))
    button(panel, "只改引用编号").click()
    size = len(cells[0]["sources"])
    for version in versions:
        fixed = panel.get_by_label("固定摘要")
        if len(versions) == 2:
            fixed.select_option(version)
        else:
            expect(fixed).to_be_disabled()
        for position in range(1, size + 1):
            panel.get_by_label("固定位置").select_option(str(position))
            records = [r for r in cells if r["text"] == version and r["position"] == position]
            assert len(records) == size
            for record in records:
                label = f"编号 S{record['number']} · 第 {record['ordinal']} 次回答"
                card = panel.get_by_role("region", name=label, exact=True)
                expect(card).to_be_visible()
                assert card.locator("p.whitespace-pre-wrap").text_content() == record["answer"]
                prefix = "出现" if record["target_marker"] else "未出现"
                expect(card).to_contain_text(f"{prefix}目标角标 [S{record['number']}]")
                if record["reading"] == "E":
                    expect(card).to_contain_text("核心回答有误或依据不足")
                assert card.locator("details blockquote").all_text_contents() == [
                    s["text"] for s in record["sources"]]
                counts["order_cells"] += 1
            layout(page)
    button(panel, "只改输入位置").click()
    expect(panel.get_by_label("固定位置")).to_have_count(0)
    expect(panel.get_by_label("固定编号")).to_be_visible()
    toggle.click()


def review(page, data):
    counts = Counter()
    expect(page.locator(".snapshot")).to_have_text("离线快照")
    for case in data["cases"]:
        key = case["id"]
        button(page, case["industry"]).click()
        page.get_by_label("选择案例").select_option(key)
        article = page.locator("article")
        expect(article.locator("h2")).to_have_text(case["question"])
        expect(article).to_contain_text(case["original"])
        expect(article).to_contain_text(case["candidate"])
        assert not article.locator('[aria-label="BM25 对照结果"]').count()
        for i, url in enumerate([case["source_url"], case["license_url"]]):
            source = article.locator("footer button.source-address").nth(i)
            source.click()
            expect(article.locator("footer .source-url")).to_have_text(url)
            layout(page)
            source.click()
        button(article, "查看排名与回答").click()
        before = data["rankings"][key]["original"]
        ranking(page, "原版排名", before)
        ranking(page, "候选副本排名", data["rankings"][key]["candidate"])
        questions = article.get_by_role("region", name="本地模型回答")
        for group in data["answers"][key]["questions"]:
            if group["kind"] == "paraphrase":
                button(questions, "换个问法").click()
                counts["paraphrases"] += 1
            expect(questions.locator("h4")).to_have_text(group["question"])
            expect(questions.locator("aside")).to_contain_text(group["observation"])
            split = button(questions, "拆开看文字和顺序")
            assert split.count() == int(len(group["records"]) == 4)
            for record in group["records"]:
                if record["arm"] == "text_only":
                    split.click()
                    counts["split_views"] += 1
                    counts["magic_split"] += int(key == "magic-mouse-gen1")
                answer(page, record, counts)
            compare_one_factor(page, questions, group, counts)
        button(questions, "原问题").click()
        expect(questions.locator("h4")).to_have_text(case["question"])
        undo = button(article, "撤销演示，回看原版排名")
        if case["action"] == "edit":
            undo.click()
            ranking(page, "撤销后排名（回放）", before)
            expect(article).to_contain_text("撤销仅展示保存的原版排名")
            counts["undo"] += 1
        expect(undo).to_have_count(0)
        layout(page)
        counts["cases"] += 1
    assert counts["magic_split"] == 1 and counts["cases"] == 5 and counts["paraphrases"] == 5
    assert counts["citation_clicks"] > 0 and counts["undo"] == 3
    assert counts["order_cells"] == 114
    return counts


def main():
    root = Path(__file__).resolve().parents[3]
    location = Path(sys.argv[1]).resolve(strict=True)
    assert location == root / ".local/goal/demo/见引-五例同题对照.html"
    data = json.load(sys.stdin)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", headless=True)
        report = dict(edge=browser.version, widths={})
        for width in (390, 1440):
            context = browser.new_context(offline=True, service_workers="block", viewport={"width": width, "height": 900})
            errors = []
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith("file:")
                          else route.abort())
            context.on("request", lambda req: errors.append("non-file request")
                       if not req.url.startswith("file:") else None)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("websocket", lambda _: errors.append("websocket"))
            page.add_init_script("""window.cspFailures = [];
              addEventListener("securitypolicyviolation", e => cspFailures.push(e.violatedDirective));""")
            page.set_default_timeout(4500)
            page.goto(location.as_uri())
            assert page.get_by_text("离线快照", exact=True).count() == 1
            counts = review(page, data)
            assert len(context.pages) == 1 and not errors, errors
            report["widths"][width] = dict(counts, external_requests=0)
            context.close()
        browser.close()
    print(json.dumps(report))


if __name__ == "__main__":
    main()

"""Produce a silent captioned excerpt-comparison walkthrough from live localhost captures."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_demo import FPS, SCALE, Timeline
from smoke_web import local_site, seed_demo


def record(page, url, mid, film):
    page.set_default_timeout(7000)
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
    errors, writes = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{url}/optimize?merchant_id={mid}&review=preview")
    page.get_by_role("dialog").get_by_role("button", name="跳过").click()
    panel = page.locator("details.dg-preview")
    expect(panel).to_have_js_property("open", True)
    page.evaluate("document.fonts.ready")
    site = panel.get_by_label("网页摘录", exact=True)
    kb = panel.get_by_label("已核实的知识摘录", exact=True)
    result = panel.get_by_role("region", name="核对结果")
    pair = panel.get_by_role("region", name="同题对照")
    page.on("request", lambda r: writes.append(r.url) if r.method not in {"GET", "HEAD", "OPTIONS"} else None)

    def button(text):
        return panel.get_by_role("button", name=text, exact=True)

    def show(target, offset, seconds):
        page.locator("main").evaluate(
            "(main, [top, y]) => { main.scrollTop += top - y }", [target.bounding_box()["y"], offset])
        page.wait_for_timeout(100)
        film.still(page, seconds)

    def run(label, verdict, propose, conflict=False):
        with page.expect_response(url + "/api/degeo/preview") as reply:
            film.click(button("核对这道题"))
        response = reply.value.json()
        assert response["merchant_id"] == mid and response["verdict"] == verdict
        assert response["conflict"] == conflict and response["proposes_change"] == propose
        expect(result).to_contain_text(label)
        expect(result.locator("blockquote")).to_have_count(2)
        page.wait_for_timeout(200)

    gap = "建议人工核实后补充网页"
    both = "两份摘录都能支持回答"
    original, source = site.input_value(), kb.input_value()
    film.caption("01  单题核对", "虚构练习。顾客想知道下午几点可以打电话订晚餐。")
    show(panel, 80, 4.0)
    film.caption("核对原文", "网页写着十七点半迎客，能据此判断何时有人接电话吗？")
    show(button("核对这道题"), 538, 3.6)
    run(gap, "missing_site", True)
    film.caption("核对证据", "不能。只有右侧的专线说明写明每天下午三点起接听。")
    show(result, 84, 5)
    film.caption("02  同题复测", "把当前结果设为对照，保留问题和知识原文。")
    film.click(button("设为对照"))
    expect(pair).to_be_visible()
    show(pair, 94, 3.2)
    show(site, 207, 1.0)
    film.click(site)
    film.caption("手动补充", "把专线说明补到网页摘录，重新核对。操作只在练习页生效。")
    site.fill(original + source)
    expect(result).to_have_count(0)
    expect(pair).to_contain_text("待重新核对")
    show(site, 207, 4.0)
    run(both, "covered", False)
    expect(pair).to_contain_text("核对结论已变化")
    film.caption("修改后", "相同的问题，两份摘录现在都能回答。对照版仍保留原文。")
    show(pair, 84, 5.4)
    film.caption("还原", "还原原文，重新核对同一个问题。")
    film.click(button("还原对照原文"))
    expect(site).to_have_value(original)
    show(button("核对这道题"), 260, 2.6)
    run(gap, "missing_site", True)
    expect(pair).to_contain_text("核对结论未变化")
    film.caption("核对还原", "原来的缺口再次出现。这里只比较网页内容，未测平台推荐率。")
    show(pair, 84, 4.6)
    film.caption("03  保持原文", "当两份资料给出的接听时间不同，先查明哪份有效。")
    show(panel, 80, 1.1)
    film.click(button("资料冲突"))
    expect(pair).to_have_count(0)
    show(button("核对这道题"), 538, 3.2)
    run("两份资料存在冲突", "theme_only", False, True)
    film.caption("存在冲突", "同一条专线分别写着十六点和十五点，系统保留原文。")
    show(result, 84, 5.0)
    film.caption("04  核对型号", "再试一道无线鼠标的问题。注意型号末尾的字母。")
    show(panel, 80, 1.1)
    film.click(button("鼠标电池"))
    show(button("核对这道题"), 538, 3.2)
    run(gap, "missing_site", True)
    film.caption("区分型号", "顾客问的是 K46，不能用 K46S 的电池规格作答。")
    show(result, 84, 4.7)
    film.caption("使用范围", "虚构摘录只作练习。真实修改前仍须核对来源、授权和适用条件。")
    film.hold(4.4)
    assert not errors and writes == [url + "/api/degeo/preview"] * 5, (errors, writes)


def record_sources(page, url, film):
    from preview_practice import EXAMPLES

    mid, _, _, _, _, question, page_text, knowledge = EXAMPLES[0]
    page.set_default_timeout(7000)
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
    errors, posts = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(f"{url}/optimize?merchant_id={mid}")
    page.get_by_role("dialog").get_by_role("button", name="跳过").click()
    entry = page.get_by_role("button", name="带着问题核对", exact=True).first
    expect(entry).to_be_visible()
    page.evaluate("document.fonts.ready")
    panel = page.locator("details.dg-preview")
    site = panel.get_by_label("网页摘录", exact=True)
    result = panel.get_by_role("region", name="核对结果")
    pair = panel.get_by_role("region", name="同题对照")
    page.on("request", lambda r: posts.append(r) if r.method not in {"GET", "HEAD", "OPTIONS"} else None)

    def show(target, y, seconds):
        page.locator("main").evaluate(
            "(m, [top, y]) => { m.scrollTop += top - y }", [target.bounding_box()["y"], y])
        page.wait_for_timeout(150)
        film.still(page, seconds)

    def button(text):
        return panel.get_by_role("button", name=text, exact=True)

    def run(origin, verdict):
        with page.expect_response(url + "/api/degeo/preview/linked") as response:
            film.click(button("核对这道题"))
        if origin:
            data = response.value.json()
            assert data["merchant_id"] == mid and data["verdict"] == verdict and data["page_origin"] == origin
            expect(result).to_be_visible()
        else:
            assert response.value.status == 409
            expect(panel).to_contain_text("重新选择")
            expect(pair).to_have_count(0)
            expect(result).to_have_count(0)
        page.wait_for_timeout(200)

    film.caption("01  历史报告", "虚构小馆的报告指出，顾客想知道下午几点能打电话订位。")
    show(entry, 282, 4.8)
    film.caption("重新核对", "只带入顾客的问题。上一次的判断和资料都不会自动沿用。")
    film.click(entry)
    expect(panel.get_by_label("顾客问题", exact=True)).to_have_value(question)
    show(panel, 78, 4.4)
    for title, excerpt, caption, line in (
        ("选择已采集网页", page_text, "02  网页来源", "选中店铺的网页段落。这里写的是迎客时间。"),
        ("选择已确认知识", knowledge, "03  知识来源", "再选一条已确认的知识。这里明确写了下午三点起接听。"),
    ):
        film.caption(caption, line)
        film.click(button(title))
        dialog = page.get_by_role("dialog", name=title)
        found = dialog.get_by_text(excerpt, exact=True)
        expect(found).to_be_visible()
        film.still(page, 4.5)
        film.click(found)
        expect(dialog).to_have_count(0)
        show(button("核对这道题"), 539, 1.1)
    film.caption("来源与版本", "核对网页地址和知识版本。提交时服务会重新检查资料。")
    film.hold(3.1)
    run("captured", "missing_site")
    film.caption("04  找到缺口", "这段网页没有给出接听时间。先保留原文作为对照。")
    show(result, 87, 4.8)
    film.click(button("设为对照"))
    expect(pair).to_be_visible()
    film.caption("临时改稿", "只在网页摘录中手动补上专线说明，采集原文和知识库保持不变。")
    show(site, 154, 1.3)
    film.click(site)
    site.fill(page_text + knowledge)
    show(site, 154, 4.2)
    run("draft", "covered")
    expect(pair).to_contain_text("核对结论已变化")
    film.caption("05  同题复测", "问题和知识都没有变。右侧改稿已能回答，左侧保留原文。")
    show(pair, 112, 5.7)
    film.caption("还原", "恢复网页原文，再核对一次。")
    film.click(button("还原对照原文"))
    expect(site).to_have_value(page_text)
    show(button("核对这道题"), 310, 2.9)
    run("captured", "missing_site")
    expect(pair).to_contain_text("核对结论未变化")
    film.caption("恢复原判", "初始缺口重新出现。这里验证的是资料，未测平台推荐率。")
    show(pair, 112, 4.5)
    iid = next(r.post_data_json["knowledge"]["id"] for r in posts if r.url.endswith("/linked"))
    with httpx.Client(base_url=url, trust_env=False, timeout=8) as client:
        client.put(f"/api/knowledge/items/{iid}", json={"review_status": "needs_review"}).raise_for_status()
    film.caption("06  撤回确认", "脚本在临时库把知识改为需复审。用刚才的选择再次提交。")
    show(button("核对这道题"), 285, 4)
    run(None, None)
    film.caption("过期选择", "系统拒绝旧选择并清除对照，保留问题。核实后需重新选择资料。")
    show(button("核对这道题"), 431, 5.6)
    assert not errors and len(posts) == 6
    assert all(r.url in (url + "/api/degeo/preview/linked", url + "/api/degeo/preview/sources") for r in posts)


def record_claims(page, url, film):
    from preview_practice import EXAMPLES, MISREADINGS

    mid, _, _, _, _, question, original, fact = EXAMPLES[1]
    line = MISREADINGS[mid]
    reason = "K46 和 K46S 的电池规格不同，需分别核实。"
    errors, posts = [], []
    page.set_default_timeout(7000)
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: posts.append(r) if r.method not in {"GET", "HEAD", "OPTIONS"} else None)
    path = f"/api/monitoring/claims?merchant_id={mid}"
    with httpx.Client(base_url=url, trust_env=False, timeout=8) as api:
        rows = api.get(path).raise_for_status().json()["queue"]
        run_id, = [r["id"] for r in rows if r["platform"] == "fixture-甲" and r["prompt"] == question]
        path += "&run_id=" + run_id
        before = api.get(path).raise_for_status().json()
    assert line in before["current"]["answer"] and not before["current"]["history"]

    def show(target, y, seconds):
        page.locator("main").evaluate(
            "(m, [top, y]) => { m.scrollTop += top - y }", [target.bounding_box()["y"], y])
        page.wait_for_timeout(160)
        film.still(page, seconds)

    def label(name):
        return page.get_by_label(name, exact=True)

    page.goto(f"{url}/monitors/history?merchant_id={mid}")
    page.get_by_role("dialog").get_by_role("button", name="跳过").click()
    batch = page.locator("main button[aria-pressed]").filter(has_text="%")
    expect(batch).to_be_visible()
    page.evaluate("document.fonts.ready")
    film.caption("01  监测历史", "虚构练习。顾客问汀狐 K46 无线鼠标要用什么电池。")
    show(batch, 285, 2.8)
    film.click(batch)
    answer = page.locator(".monitor-run-in").filter(has_text="fixture-甲")
    expect(answer).to_contain_text(question)
    show(answer, 301, 1.2)
    film.click(answer.get_by_role("button").first)
    link = answer.get_by_role("link", name="核查这条回答的事实与引用")
    expect(link).to_be_visible()
    film.caption("查看回答", "甲回答一节五号电池，还附了引用。原文说的是哪个型号？")
    show(link, 496, 4.6)
    film.click(link)
    expect(label("选择监测回答")).to_have_value(run_id)
    expect(page.get_by_text("所有回答、引用和指标均为界面测试数据", exact=False)).to_be_visible()
    marker = page.get_by_role("button", name="核查第 1 处引用")
    expect(marker).to_be_visible()
    film.caption("02  事实核查", "点选引用旁的原句，核对甲的说法。")
    show(marker, 432, 3)
    film.click(marker)
    quote = page.get_by_role("textbox", name="回答原句", exact=True)
    expect(quote).to_have_value(line)
    source = label("已确认的商家资料")
    show(quote, 141, 0.8)
    film.point(source)
    source.select_option(index=1)
    period = page.get_by_role("checkbox", name="已核对资料适用于回答当日")
    decision = label("事实判断")
    note = label("判断或撤回理由")
    film.caption("核对资料", "商家资料写着两节七号电池，与甲的说法矛盾。")
    show(quote, 135, 3.5)
    film.click(period)
    film.point(decision)
    decision.select_option("incorrect")
    note.fill(reason)
    film.caption("暂存判断", "先把理由留在表单里，不提交。再查网页为什么可能让人误读。")
    show(decision, 301, 3.7)
    check = page.get_by_role("region", name="从回答核对网页")

    def button(name):
        return check.get_by_role("button", name=name, exact=True)

    film.caption("03  原题查证", "只带入顾客的问题。平台回答与引用都不会自动当成商家资料。")
    show(check, 282, 1.0)
    film.click(button("用原问题核对网页"))
    expect(label("顾客问题")).to_have_value(question)
    expect(label("顾客问题")).not_to_be_editable()
    site = label("网页摘录")
    kb = label("已核实的知识摘录")
    expect(site).to_have_value("")
    expect(kb).to_have_value("")
    show(check, 78, 2.7)
    for title, excerpt, chapter, caption in (
        ("选择已采集网页", original, "采集原文", "看型号末尾的 S。网页只写了 K46S 使用一节五号电池。"),
        ("选择已确认知识", fact, "确认知识", "选取同一商家的 K46 说明。对比两款鼠标的电池规格。"),
    ):
        film.click(button(title))
        dialog = page.get_by_role("dialog", name=title)
        found = dialog.get_by_text(excerpt, exact=True)
        expect(found).to_be_visible()
        film.caption(chapter, caption)
        film.still(page, 3.5)
        film.click(found)
        expect(dialog).to_have_count(0)
        show(button("核对这道题"), 535, 1.0)
    expect(site).to_have_value(original)
    expect(kb).to_have_value(fact)
    result = check.get_by_role("region", name="核对结果")
    pair = check.get_by_role("region", name="同题对照")

    def run(draft=False):
        with page.expect_response(url + "/api/degeo/preview/linked") as response:
            film.click(button("核对这道题"))
        data = response.value.json()
        assert data["merchant_id"] == mid and data["page_origin"] == ("draft" if draft else "captured")
        assert data["verdict"] == ("covered" if draft else "missing_site")
        expect(result).to_contain_text("两份摘录都能支持回答" if draft else "建议人工核实后补充网页")
        page.wait_for_timeout(200)

    run()
    film.caption("04  网页缺口", "这段网页没写 K46 的规格。先把原文设为对照。")
    show(result, 90, 4.1)
    film.click(button("设为对照"))
    expect(pair).to_be_visible()
    film.caption("手动补充", "保留 K46S 的说明，把 K46 的原句补到临时摘录。")
    show(site, 150, 0.8)
    film.click(site)
    site.fill(original + fact)
    show(site, 150, 3.4)
    run(True)
    expect(pair).to_contain_text("核对结论已变化")
    film.caption("05  同题复测", "问题与知识保持不变。右边的临时改稿已经能回答。")
    show(pair, 95, 4.8)
    film.click(button("还原对照原文"))
    expect(site).to_have_value(original)
    film.caption("还原原文", "还原网页摘录，重新核对同一题。")
    show(button("核对这道题"), 370, 2.2)
    run()
    expect(pair).to_contain_text("核对结论未变化")
    film.caption("复核结果", "原来的缺口再次出现。网页和知识库都没有被修改。")
    show(pair, 94, 3.9)
    film.caption("06  回到原句", "返回原句核查，查看之前填写的判断与理由。")
    show(button("返回原句核查"), 400, 1.9)
    film.click(button("返回原句核查"))
    expect(quote).to_be_focused()
    expect(quote).to_have_value(line)
    expect(note).to_have_value(reason)
    expect(decision).to_have_value("incorrect")
    show(decision, 331, 2.8)
    film.caption("使用范围", "判断仍未提交。本次仅在本地核对摘录，无法推断平台推荐率。")
    film.hold(4.4)
    assert not errors and len(posts) == 5, (errors, posts)
    assert all(r.url in (url + "/api/degeo/preview/sources", url + "/api/degeo/preview/linked") for r in posts)
    calls = [r.post_data_json for r in posts if r.url.endswith("/linked")]
    assert [call["page"] for call in calls] == [original, original + fact, original]
    assert all(call["question"] == question and call["merchant_id"] == mid for call in calls)
    with httpx.Client(base_url=url, trust_env=False, timeout=8) as api:
        assert api.get(path).raise_for_status().json() == before


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--sources", action="store_true", help="Show a report, selected sources and a revoked reference")
    modes.add_argument("--claims", action="store_true", help="Check a fictional platform answer against both sources")
    cli.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    args = cli.parse_args()
    output = args.out.absolute()
    if output.exists() or output.suffix.lower() != ".mp4":
        raise ValueError("Use a new MP4 filename")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        film = Timeline(Path(folder))
        with local_site(chart_fixture=True) as (url, _), sync_playwright() as driver:
            with httpx.Client(base_url=url, trust_env=False, timeout=8) as client:
                mid = seed_demo(client)
            browser = driver.chromium.launch(headless=True, channel=args.channel)
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=SCALE,
                                        reduced_motion="reduce", locale="zh-CN", service_workers="block")
                if args.claims:
                    record_claims(page, url, film)
                elif args.sources:
                    record_sources(page, url, film)
                else:
                    record(page, url, mid, film)
            finally:
                browser.close()
        for start, stage, text in film.captions:
            print(f"{start / FPS:05.2f}s {stage} {text}", flush=True)
        master = Path(folder) / "checked.mp4"
        film.encode(master, create_only=True)
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", master, "-f", "null", "-"], check=True)
        os.link(master, output)
    print(output.name, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()

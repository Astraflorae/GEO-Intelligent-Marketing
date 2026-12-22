"""Run a real browser against the built SPA and API, with disposable local data."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated_check import API, ROOT, cluster, free_port
from smoke_onboarding import check_onboarding

DIST = ROOT / "apps/web/dist"
CHART_FIXTURE_ID = "00000000-0000-4000-8000-000000000042"
CHART_ANSWER = ("🥣 仅用于界面测试。虚构门店周六营业至 20:00[ref_3]。\n"
                "一楼，周六可堂食[ref_3]。二楼，周六可堂食[ref_3]。")


def seed_chart_fixture():
    """Only for browser checks and the opt-in, isolated practice site."""
    from datetime import datetime, timezone
    from app.db import SessionLocal
    from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBatch, MonitorRun

    with SessionLocal() as db:
        db.add(Merchant(id=CHART_FIXTURE_ID, name="指标合成测试", industry="零售", site="https://charts.test/"))
        db.flush()
        library = KnowledgeLibrary(merchant_id=CHART_FIXTURE_ID)
        db.add(library)
        db.flush()
        db.add(KnowledgeItem(library_id=library.id, kind="hours", content="虚构门店周六营业至 19:30。",
                             review_status="confirmed", trust_status="manual", evidence="仅供隔离浏览器测试"))
        for day in (1, 2, 3):
            stamp = datetime(2026, 12, day, 10, tzinfo=timezone.utc)
            batch = MonitorBatch(merchant_id=CHART_FIXTURE_ID, status="completed", current_step="完成",
                                 total=4, done=4, created_at=stamp)
            db.add(batch)
            db.flush()
            for kind, web, success in (("organic", True, True), ("brand_fact", True, True),
                                        ("organic", False, True), ("organic", True, False)):
                evidence = {
                    "mention": True, "positive": day == 3 or not web or kind == "brand_fact",
                    "first_recommend": day == 3, "official_cite": True, "cited": True,
                    "eval_kind": kind, "family": "organic" if kind == "organic" else "brand_direct",
                    "scoring_version": "synthetic-browser-test",
                }
                db.add(MonitorRun(
                    batch_id=batch.id, merchant_id=CHART_FIXTURE_ID, prompt_text=f"虚构样本 {kind}",
                    platform="fixture", model="test", kind="web_search_api" if web else "chat",
                    web_search=web, search_requested=web, search_executed=web and success,
                    status="succeeded" if success else "failed", created_at=stamp, finished_at=stamp,
                    answer=CHART_ANSWER if success else "", evidence=evidence if success else {},
                    search_sources=[{"index": 3, "url": "https://charts.test/"}] if web and success else [],
                    cited_urls=["https://charts.test/"] if success else [],
                ))
        db.commit()


def serve(port: int, chart_fixture: bool = False) -> None:
    if os.getenv("GEO_ISOLATED") != "1":
        raise RuntimeError("This test server requires an isolated environment.")
    sys.path.insert(0, str(API))
    import uvicorn
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from app.main import app

    if chart_fixture:
        seed_chart_fixture()
        from preview_practice import seed as seed_preview
        seed_preview()
        from paired_practice import seed
        from app.db import SessionLocal
        with SessionLocal() as db:
            seed(db)

    def spa():
        return FileResponse(DIST / "index.html")

    for path in ("merchants", "monitors", "monitors/new", "monitors/history", "monitors/tasks",
                 "monitors/debug", "diagnosis", "knowledge", "retrieval", "qa", "optimize", "tasks",
                 "evaluation", "analytics", "research", "help", "art"):
        app.add_api_route("/" + path, spa, methods=["GET"], include_in_schema=False)
    app.mount("/", StaticFiles(directory=DIST, html=True))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def check_layout(page, *, mobile: bool) -> None:
    # The viewport alone can hide a too-wide nested flex item or scrolled main.
    dimensions = page.evaluate("""() => {
        const header = document.querySelector('header.merchant-bar');
        const main = document.querySelector('main');
        const input = document.querySelector('input[aria-label="检索问题"]');
        return {
            viewport: window.innerWidth, root: document.documentElement.scrollWidth,
            header: header.clientWidth, headerContent: header.scrollWidth,
            main: main.clientWidth, mainContent: main.scrollWidth,
            input: input.getBoundingClientRect().width,
        };
    }""")
    assert dimensions["root"] <= dimensions["viewport"], dimensions
    assert dimensions["headerContent"] <= dimensions["header"] + 1, dimensions
    assert dimensions["mainContent"] <= dimensions["main"] + 1, dimensions
    if mobile:
        assert dimensions["main"] >= dimensions["viewport"] - 24, dimensions
        assert dimensions["input"] >= dimensions["viewport"] - 110, dimensions


def check_navigation(page, output, mid):
    from playwright.sync_api import expect

    trigger = page.get_by_role("button", name="打开主菜单")
    dialog = page.get_by_role("dialog", name="主菜单")
    close = dialog.get_by_role("button", name="关闭主菜单")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    trigger.focus()
    page.keyboard.press("Enter")
    expect(dialog).to_be_visible()
    expect(close).to_be_focused()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Tab")
    expect(dialog.get_by_role("link", name="经营总览")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(trigger).to_be_focused()
    trigger.click()
    expect(dialog.get_by_role("link", name="检索", exact=True)).to_be_in_viewport(ratio=0.95)
    page.screenshot(path=output / "menu-390.png", animations="disabled")
    close.click()
    expect(dialog).to_be_hidden()
    trigger.click()
    page.mouse.click(380, 300)
    expect(dialog).to_be_hidden()
    trigger.click()
    dialog.get_by_role("link", name="商家", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(page.get_by_role("heading", name="商家目录", exact=True)).to_be_visible()
    expect(page.get_by_label("当前商家", exact=True).first).to_have_value(mid)
    trigger.click()
    dialog.get_by_role("link", name="检索", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(page.get_by_role("heading", name="知识检索", exact=True)).to_be_visible()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    for width in (320, 768):
        page.set_viewport_size({"width": width, "height": 760})
        check_layout(page, mobile=True)
    trigger.click()
    page.set_viewport_size({"width": 1280, "height": 920})
    expect(dialog).to_be_hidden()
    expect(page.get_by_role("button", name="收起导航")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    expect(trigger).to_have_attribute("aria-expanded", "false")
    check_layout(page, mobile=True)


def check_replays(page, url, output, width):
    from playwright.sync_api import expect

    page.goto(f"{url}/evaluation")
    page.get_by_role("button", name="公开资料复测", exact=True).click()
    picker = page.get_by_label("选择案例", exact=True)
    expect(picker).to_have_value("qing-dumplings")
    for industry, case, edit in [
        ("餐饮", "qing-dumplings", True), ("餐饮", "seafood-branches", False),
        ("无线鼠标", "arc-touch-bt", True), ("无线鼠标", "magic-mouse-gen1", True),
        ("无线鼠标", "m185", False),
    ]:
        page.get_by_role("button", name=industry, exact=True).click()
        picker.select_option(case)
        expect(page.get_by_label("BM25 对照结果")).to_have_count(0)
        page.get_by_role("button", name="运行前后复测").click()
        expect(page.get_by_label("候选副本排名")).to_be_visible()
        answers = page.get_by_role("region", name="本地模型回答")
        expect(answers).to_be_visible()
        original = answers.get_by_role("region", name="原版回答")
        expect(original).to_be_visible()
        expect(original).to_contain_text("AI 核对正文")
        control = answers.get_by_role("region", name="同题单项对照")
        toggle = control.get_by_role("button", name="只改一项")
        toggle.click()
        expect(control.get_by_role("button", name="只改摘要文字")).to_have_count(int(edit))
        if case == "seafood-branches":
            correct_source = control.get_by_role("region", name="编号 S1 · 第 98 次回答")
            wrong_source = control.get_by_role("region", name="编号 S2 · 第 114 次回答")
            expect(correct_source).to_contain_text("核心回答有误或依据不足")
            expect(wrong_source).to_contain_text("引用了其他摘要")
            for card, expected in ((correct_source, "天天渔港"), (wrong_source, "大清花饺子")):
                card.get_by_role("button", name="查看来源 S1", exact=True).first.click()
                expect(card.get_by_label("引用来源").locator("blockquote")).to_contain_text(expected)
            control.screenshot(path=output / f"order-{width}.png", animations="disabled")
        if case == "magic-mouse-gen1":
            control.get_by_label("固定位置").select_option("3")
            control.get_by_label("固定编号").select_option("2")
            candidate = control.get_by_role("region", name="改写后 · 第 66 次回答")
            expect(candidate).to_contain_text("一节 AA")
            candidate.get_by_role("button", name="查看来源 S2").first.click()
            expect(candidate.get_by_label("引用来源")).to_contain_text("两节 AA")
        control.get_by_role("button", name="只改输入位置").click()
        expect(control.get_by_label("固定位置")).to_have_count(0)
        assert control.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        toggle.click()
        expect(answers.get_by_role("region", name="候选副本回答")).to_be_visible()
        if not edit:
            expect(answers.get_by_text("两次输入完全相同", exact=False)).to_be_visible()
        split = answers.get_by_role("button", name="拆开看文字和顺序")
        if case == "magic-mouse-gen1":
            original.get_by_role("button", name="查看来源 S1", exact=True).first.click()
            source = original.get_by_role("region", name="引用来源")
            expect(source).to_contain_text("M185")
            expect(answers.get_by_label("研发观察")).to_contain_text("两节 AA")
            answers.screenshot(path=output / f"answers-{width}.png", animations="disabled")
        if case in ("arc-touch-bt", "magic-mouse-gen1"):
            split.click()
            expect(answers.get_by_role("region", name="仅换文字回答")).to_be_visible()
            expect(answers.get_by_role("region", name="仅换顺序回答")).to_be_visible()
        else:
            expect(split).to_have_count(0)
        question = answers.locator("h4").inner_text()
        answers.get_by_role("button", name="换个问法").click()
        expect(answers.locator("h4")).not_to_have_text(question)
        expect(split).to_have_count(0)
        expect(original).to_be_visible()
        original.get_by_text("查看全部输入", exact=False).click()
        expect(original.locator("details blockquote").first).to_be_visible()
        assert answers.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        answers.get_by_role("button", name="原问题").click()
        expect(answers.locator("h4")).to_have_text(question)
        undo = page.get_by_role("button", name="撤销副本并复测")
        if edit:
            undo.click()
            expect(page.get_by_label("撤销后排名")).to_be_visible()
            expect(page.get_by_text("已切回原版", exact=False)).to_be_visible()
        else:
            expect(undo).to_have_count(0)
        assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if case in ("arc-touch-bt", "seafood-branches"):
            page.locator("main").evaluate("el => { el.scrollTop = 0 }")
            page.screenshot(path=output / f"{case}-{width}.png", animations="disabled")


def check_review(page, output, width):
    import json
    from playwright.sync_api import expect

    button = lambda name: page.get_by_role("button", name=name, exact=True)
    button("副本审核").click()
    page.wait_for_url("**review=copy*")
    page.reload()
    expect(button("副本审核")).to_have_attribute("aria-pressed", "true")
    button("青铃小馆 · 周末儿童餐椅").click()
    expect(button("通过并复测副本")).to_be_disabled()
    page.get_by_label("复核人代号").fill("demo-test")
    button("通过并复测副本").click()
    report = page.get_by_label("审核结果", exact=True)
    expect(report).to_contain_text("已在副本补充原句")
    button("撤销并核对原文").click()
    expect(report).to_contain_text("已撤销，原文校验通过")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=output / f"copy-review-{width}.png", full_page=True, animations="disabled")
    with page.expect_download() as event:
        button("保存含原文的复核记录").click()
    downloaded = json.loads(event.value.path().read_text(encoding="utf-8"))
    accepted, undone = downloaded["records"]
    assert accepted["before"] == undone["restored"] and accepted["review"]["status"] == "synthetic_accept"
    assert "acceptance_receipt" not in accepted and undone["review"]["status"] == "synthetic_undone"
    assert "acceptance_receipt" not in undone
    page.get_by_text("复算已保存的记录", exact=True).click()
    page.get_by_label("选择复核或诊断记录", exact=True).set_input_files({
        "name": "roundtrip.json", "mimeType": "application/json",
        "buffer": json.dumps(downloaded, ensure_ascii=False).encode("utf-8")})
    button("确认授权并复算").click()
    expect(page.get_by_role("heading", name="复核记录已复算")).to_be_visible()
    expect(report).to_contain_text(accepted["before"]["hash"][:12])
    expect(report).to_contain_text(accepted["after"]["hash"][:12])
    expect(button("撤销并核对原文")).to_have_count(0)
    expect(button("通过并复测副本")).to_have_count(0)
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    button("云芽面屋 · 素食套餐").click()
    expect(page.get_by_text("检索未返回该事实。", exact=False)).to_be_visible()
    expect(button("通过并复测副本")).to_have_count(0)
    button("豆灯粥铺 · 预约取餐").click()
    expect(page.get_by_text("原文已有依据，保留原文。")).to_be_visible()
    page.get_by_text("导入获准副本", exact=True).click()
    page.get_by_label("导入副本文件").set_input_files({
        "name": "sample.json", "mimeType": "application/json",
        "buffer": json.dumps(downloaded["material"], ensure_ascii=False).encode("utf-8")})
    button("确认材料可用并预览").click()
    page.get_by_label("复核人代号").fill("demo-test")
    button("驳回并保留原文").click()
    expect(report).to_contain_text("已驳回，保留原文")
    page.get_by_text("更多虚构练习 · 营业时段与鼠标连接方式", exact=True).click()
    for case in ("晴葵茶屋柳影店 · 周末堂食", "木梢 WF-31 · 蓝牙", "木梢 WF-42 · USB-A 接收器"):
        button(case).click()
        expect(button("通过并复测副本")).to_be_disabled()
        page.get_by_label("复核人代号").fill("demo-test")
        button("通过并复测副本").click()
        expect(report).to_contain_text("已在副本补充原句")
        expect(report).to_contain_text("证据原句已出现")
        if "WF-42" in case:
            page.screenshot(path=output / f"receiver-{width}.png", animations="disabled")
        button("撤销并核对原文").click()
        expect(report).to_contain_text("已撤销，原文校验通过")
        assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    for case in ("晴葵茶屋杏桥店 · 时间冲突", "木梢 WF-35 · 工程样机限制"):
        button(case).click()
        expect(button(case)).to_have_attribute("aria-pressed", "true")
        expect(button("通过并复测副本")).to_have_count(0)
        expect(page.get_by_text("暂缓修改。", exact=False)).to_be_visible()
    check_copy_intake(page, output, width)


def check_copy_intake(page, output, width):
    """Exercise only reserved-domain training data, including a blocked local submission."""
    import json
    from playwright.sync_api import expect

    button = lambda name: page.get_by_role("button", name=name, exact=True)
    label = lambda name: page.get_by_label(name, exact=True)
    posted = []

    def capture(req):
        if req.url.endswith("/review/prepare"):
            posted.append(req.post_data_json)

    page.on("request", capture)
    page.get_by_text("直接录入获准副本", exact=True).click()
    panel = page.get_by_label("副本审核").locator("form")
    checks = panel.get_by_role("checkbox")

    def confirm():
        for i in range(3):
            checks.nth(i).check()

    expect(button("发送给当前服务并预览")).to_be_disabled()
    expect(label("检索已命中")).to_have_value("null")
    expect(label("目标页是否已有这项事实")).to_have_value("unknown")
    button("门店时段").click()
    expect(button("预览虚构练习")).to_be_disabled()
    confirm()
    field = label("目标页全文")
    original = field.input_value()
    field.fill(original + "联系 demo@example.test。")
    expect(button("预览虚构练习")).to_be_disabled()
    expect(label("建议在哪句后补充")).to_have_value("")
    label("建议在哪句后补充").select_option(index=1)
    confirm()
    button("预览虚构练习").click()
    expect(panel.get_by_role("alert")).to_contain_text("尚未发送")
    assert not posted
    field.fill(original)
    label("建议在哪句后补充").select_option(index=1)
    expect(label("目标页是否已有这项事实")).to_have_value("unknown")
    expect(label("检索已命中")).to_have_value("null")
    label("目标页是否已有这项事实").select_option("missing")
    label("知识库已提取").select_option("true")
    label("检索已命中").select_option("false")
    confirm()
    button("预览虚构练习").click()
    expect(page.get_by_text("检索未返回该事实。", exact=False)).to_be_visible()
    expect(button("通过并复测副本")).to_have_count(0)
    page.get_by_text("直接录入获准副本", exact=True).click()
    button("鼠标蓝牙").click()
    confirm()
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    panel.get_by_role("heading").first.evaluate("el => el.scrollIntoView({block:'start'})")
    page.screenshot(path=output / f"copy-intake-{width}.png", full_page=True, animations="disabled")
    button("预览虚构练习").click()
    expect(button("通过并复测副本")).to_be_disabled()
    with page.expect_download() as event:
        button("下载含原文的录入材料").click()
    uploaded = event.value.path().read_bytes()
    material = json.loads(uploaded)
    assert material["page"]["origin"] == "synthetic" and material["case"]["intake"]["practice"]
    assert material["case"]["intake"]["source_ref"] == "demo-note"
    assert len(posted) == 2 and all(p["practice"] for p in posted)
    page.remove_listener("request", capture)
    label("导入副本文件").set_input_files({
        "name": "form.json", "mimeType": "application/json", "buffer": uploaded})
    expect(button("通过并复测副本")).to_have_count(0)
    button("确认材料可用并预览").click()
    label("复核人代号").fill("demo-02")
    button("通过并复测副本").click()
    button("用同一问题检索各版副本").click()
    expect(label("审核后检索")).to_contain_text("包含完整证据原句")
    expect(label("审核后检索")).to_contain_text(posted[-1]["quote"])
    expect(label("原文检索")).to_contain_text("未含完整证据原句")
    button("撤销并核对原文").click()
    button("用同一问题检索各版副本").click()
    expect(label("撤销后检索")).to_contain_text("未含完整证据原句")
    assert label("原文检索").locator("blockquote").inner_text() == label("撤销后检索").locator("blockquote").inner_text()
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    label("同题检索结果").evaluate("el => el.scrollIntoView({block:'center'})")
    page.screenshot(path=output / f"copy-retest-{width}.png", full_page=True, animations="disabled")
    page.get_by_text("直接录入获准副本", exact=True).click()
    button("清空并填写获准资料").click()
    expect(label("品牌名")).to_have_value("")
    expect(label("核验人代号")).to_have_value("")
    expect(field).to_have_value("")
    expect(button("发送给当前服务并预览")).to_be_disabled()
    expect(label("同题检索结果")).to_have_count(0)


def check_monitor(page, url):
    from playwright.sync_api import expect

    page.goto(f"{url}/evaluation?merchant_id={CHART_FIXTURE_ID}")
    expect(page.get_by_text("主动推荐 33.3%", exact=False)).to_be_visible()
    page.get_by_role("button", name="指标说明", exact=True).click()
    expect(page.get_by_text("有效 6 条 · 失败或取消 3 条 · 未完成 0 条 · 离线有效 3 条")).to_be_visible()
    expect(page.get_by_role("row").filter(has_text="正向推荐")).to_contain_text("4 / 6")
    for label in ("提及推荐趋势", "曝光漏斗", "成功失败取消", "引用域名"):
        expect(page.get_by_role("img", name=label).locator("canvas").first).to_be_attached()
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")


def check_claims(page, output, width):
    from playwright.sync_api import expect

    def fill_identity(reason):
        page.get_by_label("核查人代号", exact=True).fill("test-" + str(width))
        page.get_by_label("判断或撤回理由", exact=True).fill(reason)

    page.get_by_role("button", name="事实核查", exact=True).click()
    stats = page.get_by_role("region", name="人工核查统计")
    expect(page.get_by_text("所有回答、引用和指标均为界面测试数据", exact=False)).to_be_visible()
    expect(stats).to_contain_text("0 / 6")
    expect(stats).to_contain_text("暂无判断")
    page.get_by_role("textbox", name="回答原句", exact=True).fill("虚构门店周六营业至 20:00")
    page.get_by_label("已确认的商家资料", exact=True).select_option(index=1)
    page.get_by_role("checkbox", name="已核对资料适用于回答当日").check()
    expect(page.get_by_text("[ref_3]　https://charts.test/", exact=True)).to_be_visible()
    page.get_by_label("事实判断", exact=True).select_option("incorrect")
    page.get_by_label("引用判断 1", exact=True).select_option("supported")
    fill_identity("隔离测试，当前资料和旧网页不同")
    save = page.get_by_role("button", name="保存核查", exact=True)
    expect(save).to_be_disabled()
    page.get_by_label("引用定位 1", exact=True).fill("模拟旧版网页营业时间栏")
    save.click()
    expect(stats).to_contain_text("1 / 6")
    page.reload()
    expect(stats).to_contain_text("0 / 1")
    expect(stats).to_contain_text("1 / 1")
    expect(page.get_by_role("region", name="核查历史")).to_contain_text("与资料矛盾")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=output / f"claims-{width}.png", full_page=True, animations="disabled")
    page.get_by_role("button", name="复核或撤回", exact=True).click()
    page.get_by_role("textbox", name="回答原句", exact=True).fill("仅用于界面测试")
    expect(page.get_by_label("事实判断", exact=True)).to_have_value("")
    expect(page.get_by_label("引用判断 1", exact=True)).to_have_value("")
    page.get_by_role("button", name="复核或撤回", exact=True).click()
    fill_identity("回滚本次测试记录")
    page.get_by_role("button", name="撤回这句判断", exact=True).click()
    expect(stats).to_contain_text("0 / 6")
    expect(stats).to_contain_text("暂无判断")
    expect(page.get_by_role("region", name="核查历史")).to_contain_text("已撤回")

    quote = "周六可堂食"
    field = page.get_by_role("textbox", name="回答原句", exact=True)
    field.fill(quote)
    position = page.get_by_label("选择原句位置", exact=True)
    expect(position).to_have_value("")
    expect(save).to_be_disabled()
    starts = [CHART_ANSWER.index(quote), CHART_ANSWER.rindex(quote)]
    position.select_option(str(starts[1]))
    expect(position).to_have_value(str(starts[1]))
    for number, (start, verdict, locator) in enumerate(zip(starts, ["supported", "partial"],
            ["练习公告明确写一楼周六堂食", "二楼只写堂食，未说明星期几"]), 2):
        page.get_by_role("button", name=f"核查第 {number} 处引用", exact=True).click()
        expect(field).to_have_value(quote)
        expect(position).to_have_value(str(start))
        expect(page.get_by_label("引用判断 1", exact=True)).to_have_value("")
        if number == 2:
            page.get_by_role("region", name="按引用位置核查").evaluate(
                "el => el.scrollIntoView({block: 'start', behavior: 'instant'})")
            page.screenshot(path=output / f"claims-position-{width}.png", animations="disabled")
        page.get_by_label("事实判断", exact=True).select_option("unknown")
        page.get_by_label("引用判断 1", exact=True).select_option(verdict)
        page.get_by_label("引用定位 1", exact=True).fill(locator)
        fill_identity("仅核实模拟公告对该楼层的支持范围")
        save.click()
        expect(stats).to_contain_text(f"共 {number - 1} 条有效主张")
    page.reload()
    for phrase in ("1 / 6", "1 / 2", "部分支持 1 对", "已关联来源 1 组", "支持与未充分支持并存 1", "全部支持 0"):
        expect(stats).to_contain_text(phrase)
    history = page.get_by_role("region", name="核查历史")
    expect(history).to_contain_text("引用部分支持")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=output / f"claims-links-{width}.png", full_page=True, animations="disabled")
    for remaining, start in zip([1, 0], reversed(starts)):
        record = history.get_by_role("article").filter(has_text=f"从第 {start + 1} 个字符开始")
        record.get_by_role("button", name="复核或撤回", exact=True).click()
        expect(position).to_have_value(str(start))
        fill_identity("按位置逐一撤回练习记录")
        page.get_by_role("button", name="撤回这句判断", exact=True).click()
        expect(stats).to_contain_text(f"共 {remaining} 条有效主张")
        expect(stats).to_contain_text(f"全部支持 {remaining}")
    expect(stats).to_contain_text("0 / 6")


def check_paired(page, url, output, width):
    import json
    from playwright.sync_api import expect
    from paired_practice import PRACTICE_ID, MODELS, PROMPTS

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.goto(f"{url}/evaluation?merchant_id={PRACTICE_ID}&review=paired")
    expect(button("两期对照")).to_have_attribute("aria-pressed", "true")
    expect(button("核对并计算")).to_be_disabled()
    picker = page.locator('select[aria-label^="批次分期"]')
    expect(picker).to_have_count(4)
    picker.first.select_option("before")
    picker.last.select_option("after")
    button("核对并计算").click()
    expect(page.get_by_role("alert")).to_contain_text("时段重叠")
    button("练习 · 前两批与后两批").click()
    button("核对并计算").click()
    results = page.get_by_role("region", name="两期结果")
    expect(results).to_contain_text("虚构对照练习")
    button(MODELS[0]).click()
    expect(results).to_contain_text("后期有效 11 / 12 条")
    expect(results).to_contain_text("未确认执行搜索 1")
    change = page.get_by_role("region", name="变化范围")
    expect(change).to_contain_text("能配对 3 / 3 题")
    expect(change).to_contain_text("+8.3 至 +16.7")
    expect(results).to_contain_text("+13.9 个百分点")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    results.evaluate("el => el.scrollIntoView({block: 'start',behavior:'instant'})")
    page.screenshot(path=output / f"paired-{width}.png", animations="disabled")
    button(MODELS[1]).click()
    expect(results).to_contain_text("超时 1")
    button("品牌事实").click()
    expect(page.get_by_role("button", name="正向推荐率", exact=False)).to_have_count(0)
    button("自然提问").click()
    page.get_by_text("设置参照题 · 仅作探索", exact=True).click()
    page.get_by_role("checkbox", name=PROMPTS[2]).check()
    button("重新分组计算").click()
    expect(button("自然参照题")).to_be_visible()
    button(MODELS[0]).click()
    expect(results).to_contain_text("+58.3 个百分点")
    with page.expect_download() as result:
        button("导出复算记录").click()
    dest = output / f"paired-{width}.json"
    result.value.save_as(dest)
    raw = dest.read_text(encoding="utf-8")
    packet = json.loads(raw)
    assert "松涧" not in raw and PRACTICE_ID not in raw and len(packet["data"]["units"]) == 64
    subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", API / "app/monitor/paired_stats.py", dest],
                   check=True, stdout=subprocess.DEVNULL)
    button("查看逐题证据").click()
    page.locator("summary").filter(has_text=PROMPTS[0]).click()
    link = page.get_by_role("link", name="核对原回答", exact=True).first
    expect(link).to_be_visible()
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    href = link.get_attribute("href")
    assert href.startswith("/evaluation?merchant_id=" + PRACTICE_ID)
    page.goto(url + href)
    expect(page.get_by_role("heading", name=PROMPTS[0], exact=True)).to_be_visible()


def seed_demo(api) -> str:
    import httpx

    for _ in range(60):
        try:
            if api.get("/api/health").json() == {"status": "ok"}:
                break
        except httpx.TransportError:
            pass
        time.sleep(0.4)
    else:
        raise RuntimeError("API did not become ready")
    mid = api.post("/api/merchants", json={
        "name": "青杏茶社（演示）", "site": "https://cafe.example/", "industry": "餐饮",
        "city": "大连", "competitors": [],
    }).raise_for_status().json()["id"]
    fact = "周末营业时间为上午 10:00 至晚上 20:30。"
    iid = api.post("/api/knowledge/items", json={
        "merchant_id": mid, "kind": "hours", "content": fact, "evidence": "虚构餐饮样例，仅用于界面测试。",
    }).raise_for_status().json()["id"]
    api.put(f"/api/knowledge/items/{iid}", json={"review_status": "confirmed"}).raise_for_status()
    graph = api.get("/api/knowledge/graph", params={"merchant_id": mid}).raise_for_status().json()
    assert graph["item_total"] == 1
    return mid


def check_evidence_preview(page, url, mid, width, output):
    from playwright.sync_api import expect

    page.goto(f"{url}/optimize?merchant_id={mid}" + ("&review=preview" if width == 390 else ""))
    panel = page.locator("details.dg-preview")
    if width == 390:
        expect(panel).to_have_js_property("open", True)
    else:
        expect(panel).to_have_js_property("open", False)
        panel.locator("summary").click()
    result = panel.get_by_role("region", name="核对结果")
    run = panel.get_by_role("button", name="核对这道题")
    changes = []

    def track(request):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            changes.append(request.url)

    page.on("request", track)
    for sample, verdict, text in [
        ("接听时间", "missing_site", "15:00 起"),
        ("跨周预约", "covered", "10:00 至 21:00"),
        ("资料冲突", "theme_only", "存在冲突"),
        ("鼠标电池", "missing_site", "未匹配同一型号"),
    ]:
        panel.get_by_role("button", name=sample, exact=True).click()
        expect(result).to_have_count(0)
        with page.expect_response(url + "/api/degeo/preview") as response:
            run.click()
        body = response.value.json()
        assert body["merchant_id"] == mid
        if sample == "资料冲突":
            assert body["conflict"] and not body["proposes_change"]
        else:
            assert body["verdict"] == verdict and body["proposes_change"] == (verdict == "missing_site")
        expect(result).to_contain_text(text)
        expect(result.locator("blockquote")).to_have_count(2)
        assert page.evaluate("""() => {
            const main = document.querySelector('main');
            return main.scrollWidth <= main.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth;
        }""")
        if sample in ("跨周预约", "鼠标电池"):
            part = "reservation" if sample == "跨周预约" else "device"
            # The responsive layout was checked above. Increase only height
            # while capturing the entire panel in the nested scroll area.
            previous = page.viewport_size
            if width == 390:
                page.set_viewport_size({"width": width, "height": 1500})
            result.screenshot(path=output / f"preview-{part}-{width}.png", animations="disabled")
            if width == 390:
                page.set_viewport_size(previous)
        if sample == "接听时间":
            # Only the page changes. Keep the question and supplied policy
            # fixed, then verify a manual restoration gives the earlier verdict.
            comparison = panel.get_by_role("region", name="同题对照")
            site = panel.get_by_label("网页摘录", exact=True)
            knowledge = panel.get_by_label("已核实的知识摘录", exact=True)
            before = site.input_value()
            after = before + knowledge.input_value()
            result.get_by_role("button", name="设为对照").click()
            site.fill(after)
            expect(result).to_have_count(0)
            expect(comparison).to_contain_text("待重新核对")
            expect(comparison.locator("blockquote").first).to_have_text(before)
            expect(comparison.locator("blockquote").last).to_have_text(after)
            run.click()
            expect(result).to_contain_text("两份摘录都能支持回答")
            expect(comparison).to_contain_text("核对结论已变化")
            expect(comparison).to_contain_text("网页文字已变化")
            comparison.screenshot(path=output / f"preview-compare-{width}.png", animations="disabled")
            comparison.get_by_role("button", name="还原对照原文").click()
            expect(site).to_have_value(before)
            expect(result).to_have_count(0)
            run.click()
            expect(result).to_contain_text("建议人工核实后补充网页")
            expect(comparison).to_contain_text("核对结论未变化")
            comparison.get_by_role("button", name="取消对照").click()
            expect(comparison).to_have_count(0)
            result.get_by_role("button", name="设为对照").click()
            knowledge.fill("调整后的摘录。")
            expect(comparison).to_have_count(0)
            expect(result).to_have_count(0)
            panel.get_by_role("button", name="恢复原题").click()
    panel.get_by_role("button", name="自行填写").click()
    expect(run).to_be_disabled()
    for name, value in [("顾客问题", "林帆 Z-84 无线鼠标需要几节几号电池？"),
                        ("网页摘录", "林帆 Z-84 无线鼠标由两节七号电池供电。"),
                        ("已核实的知识摘录", "林帆 Z-84 无线鼠标使用2节AAA电池。")]:
        panel.get_by_label(name, exact=True).fill(value)
    run.click()
    expect(result).to_contain_text("两份摘录都能支持回答")
    panel.get_by_label("网页摘录", exact=True).fill("网页已经修改。")
    expect(result).to_have_count(0)
    panel.get_by_role("button", name="清空填写").click()
    expect(run).to_be_disabled()
    page.remove_listener("request", track)
    assert changes == [url + "/api/degeo/preview"] * 7, changes


def check_run_website(page, url, api, width, output):
    """Start from a stored answer. An excerpt comparison must never change a claim."""
    from playwright.sync_api import expect
    from preview_practice import EXAMPLES, MISREADINGS

    mid, _, _, _, _, question, original, fact = EXAMPLES[0 if width == 1440 else 1]
    line = MISREADINGS[mid]
    path = f"/api/monitoring/claims?merchant_id={mid}"
    records = api.get(path).raise_for_status().json()
    runs = {row["platform"]: row["id"] for row in records["queue"]}
    path += "&run_id=" + runs["fixture-甲"]
    before = api.get(path).raise_for_status().json()
    page.goto(f"{url}/monitors/history?merchant_id={mid}")
    page.locator("main button[aria-pressed]").filter(has_text="%").click()
    page.locator(".monitor-run-in").filter(has_text="fixture-甲").get_by_role("button").first.click()
    page.get_by_role("link", name="核查这条回答的事实与引用").click()
    select = page.get_by_label("选择监测回答", exact=True)
    expect(select).to_have_value(runs["fixture-甲"])
    expect(page.get_by_text("所有回答、引用和指标均为界面测试数据", exact=False)).to_be_visible()
    quote = page.get_by_role("textbox", name="回答原句", exact=True)
    quote.fill(line)
    page.get_by_label("已确认的商家资料", exact=True).select_option(index=1)
    page.get_by_role("checkbox", name="已核对资料适用于回答当日").check()
    decision = page.get_by_label("事实判断", exact=True)
    decision.select_option("incorrect")
    reason = page.get_by_label("判断或撤回理由", exact=True)
    reason.fill("保留本地未保存判断")
    posts = []

    def track(request):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            posts.append(request)

    page.on("request", track)
    check = page.get_by_role("region", name="从回答核对网页")
    check.get_by_role("button", name="用原问题核对网页").click()
    question_field = check.get_by_label("顾客问题", exact=True)
    expect(question_field).to_have_value(question)
    expect(question_field).not_to_be_editable()
    site = check.get_by_label("网页摘录", exact=True)
    kb = check.get_by_label("已核实的知识摘录", exact=True)
    run = check.get_by_role("button", name="核对这道题")
    expect(site).to_have_value("")
    expect(site).not_to_be_editable()
    expect(kb).to_have_value("")
    expect(run).to_be_disabled()
    for title, excerpt in [("选择已采集网页", original), ("选择已确认知识", fact)]:
        check.get_by_role("button", name=title, exact=True).click()
        page.get_by_role("dialog", name=title).get_by_text(excerpt, exact=True).click()
    result = check.get_by_role("region", name="核对结果")
    run.click()
    expect(result).to_contain_text("建议人工核实后补充网页")
    result.get_by_role("button", name="设为对照").click()
    site.fill(original + fact)
    run.click()
    expect(result).to_contain_text("两份摘录都能支持回答")
    expect(check).to_contain_text("核对结论已变化")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=output / f"answer-check-{width}.png", animations="disabled")
    check.get_by_role("button", name="还原对照原文").click()
    run.click()
    expect(check).to_contain_text("核对结论未变化")
    expect(site).to_have_value(original)
    check.get_by_role("button", name="返回原句核查").click()
    expect(quote).to_be_focused()
    expect(quote).to_have_value(line)
    expect(reason).to_have_value("保留本地未保存判断")
    expect(decision).to_have_value("incorrect")
    assert question not in page.url and line not in page.url
    assert api.get(path).raise_for_status().json() == before
    assert len(posts) == 5 and all(r.url in (url + "/api/degeo/preview/sources",
                                             url + "/api/degeo/preview/linked") for r in posts)
    calls = [r.post_data_json for r in posts if r.url.endswith("/linked")]
    assert [call["page"] for call in calls] == [original, original + fact, original]
    for call in calls:
        assert set(call) == {"merchant_id", "question", "passage", "knowledge", "page"}
        assert call["merchant_id"] == mid and call["question"] == question
        assert all(set(call[key]) == {"id", "revision"} for key in ("passage", "knowledge"))
    page.remove_listener("request", track)
    page.once("dialog", lambda d: d.dismiss())
    select.select_option(runs["fixture-乙"])
    expect(select).to_have_value(runs["fixture-甲"])
    expect(reason).to_have_value("保留本地未保存判断")
    page.once("dialog", lambda d: d.accept())
    select.select_option(runs["fixture-乙"])
    expect(select).to_have_value(runs["fixture-乙"])
    expect(check.get_by_role("button", name="用原问题核对网页")).to_be_visible()
    expect(quote).to_have_value("")
    expect(result).to_have_count(0)
    expect(site).to_have_count(0)
    expect(decision).to_have_value("")


def check_linked_preview(page, url, api, width, output):
    from playwright.sync_api import expect
    from preview_practice import EXAMPLES

    mid, _, _, _, _, question, original, fact = EXAMPLES[0 if width == 1440 else 1]
    jobs_url = f"/api/degeo/jobs?merchant_id={mid}"
    jobs = api.get(jobs_url).raise_for_status().json()
    assert len(jobs) == 1 and jobs[0]["report"]["merchant_view"]["major_issues"][0]["question"] == question
    page.goto(f"{url}/optimize?merchant_id={mid}")
    panel = page.locator("details.dg-preview")
    carry = page.get_by_role("button", name="带着问题核对", exact=True).first
    carry.click()
    expect(panel).to_have_js_property("open", True)
    expect(panel.get_by_role("button", name="知识库核对")).to_have_attribute("aria-pressed", "true")
    expect(panel.get_by_label("顾客问题", exact=True)).to_have_value(question)
    site = panel.get_by_label("网页摘录", exact=True)
    kb = panel.get_by_label("已核实的知识摘录", exact=True)
    run = panel.get_by_role("button", name="核对这道题")
    result = panel.get_by_role("region", name="核对结果")
    comparison = panel.get_by_role("region", name="同题对照")
    expect(kb).not_to_be_editable()
    expect(kb).to_have_value("")
    expect(site).to_have_value("")
    expect(run).to_be_disabled()
    posts = []

    def track(request):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            posts.append(request)

    page.on("request", track)
    for title, excerpt in [("选择已确认知识", fact), ("选择已采集网页", original)]:
        panel.get_by_role("button", name=title, exact=True).click()
        dialog = page.get_by_role("dialog", name=title)
        expect(dialog).to_be_visible()
        query = dialog.get_by_role("searchbox")
        query.fill("并不存在的条件")
        query.press("Enter")
        expect(dialog).to_contain_text("未找到匹配的资料")
        query.fill(excerpt[:4])
        query.press("Enter")
        expect(dialog.get_by_text(excerpt, exact=True)).to_be_visible()
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if title == "选择已采集网页":
            page.screenshot(path=output / f"linked-picker-{width}.png", animations="disabled")
        dialog.get_by_text(excerpt, exact=True).click()
        expect(dialog).to_have_count(0)
    expect(site).to_have_value(original)
    expect(kb).to_have_value(fact)
    run.click()
    expect(result).to_contain_text("建议人工核实后补充网页")
    expect(panel).to_contain_text("网页来自采集原文")
    result.get_by_role("button", name="设为对照").click()
    site.fill(original + fact)
    expect(comparison).to_contain_text("待重新核对")
    run.click()
    expect(comparison).to_contain_text("核对结论已变化")
    expect(result).to_contain_text("两份摘录都能支持回答")
    expect(panel).to_contain_text("网页为采集原文的临时改稿")
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.screenshot(path=output / f"linked-compare-{width}.png", animations="disabled")
    comparison.get_by_role("button", name="还原对照原文").click()
    run.click()
    expect(comparison).to_contain_text("核对结论未变化")
    expect(site).to_have_value(original)
    assert jobs == api.get(jobs_url).raise_for_status().json()
    assert all(r.url in [url + "/api/degeo/preview/sources", url + "/api/degeo/preview/linked"] for r in posts)
    calls = [r.post_data_json for r in posts if r.url.endswith("/linked")]
    assert len(calls) == 3 and all(set(r["knowledge"]) == {"id", "revision"} for r in calls)
    assert calls[0] == calls[2] and [c["page"] for c in calls] == [original, original + fact, original]
    # Simulate another reviewer changing version, only in this disposable fixture.
    iid = calls[0]["knowledge"]["id"]
    api.put(f"/api/knowledge/items/{iid}", json={"review_status": "confirmed"}).raise_for_status()
    with page.expect_response(url + "/api/degeo/preview/linked") as response:
        run.click()
    assert response.value.status == 409
    expect(panel).to_contain_text("重新选择")
    expect(comparison).to_have_count(0)
    expect(result).to_have_count(0)
    expect(kb).to_have_value("")
    expect(run).to_be_disabled()
    expect(panel.get_by_label("顾客问题", exact=True)).to_have_value(question)
    site.fill("清除这份临时输入")
    carry.click()
    expect(site).to_have_value("")
    expect(panel.get_by_label("顾客问题", exact=True)).to_have_value(question)
    page.remove_listener("request", track)


def smoke(url: str, output: Path, channel: str | None) -> None:
    import httpx
    from playwright.sync_api import expect, sync_playwright

    with httpx.Client(base_url=url, trust_env=False, timeout=4) as api:
        mid = seed_demo(api)
        errors = []
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True, channel=channel)
            for width, height in [(1440, 920), (390, 844)]:
                page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
                page.goto(f"{url}/retrieval?merchant_id={mid}")
                page.set_default_timeout(7000)
                page.get_by_role("dialog").get_by_role("button", name="跳过").click()
                expect(page.get_by_role("heading", name="知识检索", exact=True)).to_be_visible()
                expect(page.get_by_label("当前商家", exact=True)).to_have_value(mid)
                check_layout(page, mobile=width == 390)
                page.screenshot(path=output / f"search-{width}.png", animations="disabled")
                page.get_by_label("检索问题", exact=True).fill("周末几点打烊？")
                page.get_by_role("checkbox", name="只看已确认").check()
                page.get_by_role("button", name="检索", exact=True).click()
                expect(page.get_by_label("检索路径")).to_contain_text("知识图谱")
                page.get_by_role("button").filter(has_text="20:30").first.click()
                expect(page.get_by_text("虚构餐饮样例，仅用于界面测试。", exact=True)).to_be_visible()
                page.screenshot(path=output / f"retrieval-{width}.png", full_page=True, animations="disabled")
                check_layout(page, mobile=width == 390)
                if width == 390:
                    check_navigation(page, output, mid)
                else:
                    expect(page.get_by_role("button", name="打开主菜单")).to_have_count(0)
                    page.get_by_role("button", name="收起导航").click()
                    page.get_by_role("button", name="展开导航").click()
                check_replays(page, url, output, width)
                check_review(page, output, width)
                check_monitor(page, url)
                check_claims(page, output, width)
                check_onboarding(page, url, width)
                check_paired(page, url, output, width)
                check_evidence_preview(page, url, mid, width, output)
                check_run_website(page, url, api, width, output)
                check_linked_preview(page, url, api, width, output)
                page.close()
            browser.close()
        assert not errors, errors
        history = api.get("/api/retrieval/history", params={"merchant_id": mid}).raise_for_status().json()
        assert len(history) == 2 and all(r["mode"] == "adaptive" and r["result_count"] == 1 for r in history)
    print("PASS: synthetic merchant, evidence, review, graph, adaptive search, history, "
          "desktop, mobile drawer, keyboard, page navigation, responsive widths, 5 public summary replays, "
          "copy deep link, form, local sensitive text check, reimport, BM25 retest before and after undo, "
          "copy review, rollback, export, read-only record replay, internal fault, no-op, import, rejection, synthetic metrics, charts, "
          "claim accuracy vs citation support, repeated spans, partial support, reload, independent withdrawal, "
          "merchant creation and manual entry via UI, two-layer preview with four exercises and manual input, "
          "hours, bluetooth, receiver, paired platform comparison, reference questions and offline replay")


@contextmanager
def local_site(*, chart_fixture=False):
    if not (DIST / "index.html").is_file():
        raise SystemExit("Run npm --prefix apps/web run build first")
    with cluster() as env:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
        port = free_port()
        server = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve", str(port),
                                   *(["--chart-fixture"] if chart_fixture else [])],
                                  cwd=API, env=env)
        try:
            yield f"http://127.0.0.1:{port}", server
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--chart-fixture", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/goal/smoke")
    args = parser.parse_args()
    if args.serve:
        return serve(args.serve, args.chart_fixture)
    args.output.mkdir(exist_ok=True, parents=True)
    with local_site(chart_fixture=True) as (url, _):
        smoke(url, args.output, args.channel)


if __name__ == "__main__":
    main()

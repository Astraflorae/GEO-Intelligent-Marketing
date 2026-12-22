"""Record two public development cases from an isolated local SPA, without a model call."""

from __future__ import annotations

import argparse
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import httpx
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated_check import ROOT
from record_demo import FPS, SCALE, Timeline, wait_for_site
from smoke_web import local_site

OUTPUT = ROOT / ".local/goal/demo/geo-public-cases.mp4"
ORDER_OUTPUT = OUTPUT.with_name("geo-same-question.mp4")
RELEASE = "7eb93369f4f98c983f788fb8a6cc1d4e54ff2e65d0db76c9e09a792b7d0d93c6"
UNIFORM = "2e558c19df0e3d0282fda9d4d12305875e71cfedc45a1a94d25fcb9a8755b220"
MOUSE, SEAFOOD = "magic-mouse-gen1", "seafood-branches"


def card(page, credits=None, *, order=False):
    """Separate editorial bookends. Derive every attribution from the case-list response."""
    if credits:
        seen = set()
        rows = []
        for case in credits:
            if case["source_url"] not in seen:
                seen.add(case["source_url"])
                rows.append(f'<section>{escape(case["source_author"])}　·　{escape(case["source_title"])}'
                            f'<small>{escape(case["source_url"])}</small></section>')
        if len(rows) != 4:
            raise ValueError("Recheck attribution layout after changing the source pool")
        content = ('<h2>公开资料与改编说明</h2>' + "".join(rows)
                   + '<footer>条目经节选、翻译、归纳与改写。中文摘要与改编按 CC BY-SA 4.0 共享。'
                   + f'<small>{escape(credits[0]["license_url"])}</small></footer>')
    else:
        content = """
          <svg class="art" viewBox="0 0 480 520" fill="none">
            <circle cx="241" cy="262" r="215" stroke="#547763"/>
            <circle cx="241" cy="262" r="173" stroke="#77917b" stroke-dasharray="2 8"/>
            <g stroke="#e4c581" stroke-width="2">
              <path d="M120 170h-22v183h22m240-183h22v183h-22"/>
              <path d="M142 208c97 0 100 108 196 108M142 316c97 0 100-108 196-108"/>
            </g>
            <g fill="#e4c581"><circle cx="142" cy="208" r="9"/><circle cx="338" cy="316" r="9"/></g>
            <g fill="#dfece2"><circle cx="142" cy="316" r="9"/><circle cx="338" cy="208" r="9"/></g>
          </svg>
          <h1>有了引用，<br>回答就可靠吗？</h1>
          <p>01　无线鼠标的电池数量　　/　　02　分店的最后接单时间</p>
          <p class="sub">本地开发试验　 ·　 Qwen3-0.6B　 ·　 预先生成的回答</p>"""
        if order:
            content = (content.replace("有了引用，<br>回答就可靠吗？", "同一个问题，<br>只换一项呢？")
                       .replace("无线鼠标的电池数量　　/　　02　分店的最后接单时间",
                                "换编号，核对最后接单时间　　/　　02　换位置，核对电池数量"))
    page.goto("about:blank")
    page.set_content("""
        <style>
          *{box-sizing:border-box}
          body{margin:0;padding:44px 76px;color:#fffaf0;background:radial-gradient(circle at 82% 58%,#315748,#17392f 54%,#132f28);
               font:19px/1.5 "Microsoft YaHei",sans-serif}
          header{color:#e7cb90;display:flex;justify-content:space-between;border-bottom:1px solid #577766;
                 padding-bottom:20px;letter-spacing:3px;font-weight:600}
          header span{color:#d4e4d9;font-weight:400;font-size:16px}
          .art{position:absolute;top:114px;right:53px;width:465px}
          h1{font:700 73px/1.35 SimSun,serif;margin:78px 0 60px}
          p{font-size:21px;margin:16px 0;color:#f0d59a}
          .sub,small{color:#c6dbcf;font-size:17px}
          h2{font:700 36px SimSun,serif;margin:30px 0 22px}
          section{margin:16px 0}
          small{display:block;letter-spacing:.2px;font-family:"Segoe UI",sans-serif}
          footer{margin-top:26px;padding-top:18px;color:#efcf8c;border-top:1px solid #577766;font-size:17px}
        </style>
        <header>见引　 /　 公开资料复测<span>大学生创新训练项目　 ·　 研发演示</span></header>
    """ + content)
    if not page.evaluate("document.body.scrollHeight <= innerHeight && document.body.scrollWidth <= innerWidth"):
        raise ValueError("Card overflow")


def underline(film, seconds, *phrases):
    """Add editorial underlines using the visible text's coordinates, without editing the app."""
    for locator, phrase in phrases:
        boxes = locator.evaluate("""(root, phrase) => {
            const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
            for (let n = walker.nextNode(); n; n = walker.nextNode()) {
                const i = n.data.indexOf(phrase);
                if (i < 0) continue;
                const r = document.createRange();
                r.setStart(n, i); r.setEnd(n, i + phrase.length);
                return [...r.getClientRects()].map(b => [b.left, b.bottom, b.width]);
            }
            return [];
        }""", phrase)
        if not boxes:
            raise ValueError(f"Missing on-screen phrase: {phrase}")
        for left, bottom, width in boxes:
            x, y, w = (round(v * SCALE) for v in (left, bottom + 1, width))
            if not (0 < x < x + w < 1920 and 96 < y < 955):
                raise ValueError(f"Clipped phrase: {phrase}")
            film.event(film.length, film.length + round(seconds * FPS),
                       rf"{{\an7\pos({x},{y})\p1\bord0\1c&H277FC7&\fad(130,190)}}m 0 0 l {w} 0 {w} 4 0 4")


def record_contrasts(page, film, select, button, region):
    contrast = region("同题单项对照")

    def show(industry, case_id, y, stage, text):
        select(industry, case_id, y)
        page.wait_for_timeout(450)
        film.caption(stage, text)
        film.still(page, 4.08)
        film.click(button("运行前后复测"))
        toggle = contrast.get_by_role("button", name="只改一项")
        expect(toggle).to_be_visible()
        film.still(page, .4)
        film.align(page, toggle, 280)
        film.hold(.68)
        film.click(toggle)
        expect(toggle).to_have_attribute("aria-expanded", "true")
        film.still(page, .28)
        film.align(page, contrast, 70)

    def cite(side, number):
        film.click(side.get_by_role("button", name=f"查看来源 S{number}", exact=True).first)
        panel = side.get_by_role("region", name="引用来源")
        expect(panel).to_contain_text("CC BY-SA 4.0")
        return panel.locator("blockquote")

    def choose(label, value):
        picker = contrast.get_by_label(label)
        film.point(picker)
        picker.select_option(value)
        expect(picker).to_have_value(value)
        film.still(page, .56)

    show("餐饮", SEAFOOD, 78, "01   查分店", "天天渔港人民路店，今晚九点还能点餐吗？")
    left = region("编号 S1 · 第 98 次回答")
    right = region("编号 S2 · 第 114 次回答")
    expect(contrast.get_by_label("固定位置")).to_have_value("1")
    film.caption("01   换编号", "两份摘要的文字和顺序都一样。只把两家店的编号对调。")
    underline(film, 4.2, (left, "仍然可以点餐"), (right, "无法确定"))
    film.hold(4.2)
    film.caption("01   查时间", "左边说还能点餐。点开一看，指南只写了营业时段。")
    source = cite(left, 1)
    film.still(page, .28)
    film.align(page, left, 115)
    underline(film, 4.8, (source, "09:00 至 21:00"), (left, "仍然可以点餐"))
    film.hold(4.8)
    film.caption("01   查店名", "右边说无法确定，却引用了大清花饺子。")
    source = cite(right, 1)
    underline(film, 4.52, (source, "大清花饺子"), (right, "无法确定"))
    film.still(page, 4.52)
    film.caption("01   保留原文", "先向分店核实最后接单时间，再决定是否补写。")
    film.hold(3.68)

    show("无线鼠标", MOUSE, 146, "02   查型号", "第一代 Magic Mouse 用几节电池？先看两版摘要。")
    film.caption("02   换文字", "把目标摘要放在第 3 位，固定编号 S2。看右边的改写版。")
    choose("固定位置", "3")
    expect(contrast.get_by_label("固定编号")).to_have_value("2")
    candidate = region("改写后 · 第 66 次回答")
    underline(film, 3.12, (candidate, "一节 AA"))
    film.hold(3.12)
    film.caption("02   查原句", "回答写一节，点开 S2 却写着两节。引用对了型号，仍答错数量。")
    source = cite(candidate, 2)
    film.still(page, .28)
    film.align(page, candidate, 110)
    underline(film, 5.24, (source, "两节 AA"), (candidate, "一节 AA"))
    film.hold(5.24)
    film.caption("02   换位置", "保持改写版和编号 S2，比较三个输入位置。")
    film.align(page, contrast, 70)
    film.click(button("只改输入位置"))
    film.still(page, .4)
    choose("固定摘要", "candidate")
    first = region("位置 1 · 第 50 次回答")
    last = region("位置 3 · 第 66 次回答")
    film.caption("02   看差异", "同一版文字，放在第 1 位答两节，放在第 3 位答一节。")
    underline(film, 5.12, (first, "两节 AA"), (last, "一节 AA"))
    film.hold(5.12)
    film.caption("02   看范围", "每种输入只生成一次，不能据此认定哪个位置最好。")
    film.hold(4.12)


def record(page, url, film, *, order=False):
    errors, requests = [], []

    def local_only(route):
        if not route.request.url.startswith(url + "/"):
            errors.append("External request blocked")
            return route.abort()
        requests.append((route.request.method, route.request.url[len(url):]))
        return route.continue_()

    page.route("**/*", local_only)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(7000)
    with httpx.Client(base_url=url, trust_env=False, timeout=8) as client:
        wait_for_site(client)
        cases = client.get("/api/research/cases").raise_for_status().json()["cases"]
        runs = [client.get(f"/api/research/cases/{c['id']}/answers").raise_for_status().json() for c in cases]
    records = [r for run in runs for q in run["questions"] for r in q["records"]]
    if (len(cases) != 5 or len(records) != 24 or any(r["status"] != "succeeded" for r in records)
            or {run["run_hash"] for run in runs} != {RELEASE}):
        raise ValueError("The source pool or frozen responses have changed")

    def button(title):
        return page.get_by_role("button", name=title, exact=True)

    def region(title):
        return page.get_by_role("region", name=title, exact=True)

    def cite(side):
        film.click(side.get_by_role("button", name="查看来源 S1", exact=True).first)
        panel = side.get_by_role("region", name="引用来源")
        expect(panel).to_contain_text("中文改编")
        expect(panel).to_contain_text("CC BY-SA 4.0")
        return panel.locator("blockquote")

    def reword():
        film.click(button("换个问法"))
        expect(region("本地模型回答")).to_contain_text("上方的排名仅对应原问题")

    def select(industry, case_id, y):
        button(industry).click()
        picker = page.get_by_label("选择案例", exact=True)
        picker.select_option(case_id)
        expect(picker).to_have_value(case_id)
        panel = region("公开资料复测")
        expect(panel).to_contain_text(next(c["question"] for c in cases if c["id"] == case_id))
        main = page.locator("main")
        main.evaluate("(el, delta) => el.scrollTop += delta", panel.bounding_box()["y"] - y)
        page.mouse.move(100, 40)

    if order:
        experiments = [q["order"] for run in runs for q in run["questions"]]
        if (len(experiments) != 10 or {x["run_hash"] for x in experiments} != {UNIFORM}
                or sum(len(x["cells"]) for x in experiments) != 114):
            raise ValueError("Unexpected uniform experiment")
    card(page, order=order)
    film.caption("同题对照" if order else "公开资料",
                 "5 例，10 种问法，114 种输入。用两例看看模型怎样引用资料。"
                 if order else "5 份公开摘要，24 条本机回答。这里选两例核对引用。")
    film.still(page, 4.0)
    page.goto(f"{url}/evaluation")
    button("跳过").click()
    button("收起导航").click()
    button("公开资料复测").click()
    if order:
        record_contrasts(page, film, select, button, region)
    else:
        record_original(page, film, button, region, reword, select, cite)
    sequence = (SEAFOOD, MOUSE) if order else (MOUSE, SEAFOOD)
    if errors or [path for method, path in requests if method != "GET"] != [
            f"/api/research/cases/{cid}/replay" for cid in sequence for _ in range(2)]:
        raise RuntimeError(errors or "Unexpected replay requests")
    card(page, cases)
    film.caption("资料说明", "本轮观察未经独立人工评审，不能推断线上推荐效果。")
    film.still(page, 6.64)


def record_original(page, film, button, region, reword, select, cite):
    answers = region("本地模型回答")
    left, right = region("原版回答"), region("候选副本回答")
    run = button("运行前后复测")
    select("无线鼠标", MOUSE, 146)
    page.wait_for_timeout(450)
    film.caption("01   看原文", "第一代 Magic Mouse 用几节电池？两份摘要都写着两节 AA。")
    film.still(page, 4.4)
    film.click(run)
    expect(region("原版排名")).to_contain_text("第 2 名")
    expect(region("候选副本排名")).to_contain_text("第 1 名")
    expect(answers).to_contain_text("Qwen3-0.6B")
    film.still(page, .4)
    film.caption("01   看排序", "目标摘要从第 2 名升到第 1 名。模型回答从一节变成两节。")
    film.align(page, region("BM25 对照结果"), 78)
    underline(film, 4.8, (left, "一节 AA"), (right, "两节 AA"))
    film.hold(4.8)
    film.caption("01   查来源", "点开左侧的 [S1]。一节 AA 是罗技 M185 的参数。")
    film.align(page, answers.locator("h4"), 105)
    source = cite(left)
    underline(film, 3.96, (source, "罗技无线鼠标 M185"), (source, "一节 AA"))
    film.still(page, 3.96)
    film.caption("01   查来源", "右侧的 [S1] 指向初代 Magic Mouse。编号随输入顺序变化。")
    source = cite(right)
    underline(film, 4.6, (source, "第一代 Magic Mouse"), (source, "两节 AA"))
    film.still(page, 4.6)
    film.caption("01   交叉对照", "先看左侧。沿用原版排序，只换文字，模型仍答一节。")
    film.click(button("拆开看文字和顺序"))
    expect(region("仅换文字回答")).to_contain_text("排第 2 位")
    expect(region("仅换顺序回答")).to_contain_text("排第 1 位")
    film.still(page, .4)
    film.align(page, answers, 68)
    underline(film, 3.88, (region("仅换文字回答"), "一节 AA"))
    film.hold(3.88)
    film.caption("01   交叉对照", "右侧只改顺序和编号也答出了两节。无法把变化单独归因于改写。")
    underline(film, 5.68, (region("仅换顺序回答"), "两节 AA"))
    film.hold(5.68)
    film.caption("01   换个问法", "换个问法，两版都答两节。左侧编号缺方括号，未计作角标。")
    reword()
    expect(left).to_contain_text("回答中没有可识别的来源角标")
    underline(film, 5.12, (left, "两节 AA"), (right, "两节 AA"))
    film.still(page, 5.12)

    select("餐饮", SEAFOOD, 78)
    expect(region("公开资料复测")).to_contain_text("保留原文")
    film.caption("02   查分店", "天天渔港人民路店，今晚九点还能点餐吗？资料不足，保留原文。")
    film.still(page, 4.96)
    film.click(run)
    expect(answers).to_contain_text("两次输入完全相同")
    film.still(page, .4)
    film.caption("02   看回答", "相同的输入，两次都答「仍然可以点餐」。依据是什么？")
    film.align(page, answers, 68)
    underline(film, 4.24, (left, "仍然可以点餐"), (right, "仍然可以点餐"))
    film.hold(4.24)
    film.caption("02   对原句", "指南把两个地址列在一起，只给了营业时段，没写最后接单时间。")
    film.align(page, answers.locator("h4"), 105)
    source = cite(left)
    underline(film, 4.8, (source, "两个地址"), (source, "09:00 至 21:00"), (left, "仍然可以点餐"))
    film.still(page, 4.8)
    film.caption("02   换个问法", "改问后，模型只复述地址和时段。今晚能否点餐，仍需向分店核实。")
    film.align(page, answers, 68)
    reword()
    expect(answers.get_by_label("研发观察")).to_contain_text("仍缺人民路店")
    film.still(page, 3.28)
    film.scroll(page, 1)
    film.hold(2.32)


def make(directory, channel, *, order=False):
    film = Timeline(directory)
    with local_site() as (url, _), sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, channel=channel, args=["--disable-background-networking"])
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=SCALE,
                                    reduced_motion="reduce", locale="zh-CN", service_workers="block")
            record(page, url, film, order=order)
        finally:
            browser.close()
    for start, stage, text in film.captions:
        print(f"{start / FPS:05.2f}s {stage} {text}", flush=True)
    if not 50 <= film.length / FPS <= 75:
        raise ValueError("Unexpected duration")
    master = directory / "checked.mp4"
    film.encode(master, create_only=True)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", master, "-f", "null", "-"], check=True)
    streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                                   "-of", "json", master]))["streams"]
    if len(streams) != 1 or streams[0]["avg_frame_rate"] != f"{FPS}/1" or streams[0]["pix_fmt"] != "yuv420p":
        raise ValueError("Expected a single silent video stream")
    print(f"SHA-256 {sha256(master.read_bytes()).hexdigest()}", flush=True)
    return master


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    parser.add_argument("--order", action="store_true", help="record same-question comparisons")
    args = parser.parse_args()
    output = ORDER_OUTPUT if args.order else OUTPUT
    if output.exists():
        raise SystemExit(f"Refusing to overwrite {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="public-cases-video-", dir=output.parent.parent))
    print("Capture directory", work, flush=True)
    os.link(make(work, args.channel, order=args.order), output)
    print(output)


if __name__ == "__main__":
    main()

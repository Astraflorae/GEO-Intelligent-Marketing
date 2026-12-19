"""Record a local-only walkthrough of the built app using disposable PostgreSQL.

The stills are real Playwright viewport captures. Only their timing, pointer,
captions, title and attribution cards are editorial. No desktop recording.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated_check import ROOT
from smoke_web import CHART_FIXTURE_ID, DIST, local_site, serve

OUTPUT = ROOT / ".local/goal/demo/geo-walkthrough.mp4"
REVIEW_OUTPUT = OUTPUT.with_name("geo-review-v2.mp4")
FPS, SCALE = 25, 1.5
ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Text,Microsoft YaHei,42,&H00F3F8FC,&H00FFFFFF,&H00243C30,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def timestamp(frame):
    centis = int(frame * 100 / FPS)
    return f"0:{centis // 6000:02}:{centis // 100 % 60:02}.{centis % 100:02}"


class Timeline:
    def __init__(self, path):
        self.path = path
        self.frames = []
        self.length = 0
        self.captions = []
        self.events = []
        self.cursor = (890, 350)

    def still(self, page, seconds):
        name = f"shot-{len(self.frames):03}.png"
        page.screenshot(path=self.path / name, animations="disabled", caret="hide")
        self.frames.append([name, 0])
        self.hold(seconds)

    def hold(self, seconds):
        duration = round(seconds * FPS)
        self.frames[-1][1] += duration
        self.length += duration

    def caption(self, stage, line):
        self.captions.append((self.length, stage, line))

    def event(self, start, end, content):
        self.events.append(f"Dialogue: 0,{timestamp(start)},{timestamp(end)},Text,,0,0,0,,{content}\n")

    def point(self, locator):
        """Match the rendered cursor and pulse to the actual control's center."""
        box = locator.bounding_box()
        x, y = [round((box[pos] + box[size] / 2) * SCALE) for pos, size in (("x", "width"), ("y", "height"))]
        if not (0 < x < 1920 and 0 < y < 960):
            raise ValueError(f"control outside the recorded viewport: {box}")
        sx, sy = self.cursor
        self.cursor = x, y
        t = self.length
        self.hold(.60)
        self.event(t, t + 21, rf"{{\an7\move({sx},{sy},{x},{y},0,530)\fad(70,160)\p1\bord2\1c&HFFFFFF&}}"
                   "m 0 0 l 3 32 11 25 18 38 24 34 17 22 28 21")
        self.event(t + 12, t + 25, rf"{{\an5\pos({x},{y})\p1\1a&HFF&\3c&H46ACFF&\bord4\fad(50,260)"
                   r"\fscx50\fscy50\t(\fscx135\fscy135)}m 0 24 b 0 -8 48 -8 48 24 48 56 0 56 0 24")

    def click(self, locator):
        self.point(locator)
        locator.click()

    def scroll(self, page, fraction):
        main = page.locator("main")
        start, maximum = main.evaluate("el => [el.scrollTop, el.scrollHeight - el.clientHeight]")
        delta = maximum * fraction - start
        if abs(delta) < 1:
            return
        for i in range(1, 17):
            top = start + delta * (1 - math.cos(math.pi * i / 16)) / 2
            main.evaluate("(el, top) => { el.scrollTop = top }", top)
            self.still(page, 1 / FPS)

    def align(self, page, locator, y):
        """Scroll the recording viewport to show a control with its surrounding evidence."""
        main = page.locator("main")
        start, maximum = main.evaluate("el => [el.scrollTop, el.scrollHeight - el.clientHeight]")
        if maximum:
            self.scroll(page, min(1, max(0, (start + locator.bounding_box()["y"] - y) / maximum)))

    def encode(self, output, *, create_only=False):
        for i, (start, stage, line) in enumerate(self.captions):
            end = self.captions[i + 1][0] if i + 1 < len(self.captions) else self.length
            self.event(start, end, r"{\pos(60,1020)\fs35\b1\1c&H9BD4EA&}" + stage)
            self.event(start, end, r"{\pos(306,1020)\fs38\1c&H799682&}│")
            self.event(start, end, r"{\pos(370,1020)\fad(80,60)}" + line)
        self.event(0, self.length, rf"{{\an7\move(-1920,960,0,960)\p1\1c&H89C4DE&}}m 0 0 l 1920 0 1920 5 0 5")
        (self.path / "labels.ass").write_text(ASS + "".join(self.events), encoding="utf-8")
        timeline = "".join(f"file '{name}'\nduration {frames / FPS:.2f}\n" for name, frames in self.frames)
        timeline += f"file '{self.frames[-1][0]}'\n"
        (self.path / "timeline.txt").write_text(timeline, encoding="ascii")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "concat", "-i", "timeline.txt",
            "-vf", f"fps={FPS},pad=1920:1080:0:0:0x1B362D,ass=labels.ass,format=yuv420p",
            "-frames:v", str(self.length), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            "-movflags", "+faststart", "-an", "render.mp4",
        ], check=True, cwd=self.path)
        result = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
            "stream=codec_name,width,height,pix_fmt,duration,nb_frames", "-of", "json", "render.mp4",
        ], cwd=self.path))["streams"][0]
        if (result["codec_name"] != "h264" or (result["width"], result["height"]) != (1920, 1080)
                or int(result["nb_frames"]) != self.length or not 45 <= float(result["duration"]) <= 75):
            raise ValueError(result)
        if create_only:
            os.link(self.path / "render.mp4", output)
        else:
            (self.path / "render.mp4").replace(output)
        print(output, result, flush=True)


def card(page, cases=None, *, review=None):
    """Opening and closing cards. Credits come from the exact case payloads."""
    if review == "start":
        headline = "核对原句，再决定是否修改"
        lead = "两项练习使用虚构门店和模拟回答，只演示操作流程。"
        body = "<div class='index'>01　保留原文　　 /　　 02　审核与撤销　　 /　　 03　事实与引用</div>"
    elif review == "end":
        headline = "引用支持和事实准确要分开看"
        lead = "引文可能忠实复述旧资料，实际情况仍需核实。"
        body = "<div class='index'>虚构界面测试　 /　 无真实平台调用　 /　 未发布网站</div>"
    elif cases:
        headline = "这次复测能说明什么？"
        lead = "改写影响了本地排序。实际推荐率和经营效果仍需独立验证。"
        body = "".join(
            f"<section>{escape(item['source_title'])}　·　{escape(item['source_author'])}"
            f"<small>{escape(item['source_url'])}</small></section>" for item in cases)
        body += f"<p>第三方条目经中文摘要与改编，按 CC BY-SA 4.0 共享　 {escape(cases[0]['license_url'])}</p>"
    else:
        headline = "从证据检索到改写复测"
        lead = "先核实顾客的问题，再判断哪些文字值得改。"
        body = "<div class='index'>01　查营业时间　　 /　　 02　保留原文　　 /　　 03　改写与撤销</div>"
    page.set_content("""
      <style>
        body{margin:0;background:#f8f5ea;color:#203c30;font:18px 'Microsoft YaHei';padding:50px 76px}
        header{display:flex;align-items:center;gap:15px;font-size:20px;font-weight:bold;letter-spacing:2px}
        header span{margin-left:auto;font-size:15px;letter-spacing:3px;color:#597360}
        h1{font:600 54px 'SimSun';margin:58px 0 12px;letter-spacing:3px}
        h2{font-size:23px;font-weight:400;margin:0 0 40px;color:#4c6758}
        section{margin:18px 0;font-size:18px;font-weight:600}
        small{font:16px 'Segoe UI';display:block;margin-top:5px;color:#3c5848}
        p{font-size:16px;margin-top:25px}
        .index{border-top:1px solid #b9c9b7;padding-top:22px;display:inline-block;margin-top:10px;color:#52765e}
        .land{position:absolute;right:0;bottom:0;z-index:-1}
      </style>
      <svg class="land" width="1280" height="620" viewBox="0 0 1280 620">
        <circle cx="1070" cy="243" r="95" fill="#eddfbf"/>
        <path fill="#dfe7d8" d="M420 620 Q830 525 995 312 Q1055 235 1100 265 L1280 373 V620Z"/>
        <path fill="#c4d4c4" d="M90 620 Q600 494 840 528 Q1040 557 1280 338V620Z"/>
        <path fill="#98b49e" d="M720 620 Q950 432 1130 460 L1280 480V620Z"/>
        <path fill="#638574" d="M826 620 Q1070 588 1280 472 V620Z"/>
        <path fill="none" stroke="#d1ba83" stroke-width="2" d="M843 620 Q1000 413 1280 577"/>
      </svg>
      <header><svg width="45" height="45" viewBox="0 0 45 45">
        <circle cx="22" cy="22" r="21" fill="#345444"/><circle cx="22" cy="16" r="3" fill="#ddc481"/>
        <path d="M8 29Q22 6 36 29" fill="none" stroke="#f5f1e5" stroke-width="1.5"/>
      </svg>见引　GEO 智能营销<span>大学生创新训练项目　 /　 阶段演示</span></header>
    """ + f"<h1>{headline}</h1><h2>{lead}</h2>{body}")


def wait_for_site(client):
    import httpx
    for _ in range(60):
        try:
            if client.get("/api/health").json() == {"status": "ok"}:
                return
        except httpx.TransportError:
            pass
        time.sleep(.4)
    raise RuntimeError("isolated service not ready")


def setup(url):
    import httpx
    with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
        wait_for_site(client)
        mid = client.post("/api/merchants", json={
            "name": "青杏茶社（虚构演示）", "site": "https://tea.example/", "city": "大连",
            "industry": "餐饮", "competitors": [],
        }).raise_for_status().json()["id"]
        iid = client.post("/api/knowledge/items", json={
            "merchant_id": mid, "kind": "hours", "content": "周末营业时间为上午 10:00 至晚上 20:30。",
            "evidence": "虚构门店公告（仅供演示）　周六、周日 10:00 至 20:30 营业。",
        }).raise_for_status().json()["id"]
        client.put(f"/api/knowledge/items/{iid}", json={"review_status": "confirmed"}).raise_for_status()
        cases = client.get("/api/research/cases").raise_for_status().json()["cases"]
        return mid, {c["id"]: c for c in cases}


def walkthrough(page, url, film):
    from playwright.sync_api import expect
    mid, cases = setup(url)
    seafood, mouse = cases["seafood-branches"], cases["arc-touch-bt"]
    button = lambda text: page.get_by_role("button", name=text, exact=True)
    rank = lambda text: page.get_by_label(text, exact=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    page.set_default_timeout(8000)
    card(page)
    film.caption("见引   /   演示", "以下操作使用临时测试环境，仅展示当前产品功能。")
    film.still(page, 3.6)

    page.goto(f"{url}/retrieval?merchant_id={mid}")
    button("跳过").click()
    expect(rank("当前商家")).to_have_value(mid)
    expect(rank("检索问题")).to_be_visible()
    page.wait_for_timeout(350)
    film.caption("01   查证据", "以虚构的青杏茶社为例，顾客想知道周末几点打烊。")
    film.still(page, 1.4)
    question = rank("检索问题")
    film.click(question)
    for char in "周末几点打烊？":
        page.keyboard.insert_text(char)
        film.still(page, .20)
    film.hold(.52)
    film.caption("01   查证据", "勾选「只看已确认」，在当前商家的资料里检索。")
    film.click(page.get_by_role("checkbox", name="只看已确认"))
    film.still(page, 1.4)
    film.click(button("检索"))
    expect(rank("检索路径")).to_contain_text("知识图谱")
    hit = page.get_by_role("button").filter(has_text="20:30").first
    expect(hit).to_be_visible()
    page.wait_for_timeout(300)
    film.still(page, 1.0)
    film.caption("01   查证据", "系统识别出营业时间问题，沿知识图谱找到了门店记录。")
    film.scroll(page, 1)
    film.hold(2.8)
    film.click(hit)
    expect(page.get_by_text("虚构门店公告", exact=False)).to_be_visible()
    page.wait_for_timeout(350)
    film.still(page, .48)
    film.scroll(page, 1)
    film.caption("01   查证据", "展开原始摘录，可以核对周六、周日的闭店时间为 20:30。")
    film.hold(4.04)

    film.caption("02   看限制", "进入效果评估，切换到独立的公开资料复测。")
    film.click(page.get_by_role("link", name="效果评估", exact=True))
    expect(button("公开资料复测")).to_be_visible()
    rank("当前商家").select_option("")
    page.wait_for_timeout(450)
    film.still(page, 1.24)
    film.click(button("公开资料复测"))
    picker = rank("选择案例")
    expect(picker).to_have_value("qing-dumplings")
    film.still(page, 1.04)
    film.point(picker)
    picker.select_option(seafood["id"])
    expect(page.get_by_role("heading", name=seafood["question"])).to_be_visible()
    film.caption("02   看限制", "晚上九点还能点餐吗？旅行指南只列了营业时段。")
    film.still(page, 2.2)
    film.scroll(page, 1)
    film.hold(1.72)
    film.caption("02   看限制", "闭店时间无法证明最后接单时间。这条建议保留原文。")
    film.hold(3.04)
    film.click(button("运行前后复测"))
    expect(rank("候选副本排名")).to_contain_text("第 1 名")
    expect(rank("原版排名")).to_contain_text("第 1 名")
    expect(button("撤销副本并复测")).to_have_count(0)
    film.still(page, .68)
    film.scroll(page, 1)
    film.caption("02   看限制", "两次检索都排第一。具体分店能否接单，仍需另行核实。")
    film.hold(4.2)

    film.caption("03   改副本", "换到无线鼠标案例，核对 Arc Touch 蓝牙款的连接方式。")
    film.scroll(page, 0)
    film.hold(.56)
    film.click(button("无线鼠标"))
    expect(picker).to_have_value(mouse["id"])
    expect(page.get_by_role("heading", name=mouse["question"])).to_be_visible()
    film.still(page, 2.08)
    film.scroll(page, 1)
    film.caption("03   改副本", "候选摘要补上品牌和品类，把蓝牙连接写在具体型号之后。")
    film.hold(4.24)
    film.caption("03   改副本", "问题保持不变，只替换本地中文摘要，再用 BM25 排序。")
    film.click(button("运行前后复测"))
    expect(rank("原版排名")).to_contain_text("第 2 名")
    expect(rank("候选副本排名")).to_contain_text("第 1 名")
    film.still(page, .80)
    film.scroll(page, 1)
    film.hold(2.12)
    film.caption("03   改副本", "在这三份摘要中，排名从第 2 变为第 1。原网站没有改动。")
    film.hold(4.52)
    film.caption("04   撤销", "撤销候选副本，再次用原版检索。")
    film.click(button("撤销副本并复测"))
    expect(rank("撤销后排名")).to_contain_text("第 2 名")
    expect(page.get_by_text("已切回原版", exact=False)).to_be_visible()
    film.still(page, 1.12)
    film.scroll(page, 1)
    film.hold(.92)
    film.caption("04   撤销", "排名回到第 2。页面哈希和索引哈希也与首次复测一致。")
    film.hold(4.36)
    assert not errors, errors

    page.goto("about:blank")
    card(page, (seafood, mouse))
    film.caption("来源与范围", "第三方资料未经商家确认。本地排名变化不能代表 AI 推荐率。")
    film.still(page, 6.48)


def review_walkthrough(page, url, film):
    """Exercise the copy and claim editors only on smoke_web's disposable test site."""
    import httpx
    from playwright.sync_api import expect

    button = lambda text: page.get_by_role("button", name=text, exact=True)
    field = lambda text: page.get_by_label(text, exact=True)
    region = lambda text: page.get_by_role("region", name=text, exact=True)
    errors = []
    page.set_default_timeout(8000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
        wait_for_site(client)

    card(page, review="start")
    film.caption("见引   /   演示", "全程使用隔离测试库。门店、监测回答和核查判断均为虚构。")
    film.still(page, 3.84)
    page.goto(f"{url}/evaluation?merchant_id={CHART_FIXTURE_ID}")
    button("跳过").click()
    expect(field("当前商家")).to_have_value(CHART_FIXTURE_ID)
    button("收起导航").click()
    button("副本审核").click()
    fault = button("云芽面屋 · 素食套餐")
    expect(fault).to_be_visible()
    page.wait_for_timeout(300)
    film.caption("01   保留原文", "进入「副本审核」，先看云芽面屋的素食套餐。")
    film.still(page, 1.96)
    film.click(fault)
    expect(page.get_by_text("检索未返回该事实。", exact=False)).to_be_visible()
    expect(button("通过并复测副本")).to_have_count(0)
    film.still(page, .48)
    film.scroll(page, 1)
    film.caption("01   保留原文", "原文已写明周三套餐。模拟检索漏掉了它，先排查检索。")
    film.hold(3.84)

    film.caption("02   审核副本", "换到青铃小馆。原文只说能借高脚椅，数量要查服务须知。")
    film.scroll(page, 0)
    film.click(button("青铃小馆 · 周末儿童餐椅"))
    expect(button("通过并复测副本")).to_be_disabled()
    expect(page.locator("ins")).to_have_text("周末儿童餐椅数量为6把。")
    film.still(page, .8)
    film.scroll(page, 1)
    film.hold(2.52)
    film.caption("02   审核副本", "核实周末有六把，填入练习代号，只在副本上补充原句。")
    film.click(field("复核人代号"))
    for char in "demo-01":
        page.keyboard.insert_text(char)
        film.still(page, .12)
    film.hold(.8)
    film.click(button("通过并复测副本"))
    result = region("审核结果")
    expect(result).to_contain_text("已在副本补充原句")
    expect(result).to_contain_text("命中问题词 4 / 16")
    film.still(page, .48)
    film.scroll(page, 1)
    film.caption("02   审核副本", "证据原句已出现。命中词从一个变为四个，只反映文字变化。")
    film.hold(3.68)
    film.click(button("撤销并核对原文"))
    expect(result).to_contain_text("已撤销，原文校验通过")
    film.caption("02   撤销复测", "撤销后，当前副本和首次核对的原文完全一致。")
    film.still(page, .64)
    film.scroll(page, 1)
    film.hold(2.68)
    with page.expect_download() as download:
        film.click(button("保存含原文的复核记录"))
    first, undo = json.loads(download.value.path().read_text(encoding="utf-8"))["records"]
    assert first["before"] == undo["restored"] and first["review"]["status"] == "synthetic_accept"
    assert undo["review"]["status"] == "synthetic_undone" and not first["published"]
    assert len(first["before"]["matches"]) == 1 and len(first["after"]["matches"]) == 4

    film.caption("03   虚构核查", "进入「事实核查」。六份模拟回答还没有核查记录。")
    film.scroll(page, 0)
    film.click(button("事实核查"))
    stats = region("人工核查统计")
    history = region("核查历史")
    expect(stats).to_contain_text("0 / 6")
    expect(stats).to_contain_text("暂无判断")
    film.still(page, 2.32)

    answer = page.locator("blockquote")
    quote = "虚构门店周六营业至 20:00"
    expect(answer).to_contain_text(quote)
    film.caption("03   虚构核查", "在模拟回答里划选一句话，核对周六的闭店时间。")
    film.align(page, answer, 108)
    film.hold(.92)
    # Use the browser's actual mouse selection, without changing the DOM or the response.
    left, right, y = answer.evaluate("""(el, quote) => {
        const text = el.firstChild, offset = text.textContent.indexOf(quote);
        const range = document.createRange();
        range.setStart(text, offset); range.setEnd(text, offset + quote.length);
        const rect = range.getBoundingClientRect();
        return [rect.left + 1, rect.right - 1, rect.y + rect.height / 2];
    }""", quote)
    page.mouse.move(left, y)
    page.mouse.down()
    for i in range(1, 9):
        page.mouse.move(left + (right - left) * i / 8, y)
        film.still(page, .08)
    page.mouse.up()
    answer_box = page.get_by_role("textbox", name="回答原句", exact=True)
    expect(answer_box).to_have_value(quote)
    film.still(page, .92)
    reference = field("已确认的商家资料")
    film.point(reference)
    reference.select_option(index=1)
    expect(page.get_by_text("虚构门店周六营业至 19:30。", exact=True)).to_be_visible()
    film.caption("03   虚构核查", "回答写着 20:00，当前资料是 19:30。事实判断选「与资料矛盾」。")
    film.still(page, 1.72)
    film.align(page, answer_box, 116)
    applies = page.get_by_role("checkbox", name="已核对资料适用于回答当日")
    if applies.count():
        expect(answer).to_contain_text("[ref_3]")
        expect(page.get_by_text("[ref_3]　https://charts.test/", exact=True)).to_be_visible()
        film.caption("03   虚构核查", "这次练习假设资料适用于回答当日，核对日期后再判断。")
        film.point(applies)
        applies.check()
        film.still(page, 1.4)
        film.align(page, field("事实判断"), 422)
    film.point(field("事实判断"))
    field("事实判断").select_option("incorrect")
    film.still(page, 1.48)
    film.caption("03   虚构核查", "假设所引旧公告确实写着 20:00，就可以单独标记引用支持。")
    film.point(field("引用判断 1"))
    field("引用判断 1").select_option("supported")
    film.still(page, .88)
    film.click(field("引用定位 1"))
    field("引用定位 1").fill("模拟旧公告 · 营业时间栏写明 20:00")
    film.still(page, 2.6)
    film.caption("03   虚构核查", "在临时库保存模拟判断。这里没有访问外部网页。")
    film.scroll(page, 1)
    field("核查人代号").fill("demo-01")
    film.still(page, .56)
    field("判断或撤回理由").fill("虚构测试，模拟旧公告与当前资料不一致")
    film.still(page, 1.44)
    film.click(button("保存核查"))
    for text in ("1 / 6", "0 / 1", "1 / 1"):
        expect(stats).to_contain_text(text)
    expect(history).to_contain_text("与资料矛盾")
    expect(history).to_contain_text("引用支持")
    film.still(page, .32)
    film.scroll(page, 0)
    film.caption("03   虚构核查", "只核查了一句。事实符合零条，引用支持一条，两个指标分开统计。")
    film.hold(4.36)
    film.caption("04   撤回判断", "下方保留判断、资料版本和依据。现在撤回这次练习。")
    film.scroll(page, 1)
    film.hold(1.96)
    film.click(button("复核或撤回"))
    expect(button("撤回这句判断")).to_be_visible()
    film.still(page, .44)
    film.align(page, button("撤回这句判断"), 470)
    field("核查人代号").fill("demo-01")
    field("判断或撤回理由").fill("撤回本次虚构练习")
    film.still(page, 1.08)
    film.click(button("撤回这句判断"))
    expect(stats).to_contain_text("0 / 6")
    expect(stats).to_contain_text("暂无判断")
    expect(history).to_contain_text("已撤回")
    film.caption("04   撤回判断", "历史记录仍可查。撤回后，这条判断退出统计。")
    film.still(page, .44)
    film.scroll(page, 1)
    film.hold(1.84)
    film.scroll(page, 0)
    film.hold(2.08)
    assert not errors, errors
    page.goto("about:blank")
    card(page, review="end")
    film.caption("范围与限制", "以上是虚构界面测试，不能用来评价真实商家或 AI 推荐效果。")
    film.still(page, 4.28)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    parser.add_argument("--review", action="store_true", help="Record the isolated copy and claim review supplement")
    args = parser.parse_args()
    if args.serve:
        return serve(args.serve)
    if not (DIST / "index.html").is_file():
        raise SystemExit("Build the app with npm --prefix apps/web run build first")
    from playwright.sync_api import sync_playwright
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=OUTPUT.parent) as directory:
        film = Timeline(Path(directory))
        with local_site(chart_fixture=args.review) as (url, _), sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True, channel=args.channel,
                                             args=["--disable-background-networking"])
            page = browser.new_page(viewport={"width": 1280, "height": 640},
                                    device_scale_factor=SCALE, reduced_motion="reduce",
                                    locale="zh-CN", service_workers="block")
            try:
                (review_walkthrough if args.review else walkthrough)(page, url, film)
            finally:
                browser.close()
        for start, _, line in film.captions:
            print(f"{start / FPS:.2f}s {line}", flush=True)
        if args.review:
            output = REVIEW_OUTPUT
            if output.exists():
                output = output.with_name(f"geo-review-v2-{time.time_ns()}.mp4")
            film.encode(output, create_only=True)
        else:
            film.encode(OUTPUT)


if __name__ == "__main__":
    main()

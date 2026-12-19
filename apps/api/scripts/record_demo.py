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

from isolated_check import API, ROOT, cluster, free_port
from smoke_web import DIST, serve

OUTPUT = ROOT / ".local/goal/demo/geo-walkthrough.mp4"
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

    def encode(self, output):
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
        (self.path / "render.mp4").replace(output)
        print(output, result, flush=True)


def card(page, cases=None):
    """Opening and closing cards. Credits come from the exact case payloads."""
    if cases:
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


def setup(url):
    import httpx
    with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
        for _ in range(60):
            try:
                if client.get("/api/health").json() == {"status": "ok"}:
                    break
            except httpx.TransportError:
                pass
            time.sleep(.4)
        else:
            raise RuntimeError("isolated service not ready")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    args = parser.parse_args()
    if args.serve:
        return serve(args.serve)
    if not (DIST / "index.html").is_file():
        raise SystemExit("Build the app with npm --prefix apps/web run build first")
    from playwright.sync_api import sync_playwright
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=OUTPUT.parent) as directory:
        film = Timeline(Path(directory))
        with cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
            port = free_port()
            server = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve", str(port)],
                                      cwd=API, env=env)
            try:
                with sync_playwright() as driver:
                    browser = driver.chromium.launch(headless=True, channel=args.channel,
                                                     args=["--disable-background-networking"])
                    page = browser.new_page(viewport={"width": 1280, "height": 640},
                                            device_scale_factor=SCALE, reduced_motion="reduce",
                                            locale="zh-CN", service_workers="block")
                    walkthrough(page, f"http://127.0.0.1:{port}", film)
                    browser.close()
            finally:
                server.terminate()
                server.wait(timeout=10)
        for start, _, line in film.captions:
            print(f"{start / FPS:.2f}s {line}", flush=True)
        film.encode(OUTPUT)


if __name__ == "__main__":
    main()

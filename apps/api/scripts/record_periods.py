"""Record a captioned, synthetic two-period comparison and replay the browser export."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import httpx
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated_check import API, ROOT
from paired_practice import MODELS, PRACTICE_ID, PROMPTS
from record_demo import FPS, SCALE, Timeline, wait_for_site
from smoke_web import local_site

OUTPUT = ROOT / ".local/goal/demo/geo-periods.mp4"


def replay(page, film, download):
    """Display a clearly labelled extract from the actual offline verifier output."""
    dest = film.path / "periods.json"
    download.save_as(dest)
    raw = dest.read_text(encoding="utf-8")
    if any(word in raw for word in ("松涧", PRACTICE_ID, *PROMPTS)):
        raise ValueError("Unexpected merchant or prompt in practice export")
    run = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-X", "utf8", API / "app/monitor/paired_stats.py", dest],
        check=True, stdout=subprocess.PIPE, encoding="utf-8",
    )
    data = json.loads(run.stdout)
    gaps = sorted(round(p["recommendation_gap"] * 100, 1) for p in data["platforms"].values())
    if (data["verified"], data["origin"], data["units"], gaps) != (True, "practice", 64, [-58.3, 58.3]):
        raise ValueError("Unexpected replay statistics")
    if data["sha256"] != json.loads(raw)["sha256"]:
        raise ValueError("Replay digest mismatch")
    print("Verified practice export", data["sha256"], flush=True)
    page.goto("about:blank")
    page.set_content("""
        <style>
          body{margin:0;padding:62px 78px;background:#faf9f3;color:#213f33;font:23px 'Microsoft YaHei'}
          header{font-weight:bold;letter-spacing:2px}
          h1{font:600 46px 'SimSun';margin:58px 0 24px}
          code,pre{font:26px/1.6 Consolas,monospace}
          pre{font-size:23px;background:#204335;color:#faf9f3;padding:24px;margin:25px 0 34px}
          footer{font-size:21px;color:#486052}
        </style>
        <header>见引　 /　 两期对照　 /　 虚构练习</header>
        <h1>离线复算结果摘录</h1>
        <code>python -I -B -S -X utf8 apps/api/app/monitor/paired_stats.py periods.json</code>
        <pre></pre>
        <footer>复算只核对导出记录和统计是否一致。练习数据无法证明真实平台表现或改站效果。</footer>
    """)
    page.locator("pre").evaluate("(el, text) => el.textContent = text", "\n".join(run.stdout.splitlines()[1:5]))
    if not page.locator("pre").evaluate("el => el.scrollWidth <= el.clientWidth"):
        raise ValueError("Clipped replay summary")
    film.caption("05   离线复算", "64 条计划记录复算通过。统计一致，仍不能证明改站有效。")
    film.still(page, 6.4)


def record(page, url, film):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
    page.set_default_timeout(8000)
    with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
        wait_for_site(client)
    page.goto(f"{url}/evaluation?merchant_id={PRACTICE_ID}")
    button("跳过").click()
    button("收起导航").click()
    choose = button("两期对照")
    expect(choose).to_be_visible()
    page.wait_for_timeout(400)
    film.caption("01   两期对照", "松涧小厨和两个平台都是虚构样例。打开「两期对照」。")
    film.still(page, 2.6)
    film.click(choose)
    preset = button("练习 · 前两批与后两批")
    expect(preset).to_be_visible()
    film.still(page, .84)
    film.caption("01   选择批次", "按时间分成前后两期，各选两批，再核对题目和平台设置。")
    film.align(page, preset, 130)
    film.click(preset)
    film.still(page, 2)
    calculate = button("核对并计算")
    film.align(page, calculate, 536)
    film.click(calculate)
    results = page.get_by_role("region", name="两期结果")
    expect(results).to_contain_text("虚构对照练习")
    film.still(page, .44)
    film.align(page, results, 68)
    a, b = map(button, MODELS)
    film.caption("02   分平台看", "乙平台后期有一条超时，十二条自然提问记录里只有十一条有效。")
    film.click(b)
    expect(results).to_contain_text("超时 1")
    expect(results).to_contain_text("后期有效 11 / 12 条")
    film.still(page, 4.4)
    film.caption("02   分平台看", "甲平台后期也只有十一条有效，缺的一条无法确认执行过搜索。")
    film.click(a)
    for part in ("前期有效 12 / 12 条", "后期有效 11 / 12 条", "未确认执行搜索 1", "6/12", "7/11", "+13.9 个百分点"):
        expect(results).to_contain_text(part)
    film.still(page, 4.4)
    film.caption("02   看分母", "甲平台的正向推荐从 6/12 变为 7/11。各题的有效条数不同。")
    film.hold(4.6)
    change = page.get_by_role("region", name="变化范围")
    expect(change).to_contain_text("能配对 3 / 3 题")
    expect(change).to_contain_text("+8.3 至 +16.7")
    film.caption("03   同题变化", "先算每道题的前后差，再把三道题平均，增加了 13.9 个百分点。")
    film.align(page, change, 391)
    film.hold(4.48)
    film.caption("03   漏采界限", "漏采那条若没推荐，增幅为 8.3 个百分点。若有推荐，则为 16.7。")
    film.hold(5.6)
    ref = page.get_by_text("设置参照题 · 仅作探索", exact=True)
    film.caption("04   设置参照", "把早餐自取题移出观察组，单独用它作参照。")
    film.align(page, ref, 156)
    film.click(ref)
    check = page.get_by_role("checkbox", name=PROMPTS[2])
    film.still(page, 1)
    film.click(check)
    film.still(page, 1.8)
    film.click(button("重新分组计算"))
    expect(button("自然参照题")).to_be_visible()
    film.still(page, .36)
    film.align(page, results, 68)
    film.caption("04   观察题", "回到甲平台。剩下两道观察题，正向推荐率平均增加 33.3 个百分点。")
    film.click(a)
    expect(results).to_contain_text("+33.3 个百分点")
    expect(results).to_contain_text("+58.3 个百分点")
    film.still(page, 4.48)
    film.caption("04   参照题", "早餐自取题每期都问四次，推荐从三次减到两次，下降 25 个百分点。")
    film.click(button("自然参照题"))
    expect(results).to_contain_text("-25.0 个百分点")
    film.still(page, 4.8)
    gap = page.get_by_text("+58.3 个百分点", exact=True)
    film.caption("04   参照差", "两组变化相减，差 58.3 个百分点。事后选题只能用于探索。")
    film.align(page, gap, 444)
    film.hold(4.88)
    film.caption("05   导出记录", "导出两平台的复算文件，保存为 periods.json，再运行本地脚本。")
    film.align(page, results, 68)
    film.hold(1.4)
    with page.expect_download() as saved:
        film.click(button("导出复算记录"))
    film.hold(2)
    replay(page, film, saved.value)
    if errors:
        raise RuntimeError(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    args = parser.parse_args()
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    if OUTPUT.exists():
        raise SystemExit(f"Preserve the existing video before recording again: {OUTPUT}")
    with tempfile.TemporaryDirectory(prefix="periods-", dir=OUTPUT.parent) as directory:
        film = Timeline(Path(directory))
        with local_site(chart_fixture=True) as (url, _), sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True, channel=args.channel,
                                             args=["--disable-background-networking"])
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=SCALE,
                                        reduced_motion="reduce", locale="zh-CN", service_workers="block")
                record(page, url, film)
            finally:
                browser.close()
        for start, _, line in film.captions:
            print(f"{start / FPS:.2f}s {line}", flush=True)
        film.encode(OUTPUT, create_only=True)


if __name__ == "__main__":
    main()

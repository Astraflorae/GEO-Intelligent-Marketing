"""Exercise the extracted team package in an offline local browser."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def check(browser, root, width, screenshots):
    context = browser.new_context(
        viewport={"width": width, "height": 844 if width == 390 else 960},
        offline=True, locale="zh-CN", service_workers="block",
    )
    page = context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    context.on("request", lambda r: None if r.url.startswith("file:") else errors.append(r.url))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    start = root / "00-从这里开始.html"
    page.goto(start.as_uri())
    expect(page.get_by_role("heading", level=1)).to_contain_text("这家店还接单吗")
    links = set(page.locator("a").evaluate_all("a => a.map(x => x.getAttribute('href'))"))
    files = {p.name for p in root.iterdir() if p.is_file() and p != start}
    assert links == files, sorted(links ^ files)
    has_links = "24-逐句查引用.html" in links
    has_twins = "25-同题故障对照.html" in links
    has_transfer = "26-新题诊断对照.html" in links
    assert len(links) == 25 + int(has_links) + int(has_twins) + int(has_transfer)
    assert page.locator("video").get_attribute("src") == "23-同题对照.mp4"
    video = page.locator("video")
    expect(video).to_have_js_property("videoWidth", 1920)
    assert abs(video.evaluate("v => v.duration") - 68.88) < .05
    video.evaluate("v => v.play()")
    for _ in range(60):
        if video.evaluate("v => v.currentTime") > 1.8:
            break
        page.wait_for_timeout(100)
    else:
        raise AssertionError("video playback stalled")
    video.evaluate("v => v.pause()")
    if screenshots:
        page.screenshot(path=screenshots / f"start-{width}.png", full_page=True)
    has_retry = bool(page.locator("#retry").count())
    if has_retry:
        page.locator("#retry summary").click()
        expect(page.locator("#retry p")).to_be_visible()
        expect(page.locator("#retry p")).to_contain_text("系统只采信 F12")
    page.locator("summary").filter(has_text="更多材料").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.get_by_text("安装步骤与复算命令")).to_be_visible()

    page.locator("a.cta").click()
    page.get_by_role("button", name="餐饮", exact=True).click()
    page.get_by_label("选择案例").select_option("seafood-branches")
    page.get_by_role("button", name="查看排名与回答").click()
    page.get_by_role("button", name="只改一项").click()
    for ordinal, title in [(98, "天天渔港"), (114, "大清花饺子")]:
        card = page.get_by_role("region", name=f"第 {ordinal} 次回答")
        card.get_by_role("button", name="查看来源 S1").first.click()
        expect(card.get_by_role("region", name="引用来源").locator("blockquote")).to_contain_text(title)
    page.go_back()
    page.locator('a[href^="21-"]').click()
    page.locator("#case").select_option("magic-mouse-gen1")
    page.locator("#version").select_option("candidate")
    page.get_by_role("button", name="第 3 位，编号 S2").click()
    expect(page.locator("#ordinal")).to_contain_text("第 66 次")
    page.go_back()
    page.locator('a[href^="22-"]').click()
    expect(page.locator("#brand option")).to_have_count(3)
    page.go_back()
    if has_links:
        page.locator('a[href^="24-"]').click()
        expect(page.locator("#record")).to_have_value("66")
        expect(page.locator("#badge")).to_have_text("与来源矛盾")
        evidence = page.locator("#evidence").text_content()
        expect(page.locator("#sentence")).to_contain_text("一节 AA")
        page.get_by_role("button", name="第 2 处引用 S2").click()
        expect(page.locator("#badge")).to_have_text("充分支持")
        expect(page.locator("#evidence")).to_have_text(evidence)
        expect(page.locator("#sentence")).to_contain_text("蓝牙")
        page.go_back()
    if has_twins:
        page.locator('a[href^="25-"]').click()
        page.locator("#merchant").select_option("d2")
        page.locator("#method").select_option("full")
        page.locator('button[data-scene="retrieve_gap"]').click()
        expect(page.locator("#question")).to_contain_text("栖帆")
        expect(page.locator("#index")).to_have_text("未入索引")
        expect(page.locator("#prediction")).to_contain_text("诊断未命中")
        expect(page.locator("#documents [data-retrieved=true]")).to_contain_text("杏池")
        page.go_back()
    if has_transfer:
        page.locator('a[href^="26-"]').click()
        expect(page.locator("#after")).to_have_text("57 / 96")
        expect(page.locator("#question")).to_contain_text("栗舟")
        expect(page.locator("#comparison .card").nth(1)).to_contain_text("诊断未命中")
        expect(page.locator("#comparison .card").last).to_contain_text("严格命中")
        if screenshots:
            page.screenshot(path=screenshots / f"transfer-{width}.png", full_page=True)
        page.locator("#group").select_option("seen")
        page.locator("#case").select_option("d3")
        expect(page.locator("#comparison .card").last).to_contain_text("漏检索")
        page.go_back()
    expect(page.locator("a.cta")).to_be_visible()
    assert not errors, errors
    context.close()
    return dict(files=len(links), video_played=True, ordinals=[98, 114, 66], worksheet=True,
                two_occurrences_checked=has_links, branch_mismatch_checked=has_twins,
                held_case_checked=has_transfer, contact_retry_checked=has_retry, external_requests=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="trusted, freshly extracted team package")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel=args.channel, headless=True)
        try:
            results = {w: check(browser, args.folder.resolve(), w, args.screenshots) for w in (390, 1440)}
            print(json.dumps({"browser": browser.version, "checked": results}))
        finally:
            browser.close()


if __name__ == "__main__":
    main()

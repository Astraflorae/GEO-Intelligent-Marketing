"""Browser-only onboarding in smoke_web.local_site's disposable test database."""

from urllib.parse import urlsplit
from uuid import uuid4


def check_onboarding(page, url, width):
    """Start on an open SPA screen. All writes go through visible controls."""
    from playwright.sync_api import expect

    if urlsplit(url).hostname != "127.0.0.1" or not page.url.startswith(url + "/"):
        raise ValueError("onboarding smoke requires the isolated local SPA")

    def visit(label):
        menu = page.get_by_role("button", name="打开主菜单")
        if menu.is_visible():
            menu.click()
            links = page.get_by_role("dialog", name="主菜单")
        else:
            links = page
        links.get_by_role("link", name=label, exact=True).click()

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    tag = uuid4().hex[:8]
    name = f"松禾茶馆（虚构{width}·{tag}）"
    fact = "周末营业时间为上午 09:00 至晚上 19:45。"
    source = f"虚构营业时间表，隔离测试 {tag}。"
    visit("商家")
    button("新增商家").click()
    page.get_by_label("名称", exact=True).fill(name)
    page.get_by_label("官网", exact=True).fill(f"https://tea-{tag}.test/")
    page.get_by_label("城市", exact=True).fill("大连")
    page.get_by_role("combobox", name="行业").select_option(label="餐饮")
    button("保存").click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    page.get_by_role("link", name="打开知识库", exact=True).click()
    expect(page.get_by_role("heading", name="商家知识库", exact=True)).to_be_visible()
    merchant = page.get_by_label("当前商家", exact=True)
    expect(merchant.locator("option:checked")).to_have_text(name)

    manual = page.locator("section").filter(has=page.get_by_role("heading", name="手工录入", exact=True))
    manual.get_by_role("combobox").select_option("hours")
    content = manual.get_by_placeholder("知识内容", exact=True)
    evidence = manual.get_by_placeholder("备注，可选", exact=True)
    content.fill(fact)
    evidence.fill(source)
    button("保存条目").click()
    expect(page.get_by_text("手工条目已保存")).to_be_visible()
    # Newly added facts should stay visible and open without resetting the filters.
    entry = page.get_by_role("button").filter(has_text=fact)
    expect(entry).to_have_count(1)
    expect(entry).to_contain_text("收起")
    expect(page.get_by_text(source, exact=True)).to_be_visible()
    if not button("确认").is_visible():
        button("人工标记").click()
    button("确认").click()
    expect(page.get_by_text("已保存为已确认。", exact=True)).to_be_visible()
    expect(entry).to_contain_text("已确认")

    visit("检索")
    expect(page.get_by_role("heading", name="知识检索", exact=True)).to_be_visible()
    expect(merchant.locator("option:checked")).to_have_text(name)
    page.get_by_label("检索问题", exact=True).fill("周末几点打烊？")
    page.get_by_role("checkbox", name="只看已确认").check()
    button("检索").click()
    route = page.get_by_label("检索路径")
    expect(route).to_contain_text("知识图谱")
    expect(route).to_contain_text("1 条证据")
    result = page.get_by_role("button").filter(has_text="19:45")
    expect(result).to_have_count(1)
    expect(result).to_contain_text(name)
    expect(result).to_contain_text("已确认")
    result.click()
    expect(page.get_by_text(source, exact=True)).to_be_visible()
    assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth + 1")

    visit("知识库")
    expect(merchant.locator("option:checked")).to_have_text(name)
    content.fill(f"未保存的营业时间草稿 {tag}")
    evidence.fill(f"未保存的备注 {tag}")
    merchant.select_option(label="指标合成测试")
    expect(merchant.locator("option:checked")).to_have_text("指标合成测试")
    expect(content).to_have_value("")
    expect(evidence).to_have_value("")

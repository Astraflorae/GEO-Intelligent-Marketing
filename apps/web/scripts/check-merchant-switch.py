"""Run the built UI offline, injecting late and out-of-scope responses. No backend."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"
ORIGIN = "https://example.invalid"

STUB = """
localStorage.setItem("jianyin-onboarding-dismissed","1");
localStorage.setItem("jianyin-merchant-id","other");
window.pending={};
window.violations=[];
const merchants=['a','b'].map(id=>({id, name:'商家'+id, site:'https://'+id+'.example',
    city:'大连', industry:'餐饮', competitors:['其他店']}));
function report(id){
    return {id,merchant_id:id[0],checks:[],status:'completed',score:50,
        requested_url:'https://'+id+'.example',summary:'报告摘要'+id,created_at:'2026-12-21'};
}
function task(id){
    return {id,merchant_id:id[0],task_name:'任务'+id,platforms:[],prompts:[],status:'configured'};
}
const hold=key=>new Promise(resolve=>{pending[key]=resolve});
window.release=async key=>{
    pending[key]();
    delete pending[key];
    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
};
window.fetch=async (path,opts={})=>{
    const u=new URL(path,location.href), p=u.pathname, m=u.searchParams.get('merchant_id');
    const ok=data=>new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
    if(p==='/api/merchants/impact' && opts.method==='POST'){
        const ids=JSON.parse(opts.body).merchant_ids;
        if(ids[0]==='a') await hold('impact');
        return ok({names:['商家'+ids[0]],merchant_count:1,deleted:[],kept:[]});
    }
    if(!opts.method || opts.method==='GET'){
        if(p==='/api/merchants') return ok(merchants);
        if(p.endsWith('/relations')) return ok({merchant_id:p.split('/')[3],detail:'关联'+p.split('/')[3]});
        if(p==='/api/monitoring/platforms') return ok([]);
        if(p==='/api/monitoring/tasks'){
            if(m==='a') await hold('task');
            return ok(m==='a' ? [task('a1')] : [task('a1'),task(m+(u.searchParams.has('q')?'2':'1'))]);
        }
        if(p==='/api/diagnosis/rules') return ok({checks:[]});
        if(p==='/api/diagnosis/reports') return ok([report(m+'1'),report(m+'2'),report(m+'3')]);
        if(p.endsWith('/reports/compare')){
            await hold('compare');
            return ok({left:report('b1'),right:report('b2'),deltas:[]});
        }
        if(p.startsWith('/api/diagnosis/reports/')){
            const id=p.split('/').pop();
            if(id==='a1') await hold('old');
            return ok(report(id));
        }
    }
    violations.push(path);
    throw Error('Unexpected request');
};
"""


def check(browser, path):
    errors = []
    page = browser.new_page(reduced_motion="reduce", service_workers="block")
    page.context.set_offline(True)
    page.set_default_timeout(4000)
    page.on("pageerror", lambda e: errors.append(str(e)))

    def asset(route):
        url = urlsplit(route.request.url)
        file = (DIST / ("index.html" if url.path == path else url.path.lstrip("/"))).resolve()
        if (url.netloc != "example.invalid" or route.request.method != "GET"
                or not file.is_relative_to(DIST) or not file.is_file()):
            errors.append(route.request.url)
            return route.abort()
        route.fulfill(path=file)

    page.route("**/*", asset)
    page.add_init_script(STUB)
    page.goto(ORIGIN + path + "?merchant_id=a")
    merchant = page.get_by_label("当前商家", exact=True).first
    button = lambda title: page.get_by_role("button", name=title, exact=True)
    waiting = lambda key: page.wait_for_function("k=>Boolean(pending[k])", arg=key)
    release = lambda key: page.evaluate("k=>release(k)", key)
    try:
        expect(merchant).to_have_value("a")
        if path == "/monitors/tasks":
            waiting("task")
            merchant.select_option("b")
            expect(page.get_by_role("heading", name="任务b1")).to_be_visible()
            release("task")
            expect(page.get_by_text("任务a1")).to_have_count(0)
            button("删除").click()
            expect(button("确认删除")).to_be_visible()
            page.get_by_placeholder("搜索任务、商家或问题").fill("2")
            expect(page.get_by_role("heading", name="任务b2")).to_be_visible()
            expect(button("确认删除")).to_have_count(0)
        elif path == "/diagnosis":
            waiting("old")
            url = page.get_by_placeholder("https://")
            url.fill("https://private.example")
            merchant.select_option("b")
            expect(url).to_have_value("https://b.example")
            expect(page.get_by_text("报告摘要b1")).to_be_visible()
            release("old")
            expect(page.get_by_text("报告摘要a1")).to_have_count(0)
            select = page.locator("select").filter(has_text="选择另一份报告")
            select.select_option("b2")
            button("查看分数变化").click()
            waiting("compare")
            select.select_option("b3")
            release("compare")
            expect(page.get_by_text("综合分 50")).to_have_count(0)
            expect(select).to_have_value("b3")
        else:
            button("删除商家").click()
            waiting("impact")
            merchant.select_option("b")
            expect(page.get_by_text("关联b", exact=True)).to_be_visible()
            release("impact")
            expect(page.get_by_role("dialog")).to_have_count(0)
            button("删除商家").click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_contain_text("商家b")
            button("我了解风险，继续").click()
            dialog.get_by_role("textbox").fill("确认删除")
            expect(dialog.get_by_role("button", name="删除商家")).to_be_enabled()
            button("取消").click()
            expect(dialog).to_have_count(0)
            button("删除商家").click()
            button("我了解风险，继续").click()
            expect(dialog.get_by_role("textbox")).to_have_value("")
            expect(dialog.get_by_role("button", name="删除商家")).to_be_disabled()
            button("取消").click()
            expect(dialog).to_have_count(0)
            button("修改商家").click()
            field = page.locator('form input[name="name"]')
            expect(field).to_have_value("商家b")
            expect(page.locator('form input[name="site"]')).to_have_value("https://b.example")
            expect(page.locator('form input[name="competitors"]')).to_have_value("其他店")
            field.fill("勿保存")
            page.keyboard.press("Escape")
            expect(field).to_have_count(0)
            button("新增商家").click()
            expect(field).to_have_value("")
            page.keyboard.press("Escape")
        expect(merchant).to_have_value("b")
        assert not errors and not page.evaluate("violations"), (errors, page.evaluate("violations"))
        print(path, "passed", flush=True)
    except Exception:
        print(errors, page.evaluate("violations"), page.locator("body").inner_text()[-430:])
        raise
    finally:
        page.context.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        for path in ("/monitors/tasks", "/diagnosis", "/merchants"):
            check(browser, path)
        browser.close()

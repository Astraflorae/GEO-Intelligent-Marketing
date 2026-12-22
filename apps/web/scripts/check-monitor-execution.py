"""Render only the execution controls with deferred API doubles. No network or credentials."""
from pathlib import Path
import os
import subprocess

from playwright.sync_api import sync_playwright, expect

WEB = Path(__file__).resolve().parents[1]


def components(setup):
    result = subprocess.check_output(["node", "-e", r"""
const {rolldown}=require("rolldown");
(async()=>{
 const build=await rolldown({
   input:"entry.js",
   plugins:[{name:"test",resolveId(id){if(id==="entry.js") return process.cwd()+"/entry.js"},
   load(id){if(id.endsWith("/entry.js")) return 'import React from "react";import {createRoot} from "react-dom/client";import {MonitorExecution} from "./src/components/MonitorExecution";'+process.argv[1]}}],
   external:["../api/monitoring","../api/monitorConfirm","./MonitorRunPanel"],
   transform:{jsx:{runtime:"automatic"},define:{"process.env.NODE_ENV":JSON.stringify("production")}}
 });
 const bundle=await build.generate({format:"cjs"});
 process.stdout.write(bundle.output[0].code);
 await build.close();
})();
""",setup], cwd=WEB)
    return result.decode()


SETUP = """
const root = createRoot(document.querySelector("main"));
const props={merchantId:'a',versionId:'v',questionIds:['2','1'],platforms:['p']};
window.show = patch => root.render(React.createElement(MonitorExecution,{...props,...patch}));
show({});
"""


def test_execution():
    # Inject a small virtual entry so hooks and renderer use the same React instance.
    code = components(SETUP)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge" if os.name == "nt" else None, headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.context.set_offline(True)
        page.set_default_timeout(3000)
        page.set_content("<main></main>")
        page.evaluate("""code=>{
          window.calls=[];
          const mock = {
            listPlatforms: async()=>[{id:'p',name:'平台一',queue_role:'live'},
              {id:'q',name:'平台二',queue_role:'live'},{id:'off',name:'离线',queue_role:'offline_control'}],
            previewBatchEstimate: body=>new Promise(resolve=>calls.push({body,resolve})),
            confirmBatchStart: async body=>{
              window.submitted=body;
              return {id:'r',merchant_id:body.merchant_id,status:'queued'};
            },
            getBatch: async id=>({id,merchant_id:'a',runs:[],status:'failed',progress:85,fail:1}),
            previewBatchRetry:async id=>({action:'batch_retry',batch_id:id,merchant_id:'a',confirmation_token:'retry'}),
            confirmBatchRetry:async id=>({id,merchant_id:'a',runs:[],status:'completed',progress:100})
          };
          const req=name=> name.endsWith('MonitorRunPanel')?{BatchLiveBar:()=>null,BatchMetrics:()=>null,MonitorRunPanel:()=>null}:mock;
          window.finish=(index,patch={})=>{
            const {resolve,body}=calls[index];
            resolve({...body,confirmation_token:'test',merchant_name:'商家'+index,...patch});
          };
          new Function('require','exports','module',code)(req,{},{exports:{}});
        }""", code)
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        estimate = button("预览费用与范围")
        start = button("确认并开始监测")
        consent = page.get_by_label("我已阅读")
        estimate.click()
        page.evaluate("show({merchantId:'b'})")
        estimate.click()
        page.evaluate("finish(1)")
        consent.check()
        page.evaluate("finish(0)")
        expect(page.get_by_text("商家1", exact=False)).to_be_visible()
        expect(start).to_be_enabled()
        page.evaluate("show({})")
        expect(start).to_be_disabled()
        estimate.click()
        page.get_by_role("combobox").select_option("2")
        page.evaluate("finish(2)")
        expect(consent).to_have_count(0)
        estimate.click()
        page.evaluate("finish(3,{merchant_id:'other'})")
        expect(page.get_by_text("预览范围与当前选择不一致",exact=False)).to_be_visible()
        estimate.click()
        page.evaluate("finish(4)")
        consent.check()
        page.evaluate("show({concurrency:'4'})")
        expect(start).to_be_disabled()
        estimate.click()
        page.evaluate("finish(5)")
        consent.check()
        start.click()
        button("确认后只重试失败项").click()
        assert page.evaluate("submitted.concurrency_mode==='fixed' && submitted.concurrency_target===4")
        consent.check()
        button("已确认并重试失败项").click()
        expect(page.get_by_text("100%", exact=True)).to_be_visible()
        page.evaluate("show({versionId:'next'})")
        expect(start).to_be_disabled()
        page.evaluate("show({questionIds:['1','2','3'],platforms:['p','q','off'],includeOffline:true,trialDefault:true})")
        expect(page.get_by_label("小规模试运行")).to_be_checked()
        estimate.click()
        page.evaluate("finish(6,{question_ids:['1','3'],platforms:['off','p']})")
        consent.check()
        expect(start).to_be_enabled()
        button("平台二").click()
        expect(start).to_be_disabled()
        estimate.click()
        page.evaluate("finish(7,{question_ids:['1','3'],platforms:['off','p'],include_offline_control:false})")
        expect(page.get_by_text("预览范围与当前选择不一致", exact=False)).to_be_visible()
        expect(consent).to_have_count(0)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    test_execution()
    print("Mock monitoring execution passed.")

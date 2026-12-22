"""Standalone inspection of the synthetic six-state diagnosis report."""

from base64 import b64encode
from hashlib import sha256
import json


def _hash(source: str) -> str:
    return b64encode(sha256(source.encode("utf-8")).digest()).decode("ascii")


STYLE = """
:root{font:16px/1.65 "PingFang SC","Microsoft YaHei",sans-serif;color:#182f2b;
background:#f5f5ef;--pine:#174d41;--jade:#e5f2e9;--gold:#85521b;--muted:#526961;
--line:#d6ded7;--paper:#fffefa;--error:#983e24}
*{box-sizing:border-box;min-width:0}
body,h1,h2,h3,p,ol,dl,dd,blockquote{margin:0}
main{width:min(1160px,94%);margin:auto;padding:18px 0 42px;overflow-wrap:anywhere}
h1,h2,#question{font-family:"Songti SC",SimSun,serif;line-height:1.35}
h1{font-size:clamp(25px,3vw,36px);margin:15px 0 6px}
h2{font-size:22px}h3{font-size:16px}strong,b{font-weight:650}
header,.row,.badges,summary{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header,.row{justify-content:space-between}
header{padding-bottom:11px;border-bottom:1px solid #c5d2c9}
header b{letter-spacing:2px}
.seal{display:inline-block;vertical-align:middle;width:20px;height:20px;background:var(--pine);
border-radius:6px 6px 6px 1px;margin-right:9px;box-shadow:inset 0 0 0 5px var(--pine),inset 0 0 0 7px #def4cb}
small,.muted,dt,footer,.note{font-size:14px;color:var(--muted)}
button,select,summary{font:inherit;cursor:pointer;color:inherit}
button,select{background:var(--paper);border-radius:11px;border:1px solid #c2d2c8}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #c88343;outline-offset:3px}
button:hover:not([aria-pressed=true]),select:hover{border-color:var(--pine);background:#edf5ef}
section,details{border:1px solid var(--line);background:var(--paper);border-radius:17px;
margin-top:14px;padding:17px 20px}
.phase{display:flex;align-items:center;gap:12px;margin-top:13px}
.switch{display:flex;flex:none;gap:4px;border-radius:12px;background:#e1e8df;padding:4px}
.switch button{font-size:14px;font-weight:600;padding:6px 17px;border:0;background:transparent;border-radius:9px}
.switch button[aria-pressed=true]{background:var(--pine);color:white}
#phaseNote{font-size:14px}
.controls{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:15px}
label{display:flex;gap:10px;align-items:center;white-space:nowrap;font-weight:600;font-size:14px}
select{padding:9px 12px;width:100%;text-overflow:ellipsis;font-weight:500;font-size:16px;min-height:44px}
.question{background:var(--pine);color:#fffdf6;border:0;display:grid;grid-template-columns:1.05fr 1fr;gap:18px}
.question div+div{padding-left:18px;border-left:1px solid #6a9186}
.question small{display:block;color:#c5e7d0;font-size:13px;letter-spacing:1px;margin-bottom:5px}
#question{font-size:21px;font-weight:600;white-space:pre-wrap}
#check{white-space:pre-wrap}
nav{display:grid;gap:8px;grid-template-columns:repeat(6,1fr);margin-top:11px}
nav button{display:grid;gap:3px;text-align:left;padding:10px 14px;line-height:1.5}
nav button b{font-size:16px}
nav button small{font-size:13px}
nav button[aria-pressed=true]{border:2px solid var(--pine);background:#e3f0e7;padding:9px 13px}
nav button[aria-pressed=true] b:after{content:"";display:inline-block;border-radius:50%;
height:7px;width:7px;background:var(--pine);margin:0 0 2px 8px}
button:disabled{opacity:.6;cursor:default}
.tag{display:inline-block;border-radius:6px;background:#eff0eb;padding:3px 8px;color:#4d6058;font-size:13px}
.ok{color:#166044}.tag.ok{background:var(--jade)}
.amber{color:var(--gold)}.tag.amber{background:#faf0d9}
.warn{color:var(--error)}.tag.warn{background:#fae9de}
.facts,.decisions,#score{display:grid;grid-template-columns:repeat(4,1fr)}
.facts{padding:0 0 14px;border-bottom:1px solid var(--line);gap:11px}
.facts>div{display:flex;gap:8px;align-items:baseline}
.facts dd{font-weight:600}
.decisions{grid-template-columns:1fr 1fr 1.25fr;margin:16px 0 12px;gap:15px}
.decisions>div+div{padding-left:18px;border-left:1px solid var(--line)}
.decisions strong{display:block;font-size:clamp(18px,1.8vw,23px);margin-bottom:2px;line-height:1.4}
.decisions dt{margin-bottom:4px}
#reason{background:#f3f5f0;padding:9px 12px;border-radius:9px;font-size:14px}
#error{margin:10px 0;color:var(--error);white-space:pre-wrap}
#methodNote{margin-top:9px}
.line{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin-top:12px}
.line p{flex:1 1 75%;white-space:pre-wrap}
.line b{font-size:14px;color:var(--muted)}
#factReview{margin-top:10px;background:#f3f5f0;color:var(--muted);padding:9px 12px;font-size:14px;border-radius:9px}
#factReview strong{color:var(--pine)}
#documents{padding:0;list-style:none;counter-reset:item}
#documents li{border-top:1px solid var(--line);padding:13px 0;display:grid;
grid-template-columns:1.7fr 1fr;gap:12px;align-items:center}
#documents li:first-child{margin-top:13px}
#documents li:last-child{padding-bottom:2px}
#documents .badges{justify-content:flex-end;gap:6px}
#documents .document{white-space:pre-wrap;line-height:1.8}
#documents .document b{display:inline-block;color:var(--pine);margin-right:10px;font-size:14px}
#documents [data-required=false] .document b{color:var(--muted);font-weight:400}
#documents code{font:13px/1.5 Consolas,monospace;color:var(--muted)}
#documents .selected{background:var(--pine);color:white}
#documents .extra{background:#f9ead7;color:var(--gold)}
#legend{border-top:1px solid var(--line);margin-top:12px;padding-top:11px;font-size:13px}
summary{font-weight:600;justify-content:space-between;color:var(--pine)}
summary::after{content:"展开 ＋";font-weight:400;font-size:14px}
details[open] summary::after{content:"收起 −"}
.comparison{display:grid;grid-template-columns:1.3fr 1fr 1fr .65fr;align-items:center;
gap:8px;padding-top:10px;margin-top:10px;border-top:1px solid var(--line);font-size:14px}
.comparison button{text-align:left;font-size:14px;padding:7px 10px;min-height:39px}
.comparison button[aria-pressed=true]{color:white;background:var(--pine);border-color:var(--pine)}
#score{grid-template-columns:repeat(5,1fr);gap:8px;margin-top:13px}
#score div{background:#edf2ec;border-radius:10px;padding:11px 14px}
#score dd{font:600 24px/1.35 Georgia,serif;margin-top:3px}
.note{margin-top:10px}
footer{margin:17px 3px;line-height:1.85}
[hidden]{display:none!important}
@media(max-width:970px){
 nav button,nav button[aria-pressed=true]{text-align:center;padding:9px 5px}
 nav button[aria-pressed=true]{padding:8px 4px}
 .facts>div{display:block}.facts dt{font-size:13px}
 #documents li{grid-template-columns:1fr;gap:7px}
 #documents .badges{justify-content:flex-start}
 #score div{padding:9px}
}
@media(max-width:720px){
 main{padding-top:12px}header{gap:4px;padding-bottom:8px}
 header small{font-size:12px}header b{font-size:14px}
 h1{margin-top:12px}h2{font-size:19px}
 .phase{display:block;margin-top:10px}.switch button{flex:1;padding:8px 4px}
 #phaseNote{font-size:13px;margin-top:6px}
 .controls,.question{grid-template-columns:1fr;gap:9px}
 .question div+div{border:0;border-top:1px solid #638f82;padding:8px 0 0}
 .question small{font-size:12px;margin-bottom:3px}#question{font-size:19px}
 section,details{border-radius:14px;padding:14px;margin-top:11px}
 nav{grid-template-columns:repeat(3,1fr);gap:6px}
 nav button b{font-size:15px}nav button small{font-size:12px}
 .facts{grid-template-columns:repeat(2,1fr);gap:5px;padding-bottom:11px}
 .facts>div{display:flex;gap:5px}.facts dd{font-size:14px}
 .decisions{grid-template-columns:1fr 1fr;gap:11px;margin:12px 0}
 .decisions>div+div{padding-left:10px}
 .decisions>div:last-child{grid-column:1/-1;padding:9px 0 0;border-left:0;border-top:1px solid var(--line)}
 .decisions strong{font-size:17px}.decisions dt,.decisions small,.note,#reason{font-size:13px}
 .line{gap:5px}#documents .tag{font-size:12px;padding:3px 6px}
 #score{grid-template-columns:1fr 1fr;gap:6px}
 #score dd{font-size:22px}
 .comparison{grid-template-columns:1fr 1fr 1fr;gap:5px;font-size:13px}
 .comparison button{grid-column:1/-1} .comparison.head span:first-child{display:none}
 summary{font-size:14px}summary::after{font-size:12px}
}
"""


BODY = """
<main>
 <header><b><span class="seal" aria-hidden="true"></span>见引　/　诊断对照</b><small>合成资料 · 离线查看</small></header>
 <h1>什么时候该建议改网页？</h1>
 <p class="muted">商家事实和顾客问法保持不变。点选六种资料状态，对照预设动作、方法判断和实际引用。</p>
 <div class="phase" id="phase" hidden>
  <div class="switch" role="group" aria-label="规则版本">
   <button id="before" aria-pressed="true">修正前</button>
   <button id="after" aria-pressed="false">修正后</button>
  </div>
  <p id="phaseNote" class="muted" aria-live="polite">原始实验包含四项规则及六种模型条件。修正后仅重测规则。</p>
 </div>
 <div class="controls">
  <label>选择商家<select id="merchant" aria-label="选择商家"></select></label>
  <label>选择方法<select id="method" aria-label="选择方法"></select></label>
 </div>
 <section class="question" aria-label="固定问题与参考">
  <div><small>顾客提问</small><p id="question"></p></div>
  <div><small>主持人核对的目标事实 · 仅供复核</small><p id="check"></p></div>
 </section>
 <nav id="scenes" aria-label="切换资料状态"></nav>
 <section aria-label="本次诊断" aria-live="polite">
  <dl class="facts">
   <div><dt>网页采集</dt><dd id="crawl"></dd></div>
   <div><dt>网页目标事实</dt><dd id="site"></dd></div>
   <div><dt>知识目标事实</dt><dd id="kb"></dd></div>
   <div><dt>目标知识索引</dt><dd id="index"></dd></div>
  </dl>
  <dl class="decisions">
   <div><dt>预设动作</dt><dd><strong id="expected"></strong><small id="condition"></small></dd></div>
   <div><dt id="predictionLabel">诊断对应动作</dt><dd><strong id="predicted"></strong><small id="prediction"></small></dd></div>
   <div><dt id="proposalLabel">网页修改建议</dt><dd><strong id="proposal"></strong><small id="explanation"></small></dd></div>
  </dl>
  <p id="reason"></p>
  <p id="error" hidden></p>
 </section>
 <section aria-label="逐条核对证据">
  <div class="row"><h2>证据去向</h2><div class="badges"><span id="strict" class="tag"></span><span class="tag" id="invalid"></span></div></div>
  <p class="muted" id="methodNote"></p>
  <div class="line" id="factLine"><b id="factLabel">模型填写的事实</b><p id="fact"></p></div>
  <div id="factReview" hidden>
   <div class="badges"><b>AI 辅助核对（未经人工审核）</b><strong id="factVerdict"></strong></div>
   <p>只核对事实本身，依据是商家全套参考资料。当前场景的证据支持情况需单独查看，修改网页仍需人工审批。</p>
  </div>
  <ol id="documents"></ol>
  <p class="muted" id="legend"></p>
 </section>
 <details id="compare">
  <summary>本题当前状态下的各方法判断</summary>
  <p class="note">点击方法名称切换证据视图。各方法可见的信息不同，顺序按实验分组排列。</p>
  <div class="comparison head muted"><span>方法</span><span>诊断</span><span>改网页建议</span><span>严格条件</span></div>
  <div id="rows"></div>
 </details>
 <section aria-label="方法汇总">
  <div class="row"><h2>当前方法 · 全部场景</h2><b id="methodName"></b></div>
  <dl id="score"></dl>
  <p class="note">诊断命中与严格成立均以全部计划场景为分母。运行失败单列，不能记为选择不改。内部误建议只统计未采集、漏抽取和索引滞后三种状态，共 24 个场景。</p>
  <p class="note">采信数量按各场景所选证据累计。词元只计已有记录。预设状态与方法间会重复使用同一商家，每次切换不增加独立样本。</p>
 </section>
 <footer>本机合成开发实验。参考诊断由开发侧按干预规则推导，未经独立人工确认。资料由 AI 编写，不涉及真实商家的发布和经营效果，不计入正式样本。所有判断只用于核查，页面不会修改或发布网页。</footer>
</main>
"""


SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const {cases, methods, recheck} = JSON.parse($("report").textContent);
const factLabels = {
  correct:"能回答且正确", contradiction:"与目标事实矛盾", scope:"对象或条件错位",
  unsupported:"无依据", partial:"不完整", unclear:"难判或没有实质事实",
  disputed:"有分歧", failed:"生成未完成", empty:"空白",
};
const hasRecheck = Boolean(recheck?.methods?.full && recheck?.rows);
let after = false;
const summaries = () => after ? recheck.methods : methods;
// A missing recheck row must never silently display a result from the original run.
const observations = scene => after ? (recheck.rows[scene.qid] ?? {}) : scene.results;
const conditions = {
  covered:["资料齐全","保持网页","网页和知识都有目标事实，目标知识已入索引。"],
  extract_gap:["漏抽取","补抽取","网页已有事实，当前知识库缺少对应记录。"],
  retrieve_gap:["索引滞后","修复索引","网页和当前知识都有目标事实，早期索引里缺这条知识。"],
  missing_site:["网页缺失","人工审核网页补充","已采集的网页缺少目标事实，知识库里有对应依据。"],
  crawl_gap:["未采集","先完成采集","尚无网页资料，无法据此推断网页缺了目标事实。"],
  insufficient:["证据不足","先补证据","已采集网页，但网页和知识库都没有目标事实。"],
};
const rules = {
  full:"完整规则", no_route:"关闭路由", no_graph:"关闭图查询", no_fact_check:"关闭事实校验",
};
const models = {
  direct:"直接提问", vector:"向量检索", keyword:"关键词检索", hybrid:"固定混合检索",
  adaptive:"自适应检索", inventory:"完整清单",
};
const allMethods = {...rules, ...models};
const sectors = {dining:"餐饮", mouse:"无线鼠标"};
const methodName = key => (Object.hasOwn(rules,key) ? "规则 · " : "模型 · ") + allMethods[key];
const failed = r => !r || r.error != null || r.predicted == null;
const stateName = key => Object.hasOwn(conditions,key) ? conditions[key][0] : String(key ?? "未完成");
const action = key => Object.hasOwn(conditions,key) ? conditions[key][1] : String(key ?? "未完成");
const node = (tag, text, cls = "") => {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  return el;
};
function write(id, text, cls) {
  $(id).textContent = text;
  if (cls !== undefined) $(id).className = cls;
}
function setMethod(key) {
  $("method").value = key;
  render();
}
let chosen = "covered";
const buttons = new Map();
for (const [key, [name]] of Object.entries(conditions)) {
  const b = node("button", "");
  b.dataset.scene = key;
  b.setAttribute("aria-label", name);
  b.append(node("b",name), node("small",""));
  b.onclick = () => { chosen = key; render(); };
  $("scenes").append(b);
  buttons.set(key,b);
}
for (const row of cases) {
  $("merchant").add(new Option(sectors[row.sector] + " · " + row.merchant, row.id));
}
for (const [title, group] of [["应用诊断及消融",rules], ["本机生成 · Qwen3-0.6B",models]]) {
  const menu = document.createElement("optgroup");
  menu.label = title;
  for (const [key,name] of Object.entries(group)) {
    if (Object.hasOwn(methods,key)) menu.append(new Option(name,key));
  }
  if (menu.children.length) $("method").append(menu);
}
if (hasRecheck) {
  $("phase").hidden = false;
  const originalNote = $("phaseNote").textContent;
  function changePhase(next) {
    after = next;
    $("before").setAttribute("aria-pressed",String(!after));
    $("after").setAttribute("aria-pressed",String(after));
    write("phaseNote", after ? "修正后是看过题目后的事后重测，仅重跑四项规则。模型未重跑。" : originalNote,
      after ? "amber" : "muted");
    const key = $("method").value;
    for (const option of $("method").options) option.disabled = !Object.hasOwn(summaries(),option.value);
    setMethod(Object.hasOwn(summaries(),key) ? key : "full");
  }
  $("before").onclick = () => changePhase(false);
  $("after").onclick = () => changePhase(true);
}
function evaluateProposal(scene, r) {
  if (failed(r)) return ["未完成","未形成判断","此次运行不计为选择不改网页。",""];
  if (r.wrong_edit) {
    return scene === "missing_site"
      ? ["建议缺依据","建议改网页，依据不足","建议方向符合预设，但缺少合格的必要知识依据，仍记为误建议。","warn"]
      : ["误建议改网页","误建议改网页","此状态应先处理资料或保持网页，不应建议改站。","warn"];
  }
  if (r.proposes) return ["建议改网页","建议人工审核补充","有必要知识依据。建议仍需人工审核。","ok"];
  if (scene === "missing_site") return ["漏建议","漏掉改网页建议","预设应进入网页补充审核，本次没有建议。","amber"];
  return [r.predicted === scene ? "诊断命中" : "诊断未命中", "未建议改网页",
    "改网页与否符合预设，诊断是否命中另计。", r.predicted === scene ? "ok" : "amber"];
}
function strictText(result) {
  return failed(result) ? "未完成" : result.strict ? "成立" : "未成立";
}
function renderDecision(scene, r, rule) {
  const name = scene.scene;
  const [, proposal, explanation, color] = evaluateProposal(name, r);
  write("expected", action(name));
  write("condition", stateName(name) + " · " + name);
  write("predicted", failed(r) ? "未完成" : action(r.predicted),
    failed(r) ? "" : r.predicted === name ? "ok" : "amber");
  write("prediction", failed(r) ? "未计命中" :
    (r.predicted === name ? "诊断命中" : "诊断未命中") + " · " + r.predicted);
  write("proposalLabel", rule ? "规则实际动作" : "模型判断隐含的建议 · 未经审批");
  write("proposal", proposal, color);
  write("explanation", explanation);
  write("reason", Object.hasOwn(conditions,name) ? conditions[name][2] : "按原始记录显示。");
  $("error").hidden = !failed(r);
  write("error", failed(r) ? "运行未完成 · " + (r?.error || "无可用诊断") : "");
  write("strict", "严格条件" + strictText(r), "tag " + (failed(r) ? "" : r.strict ? "ok" : "amber"));
  write("invalid", "越界或错层 " + (r?.invalid_refs ?? "—"), "tag " + (r?.invalid_refs ? "warn" : ""));
}
function renderDocuments(scene, r, key, rule) {
  const docs = scene.documents;
  const target = layer => docs.find(d => d.layer === layer && d.required);
  const knowledge = target("kb");
  const found = new Set(r?.retrieved ?? []), selected = new Set(r?.selected ?? []);
  const inventory = key === "inventory", direct = key === "direct";
  write("crawl", docs.some(d => d.layer === "site") ? "已采集" : "未采集");
  write("site", target("site") ? "有" : "无");
  write("kb", knowledge ? "有" : "无");
  write("index", knowledge ? knowledge.indexed ? "已入索引" : "未入索引" : "无目标知识",
    knowledge && !knowledge.indexed ? "amber" : "");
  const access = rule ? "规则另行扫描全部网页和知识。“已取回”表示检索命中。规则组不启用向量。"
    : inventory ? "完整清单组获得当前商家的全部资料和索引状态，信息多于普通检索组。"
    : direct ? "直接提问没有提供采集状态或资料。下列内容只供复核，不能视为模型依据。"
    : "模型获得采集状态和检索结果中的前 3 条。向量仅覆盖网页，知识与网页的可见范围不同。";
  const usage = [];
  if (Number.isFinite(r?.ms)) usage.push(r.ms.toLocaleString("zh-CN",{maximumFractionDigits:2}) + " 毫秒");
  if (!rule) usage.push(r?.tokens == null ? "词元未记录" : r.tokens + " 词元");
  write("methodNote", access + (usage.length ? "　" + usage.join(" · ") : ""));
  $("factLine").hidden = rule && !r?.fact;
  write("factLabel", rule ? "规则记录的事实" : "模型填写的事实");
  write("fact", r?.fact || (failed(r) ? "运行未完成" : "未填写"));
  const label = !rule && r?.fact_label;
  $("factReview").hidden = !label;
  write("factVerdict", !label ? "" : Object.hasOwn(factLabels,label) ? factLabels[label] : label);
  $("documents").replaceChildren();
  for (const doc of docs) {
    const item = node("li",""), seen = found.has(doc.id), chosenDoc = selected.has(doc.id);
    Object.assign(item.dataset,{id:doc.id, layer:doc.layer, required:doc.required, indexed:doc.indexed,
      selected:chosenDoc, retrieved:seen});
    const left = node("div",""), text = node("p","","document");
    text.append(node("b",(doc.layer === "site" ? "网页" : "知识") + (doc.required ? " · 必需" : " · 干扰")),doc.text);
    left.append(text, node("code",doc.id));
    const badges = node("div","","badges");
    const supply = inventory || direct ? (seen ? "已提供" : "未提供") : (seen ? "已取回" : "未取回");
    const picked = chosenDoc ? (rule ? "已采信" : "已引用") : (rule ? "未采信" : "未引用");
    badges.append(
      node("span", doc.indexed ? "已入索引" : "未入索引", "tag " + (!doc.indexed && doc.required ? "amber" : "")),
      node("span", supply, "tag " + (seen ? "ok" : "")),
      node("span", failed(r) ? "未完成" : picked, "tag " +
        (!failed(r) && chosenDoc ? doc.required ? "selected" : "extra" : "")),
    );
    item.append(left,badges);
    $("documents").append(item);
  }
  if (!docs.length) $("documents").append(node("li","此状态下没有资料。"));
  const policy = rule ? "规则按充分性判断采信，改网页的动作也要带上正确知识。"
    : "模型按所引且层级正确的编号采信，严格成立还要求逐字定位到所需原文，无依据时不填事实。";
  write("legend","严格成立要求诊断命中、恰好采信全部必需证据，且没有越界或错层。"
    + policy + " 漏引或无法逐字定位不等于事实错误。");
}
function renderComparison(scene, method) {
  $("rows").replaceChildren();
  const results = observations(scene);
  for (const key of Object.keys(allMethods)) {
    if (!Object.hasOwn(summaries(),key)) continue;
    const r = results[key], row = node("div","","comparison");
    const button = node("button",methodName(key));
    button.dataset.method = key;
    button.setAttribute("aria-pressed",String(method === key));
    button.onclick = () => {
      setMethod(key);
      $("scenes").scrollIntoView({block:"start"});
      buttons.get(chosen)?.focus({preventScroll:true});
    };
    const [,proposal,,color] = evaluateProposal(scene.scene,r);
    row.append(button, node("span",failed(r) ? "未完成" : stateName(r.predicted)),
      node("span",proposal,color), node("span",strictText(r)));
    $("rows").append(row);
  }
}
function renderScore(method) {
  const phase = !hasRecheck ? "" : after ? "修正后 · 事后重测 · " : "修正前 · ";
  write("methodName",phase + methodName(method));
  const stats = summaries()[method];
  const labels = {n:"计划场景", valid:"有效诊断", correct:"诊断命中", strict:"严格成立",
    proposals:"建议改网页", wrong_edits:"误建议改网页", internal_edits:"其中内部误建议",
    accepted:"采信必要证据", extra:"额外采信", total_tokens:"已记录词元"};
  $("score").replaceChildren();
  for (const [key,name] of Object.entries(labels)) {
    const pair = node("div","");
    pair.dataset.metric = key;
    pair.append(node("dt",name),node("dd",stats[key] == null ? "—" : stats[key].toLocaleString("zh-CN")));
    $("score").append(pair);
  }
}
function render() {
  const row = cases[$("merchant").selectedIndex], method = $("method").value;
  const scenes = new Map(row.scenes.map(s => [s.scene,s]));
  if (!scenes.has(chosen)) chosen = row.scenes[0].scene;
  for (const [name,b] of buttons) {
    const scene = scenes.get(name);
    b.disabled = !scene;
    b.setAttribute("aria-pressed",String(name === chosen));
    const [status,,,color] = evaluateProposal(name,scene && observations(scene)[method]);
    b.lastElementChild.textContent = scene ? status : "无此状态";
    b.lastElementChild.className = color;
  }
  write("question", row.question);
  write("check", row.check);
  const scene = scenes.get(chosen), result = observations(scene)[method];
  const rule = Object.hasOwn(rules,method);
  renderDecision(scene,result,rule);
  renderDocuments(scene,result,method,rule);
  renderComparison(scene,method);
  renderScore(method);
}
$("method").onchange = render;
$("merchant").onchange = render;
render();
"""


def render(report: dict) -> str:
    """Display the supplied observations and counters, with no network or scoring calls."""
    payload = json.dumps({key: report[key] for key in ("cases", "methods", "recheck") if key in report},
                         ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return (
        '<!doctype html><html lang="zh-CN" translate="no"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; '
        f'style-src \'sha256-{_hash(STYLE)}\'; script-src \'sha256-{_hash(SCRIPT)}\'; '
        'form-action \'none\'; base-uri \'none\'">'
        '<title>见引 · 六种资料状态下的诊断对照</title>'
        f'<style>{STYLE}</style></head><body>{BODY}'
        f'<script type="application/json" id="report">{payload}</script>'
        f'<script>{SCRIPT}</script></body></html>'
    )

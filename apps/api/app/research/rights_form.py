"""Standalone candidate worksheet. No private inputs, permission decisions or network calls."""
import base64
import hashlib
import json
from html import escape


CSS = """
*{box-sizing:border-box}
:root{--ink:#173c34;--pine:#22644e;--line:#d6e0d8;--paper:#f6f6f0;--dim:#50675e;--gold:#854d0c}
body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif}
main,#brief{width:min(1140px,100%);margin:auto;padding:20px 26px;overflow-wrap:anywhere}
h1,h2,h3,p,ul,ol{margin:0}h1{font:650 clamp(28px,4vw,40px)/1.25 "Microsoft YaHei",sans-serif}
h2{font-size:19px;line-height:1.4}h3{font-size:15px}small,footer,.muted{font-size:13px;color:var(--dim)}
ul,ol{padding-left:1.4em}li+li{margin-top:4px}li::marker{color:var(--pine)}
nav,.bar,.actions,.stats{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
nav,.bar{justify-content:space-between}nav{padding-bottom:14px;border-bottom:1px solid var(--line)}
nav strong{font-size:20px}nav span{color:var(--dim);font-size:13px}
header{margin:23px 0 18px}header p{margin-top:8px;color:var(--dim)}
.stats{gap:22px}.stats b{display:block;font:600 28px/1.25 Georgia,serif}
button,input,select{font:inherit;min-width:0;max-width:100%;color:inherit;background:white;border:1px solid #b7c9be;border-radius:9px;padding:9px 12px}
button,select{cursor:pointer}button{font-size:14px;font-weight:600}button:hover{background:#e2efe6}
button.primary{background:var(--ink);color:white;border-color:var(--ink)}button.primary:hover{background:var(--pine)}
button:disabled{opacity:.6;cursor:wait}:focus-visible{outline:3px solid #b96103;outline-offset:3px}
label{display:block;font-size:14px;font-weight:600}label select,label input[type=text]{display:block;width:100%;margin-top:4px;font-weight:400;font-size:16px}
input[type=checkbox]{accent-color:var(--pine);width:18px;height:18px;margin:0 6px 0 0;vertical-align:middle}
input:invalid{border-color:#a93c20;background:#ffefe7}
.filters,.grid,.uses{display:grid;gap:16px;align-items:start}
.filters{grid-template-columns:1fr 1.5fr auto;align-items:end;background:#e3ede4;padding:14px 18px;border-radius:14px}
.grid{grid-template-columns:minmax(0,1.45fr) minmax(0,1fr);margin-top:16px}
.panel{background:white;border:1px solid var(--line);border-radius:16px;overflow:hidden}
.pad{padding:20px}.intro{padding:19px 20px;color:white;background:var(--ink)}
.intro h2{font-size:23px}.intro p,.intro small{color:#d6e8de}.link{display:block;line-height:1.45;user-select:all;margin-top:6px;font-size:13px}
.badge{display:inline-block;border-radius:30px;background:#fff0cf;color:var(--gold);font-size:13px;padding:3px 11px}
.uses{grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}.uses div{background:var(--paper);padding:10px 12px;border-radius:10px}
.uses p{font-size:14px;margin-top:4px}.pad>*+*{margin-top:12px}.pad ul{font-size:14px}.warn{color:var(--gold)}
details{border-top:1px solid var(--line);padding-top:12px}summary{cursor:pointer;font-weight:600}
details ul{margin-top:9px}.tasks{margin-top:15px}#status{min-height:1.6em;color:var(--gold);font-size:14px}
footer{padding:15px 0}code{font-size:12px}#brief{display:none}
@media(max-width:760px){
main{padding:15px}.grid{grid-template-columns:1fr}.filters{grid-template-columns:1fr 1fr;padding:12px;gap:9px}
.filters button{grid-column:1/-1}.stats{gap:18px}.stats b{font-size:23px}header{margin:18px 0 14px}
.intro,.pad{padding:15px}.intro h2{font-size:20px}button{padding:9px 10px}.actions{gap:7px}.uses{grid-template-columns:1fr}
}
@page{size:A4;margin:16mm}
@media print{
body{background:white;color:#111;font-size:11pt;line-height:1.5}main{display:none}#brief{display:block;padding:0}
#brief h1{font-size:19pt}#brief h2{margin:15pt 0 6pt;font-size:13pt}#brief p{margin-top:8pt}
#brief li{break-inside:avoid;margin:6pt 0}#brief small{display:block;font-size:9pt;color:#333}
}
"""


SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("packet").textContent);
const pages = data.pages;
const brands = [...new Set(pages.map(p=>p.merchant))];
const actions = new Map([
  ["unassigned","待安排"],["permission","确认有权许可的主体"],["identity","核实地区、型号和版本"],
  ["terms","核对各项用途与期限"],["source","确认来源与采集条件"],["replace","寻找可替代资料"]
]);
const make = (tag,text) => {const el=document.createElement(tag); el.textContent=text; return el;};
const opts = (el,entries) => el.replaceChildren(...entries.map(([value,text])=>new Option(text,String(value))));
const msg = text => { $("status").textContent=text; };
const list = (id,items) => $(id).replaceChildren(...items.map(text=>make("li",text)));
const validOwner = value => typeof value==="string" && /^(?:[A-Za-z][A-Za-z0-9-]{0,15})?$/.test(value);
const current = () => Number($("model").value)-1;
const selected = () => pages.filter(p=>p.merchant===$("brand").value);
let dirty=false, loading=false;
let notes=pages.map(p=>({row:p.row,owner:"",next:"unassigned",paused:false}));
const hasTask = n => n.owner!=="" || n.next!=="unassigned" || n.paused;
function progress(){
  $("saved").textContent=notes.filter(hasTask).length+" 页有分工或待办，"+notes.filter(n=>n.paused).length+" 页暂缓";
  $("changes").textContent=dirty?"有改动，请导出":"仅保存在当前页面";
  const links=pages.filter(p=>hasTask(notes[p.row-1])).map(p=>{
    const n=notes[p.row-1], link=make("button",p.merchant+" · "+p.model+"　"+(n.owner||"未分配")+" · "+actions.get(n.next)+(n.paused?" · 暂缓":""));
    link.onclick=()=>{$("brand").value=p.merchant; choose(p.row); $("brand").focus();};
    return link;
  });
  $("tasks").replaceChildren(...links);
}
function choose(row){
  const group=selected();
  opts($("model"),group.map(p=>[p.row,p.model+" · 第 "+p.row+" 页"]));
  if(row) $("model").value=String(row);
  $("briefTitle").textContent=$("brand").value+" · 页面许可核对单";
  $("briefPages").replaceChildren(...group.map(p=>{
    const item=make("li",p.model+" · "+(p.unresolved_variant?"版本待核实":p.variant)+(p.missing_sku?" · 缺 SKU":""));
    item.append(make("small",p.url));
    return item;
  }));
  show();
}
function show(){
  const index=current(), p=pages[index], n=notes[index];
  $("title").textContent=p.merchant+" · "+p.model;
  $("identity").textContent=(p.unresolved_variant?"版本待核实":p.variant)+"　"+(p.missing_sku?"SKU 待补":"已有 SKU")+"　记录于 "+p.observed;
  $("url").textContent=p.url;
  $("count").textContent=p.pending_facts+" / "+p.facts+" 条事实待审";
  list("issues",p.issues.length?p.issues:["仍需核对授权原件和独立来源。"]);
  $("notes").hidden=!p.notes.length; list("remarks",p.notes);
  $("owner").value=n.owner; $("next").value=n.next; $("pause").checked=n.paused;
  $("taskTitle").textContent="第 "+p.row+" 页 · 跟进安排";
  progress(); msg("");
}
function update(){
  const n=notes[current()];
  Object.assign(n,{owner:$("owner").value,next:$("next").value,paused:$("pause").checked});
  dirty=true; progress();
  msg(validOwner(n.owner)?"":"请用英文字母开头，最多 16 位，只用字母、数字和连字符。");
}
const schema="rights-draft-1";
function save(){
  const bad=notes.find(n=>!validOwner(n.owner));
  if(bad){msg("第 "+bad.row+" 页的代号不符合要求，请修改后再导出。");return;}
  const draft={version:schema,scope_hash:data.scope_hash,pages:notes};
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)+"\n"],{type:"application/json"}));
  link.download="见引-准入待办-"+data.scope_hash.slice(0,10)+".json";
  link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),2000);
  dirty=false;progress();msg("已请求下载，请确认文件保存成功。草稿不含许可决定。");
}
function exact(obj,keys){
  return obj && typeof obj==="object" && !Array.isArray(obj) && Object.keys(obj).length===keys.length &&
    keys.every(k=>Object.hasOwn(obj,k));
}
function validate(raw){
  const doc=JSON.parse(raw);
  // No whitespace occurs in this format's string values. Reject duplicate keys and escaped aliases.
  if(!exact(doc,["version","scope_hash","pages"]) || doc.version!==schema || doc.scope_hash!==data.scope_hash ||
     !Array.isArray(doc.pages) || doc.pages.length!==pages.length ||
     !doc.pages.every((n,i)=>exact(n,["row","owner","next","paused"]) && n.row===pages[i].row &&
       validOwner(n.owner) && actions.has(n.next) && typeof n.paused==="boolean") ||
     raw.replace(/[ \r\n\t]/g,"")!==JSON.stringify(doc)) throw new Error();
  return doc.pages;
}
async function load(){
  const file=$("file").files[0]; $("file").value="";
  if(!file || loading)return;
  loading=true;$("load").disabled=true;
  try{
    if(file.size>65536)throw new Error();
    const incoming=validate(await file.text());
    if(dirty && !confirm("载入将覆盖本页所有未导出的安排，继续吗？")){msg("已取消导入，现有安排未变。");return;}
    notes=incoming;dirty=false;show();msg("已载入同版草稿。所有页面仍须独立核实许可。");
  }catch{msg("草稿无效或版本不匹配。请选择本页导出的完整 JSON，现有安排未变。");}
  finally{loading=false;$("load").disabled=false;}
}
opts($("brand"),brands.map(b=>[b,b+" · "+pages.filter(p=>p.merchant===b).length+" 页"]));
opts($("next"),[...actions]);
$("brand").onchange=()=>choose(); $("model").onchange=show;
$("owner").oninput=update; $("next").onchange=update; $("pause").onchange=update;
$("save").onclick=save; $("load").onclick=()=>$("file").click(); $("file").onchange=load;
$("print").onclick=()=>window.print();
window.addEventListener("beforeunload",event=>{if(dirty){event.preventDefault();event.returnValue=true;}});
choose();
"""


def _sha(value):
    return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()


def render(data: dict) -> str:
    pages = data["pages"]
    if (data["version"] != "rights-preflight-1" or data["generation_allowed"] is not False
            or not pages or [p["row"] for p in pages] != list(range(1, len(pages) + 1))):
        raise ValueError("expected ordered candidate metadata")
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    absent = "、".join(map(escape, data.get("without_pages", [])))
    missing = f"{absent} 暂无候选页，不能计入已准入商家。" if absent else ""
    g = data["goals"]
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{_sha(SCRIPT)}'; style-src 'sha256-{_sha(CSS)}'; base-uri 'none'; form-action 'none'; connect-src 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 资料准入清单</title><style>{CSS}</style></head>
<body><main>
<nav><div><strong>见引</strong>　<span>无线鼠标研究　/　资料准备</span></div>
<div class="actions"><button id="load">载入草稿</button><input type="file" id="file" accept=".json" hidden>
<button class="primary" id="save">导出草稿</button></div></nav>
<header class="bar"><div><h1>资料准入清单</h1><p>先核对许可，再决定哪些页面可以留存和改写。</p></div>
<div class="stats"><div><b>{len(set(p["merchant"] for p in pages))}</b><small>有页面的品牌</small></div>
<div><b>{len(pages)}</b><small>候选页面</small></div>
<div><b>{sum(p["pending_facts"] for p in pages)}</b><small>待审事实</small></div></div></header>
<div class="filters"><label>选择商家<select id="brand"></select></label><label>选择型号与页面<select id="model"></select></label>
<button id="print">打印本商家核对单</button></div>
<div class="grid">
<section class="panel"><div class="intro"><div class="bar"><h2 id="title"></h2><span id="count" class="badge"></span></div>
<p id="identity"></p><span class="link" id="url"></span></div>
<div class="pad">
<h2>这页还缺什么？</h2><ul id="issues"></ul>
<details id="notes"><summary>查看已有页面备注</summary><ul id="remarks"></ul></details>
<h3>根据用途分别核对</h3>
<div class="uses"><div><b>背景页</b><p>确认采集方式、研究使用、全文留存和当前服务处理权限。</p></div>
<div><b>目标页</b><p>除背景页所需条件外，还要明确允许在离线副本中改编。</p></div></div>
<p class="muted">展示、再分发另行确认。网页可访问不代表获准使用。网址仅供核对，本页不会打开网站。</p>
</div></section>
<section class="panel pad"><div class="bar"><h2 id="taskTitle"></h2><small id="changes"></small></div>
<label>负责人代号<input type="text" id="owner" placeholder="例如 team-01" maxlength="16" autocomplete="off" spellcheck="false"
pattern="[A-Za-z][A-Za-z0-9\\x2d]{{0,15}}"></label>
<p class="muted">请用英文字母开头，最多 16 位。不要填写姓名、联系方式、凭证、正文或留出题。</p>
<label>下一步<select id="next"></select></label>
<label><input id="pause" type="checkbox">暂缓跟进此页</label>
<p class="muted">切换页面会保留安排。关闭前请导出草稿，文件仅用于同一批资料续填。</p>
<p id="status" role="status"></p>
<details><summary id="saved"></summary><div class="tasks actions" id="tasks"></div></details>
<p class="warn">这里只记录工作安排，不签发许可或审核结论。完整授权核验请使用私有七表导入工具。</p>
</section></div>
<footer>{missing} 首轮计划为 {int(g["merchants"])} 家商家、{int(g["target_pages"])} 张目标页、{int(g["background_pages"])} 张背景页、{int(g["dev_questions"])} 道开发题和 {int(g["holdout_questions"])} 道独立留出题。候选页未计入正式实验。<br>
离线使用　·　不上传　·　不自动保存　·　候选批次 <code>{escape(data["scope_hash"][:12])}</code></footer>
<noscript>请启用 JavaScript 后在本地打开清单。</noscript></main>
<section id="brief"><h1 id="briefTitle"></h1>
<p>仅供团队准备问题，尚未发送。每页逐项区分允许、拒绝和待确认，未经确认不要采集或保存全文。</p>
<h2>本次核对范围</h2><ol id="briefPages"></ol>
<h2>请逐页确认</h2><ol>
<li>页面对应哪个地区、完整型号、硬件版本和货号？规格表、脚注和适用条件是否完整？</li>
<li>谁有权确认使用范围？页面包含哪些第三方材料需要单独取得许可？</li>
<li>允许怎样采集？能否用于研究、在本地保存全文、由指定服务进行检索与问答？</li>
<li>如作为目标页，是否允许在离线副本改写并保留多个版本？哪些段落不得修改？</li>
<li>校内展示、竞赛展示、向评委交付及公开再分发各允许哪些内容？署名有何要求？</li>
<li>允许哪些人员与地点使用？有效期、到期处置及撤回方式是什么？</li>
</ol><p>由管理员在受控位置核对真实凭据和有效期，区分每一页的适用范围。本单不能替代授权文件。</p></section>
<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>"""

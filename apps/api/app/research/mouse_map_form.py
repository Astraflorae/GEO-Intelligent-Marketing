"""Render a private, self-contained coverage worksheet. No raw pages or gold inputs."""
import json
from .blind_form import _sha
from .manifest import canonical_hash


CSS = """
*{box-sizing:border-box}
:root{--paper:#f6f6ef;--green:#153f32;--pine:#28674d;--muted:#51665e;--jade:#e5f1e7;--line:#d9e2d9;--gold:#8d5509}
body{background:var(--paper);margin:0;color:var(--green);font:15px/1.68 "Segoe UI","Microsoft YaHei",sans-serif}
h1,h2,h3,p{margin:0} h1{font-size:clamp(26px,3.2vw,38px);line-height:1.3;letter-spacing:-.5px}
h2{font-size:21px;line-height:1.5} h3{font-size:18px}p+p{margin-top:6px}
main{width:min(1168px,100%);padding:16px 24px 32px;margin:auto;overflow-wrap:anywhere}
nav,.row,.spread,.intro{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
nav,.spread{justify-content:space-between} nav{padding:3px 0 12px;border-bottom:1px solid var(--line)}
.brand{font:700 20px/1.2 Georgia,"Microsoft YaHei",serif;letter-spacing:1px}
small,.muted,footer{font-size:13px;color:var(--muted)}
.badge{font-size:13px;border:1px solid var(--line);background:white;border-radius:40px;padding:3px 12px;display:inline-block}
.gold{color:var(--gold);background:#fff0d2;border-color:#f3d8a3}
.intro{justify-content:space-between;margin:24px 0 22px}
.intro .muted{margin-top:7px;font-size:14px}
.meter{display:flex;gap:24px}.meter div{display:grid;gap:2px}b.num{font:600 27px/1.2 Georgia,serif;font-variant-numeric:tabular-nums}
button,select,input,textarea{font:inherit;color:inherit;max-width:100%;min-width:0}
button,select{cursor:pointer}button,input,select,textarea{border-radius:10px;padding:8px 12px;border:1px solid #bfcec4;background:white}
button{font-weight:600;font-size:14px}button:hover{background:var(--jade)}
button.primary{background:var(--green);color:white;border-color:var(--green)}button.primary:hover{background:var(--pine)}
:focus-visible{outline:3px solid #c78c28;outline-offset:3px}
select{width:100%;display:block;background-color:white;text-overflow:ellipsis;margin-top:4px}
label{font-size:14px;font-weight:600;display:block;min-width:0}label select,label input{font-weight:400;font-size:15px}
.selectors{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:14px 18px;background:#e4ede3;border-radius:16px}
#focus{padding:22px;border-radius:16px;margin-top:14px;background:var(--green);color:white}
#focus p{color:#deebe1;font-size:14px;margin-top:7px}
#focus .row{margin-bottom:10px}#focus .badge{background:#285c46;color:#f5fbf6;border-color:#51846b}
#focus #limit{color:#ffdf9a}#focus #stage{color:#ffe4ad;background:#53492e;border-color:#797152}
.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:14px 0}
article,.panel{padding:18px;border:1px solid var(--line);background:#fff;border-radius:16px;min-width:0}
article{display:flex;flex-direction:column;gap:10px}article>button{margin-top:auto}
article .number{font-size:20px;font-weight:650;line-height:1.5}
article .lead{border-left:3px solid #b7862a;background:#fff8e9;padding:8px 10px;color:var(--gold);font-size:14px}
summary{cursor:pointer;font-weight:600}
details>summary{padding-block:5px}
.record{padding:8px 0;border-top:1px solid var(--line)}
.record b{font-size:14px}.record .muted{line-height:1.54}
.bar{height:6px;background:#e8efea;border-radius:8px;overflow:hidden;display:flex;gap:2px}
.bar i{flex:1;background:#e2ebe4}.bar i.on{background:#367b5e}
.panel{margin-top:15px}.panel h2{margin-bottom:6px}
#brief{white-space:pre-wrap;padding:16px;border-radius:12px;background:#f4f7f1;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:14px 0}
textarea{width:100%;display:block;resize:vertical;margin-top:4px;font-size:14px}
#status{color:#825006;margin-top:8px}
table{width:100%;border-collapse:collapse;table-layout:fixed;text-align:right;font-variant-numeric:tabular-nums}
td,th{padding:6px 8px;border-bottom:1px solid var(--line)}th:first-child{text-align:left;width:38%}
td[data-hit="yes"]{background:#edf6ee;font-weight:650}
ul{margin-block:10px;padding-left:22px}code{font-size:12px}footer{padding:20px 2px}
[hidden]{display:none!important}
@media(max-width:820px){main{padding:14px}.cards,.grid,.selectors{grid-template-columns:1fr}.intro{margin:18px 0}
nav{gap:7px}#focus,.panel,article,.selectors{padding:14px}.meter{gap:19px}.meter b.num{font-size:21px}
h2{font-size:18px}td,th{font-size:13px;padding:6px 3px}th:first-child{width:35%}.brand{font-size:18px}}
"""


SCRIPT = r"""
"use strict";
const $ = id=>document.getElementById(id);
const data=JSON.parse($("packet").textContent);
const entries=Object.entries, brand=id=>data.brands[id], product=id=>data.products[id];
const group=()=>data.scenarios[Number($("brands").value)];
const question=()=>data.questions[Number($("question").value)];
const model=id=>product(id).model+(product(id).variant==="2025版"?" 2025 版":"");
const area=mid=>entries(data.products).filter(([id,p])=>p.brand===mid).map(([id])=>id);
const el=(tag,text="",cls="")=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;};
const states={match:"字段吻合",outside:"字段不符",missing:"缺少字段",unknown:"条件不足",conflict:"记录冲突"};
const clueNames={bluetooth:"蓝牙",wired:"有线连接",battery_capacity:"电池容量"};
const names=ids=>ids.map(model).join("、");
const key=()=>question().id+"/"+$("owner").value;
const stages=["尚未开始","先核对资料范围","需核对型号或条件","已交资料管理员核实","暂不使用"];
const blank=()=>({stage:stages[0],memo:""});
let draft={},dirty=false;
const fmt="mouse-sourcing-notes/1";
const validKeys=new Set(data.questions.flatMap(q=>Object.keys(data.brands).map(mid=>q.id+"/"+mid)));
function msg(s){$("status").textContent=s;}
function refreshQueue(){
  const ul=$("tasks");ul.replaceChildren();
  for(const [k,v] of entries(draft)){
    const [qid,mid]=k.split("/"), i=data.questions.findIndex(q=>q.id===qid);
    const li=el("li"),jump=el("button",brand(mid)+" · "+data.questions[i].label);
    jump.onclick=()=>{
      $("question").value=String(i);
      if(!group().brands.includes(mid)) $("brands").value=String(data.scenarios.findIndex(s=>s.brands.includes(mid)));
      render(mid);$("owner").focus();
    };
    li.append(jump,el("span","　"+v.stage));ul.append(li);
  }
  $("saved").textContent=entries(draft).length+" 条本地笔记";
}
function edit(){
  const value={stage:$("stageNote").value,memo:$("memo").value};
  if(value.stage===stages[0]&&!value.memo) delete draft[key()];
  else draft[key()]=value;
  dirty=true;refreshQueue();msg("笔记只保存在当前窗口，关闭前请导出。");
}
function material(){
  const q=question(),mid=$("owner").value, note=draft[key()]||blank();
  $("stageNote").value=note.stage;$("memo").value=note.memo;
  $("advice").textContent=data.access[mid];
  const modelHint=mid==="ugreen"&&q.id==="dev-bluetooth"?" · 优先核实 MU101":
    mid==="logitech"?" · 先核对 M650 具体尺寸及手型":"";
  $("brief").textContent=[
    "核对对象　"+brand(mid)+" · 中国大陆无线办公鼠标"+modelHint,
    "待确认　"+q.ask,
    "资料线索　产品编码、版本与适用地区，来源编号或可分享网址，核对日期。先不要提供全文。",
    "许可范围　请有权确认者逐项说明是否允许团队研究、本地检索问答、全文留存、离线副本改写、校内展示、对外分发。请注明适用人员、保管位置与期限。未知项保留待确认。",
    "记录方式　由资料管理员在获准的环境中保管真实凭证。此提纲不授权抓取、发送资料或修改线上网站。"
  ].join("\n\n");
}
function makeCard(mid,q){
  const ids=area(mid);
  const fits=ids.filter(id=>q.products[id].state==="match");
  const lead=data.clues.find(c=>c.merchant_id===mid&&c.attribute==="bluetooth");
  const box=el("article");box.setAttribute("aria-label",brand(mid));
  const heading=el("div","","spread");heading.append(el("h3",brand(mid)),el("span",ids.length+" 个候选型号","muted"));
  const summary=q.comparable?(fits.length?"匹配型号 "+fits.length+" / "+ids.length:
    ids.length?"尚无匹配记录":"暂无候选页"):"该题暂不比较";
  box.append(heading,el("p",summary,"number"));
  if(q.comparable&&ids.length) {
    const bar=el("div","","bar");bar.setAttribute("aria-hidden","true");
    ids.forEach((_,n)=>bar.append(el("i","",n<fits.length?"on":"")));box.append(bar);
    if(fits.length) box.append(el("p",names(fits)));
    if(q.id==="dev-bluetooth"&&lead) box.append(el("p",model(lead.product_id)+" 仅有标题线索，未计入匹配数。","lead"));
  }
  box.append(el("p",data.access[mid],"muted"));
  if(ids.length&&q.comparable){
    const d=el("details");d.append(el("summary","逐型号查看"));
    for(const id of ids){
      const r=q.products[id], row=el("div","","record"), p=product(id);
      row.append(el("b",model(id)+" · "+states[r.state]+(q.target===id?" · 开发题目标":"")));
      const refs=r.constraints.flatMap(c=>[...c.yes,...c.no,...c.uncertain]);
      if(refs.length) row.append(el("p",refs.join(" / "),"muted"));
      if(p.identity!=="pending_manual_review") row.append(el("p","型号或版本待排查","muted"));
      d.append(row);
    }
    box.append(d);
  }
  const choose=el("button","查看"+brand(mid)+"核对提纲");
  choose.onclick=()=>{$("owner").value=mid;material();$("materials").scrollIntoView({block:"start"});$("owner").focus({preventScroll:true});};
  box.append(choose);return box;
}
function render(selected=""){
  const q=question(),s=group(),included=s.brands.includes(product(q.target).brand);
  const n=s.brands.filter(m=>q.field_hits.includes(m)).length;
  $("prompt").textContent=q.prompt;
  $("stage").textContent=!q.comparable?q.use:!included?"原目标不在组合内":n+" / 3 家有匹配记录";
  $("condition").textContent="当前检查条件　"+q.condition;
  const missing=s.missing[q.id]||[];
  const gap=!included?"目标品牌"+brand(product(q.target).brand)+"不在本组合，以下只供选材。":
    missing.length?"待补材料　"+missing.map(brand).join("、")+"。":"";
  $("limit").textContent=gap+(q.comparable?"全库提示　":"")+q.caution;
  $("coverage").textContent=s.fully_matched+" / "+Object.keys(s.missing).length;
  $("cards").replaceChildren(...s.brands.map(mid=>makeCard(mid,q)));
  $("owner").replaceChildren(...s.brands.map(mid=>new Option(brand(mid),mid)));
  $("owner").value=selected||s.missing[q.id]?.[0]||s.brands[0];
  material();
  $("matrixHead").replaceChildren(el("th","字段"),...s.brands.map(mid=>el("th",brand(mid))));
  const body=$("matrixBody");body.replaceChildren();
  for(const [attr,counts] of entries(data.matrix)){
    const row=el("tr"),th=el("th",data.attributes[attr]);th.scope="row";row.append(th);
    for(const mid of s.brands){const cell=el("td",String(counts[mid]));if(counts[mid])cell.dataset.hit="yes";row.append(cell);}
    body.append(row);
  }
}
function download(name,str,type){
  const a=el("a");a.href=URL.createObjectURL(new Blob([str],{type}));a.download=name;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
$("save").onclick=()=>{
  const dataFile={format:fmt,snapshot:data.records_hash,config:data.config_hash,notes:draft};
  download("补证笔记.json",JSON.stringify(dataFile,null,2),"application/json");
  dirty=false;msg("已请求导出，请确认文件保存成功。仅用于续填，请勿作为许可凭证。");
};
$("exportBrief").onclick=()=>{
  download("核对提纲-"+brand($("owner").value)+"-"+question().label+".txt","\uFEFF"+$("brief").textContent,"text/plain");
  msg("已请求下载提纲，不包含个人笔记。没有发送消息。");
};
$("load").onclick=()=>$("file").click();
function exact(x,keys){return x&&typeof x==="object"&&!Array.isArray(x)&&
    Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));}
$("file").onchange=async e=>{
  const f=e.target.files[0];e.target.value="";if(!f)return;
  try{
    if(f.size>131072)throw Error();
    const v=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()));
    if(!exact(v,["format","snapshot","config","notes"])||v.format!==fmt||v.snapshot!==data.records_hash||
       v.config!==data.config_hash||!v.notes||Array.isArray(v.notes)||typeof v.notes!=="object")throw Error();
    for(const [k,value] of entries(v.notes)){
      if(!validKeys.has(k)||!exact(value,["stage","memo"])||!stages.includes(value.stage)||
          typeof value.memo!=="string"||value.memo.length>280||
          /[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(value.memo))throw Error();
    }
    if(dirty&&!confirm("载入将替换未导出的笔记。确认继续吗？")){msg("已取消载入，当前笔记保持不变。");return;}
    draft=v.notes;dirty=false;refreshQueue();material();msg("已载入本版补证笔记。");
  }catch{msg("文件不属于本版补证笔记或内容不完整。现有记录保持不变。");}
};
$("brands").onchange=()=>render();$("question").onchange=()=>render();
$("owner").onchange=material;$("stageNote").onchange=edit;
$("memo").oninput=()=>{
  const m=$("memo");
  if(/[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(m.value)){
    m.value=(draft[key()]||blank()).memo;msg("笔记含不支持的控制字符，请使用普通文字。");return;
  }
  edit();
};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
data.scenarios.forEach((s,i)=>$("brands").add(new Option(s.brands.map(brand).join(" · "),String(i))));
data.questions.forEach((q,i)=>$("question").add(new Option(q.label+(q.comparable?"":" · "+q.use),String(i))));
stages.forEach(s=>$("stageNote").add(new Option(s,s)));
data.clues.forEach(c=>$("leads").append(el("li",brand(c.merchant_id)+" "+model(c.product_id)+" · "+
  clueNames[c.attribute]+" · "+(c.field==="title"?"标题":"摘录")+"第 "+(c.start+1)+" 至 "+c.end+" 字")));
$("evidence").textContent=data.evidence.pages+" 个候选页 · "+data.evidence.spans+" 处摘录位置 · "+data.evidence.facts+" 条候选事实";
$("version").textContent=data.records_hash;
refreshQueue();render();
"""



def render(data):
    if data["generation_allowed"] or data["formal_answers"] or data["permissions_checked"]:
        raise ValueError("development inventory only")
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c").replace(">", r"\u003e")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{_sha(SCRIPT)}';
style-src 'sha256-{_sha(CSS)}'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 无线鼠标选材</title><style>{CSS}</style></head>
<body><main>
<nav><span class="brand">见引 · 实验准备</span><span class="badge gold">候选资料 · 使用范围待确认</span></nav>
<header class="intro"><div><h1>无线鼠标，先补哪份资料？</h1><p class="muted" id="evidence"></p></div>
<div class="meter" aria-live="polite"><div><b class="num" id="coverage"></b><small>三家资料都符合条件的题</small></div>
<div><b class="num">0 / 90</b><small>正式回答</small></div></div></header>
<div class="selectors"><label>选择三家品牌<select id="brands"></select></label>
<label>选择开发题<select id="question"></select></label></div>
<section id="focus" aria-live="polite"><div class="row"><span id="stage" class="badge"></span>
<span class="badge">开发题草案</span></div>
<h2 id="prompt"></h2><p id="condition"></p><p id="limit"></p></section>
<div class="cards" id="cards"></div>
<p class="muted">只比对同一型号的已录字段，标题线索不计入。字段不符仍需人工核实。上方统计仅含本组合中有目标品牌的规格题，另外两题单列。三家同时吻合是选材参考，并非实验入选要求。</p>
<section class="panel" id="materials">
<div class="spread"><h2>准备核对提纲</h2><button id="exportBrief" class="primary">下载提纲 TXT</button></div>
<p class="muted">选择待核实的品牌，按当前问题整理所需信息。下载的提纲不含个人笔记，请在团队确认后自行使用。</p>
<div class="grid"><label>核对品牌<select id="owner"></select></label>
<label>跟进状态<select id="stageNote"></select></label></div>
<p id="advice"></p><div id="brief"></div>
<label>我的补证笔记 · 最多 280 字<textarea autocomplete="off" id="memo" rows="3" maxlength="280"
placeholder="例如，待核对地区和产品编号。请勿填写联系方式、密钥、全文、许可凭证或留出题。"></textarea></label>
<details><summary><span id="saved"></span> · 按品牌和题目切换</summary><ul id="tasks"></ul></details>
<div class="row"><button class="primary" id="save">导出补证笔记</button><button id="load">载入补证笔记</button>
<input hidden type="file" accept=".json" id="file"><small>关闭前请导出。文件仅用于本页续填，不会改变审核状态。</small></div>
<p id="status" role="status"></p></section>
<details class="panel"><summary>查看 13 类字段在各品牌中的分布</summary>
<p class="muted">表中为候选事实条数。同一品牌可有多个型号，0 表示尚未登记，无法据此判断产品是否支持该功能。</p>
<table aria-label="各品牌已登记字段"><thead><tr id="matrixHead"></tr></thead><tbody id="matrixBody"></tbody></table></details>
<details class="panel"><summary>还有哪些文字线索没有录成字段？</summary>
<p class="muted">在全部品牌的标题和已存摘录中查找蓝牙、有线、电池容量，每页每项最多列一处。请核对上下文和型号。以下位置从 1 开始，含首尾字符。</p>
<ul id="leads"></ul></details>
<footer>首轮计划为同业 3 家、9 个目标页、36 个背景页、18 道已审开发题、30 道独立留出题。正式三组共 90 个回答单元。本页不联网，不记录许可或签发实验任务。
<br>候选快照 <code id="version"></code> · 选材计算 <code>{canonical_hash(data)[:12]}</code></footer>
<noscript>离线选材需要 JavaScript。</noscript></main>
<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>"""

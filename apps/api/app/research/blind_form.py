"""Self-contained offline review form. Its sole input is the blinded projection."""

import base64
import hashlib
import json


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f1;color:#163f34;font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif}
main{max-width:1060px;margin:auto;padding:20px}
h1,h2,p{margin:0}h1{font-size:25px}h2{font-size:18px}
header,.bar,.line{display:flex;gap:10px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.line{justify-content:flex-start}
button,input,textarea,select{color:inherit;background:white;border:1px solid #c9d7cd;padding:9px;border-radius:8px;font:inherit;max-width:100%}
button,select,summary{cursor:pointer}button:hover{border-color:#237050}button:disabled{opacity:.55;cursor:default}
.primary{background:#10553f;color:white;border-color:transparent}
button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #a76b1a}
.bar{margin:15px 0;background:#e2efe6;padding:12px 16px;border-radius:12px}
section,details,.claim{background:white;border:1px solid #d8e1da;border-radius:12px;padding:16px;margin:12px 0;overflow-wrap:anywhere}
details{font-size:14px}summary{font-weight:600}
p{margin:6px 0}.hint,small{color:#50665d;font-size:14px}
#answer{white-space:pre-wrap;padding:10px 14px;background:#f1f6ef;border-left:4px solid #6ca17b;font-size:17px}
#answer::selection{background:#f3d495}
#study{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:15px;align-items:start}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.claim{background:#f6f8f5;padding:12px}
label{font-size:14px;font-weight:600}label input,label select,label textarea{font-weight:400}
.grid select,.claim input,#note{display:block;width:100%;margin-top:4px}
#note{resize:vertical}#info{color:#85421e;min-height:1.6em}#page{max-width:205px}#alias{width:122px}
.excerpt{padding:5px 0;border-bottom:1px solid #e2e9e4}
footer{padding:10px 0 30px}
@media(max-width:810px){main{padding:12px}#study{display:block}.grid{grid-template-columns:1fr 1fr}
section{padding:13px}.bar{padding:10px}.line{gap:7px}button,select{font-size:14px}#page{max-width:160px}}
"""

SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const spec = JSON.parse($("input").textContent), tasks = spec.tasks;
const names = {response:"回答方式",coverage:"满足问题要点",condition:"适用条件",conflict:"冲突处理"};
const blank = () => ({response:"",coverage:"",condition:"",conflict:"",note:"",claims:[]});
let rows = tasks.map(t => ({code:t.code,label:blank()})), pos=0, dirty=false;
const el = (tag,text,cls) => {
  const e=document.createElement(tag);
  if(text!==undefined) e.textContent=text;
  if(cls) e.className=cls;
  return e;
};
const exact = (x,keys) => x && typeof x==="object" && !Array.isArray(x) &&
  Object.keys(x).length===keys.length && keys.every(k=>Object.hasOwn(x,k));
const text = s => typeof s==="string" && s.length<=400 && !/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(s);
const alias = s => typeof s==="string" && s.length<=32 && /^[\p{L}\p{N}_.-]+$/u.test(s);
const choice = (v,set) => v==="" || set.includes(v);
function valid(t,l) {
  return exact(l,[...Object.keys(names),"claims","note"]) && text(l.note) &&
    Object.keys(names).every(k=>choice(l[k],spec.fields[k])) &&
    Array.isArray(l.claims) && l.claims.length<=16 && l.claims.every(c=>
      exact(c,["quote","fact","refs"]) && text(c.quote) && choice(c.fact,spec.support) &&
      exact(c.refs,Object.keys(t.references)) && Object.values(c.refs).every(v=>choice(v,spec.support)));
}
function complete(i) {
  const t=tasks[i], l=rows[i].label;
  if (!valid(t,l) || Object.keys(names).some(k=>!l[k]) || spec.adjudicate && !l.note.trim()) return false;
  if (l.response!=="具体作答") return !l.claims.length && l.coverage==="不适用" && l.condition==="不涉及";
  const quotes = new Set(l.claims.map(c=>c.quote));
  return l.coverage!=="不适用" && l.claims.length>0 && l.claims.length===quotes.size &&
    l.claims.every(c=>/[\p{L}\p{N}]/u.test(c.quote) && c.quote.trim()===c.quote && t.answer.includes(c.quote)
      && t.answer.indexOf(c.quote)===t.answer.lastIndexOf(c.quote)
      && c.fact && Object.values(c.refs).every(Boolean));
}
function update() {
  let n=0;
  tasks.forEach((t,i)=>{
    const done=complete(i);
    n+=Number(done);
    $("page").options[i].text=(done?"✓ ":"○ ")+(i+1)+" / "+tasks.length+"  "+t.code.slice(0,6);
  });
  $("progress").textContent="已填 "+n+" / "+tasks.length;
  $("save").textContent=n===tasks.length?"导出完整答卷":"导出草稿";
}
function changed(){dirty=true;$("info").textContent="当前修改尚未导出。";update();}
function dropdown(title,values,value,onchange) {
  const label=el("label",title);
  const s=el("select");
  s.add(new Option("请选择",""));
  for (const value of values) s.add(new Option(value,value));
  s.value=value;
  s.onchange=()=>{onchange(s.value); changed();};
  label.append(s);return label;
}
function claim(t,quote) {
  return {quote,fact:"",refs:Object.fromEntries(Object.keys(t.references).map(k=>[k,""]))};
}
function describe(l) {
  return Object.values(names).map((name,i)=>name+" · "+l[Object.keys(names)[i]]).join("，")+
    l.claims.map(c=>"　「"+c.quote+"」全库"+c.fact+
    Object.entries(c.refs).map(([k,v])=>" ["+k+"] "+v).join("")).join("");
}
function render() {
  const t=tasks[pos], l=rows[pos].label;
  $("page").selectedIndex=pos;
  $("prev").disabled=pos===0;
  $("next").disabled=pos===tasks.length-1;
  $("question").textContent=(t.scope?"【"+t.scope+"】":"")+t.question;
  $("answer").textContent=t.answer;
  $("references").replaceChildren();
  for (const [k,v] of Object.entries(t.references)) $("references").append(el("p","["+k+"] "+v));
  if (!Object.keys(t.references).length) $("references").textContent="此回答未列出引用。";
  $("opinions").replaceChildren();
  if (spec.adjudicate) {
    $("opinions").append(el("h2","两份独立意见"));
    for (const o of t.opinions) $("opinions").append(el("p",describe(o),"excerpt"));
  }
  const active=l.response==="具体作答";
  $("decisions").replaceChildren();
  for (const [k,title] of Object.entries(names)){
    const label=dropdown(title,spec.fields[k].filter(x=>!active || x!=="不适用"),l[k],value=>{
      if (k==="response") {
        if (active && value!==l.response && l.claims.length && !confirm("切换将清空本题已填主张，继续吗？")) {
          render();return;
        }
        if (value!==l.response) {
          l.claims=value==="具体作答"?[claim(t,t.answer)]:[];
          const na=value && value!=="具体作答";
          l.coverage=na?"不适用":"";
          l.condition=na?"不涉及":"";
        }
      }
      l[k]=value;
      if (k==="response") render();
    });
    label.lastChild.disabled=!active && ["coverage","condition"].includes(k);
    $("decisions").append(label);
  }
  $("claims").replaceChildren();
  $("more").hidden=!active;
  $("more").disabled=l.claims.length>=16;
  l.claims.forEach((c,i)=>{
    const box=el("div",undefined,"claim"), line=el("div",undefined,"line");
    const input=el("input");input.value=c.quote;input.maxLength=400;
    input.setAttribute("aria-label","主张 "+(i+1)+" 原文");
    input.placeholder="从回答正文中复制一段可核验主张";
    input.oninput=()=>{c.quote=input.value;changed();};
    const remove=el("button","删除");remove.disabled=l.claims.length===1;
    remove.onclick=()=>{l.claims.splice(i,1);render();changed();};
    line.append(el("b","主张 "+(i+1)),remove);
    const grid=el("div",undefined,"grid");
    grid.append(dropdown("全库依据",spec.support,c.fact,v=>c.fact=v));
    for (const key of Object.keys(t.references)) {
      grid.append(dropdown("仅看引用 ["+key+"]",spec.support,c.refs[key],v=>c.refs[key]=v));
    }
    box.append(line,input,grid);
    $("claims").append(box);
  });
  $("note").value=l.note;
  update();
}
function go(index) {pos=index;render();window.scrollTo(0,0);}
tasks.forEach(()=> $("page").add(new Option()));
$("title").textContent=spec.adjudicate?"回答分歧仲裁":"回答与引用独立复核";
$("noteLabel").textContent=spec.adjudicate?"仲裁理由（必填）":"判定依据或备注（选填）";
for(const line of spec.texts) $("library").append(el("p",line,"excerpt"));
$("prev").onclick=()=>go(pos-1);
$("next").onclick=()=>go(pos+1);
$("page").onchange=()=>go($("page").selectedIndex);
$("missing").onclick=()=>{
  const first=tasks.findIndex((t,i)=>!complete(i));
  if(first<0){$("info").textContent="已填完，请导出完整答卷。";return;}
  go(first);
  $("info").textContent="请补全判定、原文主张及所引各条依据。仲裁还需填写理由。";
};
$("more").onclick=()=>{rows[pos].label.claims.push(claim(tasks[pos],""));render();changed();};
$("alias").oninput=changed;
$("note").oninput=()=>{rows[pos].label.note=$("note").value;changed();};
$("save").onclick=()=>{
  const reviewer=$("alias").value.trim();
  if (!alias(reviewer)) {$("info").textContent="请填写 1–32 位代号，使用文字、数字、点、短横线或下划线。";return;}
  if (rows.some((r,i)=>!valid(tasks[i],r.label))) {$("info").textContent="请检查是否含有特殊控制字符。";return;}
  const out={version:spec.version,ticket:spec.ticket,reviewer,cursor:tasks[pos].code,rows};
  const a=el("a");a.download=(tasks.every((t,i)=>complete(i))?"review-":"draft-")+
    spec.ticket.slice(0,8)+"-"+Date.now()+".json";
  a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,2)],{type:"application/json"}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  dirty=false;$("info").textContent="关闭前请确认 JSON 下载完成。下次用同一份表继续。";
};
$("load").onclick=()=>$("file").click();
$("file").onchange=async e=>{
  const file=e.target.files[0];e.target.value="";
  if(!file) return;
  $("main").inert=true;
  try{
    if(file.size>4000000) throw Error();
    const data=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()));
    const index=tasks.findIndex(t=>t.code===data.cursor);
    if(!exact(data,["version","ticket","reviewer","cursor","rows"]) || data.version!==spec.version ||
       data.ticket!==spec.ticket || !alias(data.reviewer) || index<0 || !Array.isArray(data.rows) ||
       data.rows.length!==tasks.length || !data.rows.every((r,i)=>exact(r,["code","label"]) &&
          r.code===tasks[i].code && valid(tasks[i],r.label))) throw Error();
    if(dirty && !confirm("当前修改尚未导出，载入会替换本次内容。继续吗？"))return;
    rows=data.rows;$("alias").value=data.reviewer;dirty=false;go(index);
    $("info").textContent="已载入，请核对代号和进度。";
  }catch{$("info").textContent="导入失败，请选择本份任务导出的 JSON。";}
  finally{$("main").inert=false;}
};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
render();
"""


def _sha(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def render(packet):
    raw = json.dumps(packet, separators=(",", ":")).replace("<", r"\u003c").replace(">", r"\u003e")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{_sha(SCRIPT)}';
style-src 'sha256-{_sha(CSS)}'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 餐饮回答核对</title><style>{CSS}</style></head>
<body><main id="main"><header>
<h1 id="title"></h1><div class="line">
<label>本人代号 <input id="alias" maxlength="32" autocomplete="off"></label>
<button id="load">载入答卷</button><input id="file" type="file" accept=".json" hidden>
<button id="save" class="primary">导出草稿</button></div></header>
<p class="hint">虚构餐饮开发样本 · 独立填写，勿参考他人意见或已有报告。仅在本机处理，关闭前请导出。</p>
<details><summary>首次填写请展开判定说明</summary>
<p>只根据题目、回答正文和本表原文判断。先看完整资料，再单独核对回答实际列出的每条引用。不要猜测其他来源。</p>
<p>有具体断言或建议就选「具体作答」。仅明确说不知道、无资料或无法回答选「明确拒答」。只重复问题或承诺会查，选「未实答」。</p>
<p>具体作答要核对所有问题要点，检查商家、日期、位置、对象和例外条件。有相互冲突的相关原文时，回答应并列保留，不宜自行裁决。拒答也要判定有无遗漏相关冲突。</p>
<p>选「具体作答」后，第一条主张先带入整个回答。若有多条断言，请保留其中一段并逐条添加其他原文片段。每段必须可在回答正文中唯一定位，不能重复。请勿漏掉负面断言。</p>
<p>全库依据按全部原文判定。每个引用只看其对应原句。能证明整条主张选「充分支持」，仅支持部分内容选「部分支持」，无相关信息选「无依据」，明确相反选「矛盾」。证据歧义无法判断选「难判」。</p>
<p>尽量注明理由或原文短句，不写姓名与联系方式。导出草稿后可在同一文件续做。确认全部完成后导出完整答卷。</p></details>
<div class="bar"><div class="line"><button id="prev">上一项</button><select id="page" aria-label="任务序号"></select>
<button id="next">下一项</button></div><div class="line"><b id="progress"></b><button id="missing">定位未填项</button></div></div>
<p id="info" role="status"></p><div id="study"><div>
<section><small>问题</small><h2 id="question"></h2><p class="hint">回答正文</p><p id="answer"></p>
<p class="hint">回答列出的引用 · 沿用原序号</p><div id="references"></div><div id="opinions"></div></section>
<details id="library"><summary>完整资料 · 点击对照全部原文</summary></details></div>
<section><div class="grid" id="decisions"></div><div id="claims"></div>
<button id="more" hidden>添加主张</button>
<p><label for="note" id="noteLabel"></label><input id="note" maxlength="400" autocomplete="off"></p>
<small>填写后点「下一项」。暂时离开请先点顶部导出按钮。</small></section></div>
<noscript>本地复核表需要 JavaScript。</noscript></main>
<script type="application/json" id="input">{raw}</script><script>{SCRIPT}</script></body></html>"""

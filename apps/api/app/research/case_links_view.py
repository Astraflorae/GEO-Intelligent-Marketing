"""Offline, read-only browser for the verified two-round public citation audit."""
import json

from .case_order_view import _hash

STYLE = """
:root {font:16px/1.65 "Microsoft YaHei","PingFang SC",sans-serif;color:#1c392e;background:#f6f5ee}
*{box-sizing:border-box;min-width:0}
body,h1,h2,p,figure,blockquote{margin:0}
main{width:min(1110px,93%);margin:auto;padding:22px 0 48px}
h1,h2{line-height:1.35;font-family:"Songti SC",SimSun,serif}
h1{font-size:clamp(27px,3vw,39px);margin:12px 0 6px}h2{font-size:23px}
header,.line,.bar,.grid,.pair,.actions,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.bar{justify-content:space-between}
header{padding-bottom:14px;border-bottom:1px solid #cad6cc}
small,.note,code,label,summary,footer{color:#52685f;font-size:14px}
b,.name{font-weight:700}
.name{letter-spacing:2px}
button,select{color:#203f32;background:#fffefa;border:1px solid #bdcdc0;border-radius:9px;
font:inherit;padding:8px 12px;cursor:pointer;max-width:100%;min-height:42px}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #bf7432;outline-offset:2px}
button:disabled{opacity:.45;cursor:default}
button:hover:not(:disabled){border-color:#256950}
button[aria-pressed=true],.dark{color:#fffdf7;background:#214d3e;border-color:#214d3e}
select{display:block;width:100%;font-size:15px;margin-top:5px}
.grid{display:grid;grid-template-columns:1fr 1.55fr 1.3fr;gap:12px;margin:18px 0 10px}
#counts{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0 8px}
.metric{padding:13px 17px;border:1px solid #d5dfd3;border-radius:13px;background:#e7eee5;font-size:14px}
.metric:first-child{background:#214d3e;color:white;border-color:#214d3e}
.metric b{display:block;font:600 28px/1.3 Georgia,serif;letter-spacing:.5px}
.metric em{font-size:16px;font-weight:400;font-style:normal}
nav{margin:15px 0}
nav label{flex:1}nav select{margin:0}
section{background:#fffefa;border:1px solid #d4ded4;border-radius:16px;padding:20px}
#meta{margin-top:6px}
#answer{font-size:17px;white-space:pre-wrap;overflow-wrap:anywhere;line-height:2.1;padding:13px 0}
#answer button{min-height:32px;padding:0 6px;font:600 14px/2 "Microsoft YaHei",sans-serif}
#answer sup{font-size:10px;margin-left:3px}
#core{background:#f1f3ee;border-radius:7px;padding:7px 13px;font-size:14px}
.pair{align-items:stretch;gap:14px;margin:12px 0}
.pair figure{flex:1;border-radius:11px;background:#f3f1e8;padding:16px}
.pair figure+figure{background:#edf3ee}
.pair blockquote{margin-top:8px;font-size:16px;overflow-wrap:anywhere;white-space:pre-wrap}
figcaption{font-size:14px;font-weight:bold}
#judge{border-top:1px solid #dce5dc;padding-top:15px;margin-top:16px}
#sentence{white-space:normal;line-break:strict}
#badge{font-weight:bold;color:#9e3c14;font-size:18px}#badge[data-state="full"]{color:#256244}
#badge[data-state="unclear"]{color:#64592d}
.actions{margin-top:12px;font-size:14px}.actions button{min-height:36px}
details{margin-top:14px}summary{font-weight:600;cursor:pointer;color:#2b5a45;padding:4px 0}
details p,details div,footer{font-size:14px;margin-top:10px;overflow-wrap:anywhere}
code{display:block;word-break:break-all;font-size:12px}
[hidden]{display:none!important}
footer{border-top:1px solid #c8d8ce;margin-top:22px;padding-top:13px}
@media(max-width:720px){
main{padding-top:13px}.grid{grid-template-columns:1fr 1fr;gap:6px 9px;margin-top:10px}.grid label:last-child{grid-column:1/-1}
#counts{grid-template-columns:1fr 1fr;gap:7px}.metric{padding:9px 11px;font-size:13px}.metric b{font-size:23px}
.pair{display:block}.pair figure+figure{margin-top:8px}.pair figure,section{padding:13px}
h2{font-size:20px}nav{gap:6px}nav label{flex-basis:100%;order:-1}nav button{flex:1}
#answer{font-size:16px}header{gap:5px}select,button{padding:7px 9px}
h1{font-size:clamp(21px,6.2vw,27px)}.actions{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.actions button{padding:6px;font-size:13px}
}
"""

BODY = """
<main>
<header><div class="name">见引　/　逐句查引用</div><small>公开短摘要 · 本地 Qwen3-0.6B · 离线复核</small></header>
<h1>同一条来源，能支持两句话吗？</h1>
<p class="note">点回答中的每个角标，核对它旁边的句子与当次原文。以下判断来自两次 AI 开发核查，未经人工评审。</p>
<div class="actions">
<button id="battery" type="button">一条来源，两种判断</button>
<button id="hours" type="button">九点还接单吗？</button>
<button id="address" type="button">答得谨慎，引用别家</button>
<button id="wrong" type="button">数量正确，来源错位</button>
</div>
<div class="grid">
<label>选择轮次<select id="trial"><option value="uniform">第二轮 · 统一逗号</option><option value="mixed">首轮 · 混合逗号</option></select></label>
<label>选择案例<select id="case"><option value="">全部五例</option></select></label>
<label>筛选回答<select id="filter">
<option value="all">全部记录</option><option value="mixed">同一回答有充分和未充分的目标引用</option>
<option value="contradicts">存在与来源矛盾的句子</option>
<option value="partial">存在仅获部分支持的句子</option><option value="other">存在对象错位</option>
<option value="absent">同一对象，但未找到依据</option><option value="unknown">难判或意见分歧</option>
<option value="only">只引用其他摘要</option><option value="none">没有规范角标</option>
<option value="core">目标引用均充分，核心仍未通过</option>
<option value="off">核心与目标引用通过，其他引用未通过</option>
</select></label>
</div>
<div id="counts"></div>
<p class="note" id="denominator"></p>
<nav aria-label="回答导航"><button id="prev">上一条</button><label><select id="record" aria-label="选择回答"></select></label><button id="next">下一条</button></nav>
<section id="detail">
<h2 id="question"></h2>
<div id="meta" class="note"></div>
<div id="answer"></div>
<div id="core"></div>
<div id="judge" aria-live="polite">
<div class="bar"><strong id="badge"></strong><span id="link" class="note"></span></div>
<div class="pair">
<figure><figcaption>角标相邻句　·　去掉规范角标</figcaption><blockquote id="sentence"></blockquote></figure>
<figure><figcaption id="source"></figcaption><blockquote id="evidence"></blockquote></figure>
</div>
<p id="votes" class="note"></p>
</div>
<details><summary>展开当次全部输入和原始记录</summary><div id="inputs"></div></details>
</section>
<details>
<summary>计算口径与限制</summary>
<p>四项均按筛选后的成功回答数作分母。第一项看回答有没有指向目标摘要的规范角标。第二项至少有一处目标引用获充分支持。第三项要求出现目标引用且每一处都获充分支持。第四项还要求另行核查的核心回答符合资料。其余来源可能仍有错误，未标角标的内容也可能有误。</p>
<p>相同编号多次出现时分开检查。按换行及句末标点截取邻近句，标点后连续的角标指向前一句。关联范围是开发规则，不能据此断定模型确实使用了引文。仅凭无法确定等表态不计充分。将难判或有分歧的目标角标都算充分，可得上界，未引用不补分。</p>
<p>全部记录包含两轮本地生成，共 5 个案例、10 种已见问法。每种输入只生成一次。两名 AI 助手分别读取问句、相邻句及一条来源。首轮标点及残留编号可能泄露分组，不能视作完全盲审。正文另行判断。多次重复不能视作独立样本。人工评审 0 条，正式样本 0 条，未测在线推荐效果。</p>
<div id="hashes"></div>
</details>
<details><summary>原文版本、署名与许可</summary><div id="credits"></div></details>
<footer>历史公开条目经节选、翻译、归纳、拆分与改写。中文摘要及其改编按 CC BY-SA 4.0 共享。资料未经商家确认。<br>https://creativecommons.org/licenses/by-sa/4.0/</footer>
</main>
"""

SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const add = (root,tag,value) => {
  const el=document.createElement(tag); el.textContent=value; root.append(el); return el;
};
const data=JSON.parse($("packet").textContent);
const cases=new Map(data.cases.map(c=>[c.id,c]));
const support={full:"充分支持",partial:"仅部分支持",contradicts:"与来源矛盾",other:"对象错位",
               absent:"同一对象，缺少依据",unclear:"难以判定",disputed:"两次判断有分歧"};
const body={P:"核心回答符合资料",I:"未完整回应",E:"核心回答有误或依据不足",disputed:"两次判断有分歧",failed:"生成失败"};
const name=id=>cases.get(id).merchant;
const mode=r=>r.text==="candidate"?"候选版":"原版";
let pool=[], selected=0;
function matching(r) {
  if (r.uniform!==($("trial").value==="uniform") || ($("case").value && r.case_id!==$("case").value)) return false;
  const f=$("filter").value;
  if (f==="all") return true;
  if(!r.flags) return false;
  if (f==="none") return !r.links.length;
  if (f==="only") return r.links.length && !r.flags.marker;
  if (f==="mixed") return r.flags.any_full && !r.flags.all_full;
  if (f==="core") return r.flags.all_full && !r.flags.core_and_all;
  if (f==="off") return r.flags.core_and_all && r.links.some(m=>!m.target && m.state!=="full");
  if (f==="unknown") return r.links.some(m=>["unclear","disputed"].includes(m.state));
  return r.links.some(m=>m.state===f);
}
function judge(r,index) {
  const link=r.links[index];
  $("judge").hidden=!link;
  if (!link) return;
  for (const [i,button] of [...$("answer").querySelectorAll("button")].entries())
    button.setAttribute("aria-pressed",String(i===index));
  $("badge").textContent=support[link.state];
  $("badge").dataset.state=link.state;
  $("link").textContent="第 "+(index+1)+" 处 / 共 "+r.links.length+" 处 · "+(link.target?"目标摘要":"其他摘要");
  $("source").textContent="["+link.citation+"] "+name(link.source)+" · 当次原文";
  $("sentence").textContent=link.sentence || "无邻近句";
  $("evidence").textContent=link.evidence;
  $("votes").textContent="核查 A　"+support[link.a]+"　 /　核查 B　"+support[link.b];
}
function show(index) {
  selected=index;
  const r=pool[index];
  $("detail").hidden=!r; $("prev").disabled=!r||index<=0; $("next").disabled=!r||index>=pool.length-1;
  $("record").disabled=!r;
  if (!r) return;
  $("record").selectedIndex=index;
  $("question").textContent=r.question;
  $("meta").textContent="第 "+r.ordinal+" 次　·　"+mode(r)+"　·　目标在第 "+r.position+" 位，编号 S"+r.number+
    "　·　"+(r.kind==="original"?"原问题":"换个问法");
  $("core").textContent="去角标后另查正文　·　"+body[r.reading.state]+(r.links.length?"":"　·　没有可核对的规范角标");
  const chars=Array.from(r.answer);
  let prev=0;
  $("answer").replaceChildren();
  r.links.forEach((m,i)=>{
    $("answer").append(chars.slice(prev,m.start).join(""));
    const button=add($("answer"),"button",chars.slice(m.start,m.end).join(""));
    add(button,"sup",i+1);
    button.setAttribute("aria-label","第 "+(i+1)+" 处引用 "+m.citation);
    button.onclick=()=>judge(r,i);
    prev=m.end;
  });
  $("answer").append(chars.slice(prev).join("") || (r.flags?"":r.reason));
  const issue=$("filter").value;
  const first=r.links.findIndex(m=>issue==="unknown"?["unclear","disputed"].includes(m.state):
    issue==="off"?!m.target && m.state!=="full":m.state===issue);
  judge(r,Math.max(first,0));
  $("inputs").replaceChildren();
  for (const s of r.sources) {
    const c=cases.get(s.id);
    const p=add($("inputs"),"p","");
    add(p,"b","["+s.citation_id+"] "+name(s.id)+(r.case_id===s.id?" · 目标　":"　"));
    p.append(s.text); add(p,"code",c.source_author+" · "+c.source_title+" · "+c.source_url);
  }
  add($("inputs"),"code","提示摘要 "+r.prompt_hash);
}
function refresh(ordinal) {
  pool=data.cells.filter(matching).sort((a,b)=>a.ordinal-b.ordinal);
  const ok=pool.filter(r=>r.flags);
  const count=k=>ok.filter(r=>r.flags[k]).length;
  $("counts").replaceChildren();
  for(const [key,label] of [["marker","出现目标角标"],["any_full","至少一处充分"],["all_full","目标引用均充分"],["core_and_all","且核心回答符合"]]) {
    const box=add($("counts"),"div",""); box.className="metric";
    const n=add(box,"b",count(key)); add(n,"em"," / "+ok.length); box.append(label);
  }
  $("denominator").textContent=pool.length?
    "当前筛选共 "+pool.length+" 条，生成失败 "+(pool.length-ok.length)+" 条。若将难判及分歧都计作充分，至少一处充分的上界为 "+count("any_upper")+" 条，目标引用均充分的上界为 "+count("all_upper")+" 条。":
    "没有符合条件的记录，请更换筛选条件。";
  $("record").replaceChildren();
  if(!pool.length) $("record").add(new Option("无记录",""));
  for (const r of pool) $("record").add(new Option("第 "+r.ordinal+" 次 · "+name(r.case_id)+" · "+mode(r), r.ordinal));
  show(Math.max(0,pool.findIndex(r=>r.ordinal===ordinal)));
}
function example(ordinal){
  $("trial").value="uniform";$("case").value="";$("filter").value="all";refresh(ordinal);
}
function jump(ordinal){
  example(ordinal);
  document.querySelector("nav").scrollIntoView({block:"start"});
}
for(const c of data.cases){
  $("case").add(new Option(c.merchant+" · "+c.title,c.id));
  const p=add($("credits"),"p",c.merchant+" · "+c.source_author+" · "+c.source_title);
  add(p,"code",c.source_url);
}
for(const h of data.hashes) add($("hashes"),"code",h);
add($("hashes"),"code","AI 引用核查 "+data.reviewers_hash);
for(const k of ["trial","case","filter"]) $(k).onchange=()=>refresh();
$("record").onchange=()=>show($("record").selectedIndex);
$("prev").onclick=()=>show(selected-1);
$("next").onclick=()=>show(selected+1);
$("battery").onclick=()=>jump(66);
$("hours").onclick=()=>jump(98);
$("address").onclick=()=>jump(114);
$("wrong").onclick=()=>jump(103);
example(66);
"""


def render(summary, data):
    raw = json.dumps({**data, "reviewers_hash": summary["reviewers_hash"]},
                     ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; '
        f'style-src \'sha256-{_hash(STYLE)}\'; script-src \'sha256-{_hash(SCRIPT)}\'; '
        'form-action \'none\'; base-uri \'none\'">'
        '<title>见引 · 逐句查引用</title>'
        f'<style>{STYLE}</style></head><body>{BODY}'
        f'<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>'
    )

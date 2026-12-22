"""Standalone reader for verified, attributed open-summary development runs."""
import base64
from hashlib import sha256
import json


STYLE = """
:root{--ink:#193833;--dim:#4d665f;--green:#106356;--line:#cbdad3;--mint:#dcf0e9;--ochre:#8c4510}
*{box-sizing:border-box;min-width:0}
body{margin:0;color:var(--ink);background:#f6f8f4;font:16px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:1140px;margin:auto;padding:20px 32px 32px}
h1,h2,h3,p,ol{margin:0}h1{font-size:clamp(24px,3vw,34px);line-height:1.4;margin:20px 0 4px}
h2{font-size:21px;line-height:1.45}h3{font-size:17px}
small,.note,footer,summary{font-size:14px;color:var(--dim)}
summary,button,select{cursor:pointer}
button,select{font:inherit;color:inherit;border:0;background:none}
select{width:100%;display:block;margin-top:4px;background:white;border:1px solid #9db7ae;border-radius:8px;height:44px;
padding:0 8px;font-weight:500;font-size:16px}
select:disabled{color:var(--dim);opacity:1;background:#e8efeb;cursor:default}
:focus-visible{outline:3px solid #ae5d1d;outline-offset:2px}
nav,.row{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;justify-content:space-between}
nav{border-bottom:1px solid var(--line);padding-bottom:12px;font-size:14px;color:var(--dim)}
nav strong{font-size:20px;color:var(--green);letter-spacing:.1em;margin-right:12px}
.filters{display:grid;grid-template-columns:2fr 1fr 1fr 1.45fr;gap:14px;margin:18px 0}
label{font-size:14px;font-weight:600}
.sheet{border:1px solid var(--line);background:white;border-radius:16px;overflow:hidden}
header{padding:18px 24px;background:#173f39;color:white}
header small{display:block;color:#c6dfd6;margin-bottom:4px}
.body{display:grid;grid-template-columns:minmax(312px,38%) 1fr}
aside,article{padding:22px 24px}
aside{border-right:1px solid var(--line);background:#f9fcfa}
table{width:calc(100% + 10px);margin:6px -5px;border-spacing:5px;table-layout:fixed;font-size:14px}
th{font-weight:500;color:var(--dim);padding:0}
thead th:first-child{width:55px}
td{padding:0}td button{border-radius:9px;width:100%;min-height:58px;font-size:14px;font-weight:600;
background:#edf0ef;color:#465c56;padding:4px;border:2px solid transparent}
td .hit{background:var(--mint);color:#105448}
td .failed,.warn{background:#fff0dc;color:var(--ochre)}
td button:hover{border-color:var(--green)}
td button[aria-pressed=true]{outline:2px solid var(--green);outline-offset:0;border-color:white}
#count{font-size:14px;color:var(--dim);margin-top:4px}
.caution{border-top:1px solid var(--line);padding-top:15px;margin-top:18px}
.caution p{margin-top:5px;font-size:15px}
#result{font-size:14px;color:var(--dim);margin-top:4px}
#answer{font-size:18px;line-height:1.8;margin:12px 0;white-space:pre-wrap}
#reading{margin:10px 0 4px;border-left:3px solid var(--green);background:#eff7f4;padding:8px 12px;font-size:14px}
#reading[data-state="E"],#reading[data-state="disputed"]{border-color:#a75513;background:#fff5e6}
.citation{font:600 15px/1.55 Consolas,monospace;color:var(--green);border-radius:5px;
padding:1px 5px;margin:0 2px;background:var(--mint);text-decoration:underline;text-underline-offset:3px}
.citation:hover{background:#bddece}
.warn{padding:6px 10px;font-size:14px;border-radius:6px}
.refs{padding-top:18px;margin-top:18px;border-top:1px solid var(--line)}
ol{list-style:none;padding:0}
li{margin-top:12px;padding-left:12px;border-left:3px solid var(--line);scroll-margin:15px}
li.target{border-color:var(--green)}
li:focus{outline:2px solid var(--green);outline-offset:4px;background:#f2faf7}
li strong{font-size:15px}li b{color:var(--green);font-size:14px}
li p{margin:3px 0;white-space:pre-wrap}
summary{font-size:13px;line-height:1.9}summary:hover{color:var(--green);text-decoration:underline}
code{font-family:Consolas,monospace;font-size:13px;display:block;user-select:all;overflow-wrap:anywhere}
footer{margin-top:15px}footer details{margin-top:6px}
footer details p{margin:5px 0}
@media(max-width:830px){
 main{padding:14px}.filters{grid-template-columns:1fr 1fr;gap:10px}
 .filters label:first-child{grid-column:1/-1}
 .filters label:last-child{grid-column:1/-1}
 .body{grid-template-columns:1fr}aside,article,header{padding:16px}
 aside{border-right:0;border-bottom:1px solid var(--line)}
 td button{min-height:44px;padding:2px}
 h1{margin-top:14px}h2{font-size:19px}#answer{font-size:17px}
 .caution{margin-top:11px;padding-top:10px}.caution p{font-size:14px}
}
"""


BODY = """
<main>
<nav><span><strong>见引</strong>公开资料复测</span><span>本机开发试验 · 离线快照</span></nav>
<h1>摘要换个位置，引用会变吗？</h1>
<p class="note">选一个格子，查看当次回答和来源。目标角标只说明回答里出现了对应编号，是否支持主张还需逐句核对。</p>
<div class="filters">
<label>案例<select id="case"></select></label>
<label>问法<select id="kind"><option value="original">原问题</option><option value="paraphrase">换个问法</option></select></label>
<label>目标摘要<select id="version"></select></label>
<label>逗号处理<select id="round">
<option value="uniform">第二轮 · 全部半角</option><option value="mixed">首轮 · 目标用全角</option>
</select></label>
</div>
<section class="sheet">
<header><small id="topic"></small><h2 id="question"></h2></header>
<div class="body">
<aside>
<h3>目标摘要的位置与编号</h3>
<p class="note">行是输入顺序，列是角标编号。每格记录目标角标是否出现。</p>
<table id="grid" aria-label="按目标摘要输入位置与编号选择回答"></table>
<p id="count"></p>
<div class="caution"><strong>核对要点</strong><p id="limit"></p></div>
</aside>
<article>
<div aria-live="polite">
<div class="row"><h3 id="picked"></h3><small id="ordinal"></small></div>
<p id="result"></p>
</div>
<p id="answer"></p>
<p id="unmapped" class="warn" hidden></p>
<div id="reading" hidden><strong id="judgment"></strong>
<details><summary>两次 AI 核对的依据与局限</summary><p id="opinions"></p>
<p>核对时去掉角标，只判断回答有没有依据地解决顾客的核心问题。两次判断不同就保留分歧。这里没有人工盲审，也没有逐句判断引用能否支持主张。</p>
</details></div>
<small id="usage"></small>
<div class="row refs"><h3 id="sourceHeading"></h3><small id="sourceHint"></small></div>
<ol id="sources"></ol>
</article>
</div>
</section>
<footer>
<p>本机 Qwen3-0.6B Q8_0，每格一次生成。多次排列共用同一问题，不能当作独立样本。历史摘要未经商家确认，结果不代表平台曝光或商业效果。</p>
<p>中文摘要经过节选、翻译、归纳和改写，按 CC BY-SA 4.0 提供。每条来源可展开查看署名与版本网址。</p>
<details><summary>查看许可、实验设置与运行摘要</summary>
<code>https://creativecommons.org/licenses/by-sa/4.0/</code>
<p>来源为 Wikivoyage 和 Wikipedia 贡献者。候选版仅改写目标摘要。为检查标点差异，首轮仅保留目标摘要的全角逗号，第二轮统一为半角。</p>
<p>温度 0，种子 1847。每题使用同一组检索结果。移动目标时保留其余摘要的相对顺序，分配目标编号后将其余编号依次分给其他摘要。</p>
<p>只认方括号中以 S 开头并紧跟正整数的角标，例如 [S1]。一条回答可以同时引用多个来源。失败记录保留在表内，不计入有效回答。</p>
<div id="hashes"></div>
</details>
</footer>
</main>
"""


SCRIPT = r"""
"use strict";
const $=id=>document.getElementById(id);
const {cases,cells,hashes}=JSON.parse($("packet").textContent);
const byId=new Map(cases.map(c=>[c.id,c]));
function add(parent,tag,text,cls=""){
  const el=document.createElement(tag);
  if(text!==undefined)el.textContent=text;
  el.className=cls;
  parent.append(el);
  return el;
}
let position=1, number=1;
function detail(cell){
  const ok=cell.status==="succeeded";
  const verdict={P:"核心回答符合摘要",E:"核心回答有误或依据不足",I:"核心回答不完整",disputed:"两次判断有分歧"};
  const review=cell.reading;
  $("reading").hidden=!ok || !review;
  if(ok && review){
    $("reading").dataset.state=review.state;
    $("judgment").textContent="AI 核对 · "+verdict[review.state];
    $("opinions").textContent="A　"+verdict[review.a]+"　/　B　"+verdict[review.b];
  }
  $("picked").textContent="第 "+cell.position+" 位 · 目标编号 S"+cell.number;
  $("ordinal").textContent=(cell.uniform?"第二轮":"首轮")+" · 第 "+cell.ordinal+" 次";
  $("result").textContent=!ok?"没有有效回答":cell.target_marker?
    (cell.other_marker?"含目标和其他来源的角标":"含目标角标"):
    (cell.other_marker?"含其他来源的角标，未出现目标角标":"没有匹配到已提供来源的角标");
  $("sourceHeading").textContent=ok?"当次输入的摘要":"原计划输入的摘要";
  $("sourceHint").textContent=ok && (cell.target_marker || cell.other_marker)?"点回答中的角标定位来源":"";
  const u=cell.usage;
  $("usage").textContent="输入 "+(u.input_tokens??"—")+" 词元 · 输出 "+(u.output_tokens??"—")+
    " 词元 · 用时 "+(u.latency_ms==null?"—":(u.latency_ms/1000).toFixed(2))+" 秒";
  const list=$("sources"), refs=new Map();
  list.replaceChildren();
  cell.sources.forEach((s,i)=>{
    const c=byId.get(s.id), target=s.id===cell.case_id;
    const entry=add(list,"li",undefined,target?"target":"");
    entry.tabIndex=-1;
    refs.set(s.citation_id,entry);
    add(entry,"strong","第 "+(i+1)+" 位 · ["+s.citation_id+"] "+c.merchant);
    if(target)add(entry,"b","　目标");
    add(entry,"p",s.text);
    const info=add(entry,"details");
    add(info,"summary",c.source_author+" · 来源与改编");
    add(info,"small",c.source_title+" · CC BY-SA 4.0");
    add(info,"code",c.source_url);
    add(info,"small",target && cell.text==="candidate"?"候选改写　"+c.reason:
      "历史条目的中文节选、翻译与归纳。");
  });
  const answer=$("answer");
  answer.replaceChildren();
  if(!ok){
    answer.textContent=cell.status+" · "+cell.reason;
  }else{
    for(const fragment of cell.answer.split(/(\[S[1-9][0-9]*\])/)){
      const id=fragment.slice(1,-1);
      if(/^\[S[1-9][0-9]*\]$/.test(fragment) && refs.has(id)){
        const link=add(answer,"button",fragment,"citation");
        link.title="定位 "+id+" 的当次来源";
        link.onclick=()=>{
          const entry=refs.get(id);
          entry.querySelector("details").open=true;
          entry.focus({preventScroll:true});
          entry.scrollIntoView({block:"nearest"});
        };
      }else answer.append(fragment);
    }
  }
  $("unmapped").hidden=!ok || !cell.unmapped.length;
  $("unmapped").textContent="当次输入没有提供这些编号　"+cell.unmapped.join("、");
}
function update(){
  const c=byId.get($("case").value);
  const visible=cells.filter(x=>x.case_id===c.id && x.kind===$("kind").value &&
    x.text===$("version").value && x.uniform===($("round").value==="uniform"));
  $("topic").textContent=c.industry+"　/　"+c.merchant+" · "+c.title;
  $("question").textContent=visible[0].question;
  $("limit").textContent=c.limitation;
  const n=visible[0].sources.length;
  const grid=$("grid");
  grid.replaceChildren();
  const top=grid.createTHead().insertRow();
  add(top,"th","位置");
  for(let k=1;k<=n;k++)add(top,"th","S"+k).scope="col";
  const body=grid.createTBody();
  const valid=visible.filter(x=>x.status==="succeeded");
  const hits=valid.filter(x=>x.target_marker).length;
  $("count").textContent="含目标角标 "+hits+" 条，回答有效 "+valid.length+" / "+visible.length+" 条。";
  for(let p=1;p<=n;p++){
    const row=body.insertRow();
    add(row,"th","第 "+p+" 位").scope="row";
    for(let k=1;k<=n;k++){
      const cell=visible.find(x=>x.position===p && x.number===k);
      const ok=cell.status==="succeeded";
      const label=!ok?"失败":cell.target_marker?"含目标":"无目标";
      const btn=add(row.insertCell(),"button",label,!ok?"failed":cell.target_marker?"hit":"");
      btn.setAttribute("aria-label","第 "+p+" 位，编号 S"+k+"，"+label+(ok?"角标":""));
      btn.setAttribute("aria-pressed",p===position && k===number?"true":"false");
      btn.onclick=()=>{
        position=p;number=k;
        grid.querySelector('[aria-pressed="true"]').setAttribute("aria-pressed","false");
        btn.setAttribute("aria-pressed","true");
        detail(cell);
      };
      if(p===position && k===number)detail(cell);
    }
  }
}
function changeCase(){
  position=number=1;
  const c=byId.get($("case").value), enabled=c.original!==c.candidate;
  $("version").replaceChildren(new Option(enabled?"原版":"保留原版","original"));
  if(enabled)$("version").add(new Option("候选版","candidate"));
  $("version").disabled=!enabled;
  update();
}
for(const c of cases)$("case").add(new Option(c.merchant+" · "+c.title,c.id));
hashes.forEach((hash,i)=>{
  add($("hashes"),"small",i?"第二轮":"首轮");
  add($("hashes"),"code",hash);
});
$("case").value="seafood-branches";
$("case").onchange=changeCase;
for(const key of ["kind","version","round"])$(key).onchange=update;
changeCase();
"""


def _hash(value):
    return base64.b64encode(sha256(value.encode("utf8")).digest()).decode("ascii")


def render(data):
    """Embed only a verified public study. Source URLs remain plain, selectable text."""
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; '
        f'style-src \'sha256-{_hash(STYLE)}\'; script-src \'sha256-{_hash(SCRIPT)}\'; '
        'form-action \'none\'; base-uri \'none\'">'
        '<title>见引 · 位置与角标复测</title>'
        f'<style>{STYLE}</style></head><body>{BODY}'
        f'<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>'
    )

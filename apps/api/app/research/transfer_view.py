"""Standalone paired case explorer. User-controlled strings enter the DOM only via textContent."""
import json


def render(report):
    data = json.dumps(report, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    return PAGE.replace("__DATA__", data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"))


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>见引 · 新题诊断对照</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,'Microsoft YaHei',sans-serif;color:#132e35;background:#f4f6f2}
main,header>div{max-width:1160px;padding:0 24px;margin:auto}header{padding:26px 0 30px;background:#103841;color:#f6f9f7}
header small{letter-spacing:.1em;color:#9ee7ca}h1,h2,h3,p{margin:0}h1{font-size:clamp(23px,4vw,38px);margin:10px 0}h2{font-size:21px}
header p{color:#d2e7e4}small,.note{font-size:14px;color:#496267}main{padding-bottom:42px}
nav,.filters,.compare,.grid{display:grid;gap:14px}nav,.compare{grid-template-columns:repeat(3,minmax(0,1fr))}
nav{margin:18px 0 8px}.filters{grid-template-columns:1fr 1.8fr 1.15fr 1.2fr;margin:18px 0}
section,.card,nav div{border:1px solid #d6e1da;background:white;border-radius:13px;padding:16px 19px}
nav b{display:block;font-size:clamp(24px,4vw,32px);font-variant-numeric:tabular-nums;line-height:1.4;color:#124744}
select,button{color:inherit;background:white;border-radius:8px;border:1px solid #b7cbc2;font:inherit;cursor:pointer;padding:9px 12px;max-width:100%}
select{width:100%;display:block;margin-top:5px;font-size:16px}label{font-size:14px;min-width:0}button{color:#126055;font-weight:600}
button:hover{background:#e4f4ee}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #298a90;outline-offset:3px}
section{margin-top:15px}section p{margin-top:7px}.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px 0}
#condition{font-weight:bold;color:#165b53;margin-right:auto}.compare{margin:15px 0}.card{border-top:4px solid #65858b;min-width:0}
.card[data-grade=correct]{border-top-color:#188066}.card[data-grade=miss]{border-top-color:#c46339}.card:last-child{background:#f9faf4}
.card h3{font-size:16px;margin-bottom:7px}.card b{font-size:21px}.card p{font-size:15px}.card small{display:block;margin-top:7px}
#answer{color:#294e54}.tag{font-size:14px;display:inline-block;margin:3px 5px 3px 0;padding:2px 8px;color:#32535a;background:#e9eff0;border-radius:5px}
.good{color:#125749;background:#d7f2e5}.miss{color:#903d16;background:#fbe9d8}.grid{grid-template-columns:1fr 1fr;gap:12px;margin-top:15px}
article{padding:13px 15px;overflow-wrap:anywhere;background:#f6f8f7;border-radius:9px}article[data-required=true]{background:#edf8f3;border:1px solid #b8dbca}
article summary{font-size:14px;margin-top:9px}details{margin:15px 0 2px}summary{cursor:pointer;font-weight:600}article details{margin:0}
details p{font-size:15px}.table{overflow-x:auto}table{border-collapse:collapse;font-size:15px;width:100%}th,td{text-align:right;padding:8px 6px;white-space:nowrap;border-bottom:1px solid #e1e8e5}
th:first-child,td:first-child{text-align:left}tr[data-current=true]{background:#e6f3ed}td button{border:0;background:transparent;padding:6px}
@media(max-width:790px){.compare,.grid{grid-template-columns:1fr}.filters{grid-template-columns:repeat(2,minmax(0,1fr))}main,header>div{padding-left:14px;padding-right:14px}nav{gap:6px}nav div{padding:10px 7px}nav small{font-size:12px}nav b{font-size:21px}section,.card{padding:13px}.bar{gap:6px}.bar button{font-size:14px;padding:8px}.note{font-size:13px}h2{font-size:18px}}
@media(max-width:365px){nav,.filters{grid-template-columns:1fr}}
</style>
<header><div><small>见引　/　诊断实验　　合成开发资料</small>
<h1>换一家店，诊断还准吗？</h1>
<p>先冻结规则，再编写 16 道新题。每题只改变资料状态，观察系统如何判断是否需要改网页。</p>
</div></header>
<main>
<nav aria-label="所选题组的诊断命中"><div><small>基线命中</small><b id="before"></b></div>
<div><small>冻结版命中</small><b id="after"></b></div><div><small>事后复测</small><b id="review"></b></div></nav>
<p class="note" id="metrics"></p>
<p class="note">第三列已参考新题修正，只用于回归检查。不同状态共享一个问题，不能当成独立用户。全部场景均未发布改动。</p>
<div class="filters">
<label>题组<select id="group"><option value="fresh">全部新题</option><option value="dining">新题 · 餐饮</option><option value="mouse">新题 · 鼠标</option><option value="a">新题 · A 组</option><option value="b">新题 · B 组</option><option value="seen">原开发题</option></select></label>
<label>商家与题号<select id="case"></select></label>
<label>资料状态<select id="state"></select></label>
<label>诊断方法<select id="method"><option value="full">完整规则</option><option value="no_route">关闭路由</option><option value="no_graph">关闭图谱</option><option value="no_fact_check">相似度替代核验</option></select></label>
</div>
<section aria-live="polite"><h2 id="question"></h2><p id="answer"></p>
<div class="bar"><span id="condition"></span><button id="regress">查看退步题</button><button id="next">下一处漏判</button></div>
<p id="status" class="note"></p></section>
<div id="comparison" class="compare"></div>
<section><h2>核对证据</h2><p class="note" id="access"></p><div id="docs" class="grid"></div></section>
<section><h2>逐题看变化</h2><p class="note">每题最多命中 6 种状态。点击题目可查看不同版本的判断。</p>
<div class="table"><table><thead><tr><th>题号及商家</th><th>基线</th><th>冻结版</th><th>净变化</th><th>事后复测</th></tr></thead><tbody></tbody></table></div>
<details><summary>如何计分，哪些结论不能下</summary>
<p>诊断命中要求结论与注入状态一致。仅主题相关按证据不足处理。严格命中还要求采信的编号集合与必要证据完全相同。误改包括不该提议改站或缺少有效知识依据的改站建议。未采集、漏抽取和漏检索都属于内部故障。</p>
<p>相似度替代核验只替换单段判断，来源、复核状态、跨段冲突和行动保护仍保留。检索通道与编号顺序在不同版本间一致。以下对照使用合成商家，由 AI 编写，尚无人工判读，不衡量真实平台推荐率。</p>
<p id="sensitivity"></p></details></section>
</main>
<script type="application/json" id="report">__DATA__</script>
<script>
'use strict';
const $=id=>document.getElementById(id),report=JSON.parse($('report').textContent);
const versions=['before','after','review'],labels=['基线','冻结版','事后复测'];
const names={covered:'已覆盖',extract_gap:'漏抽取',retrieve_gap:'漏检索',missing_site:'缺网页',crawl_gap:'未采集',insufficient:'证据不足',unknown:'未确定'};
const conditions={covered:'网页、知识及索引均有答案',extract_gap:'网页有答案，知识库没有',retrieve_gap:'知识库有答案，索引中缺失',missing_site:'网页已采集，仅知识库有答案',crawl_gap:'未采集网页，知识库有答案',insufficient:'两层均无目标事实'};
const g=$('group'),m=$('method'),q=$('case'),s=$('state');
const add=(parent,tag,text,style='')=>{const el=document.createElement(tag);el.textContent=text;el.className=style;parent.append(el);return el};
const group=()=>report.cases.filter(c=>c.batch===g.value || (c.batch!=='seen' && ['fresh',c.sector].includes(g.value)));
const openCase=()=>group().find(c=>c.id===q.value);
const count=(c,v)=>c.scenes.filter(row=>row.methods[m.value][v].correct).length;
for(const [v,label] of Object.entries(names))if(v!=='unknown')s.add(new Option(label,v));
function switchGroup(target){
 q.replaceChildren();
 for(const c of group())q.add(new Option(c.id.toUpperCase()+' · '+c.merchant,c.id));
 if(group().some(c=>c.id===target))q.value=target;
 draw();
}
function draw(){
 const c=openCase(),scene=c.scenes.find(row=>row.expected===s.value),results=scene.methods[m.value];
 const stats=report.totals[g.value][m.value],a=stats.after;
 for(const v of versions)$(v).textContent=stats[v].correct+' / '+stats[v].n;
 $('metrics').textContent='冻结版严格命中 '+a.strict+'/'+a.n+'，有依据的改站建议 '+a.supported_edits+'/'+a.needed_valid+'，误改建议 '+a.wrong_edits+' 次，内部故障改站 '+a.internal_edits+'/'+a.internal+'。';
 $('question').textContent=c.question;
 $('answer').textContent='目标事实　'+c.check;
 $('condition').textContent='应判为'+names[s.value]+'　·　'+conditions[s.value];
 $('status').textContent='本题六种状态命中数　'+versions.map((v,i)=>labels[i]+' '+count(c,v)+'/6').join('　');
 $('comparison').replaceChildren();
 versions.forEach((v,i)=>{
  const r=results[v],el=add($('comparison'),'div','','card');
  el.dataset.grade=r.correct?'correct':'miss';
  add(el,'h3',labels[i]);add(el,'b',names[r.predicted]);
  add(el,'p',r.strict?'严格命中':r.correct?'诊断命中，证据不完整或多选':'诊断未命中');
  add(el,'p',r.proposes?(r.wrong_edit?'误提改站':'建议改站，有知识依据'):'未建议改站','tag '+(r.wrong_edit?'miss':''));
  add(el,'small','采信编号　'+(r.selected.join('、')||'无'));
 });
 $('access').textContent='本次检索返回顺序为 '+(results.after.retrieved.join('、')||'空')+'。三个版本顺序一致。浅绿色标出本场景的必要资料。';
 $('docs').replaceChildren();
 for(const d of [...scene.documents].sort((a,b)=>Number(b.required)-Number(a.required))){
  const el=add($('docs'),'article','');el.dataset.required=d.required;
  add(el,'b',(d.layer==='site'?'网页':'知识')+' '+d.id+'　');
  add(el,'span',d.required?'必要':'干扰','tag '+(d.required?'good':''));
  if(!d.indexed)add(el,'span','未入索引','tag miss');
  if(results.after.retrieved.includes(d.id))add(el,'span','已取回','tag');
  add(el,'p',d.text);
  const detail=add(el,'details','');add(detail,'summary','各版本判定理由');
  versions.forEach((v,i)=>{
   const item=results[v].candidates.find(x=>x.id===d.id);
   add(detail,'p',labels[i]+'　'+(!item?'未选作该层首条证据':item.sufficient?'采信':item.rejection.join('。')||'未采信'));
  });
 }
 const table=document.querySelector('tbody');table.replaceChildren();
 for(const x of group()){
  const row=add(table,'tr','');row.dataset.current=x.id===c.id;
  add(add(row,'td',''),'button',x.id.toUpperCase()+'　'+x.merchant).onclick=()=>{q.value=x.id;draw();q.focus()};
  const f=count(x,'before'),t=count(x,'after');for(const n of [f,t,t>f?'+'+(t-f):t-f,count(x,'review')])add(row,'td',n);
 }
 const e=report.effects.fresh;
 $('sensitivity').textContent='完整规则在全部新题中有 '+e.better+' 题提高、'+e.tie+' 题持平、'+e.worse+' 题下降。每次去掉一道题后，其余 '+e.denominator+' 个场景净增加 '+e.omitted_one.join(' 至 ')+' 次正确判断。此范围仅检查个别题目的影响。';
 $('next').disabled=group().every(x=>count(x,'after')===6);
}
function regression(){g.value='fresh';m.value='full';s.value='covered';switchGroup('r7')}
$('regress').onclick=regression;
$('next').onclick=()=>{
 const all=group().flatMap(x=>x.scenes),i=all.findIndex(r=>r.case===q.value&&r.expected===s.value);
 const hit=all.slice(i+1).concat(all.slice(0,i+1)).find(r=>!r.methods[m.value].after.correct);
 if(hit){q.value=hit.case;s.value=hit.expected;draw()}
};
g.onchange=()=>switchGroup(q.value);m.onchange=q.onchange=s.onchange=draw;
regression();
</script></html>"""

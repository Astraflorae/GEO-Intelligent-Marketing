"""Offline, read-only inspection of the frozen local application QA supplement."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import score_qa_generation as score

# Interpretations below refer only to these exact, reviewed records.
SUMMARY = "164ce25c23135b0173676f7e4396a374b4e1c9cd11d5e44ec5c9e7458d2181ef"


def payload():
    summary = score.summarize()
    score.require(score.digest(summary) == score.digest(score.read(score.HERE / "summary.json")) == SUMMARY,
                  "unexpected frozen review or generated records")
    merchants, items, questions = score.run.replay.documents()
    gold = {q["id"]: q for sector in ("dining", "mouse")
            for q in score.read(score.GOLD / (sector + "_gold.json"))["judgments"]}
    rows = score.verify()
    reviews = score.labels(rows)
    records = []
    for qid, (scope, question) in questions.items():
        name, industry = merchants[scope]
        docs = [dict(entry, uuid=score.run.uid("item-" + key)) for key, entry in items.items()
                if key.startswith(scope)]
        score.require(len(docs) == 5 and set(gold[qid]["requires"]) <= {d["id"] for d in docs},
                      "wrong reference scope")
        versions = {}
        for stage in score.run.REVISIONS:
            key = stage + "/" + qid
            versions[stage] = dict(rows[key], reviews={j: reviews[j][key] for j in score.JUDGES})
        records.append(dict(id=qid, merchant=name, industry="餐饮" if industry == "餐饮" else "无线鼠标",
                            question=question, reference=gold[qid], documents=docs, **versions))
    return dict(records=records, summary=summary, revisions=score.run.REVISIONS, digest=SUMMARY)


_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-@CSSHASH@'; script-src 'sha256-@JSHASH@'; base-uri 'none'; form-action 'none'">
<title>见引 · 本机问答逐题复核</title>
<style>@CSS@</style>
</head>
<body>
<header><div class="wrap line">
  <div class="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#115d4c"/>
    <path d="M8 22h4c4 0 3-12 8-12h4m-4-3 4 3-4 3M8 10h3m7 10 2 2h4m-4-3 4 3-4 3" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>
    见引<span>本机问答复核</span></div>
  <span class="tag">离线存档</span>
</div></header>
<main class="wrap">
<noscript>此页面需要浏览器启用 JavaScript，可离线查阅。</noscript>
<section class="overview">
 <div class="intro">
   <b class="overline">合成开发集　/　6 家虚构商户　/　Qwen3-0.6B</b>
   <h1>多答对 1 题，仍有 14 题弃答</h1>
   <p>每版各答 24 题。新版新增 3 道正确题，同时放弃了旧版答对的 2 道复合题。两个同类助手对 48 份答复的判读一致。未做人工盲评，不能推断真实平台表现。</p>
 </div>
 <div class="plot">
  <div class="line"><b>逐题判读</b><span class="quiet">点选方格查看原文</span></div>
  <div id="grid"></div>
  <div id="legend"></div>
 </div>
</section>
<details class="metrics" id="stats">
 <summary>查看两行业的用量、引用与得分 <span>共 42 次请求 · 27 种输入</span></summary>
 <div class="metric-content">
  <div class="metric-grid" id="metricGrid"></div>
  <p>旧版 25 次请求含 2 次续写，新版 17 次含 1 次续写。用量减少约 35.2%，其中 1,700 个 token 来自新版放弃 m01 和 m10 两道题。没有计费请求，不能用这个比例推算实际费用。</p>
  <p>必要依据按题与条目配对计数，引用冲突双方也计入。覆盖表示最终关联了参考条目，无法保证引文能证明结论。未知题允许保留不确定，6 道未知题在两版均判正确。另 16 道可支持或反驳的题，两版各答对 2 道。净增的 1 道来自识别保修冲突。</p>
 </div>
</details>
<section class="reader" aria-label="逐题查看">
 <div class="tools">
  <div class="picker">
   <label for="choose">逐题对照</label>
   <select id="choose" aria-label="选择题目"></select>
   <div class="pager"><button type="button" id="prev" aria-label="上一题">‹</button><span id="number"></span><button type="button" id="next" aria-label="下一题">›</button></div>
  </div>
  <div class="shortcuts" id="examples">
   <span>改善</span>
   <button data-id="d02">d02 接单</button><button data-id="m02">m02 型号</button><button data-id="m09">m09 保修</button>
   <span>退步</span>
   <button data-id="m01">m01 重量</button><button data-id="m10">m10 静音</button>
   <span>复查</span>
   <button data-id="m05">m05 续写</button><button data-id="d01">d01 引用</button>
  </div>
 </div>
 <div class="question" aria-live="polite" aria-atomic="true">
  <div class="eyebrow" id="sector"></div>
  <h2 id="title"></h2>
  <p id="reference"></p>
  <p id="note"></p>
 </div>
 <div id="comparison"></div>
 <section class="evidence">
  <div class="line"><h3>同店资料与引用</h3><button id="allDocs" type="button"></button></div>
  <p class="quiet">条目按编号排列。点选编号可定位原文。正文里的内部编号可与下方的完整编号对照。</p>
  <div id="documents"></div>
 </section>
</section>
<footer>
 <p>档案保留最终答复和每次模型原始返回，包括历史引用尾注及错误。后续显示修补不回写这些记录。原文中的操作指令均为实验文本。请勿将含参考答案的本页交给盲评人员。</p>
 <details><summary>查看实验条件与记录摘要</summary>
  <p>两行业各 12 题，同一商家 5 条新鲜、模拟确认的结构化资料。每题单独开对话，不加正文向量。旧版先跑，新版后跑，每版单独建库。模型在本机 CPU 运行，Qwen3-0.6B Q8_0，温度 0，种子 42，上下文 2,048，每次最多生成 256 个 token。多处程序同时变动，无法分离单项因果。</p>
  <p>两名同类助手在隐藏版本、分别重排后评阅最终文本。正确要求符合参考判断和必要条件，答出部分有效信息记为部分，事实错误或无依据裁决记为错误，本可回答却拒答或无有效内容记为弃答。判读依据最终文本的实质，未按系统可信状态或引用格式打分。错误计数为零仍不能说明原始模型输出全部可靠。</p>
  <p>来源为 research/fixtures/qa_generation，含每次调用、处理结果、版本映射和评审。摘要由 score_qa_generation.py 复算，阅读页不请求模型或网络。</p>
  <div id="hashes"></div>
 </details>
</footer>
</main>
<script id="data" type="application/json">@DATA@</script>
<script>@JS@</script></body></html>
"""

_CSS = """
*{box-sizing:border-box}
:root{--paper:#f3f5f1;--ink:#132e2c;--green:#075c4c;--mute:#546b68;--line:#d8e3dd;--amber:#95480a;--soft:#e4f1e9}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
.wrap{width:min(1192px,94%);margin:auto}
.line,.picker,.brand,.pager,.shortcuts,.tokens,.links,#legend,.heading{display:flex;align-items:center;gap:10px}
.line,.heading{justify-content:space-between}
h1,h2,h3,p,pre{margin:0}
h1{font-size:clamp(25px,2.45vw,37px);line-height:1.26;letter-spacing:-.04em;margin:10px 0}
h2{font-size:clamp(18px,1.55vw,23px);line-height:1.5}
h3{font-size:17px}
header{background:white;border-bottom:1px solid var(--line)}
header .wrap{height:63px}
.brand{font-size:21px;font-weight:750}
.brand svg{width:32px}
.brand span{padding-left:17px;margin-left:6px;border-left:1px solid var(--line);font-size:14px;font-weight:520;color:var(--mute)}
.tag,.badge{font-weight:650;font-size:13px;border-radius:7px;background:var(--soft);color:var(--green);padding:3px 10px}
.overview{display:grid;grid-template-columns:1fr 1.02fr;gap:36px;padding:26px 0 18px;align-items:center}
.overline,.eyebrow{color:var(--green);font-size:13px;font-weight:670}
.intro p,footer p,.metric-content p{color:var(--mute);font-size:14px}
.plot,.reader,.metrics{background:white;border:1px solid var(--line);border-radius:18px}
.plot{padding:14px 20px}
.quiet,.meta,.links,.pager span,.tokens{font-size:13px;color:var(--mute)}
#grid{display:grid;gap:6px;margin:10px 0 14px;grid-template-columns:32px repeat(2,minmax(0,1fr))}
#grid>div{display:grid;grid-template-columns:repeat(12,1fr);gap:3px}
#grid .category{display:block;text-align:center;font-size:12px;background:#f2f5f2;border-radius:4px}
#grid span{font-size:13px}
button,select{border:1px solid #c9d6d0;background:white;color:var(--ink);font:inherit;border-radius:8px;cursor:pointer;padding:6px 10px}
button:hover,select:hover{border-color:var(--green);color:var(--green)}
button:focus-visible,select:focus-visible,summary:focus-visible,.doc:focus-visible{outline:3px solid #3779c2;outline-offset:3px}
#grid button{border:none;min-width:0;border-radius:4px;padding:0;height:24px}
#grid button:hover,#grid button[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:1px}
#legend{flex-wrap:wrap;gap:4px 19px;font-size:13px}
#legend i{display:inline-block;width:10px;height:10px;margin-right:6px;border-radius:2px}
.correct{background:#197361}.partial{background:#df9334}.abstain{background:#c3d2d1}.wrong{background:#a72d3b}
.badge.correct{background:var(--soft);color:var(--green)}.badge.partial{color:var(--amber);background:#fff1d7}
.badge.abstain{color:#344f50;background:#e6edee}.badge.wrong{color:#921e35;background:#fff1f3}
.metrics{border-radius:11px;margin-bottom:18px}
summary{cursor:pointer;color:var(--green);font-weight:600;font-size:14px}
.metrics>summary{padding:10px 20px}
.metrics>summary span{float:right;color:var(--mute);font-weight:400;font-size:13px}
.metric-content{padding:8px 20px 18px}
.metric-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin:0 0 12px}
table{border-collapse:collapse;width:100%;font-size:13px;text-align:right}
td,th{padding:5px;border-bottom:1px solid var(--line)}
th:first-child,caption{text-align:left}
tbody th{font-weight:400}
caption{font-weight:700;font-size:15px}
.tools{padding:18px 24px}
.picker label{font-weight:700;font-size:17px}
.picker select{flex:1;min-width:0;height:40px;text-overflow:ellipsis}
.pager button{font:22px/1 Arial;width:37px}
.pager span{text-align:center;min-width:50px}
.shortcuts{flex-wrap:wrap;margin-top:14px;gap:6px;font-size:13px}
.shortcuts button,#allDocs,.links button{font-size:13px;padding:3px 8px;border-radius:7px}
.shortcuts span{font-weight:650;color:var(--mute);margin-right:4px}
.shortcuts span:not(:first-child){margin-left:12px}
.shortcuts button[aria-pressed=true]{background:var(--green);color:white}
.question{padding:18px 24px;background:#f3f8f5;border-block:1px solid var(--line)}
.question h2{margin:4px 0}
#reference,#note{font-size:14px}
#note{margin-top:4px;color:var(--amber)}
#note:empty{display:none}
#comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.version{padding:18px 24px 22px;min-width:0}
.version+.version{border-left:1px solid var(--line)}
.heading{flex-wrap:wrap}
.tokens{gap:6px 14px;flex-wrap:wrap;margin:3px 0 9px}
.answer{min-height:5.7em;border-left:3px solid #cfdfd6;padding-left:14px;font-size:15px;line-height:1.8}
pre{font-family:inherit;color:inherit;font-size:14px;white-space:pre-wrap;overflow-wrap:anywhere}
.links{gap:6px;flex-wrap:wrap;margin:9px 0}
.links button{font-family:ui-monospace,Consolas,monospace;font-size:13px;line-height:1.4;background:#f0f6f4;color:var(--green)}
.calls{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}
.calls summary,.calls p{font-size:13px}
.calls article{padding:12px 0 6px}
.calls pre{background:#f3f6f5;border-radius:8px;padding:10px 12px;margin:5px 0 10px}
.calls article+article{border-top:1px dashed var(--line)}
.calls p{color:var(--mute);margin-bottom:5px}
.calls code,footer code,.doc code{font-size:12px;overflow-wrap:anywhere}
.evidence{border-top:1px solid var(--line);padding:17px 24px 20px}
#documents{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(min(307px,100%),1fr));margin-top:12px}
.doc{min-width:0;scroll-margin:16px;border:1px solid var(--line);border-radius:12px;padding:10px 14px;font-size:14px}
.doc.need{border-color:#9ac3b2}
.doc>b{color:var(--green)}
.doc code{display:block;color:var(--mute);margin:4px 0 0}
.doc:focus{outline:3px solid #b16c20;outline-offset:1px}
footer{padding:18px 4px 45px}
footer details{margin-top:8px}
footer p,.metric-content p{margin-top:7px}
footer code{display:block}
@media(max-width:980px){
.overview{grid-template-columns:1fr;gap:16px}
.metric-grid{grid-template-columns:1fr}
#grid button{height:27px}
}
@media(max-width:730px){
.wrap{width:93%}
header .wrap{height:54px}
.brand{font-size:18px}.brand span{font-size:13px;margin-left:0;padding-left:10px}.brand svg{width:28px}
.overview{padding:16px 0 12px}
.overline{font-size:12px}
h1{margin:7px 0}
.plot,.tools,.question,.version,.evidence{padding:14px}
#legend{display:grid;grid-template-columns:1fr 1fr;gap:5px 10px;font-size:13px}
#grid{grid-template-columns:28px repeat(2,minmax(0,1fr));gap:6px}
#grid>div{gap:2px}
#grid button{height:23px;border-radius:2px}
.metrics{margin-bottom:12px}
.metrics>summary{padding:10px 14px}
.metrics>summary span{display:block;float:none;margin-left:16px}
.picker{display:grid;grid-template-columns:1fr auto;gap:9px}
.picker select{grid-column:1/-1;grid-row:2;width:100%;font-size:14px}
.shortcuts{display:grid;grid-template-columns:auto repeat(3,1fr);gap:6px;font-size:12px}
.shortcuts span:not(:first-child){grid-column:1;margin:0}
.shortcuts button{padding:5px 2px;font-size:12px}
#comparison{grid-template-columns:1fr}
.version+.version{border:0;border-top:1px solid var(--line)}
.answer{min-height:0;padding-left:10px}
.doc code{font-size:11px}
}
"""

_JS = r"""
"use strict";
const data = JSON.parse(document.getElementById("data").textContent);
const {records,summary,revisions} = data;
const $ = id => document.getElementById(id);
function add(parent, tag, text, cls) {
  const el=document.createElement(tag);
  if (text !== undefined) el.textContent=text;
  if (cls) el.className=cls;
  parent.append(el);
  return el;
}
const versions={before:"旧版",after:"新版"};
const grades={correct:"正确",partial:"部分",abstain:"弃答",wrong:"错误"};
const notes={
 d01:"两版的历史答复都说没找到可靠资料，却关联了 a02。核查时要同时看最后的答复和引用。",
 d02:"旧版拿到了停止接单的原文，仍称资料不足。新版引用 20:30 的截止时间，没有用打烊时间代替接单时间。",
 m01:"旧版给出连接方式和含电池重量。新版同样检索到两条必要依据，却因复合提问而弃答。",
 m02:"旧版续写提到了 K2 的限制，但没有出现在最终答复里。新版直接引用 K2 原文，避免混用 K5 的说明。",
 m05:"两版都续写过。展开原始返回，可看到续写中出现缺乏依据的重量判断。评审只评价用户最终看到的文字。",
 m09:"旧版只提示无资料。新版把 12 个月和 24 个月的来源同时列出，交给人工核实。",
 m10:"旧版答出了蓝牙直连和静音两项。新版已返回 z03 和 z05，仍放弃回答。",
 m12:"新版仍把充电线说明 z04 标为关联来源。它无法证明左右键是否静音。"
};
const fmt=n=>n.toLocaleString("zh-CN");
const stageNames=Object.keys(versions);
const sum={};
add($("grid"),"span");
for (const name of ["餐饮 · 12 题","无线鼠标 · 12 题"]) add($("grid"),"div",name,"category");
for (const s of stageNames) {
  add($("grid"),"span",versions[s]);
  sum[s]=summary.versions[s].all;
  for (const prefix of ["d","m"]) {
    const group=add($("grid"),"div");
    for (const r of records.filter(x=>x.id.startsWith(prefix))) {
      const result=r[s].reviews.A;
      const b=add(group,"button","",result);
      b.dataset.id=r.id;
      b.title=versions[s]+" "+r.id+" · "+grades[result]+" · "+r.question;
      b.setAttribute("aria-label",b.title);
    }
  }
}
function count(row,grade){return row.reviews.A[grade]||0}
for (const [grade,name] of Object.entries(grades)) {
  const key=add($("legend"),"span");
  add(key,"i","",grade);
  key.append(name+" "+count(sum.before,grade)+" → "+count(sum.after,grade));
}
for (const [area,label] of Object.entries({all:"全部",dining:"餐饮",mouse:"无线鼠标"})) {
  const table=add($("metricGrid"),"table");
  add(table,"caption",label);
  const head=add(add(table,"thead"),"tr");
  for (const title of ["指标","旧版","新版"]) add(head,"th",title);
  const body=add(table,"tbody");
  const metrics=[
    ["正确题数",r=>count(r,"correct")+" / "+r.answers],
    ["部分正确",r=>count(r,"partial")],["弃答",r=>count(r,"abstain")],["错误",r=>count(r,"wrong")],
    ["请求生成的题数",r=>r.generation_questions],["请求数（含续写）",r=>r.calls],
    ["请求失败",r=>r.failed_requests],["输入 token",r=>fmt(r.tokens.prompt_tokens)],
    ["输出 token",r=>fmt(r.tokens.completion_tokens)],["合计 token",r=>fmt(r.tokens.total_tokens)],
    ["关联来源的题数",r=>r.answers_with_citations],["必要依据覆盖",r=>r.covered_refs+" / "+r.required_refs],
    ["必要依据齐全",r=>r.complete_refs+" / "+r.reference_questions]
  ];
  for(const [name,value] of metrics) {
    const row=add(body,"tr");
    add(row,"th",name);
    for(const s of stageNames) add(row,"td",value(summary.versions[s][area]));
  }
}
for(const s of stageNames) {
  add($("hashes"),"code",versions[s]+"应用提交 "+revisions[s]);
  add($("hashes"),"code",versions[s]+"末条摘要 "+summary.versions[s].terminal);
}
add($("hashes"),"code","复算摘要 "+data.digest);
const picker=$("choose");
for(const r of records) add(picker,"option",r.id+" · "+r.merchant+" · "+r.question).value=r.id;
let current,all=false;
const docKinds={products:"产品",hours:"营业时间",faq:"常见问题",contact:"联系方式",address:"地址"};
function docs(){
  const r=records[current], panel=$("documents");
  panel.replaceChildren();
  const ids=new Set([...r.reference.requires,...r.before.sources,...r.after.sources]);
  const control=$("allDocs");
  control.hidden=ids.size===r.documents.length;
  control.textContent=all?"只看相关条目":"展开全部 "+r.documents.length+" 条";
  control.setAttribute("aria-expanded",String(all));
  for(const d of r.documents) {
    if(!ids.has(d.id)&&!all) continue;
    const need=r.reference.requires.includes(d.id);
    const card=add(panel,"div",undefined,need?"doc need":"doc");
    card.id="doc-"+d.id;
    card.tabIndex=-1;
    add(card,"b",d.id+" · "+(docKinds[d.kind]||d.kind)+(need?" · 必要依据":""));
    add(card,"p",d.text);
    const state=s=>r[s].cited.includes(d.id)?"已关联":r[s].sources.includes(d.id)?"仅候选":"未返回";
    add(card,"div","旧版 "+state("before")+"　新版 "+state("after"),"quiet");
    add(card,"code",d.uuid);
  }
}
$("allDocs").onclick=()=>{all=!all;docs()};
function links(panel,label,refs){
  const row=add(panel,"div",undefined,"links");
  add(row,"span",label);
  if(!refs.length) add(row,"span","无");
  for (const id of refs) {
    const b=add(row,"button",id);
    b.setAttribute("aria-label",label+" "+id+"，定位原文");
    b.onclick=()=>{
      const el=$("doc-"+id);
      el.focus({preventScroll:true});
      el.scrollIntoView({block:"center"});
    };
  }
}
function answer(r,s){
  const row=r[s], calls=row.requests;
  const card=add($("comparison"),"section",undefined,"version");
  card.id=s;
  const top=add(card,"div",undefined,"heading");
  add(top,"h3",versions[s]+"最终答复");
  add(top,"span","助手 A "+grades[row.reviews.A]+" · B "+grades[row.reviews.B],"badge "+row.reviews.A);
  const cost=add(card,"div",undefined,"tokens");
  const mode=calls.length?"调用 "+calls.length+" 次":row.refuse_reason==="conflicting_evidence"?"冲突拦截":row.refuse_reason?"条件待核":"直接引用";
  add(cost,"span",mode);
  add(cost,"span",fmt(calls.reduce((a,c)=>a+c.usage.total_tokens,0))+" token");
  add(cost,"span",(row.elapsed_ms/1000).toFixed(2)+" 秒");
  add(card,"pre",row.content,"answer");
  links(card,"最终关联",row.cited);
  links(card,"返回候选",row.sources);
  add(card,"p","存档状态 "+row.trust+(row.refuse_reason?" · "+row.refuse_reason:""),"meta");
  if (!calls.length) {
    add(card,"p","应用在生成前处理了这道题，没有模型返回。","calls quiet");
    return;
  }
  const detail=add(card,"details",undefined,"calls");
  add(detail,"summary",calls.length>1?"查看原始回答与续写 · "+calls.length+" 次请求":"查看模型原始回答与请求");
  for (const [i,call] of calls.entries()) {
    const block=add(detail,"article");
    const usage=call.usage;
    add(block,"b",(!i?"首次生成":"续写 "+i)+" · "+(call.finish==="length"?"达到长度上限":"正常停止"));
    add(block,"p","输入 "+fmt(usage.prompt_tokens)+" · 输出 "+fmt(usage.completion_tokens)+" token · "+(call.elapsed_ms/1000).toFixed(2)+" 秒");
    add(block,"pre",call.raw,"raw");
    const request=add(block,"details");
    add(request,"summary","送入模型的完整消息");
    for (const message of call.messages) {
      add(request,"code",message.role);
      add(request,"pre",message.content,"prompt");
    }
  }
}
function pick(id){
  current=records.findIndex(x=>x.id===id);
  const r=records[current];
  all=false;
  picker.value=id;
  $("number").textContent=(current+1)+" / "+records.length;
  $("sector").textContent=r.id+"　"+r.industry+" · "+r.merchant;
  $("title").textContent=r.question;
  $("reference").textContent="参考判断为“"+r.reference.decision+"”。"+r.reference.reason;
  $("note").textContent=notes[id]||"";
  for (const b of document.querySelectorAll("[data-id]")) b.setAttribute("aria-pressed",String(b.dataset.id===id));
  $("comparison").replaceChildren();
  docs();
  for (const s of stageNames) answer(r,s);
}
for (const b of document.querySelectorAll("[data-id]")) b.onclick=()=>pick(b.dataset.id);
picker.onchange=()=>pick(picker.value);
$("prev").onclick=()=>pick(records[(current+records.length-1)%records.length].id);
$("next").onclick=()=>pick(records[(current+1)%records.length].id);
pick("m01");
"""


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode("ascii")


def render() -> str:
    raw = json.dumps(payload(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # Untrusted outputs can include HTML and literal closing script tags.
    safe = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return (_PAGE.replace("@CSSHASH@", _hash(_CSS)).replace("@JSHASH@", _hash(_JS))
            .replace("@CSS@", _CSS).replace("@JS@", _JS).replace("@DATA@", safe))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="new offline page path")
    args = parser.parse_args()
    page = render()
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print(args.output, sha256(page.encode()).hexdigest())


if __name__ == "__main__":
    main()

"""Offline claim annotation. Only pass the reviewer-specific blind packet."""

import json

from .blind_form import CSS as BASE_CSS, _sha


CSS = BASE_CSS + """
main{max-width:1220px} .pane{min-width:0}
#answer,.source{white-space:pre-wrap;user-select:text;cursor:text;overflow-wrap:anywhere}
#answer::selection,.source::selection{background:#f4ca74;color:#152d22}
#answer{max-height:36vh;overflow:auto}.source{margin:.3em 0 1em}
#info{border-left:3px solid #c7a150;padding-left:.8em}
#selection{min-height:26px;max-height:84px;overflow:auto;overflow-wrap:anywhere}
#notice{margin-right:auto;font-weight:600;font-size:13px;color:#795622}
input,select,textarea{min-width:0;width:100%}button{padding:7px 11px}
#page{width:auto}#reviewer{width:135px}#occurrence{width:5em}
label{display:block;margin-block:6px}.inline{display:inline}
.citation{padding:8px 0;border-top:1px solid #cfd9ce;margin-top:8px}
#study section{margin-top:0}.quote{padding:.5em .7em;background:#edf3ec;white-space:pre-wrap;overflow-wrap:anywhere}
aside{padding-bottom:12px}.gold{color:#81481b}.compact{font-size:13px}
#opinions{overflow-wrap:anywhere}.choice{font-weight:600}
@media(min-width:900px){.pane:first-child{position:sticky;top:6px;max-height:97vh;overflow:auto;padding-right:5px}}
@media(max-width:560px){.grid{grid-template-columns:minmax(0,1fr)}h1{font-size:21px}#answer{font-size:16px}}
"""


SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const spec = JSON.parse($("packet").textContent), tasks = spec.tasks;
const blank = () => ({mode:"",claims:[],mentions:[],orphans:[],answerOrphans:[],emptyOrphans:[],noClaim:"",reason:""});
let drafts = tasks.map(blank), index = 0, dirty = false, picked = null;
const current = () => drafts[index], task = () => tasks[index];
const chars = s => Array.from(s);
const excerpt = (text,a,b) => chars(text).slice(a,b).join("");
const loc = span => [span.start,span.end].join("-");
const eq = (a,b) => a.start===b.start && a.end===b.end;
const notice = msg => { $("info").textContent = msg; };
function node(type, text="", cls="") {
  const el = document.createElement(type);
  el.className=cls; el.textContent=text; return el;
}
function button(title, cls, act) {
  const el = node("button", title, cls);
  el.onpointerdown = e => { if(e.pointerType==="mouse") e.preventDefault(); };
  el.onclick=act; return el;
}
function label(parent, text, control) {
  const wrap=node("label", text); wrap.append(control); parent.append(wrap);
}
function field(parent, name, cls, obj, key, options=null, refresh=false) {
  const el=node(options ? "select" : "input","",cls);
  if(options) {
    el.add(new Option("请选择",""));
    for(const [value,caption] of Object.entries(options)) el.add(new Option(caption,value));
  } else el.maxLength=2000;
  el.value=obj[key];
  el[options ? "onchange":"oninput"]=()=>{
    obj[key]=el.value; changed();
    if(refresh) renderAnnotations();
  };
  label(parent,name,el);
}
const verdicts={supported:"充分支持",partial:"部分支持",contradicted:"矛盾",unsupported:"无依据",unknown:"无法判断"};
const needsEvidence=s=>["supported","partial","contradicted"].includes(s);
const codes=s=>s.trim().split(/[\s,，]+/u).filter(Boolean);
const trimmed=s=>typeof s==="string" && /[\p{L}\p{N}\p{S}\p{P}]/u.test(s) && !/\p{C}/u.test(s.replace(/[\n\t]/g,""));
const source=(t,id)=>t.sources.find(s=>s.citation_id===id);
// Mirror Python's ATTACHED, including its whitespace definition.
const adjacent=(t,end)=>t.markers.filter(m=>m.start>=end &&
    /^(?:[\p{White_Space}\u001c-\u001f。、，,.;；！!?？]|\[S[1-9][0-9]*\])*$/u.test(excerpt(t.answer,end,m.start)));
const overlapsMarker=(t,span)=>t.markers.some(m=>span.start<m.end && m.start<span.end);
const orphanKeys={refusal:"orphans",answer:"answerOrphans",empty:"emptyOrphans"};
const markerNotes=t=>t.markers.map(m=>({start:m.start,reason:""}));
function unlinked(d) {
  // Keep drafts for each mode and position. Linked markers can never be
  // submitted as unattached, even if the user wrote a note before adding a claim.
  if(!d.mode) return [];
  const notes=d[orphanKeys[d.mode]];
  if(d.mode!=="answer") return notes;
  const linked=new Set(d.claims.flatMap(c=>c.links.map(l=>l.start)));
  return notes.filter(m=>!linked.has(m.start));
}
function markerText(start) {
  const m=task().markers.find(mark=>mark.start===start);
  return "["+m.citation_id+"] 第 "+(start+1)+" 字处";
}
function validSpan(text,span) {
  return Number.isInteger(span.start) && Number.isInteger(span.end) && span.start>=0 &&
    span.end<=chars(text).length && span.start<span.end && typeof span.quote==="string" && span.quote.trim() &&
    span.quote===excerpt(text,span.start,span.end);
}
function rememberSelection() {
  const sel=getSelection();
  if(!sel || sel.rangeCount!==1 || sel.isCollapsed) return;
  const r=sel.getRangeAt(0), text=r.startContainer;
  if(text!==r.endContainer || text.nodeType!==Node.TEXT_NODE) return;
  const element=text.parentElement;
  if(element.id!=="answer" && !element.classList.contains("source")) return;
  const quote=r.toString().trim();
  if(!quote) return;
  const start=chars(text.data.slice(0,r.startOffset+r.toString().indexOf(quote))).length;
  const span={start,end:start+chars(quote).length,quote};
  if(!validSpan(text.data,span)) return;
  setPick(element.id,span);
}
document.addEventListener("selectionchange", rememberSelection);
function setPick(id,span) {
  picked={id,span};
  $("selection").textContent="已选 "+(id==="answer"?"回答":id.slice(7))+" · "+span.quote;
}
function take(id) {
  if(picked?.id!==id) {
    notice("请先在"+(id==="answer"?"回答正文":"来源 "+id.slice(7))+"中划选对应原句，或展开手动定位。");
    return null;
  }
  return {...picked.span};
}
$("find").onclick=()=>{
  picked=null; $("selection").textContent="尚未选定原文。";
  getSelection()?.removeAllRanges();
  const id=$("where").value, q=$("excerpt").value.trim(), n=Number($("occurrence").value);
  const text=$(id).textContent;
  if(!q || !Number.isSafeInteger(n) || n<1) return notice("请输入原文片段和出现序号。");
  let pos=-1;
  for(let i=0;i<n;i++) {
    pos=text.indexOf(q,pos+1);
    if(pos<0) return notice("未找到对应位置，请检查标点、空格和序号。");
  }
  const start=chars(text.slice(0,pos)).length;
  setPick(id,{start,end:start+chars(q).length,quote:q}); notice("已定位，可添加标注。");
};
function addTo(list,item) {
  if(list.some(s=>eq(s,item))) return notice("该位置已标注。");
  list.push(item); redraw();
}
function removeFrom(list,item,caption) {
  return button(caption,"compact",()=>{ list.splice(list.indexOf(item),1); redraw(); });
}
function redraw() { changed(); renderAnnotations(); }
$("addClaim").onclick=()=>{
  const s=take("answer");
  if(!s) return;
  if(overlapsMarker(task(),s)) return notice("请只选一条主张，排除方括号角标。");
  const links=adjacent(task(),s.end).map(m=>({start:m.start,support:"",evidence:[],reason:""}));
  addTo(current().claims,{...s,relevant:"",correct:"",facts:"",links});
};
$("addMention").onclick=()=>{
  const s=take("answer"); if(s) addTo(current().mentions,{...s,merchant:""});
};
function showMentions(d) {
  for(const m of d.mentions) {
    const card=node("div","","claim mention");
    card.append(node("p",m.quote,"quote"),removeFrom(d.mentions,m,"移除提及"));
    field(card,"商家代号","merchant",m,"merchant");
    if(m.recommendation) {
      card.append(node("p",m.recommendation.quote,"quote"),
        button("移除推荐","",()=>{delete m.recommendation;redraw();}));
    } else {
      card.append(button("标记为明确推荐","addRecommendation",()=>{
        const s=take("answer"); if(!s) return;
        if(s.start>m.start || s.end<m.end) return notice("推荐语句需要包含刚才标注的商家。");
        m.recommendation=s; redraw();
      }));
    }
    $("mentions").append(card);
  }
}
function showCitation(card, link) {
  const m=task().markers.find(m=>m.start===link.start), id=m.citation_id;
  const src=source(task(),id), area=node("div","","citation");
  area.append(node("b","["+id+"] 第 "+(m.start+1)+" 字处 · "+(src?"来源支持程度":"本次输入未提供此来源")));
  field(area,"支持判断","support",link,"support",src?verdicts:{unknown:verdicts.unknown},true);
  if(needsEvidence(link.support)) {
    for(const s of link.evidence) {
      area.append(node("p",s.quote,"quote"),removeFrom(link.evidence,s,"移除证据"));
    }
    area.append(button("添加 "+id+" 证据","addEvidence",()=>{
      const s=take("source-"+id); if(s) addTo(link.evidence,s);
    }));
  } else if(link.support) field(area,"依据不足或无法裁定的原因","why",link,"reason");
  card.append(area);
}
function showClaims(d) {
  for(const c of d.claims) {
    const card=node("div","","claim");
    card.append(node("p",c.quote,"quote"),removeFrom(d.claims,c,"移除主张"));
    const grid=node("div","","grid");
    field(grid,"事实是否正确","correct",c,"correct",{true:"正确",false:"有误",unknown:"尚无法判断"});
    field(grid,"是否回答本题","relevant",c,"relevant",{true:"相关",false:"无关"});
    card.append(grid);
    field(card,"已采纳的事实代号（可空，空格分隔）","facts",c,"facts");
    if(!c.links.length) card.append(node("small","这段原文后没有紧邻的角标。"));
    for(const link of c.links) showCitation(card,link);
    $("claims").append(card);
  }
}
function renderAnnotations() {
  const d=current();
  $("mode").value=d.mode;
  $("noClaim").value=d.noClaim;
  $("decision").value=d.reason;
  $("decisionWrap").hidden=!spec.adjudicate;
  $("noClaimWrap").hidden=!(d.mode==="refusal"||d.mode==="empty");
  $("claimWrap").hidden=d.mode!=="answer";
  $("mentionWrap").hidden=d.mode!=="answer" && d.mode!=="empty";
  for(const id of ["orphans","claims","mentions"]) $(id).replaceChildren();
  if(d.mode && d.mode!=="refusal") {
    showMentions(d);
    if(d.mode==="answer") showClaims(d);
  }
  const stray=unlinked(d);
  if(stray.length && (d.mode!=="answer" || d.claims.length)) {
    $("orphans").append(node("h2","未挂接的角标"),
      node("p","先检查有无漏标的主张。仍无法挂接的角标请逐处说明，不能计为支持。","hint"));
    for(const m of stray) field($("orphans"),markerText(m.start)+"为何无法挂接","orphan",m,"reason");
  }
  $("warning").textContent=problem(index);
}
$("mode").onchange=()=>{
  const d=current(); d.mode=$("mode").value;
  if(d.mode && !d[orphanKeys[d.mode]].length) d[orphanKeys[d.mode]]=markerNotes(task());
  changed(); renderAnnotations();
};
$("noClaim").oninput=()=>{current().noClaim=$("noClaim").value;changed();};
$("decision").oninput=()=>{current().reason=$("decision").value;changed();};
$("reviewer").oninput=()=>{dirty=true;};

function checkDraft(d,t) {
  const check=ok=>{if(!ok) throw Error("draft");};
  const str=s=>typeof s==="string"&&s.length<=2000;
  const unique=(spans,text)=>Array.isArray(spans) && spans.every(s=>validSpan(text,s)) &&
       new Set(spans.map(loc)).size===spans.length;
  check(["","answer","empty","refusal"].includes(d.mode) && str(d.reason) && str(d.noClaim));
  check(unique(d.mentions,t.answer)&&unique(d.claims,t.answer));
  for(const m of d.mentions) {
    check(str(m.merchant));
    if(m.recommendation) check(validSpan(t.answer,m.recommendation) &&
      m.recommendation.start<=m.start && m.recommendation.end>=m.end);
  }
  for(const [mode,key] of Object.entries(orphanKeys)) {
    // Old drafts stored only refusal notes. Never reuse those reasons for other modes.
    if(mode!=="refusal" && !Object.hasOwn(d,key)) d[key]=d.mode===mode?markerNotes(t):[];
    const notes=d[key];
    check(Array.isArray(notes) && (notes.length===t.markers.length || (!notes.length && d.mode!==mode)));
    notes.forEach((m,i)=>check(m.start===t.markers[i].start && str(m.reason) && Object.keys(m).length===2));
  }
  for(const c of d.claims) {
    check(!overlapsMarker(t,c) && str(c.facts) && ["","true","false"].includes(c.relevant) &&
      ["","true","false","unknown"].includes(c.correct));
    const markers=adjacent(t,c.end);
    check(Array.isArray(c.links)&&c.links.length===markers.length);
    c.links.forEach((l,i)=>{
      const m=markers[i], s=source(t,m.citation_id);
      check(l.start===m.start && str(l.reason) && str(l.support) && (!l.support ||
        (s?Object.hasOwn(verdicts,l.support):l.support==="unknown")) &&
        unique(l.evidence,s?.text||""));
    });
  }
}
function problem(i) {
  const d=drafts[i],t=tasks[i];
  if(!d.mode) return "请先选择回答方式。";
  if(d.mode!=="answer" && !trimmed(d.noClaim)) return "请解释没有主张的原因。";
  if(d.mode==="refusal") {
    if(d.orphans.some(m=>!trimmed(m.reason))) return "每个拒答角标都需要单独说明。";
  } else {
    if(d.mentions.some(m=>!trimmed(m.merchant))) return "请填写提及的商家代号。";
    if(d.mode==="answer") {
      if(!d.claims.length) return "请先在回答中划选一条主张。";
      for(const c of d.claims) {
        if(!c.correct || !c.relevant) return "请逐条判断正确性和相关性。";
        const ids=codes(c.facts);
        if(ids.length && c.correct!=="true") return "只有正确主张可以采纳事实。";
        if(new Set(ids).size!==ids.length) return "同一主张的事实代号不能重复。";
        const seen=new Map();
        for(const link of c.links) {
          const id=t.markers.find(m=>m.start===link.start).citation_id;
          if(!link.support) return "还有角标未核对。";
          if(seen.has(id) && seen.get(id)!==link.support)
            return "同一主张多次引用 ["+id+"]，请逐处核对并保持支持判断一致。";
          seen.set(id,link.support);
          if(needsEvidence(link.support) && !link.evidence.length) return "请从对应来源划选证据。";
          if(!needsEvidence(link.support) && !trimmed(link.reason)) return "请填写该角标的判定原因。";
        }
      }
    }
    const missingNote=unlinked(d).find(m=>!trimmed(m.reason));
    if(missingNote) return "请说明第 "+(missingNote.start+1)+" 字处的角标为何无法挂接。";
  }
  if(spec.adjudicate && !trimmed(d.reason)) return "请填写独立裁决理由。";
  return "";
}
function progress() {
  let count=0;
  [...$("page").options].forEach((o,i)=>{
    const done=!problem(i); count+=Number(done);
    o.textContent=(i+1)+" / "+tasks.length+(done?" · 已填":" · 待填");
  });
  $("progress").textContent=count+" / "+tasks.length+" 项已填";
  $("warning").textContent=problem(index)||"本项已填写，可继续。";
}
function changed() { dirty=true; notice("当前修改尚未导出。"); progress(); }
function showOpinions() {
  const root=$("opinions"); root.replaceChildren();
  (task().opinions||[]).forEach((r,i)=>{
    const box=node("details");
    box.append(node("summary","匿名意见 "+(i+1)));
    if(r.refused) box.append(node("p","明确拒答"));
    if(!r.refused && !r.claims.length) box.append(node("p","无主张"));
    for(const m of r.mentions) box.append(node("p",m.merchant_id+" · "+m.quote+
      (m.recommendation?" · 推荐原句 "+m.recommendation.quote:" · 仅提及")));
    for(const c of r.claims) {
      box.append(node("p",c.quote,"quote"),
        node("p", (c.correct===true?"正确":c.correct===false?"有误":"正确性未知")+
         (c.relevant?" · 相关":" · 无关")+" · 事实 "+(c.adopted_fact_ids.join("、")||"无")));
      for(const l of c.citations) {
        box.append(node("p",markerText(l.start)+" "+verdicts[l.support]+" "+l.evidence.map(e=>e.quote).join(" / ")));
      }
    }
    for(const m of r.unattached_markers) box.append(node("p",markerText(m.start)+"未挂接，不计支持。"));
    root.append(box);
  });
}
function go(i) {
  if(i<0 || i>=tasks.length) return;
  index=i; picked=null; getSelection()?.removeAllRanges();
  $("selection").textContent="划选回答或来源原句后，这里会显示所选内容。";
  $("question").textContent=task().question;
  $("answer").textContent=task().answer;
  $("excerpt").value=""; $("occurrence").value="1";
  $("sources").replaceChildren();
  $("where").replaceChildren(new Option("回答正文","answer"));
  if(!task().sources.length) $("sources").append(node("p","本次未提供来源。","gold"));
  for(const s of task().sources) {
    const id="source-"+s.citation_id;
    const p=node("p",s.text,"source"); p.id=id;
    $("sources").append(node("b","["+s.citation_id+"]"),p);
    $("where").add(new Option("来源 "+s.citation_id,id));
  }
  $("prev").disabled=i===0; $("next").disabled=i===tasks.length-1;
  $("page").selectedIndex=i; showOpinions(); renderAnnotations(); progress();
  $("read").scrollTop=0; $("answer").scrollTop=0; notice("");
}
for(let i=0;i<tasks.length;i++) $("page").add(new Option("",String(i)));
$("next").onclick=()=>go(index+1);
$("prev").onclick=()=>go(index-1);
$("page").onchange=()=>go($("page").selectedIndex);
function missing() {
  const i=drafts.findIndex((d,i)=>!!problem(i));
  if(i>=0) { go(i);notice(problem(i));return true; }
  notice("已完成表内检查。请在导出前复核遗漏的主张和实体。"); return false;
}
$("missing").onclick=missing;
function span(s) { return {start:s.start,end:s.end,quote:s.quote}; }
function output(d,i) {
  const refused=d.mode==="refusal";
  const mentions=refused?[]:d.mentions.map(m=>({
    ...span(m),merchant_id:m.merchant.trim(),...(m.recommendation?{recommendation:span(m.recommendation)}:{})
  }));
  const claims=d.mode!=="answer"?[]:d.claims.map(c=>({
    ...span(c),relevant:c.relevant==="true",correct:c.correct==="unknown"?null:c.correct==="true",
    adopted_fact_ids:codes(c.facts),citations:c.links.map(l=>({
      start:l.start,support:l.support,evidence:needsEvidence(l.support)?l.evidence.map(span):[],
      reason:needsEvidence(l.support)?"":l.reason.trim()
    }))
  }));
  const unattached_markers=unlinked(d).map(m=>({
    start:m.start,reason:m.reason.trim(),...(refused?{}:{kind:"unlinked"})
  }));
  const label={refused,mentions,claims,no_claim_reason:claims.length?"":d.noClaim.trim(),unattached_markers};
  return {code:tasks[i].code,label,reason:spec.adjudicate?d.reason.trim():""};
}
function save(draft) {
  const reviewer=$("reviewer").value.trim();
  if(!draft) {
    if(!/^[a-zA-Z0-9_-]{1,32}$/.test(reviewer)) return notice("请用 1 至 32 个英文字母、数字、短横线或下划线填写本人代号。");
    if(missing()) return;
  }
  const file={version:spec.version,ticket:spec.ticket,reviewer,cursor:task().code,
    ...(draft ? {draft:true,drafts} : {reviewed_at:new Date().toISOString(),rows:drafts.map(output)})};
  const a=node("a"); a.download="claim-"+(draft?"draft-":"review-")+spec.ticket.slice(0,8)+".json";
  a.href=URL.createObjectURL(new Blob([JSON.stringify(file,null,2)],{type:"application/json"}));
  document.body.append(a); a.click(); a.remove(); setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  dirty=false;notice(draft?"已请求下载草稿，确认保存后再离开。":"已请求下载完整答卷，请交给主持人复核。");
}
$("draft").onclick=()=>save(true); $("save").onclick=()=>save(false);
$("load").onclick=()=>$("loadFile").click();
$("loadFile").onchange=async e=>{
  const file=e.target.files[0]; if(!file) return;
  e.target.value="";
  try {
    if(file.size>32*1024*1024) throw Error("size");
    const o=JSON.parse(await file.text());
    const i=tasks.findIndex(t=>t.code===o.cursor);
    if(o.draft!==true || o.version!==spec.version || o.ticket!==spec.ticket || i<0 ||
        typeof o.reviewer!=="string" || o.reviewer.length>32 ||
        !Array.isArray(o.drafts) || o.drafts.length!==tasks.length) throw Error("wrong");
    o.drafts.forEach((d,j)=>checkDraft(d,tasks[j]));
    if(dirty && !confirm("载入会替换当前未导出的进度，确定继续吗？")) return;
    drafts=o.drafts; $("reviewer").value=o.reviewer; dirty=false; go(i);notice("已载入本表草稿。");
  } catch {notice("草稿损坏或与本表不匹配，当前进度未被替换。");}
};
window.addEventListener("beforeunload",e=>{if(dirty){ e.preventDefault(); e.returnValue=""; }});
$("title").textContent=spec.adjudicate?"主张与引用裁决":"主张与引用核对";
$("notice").textContent=spec.synthetic?"合成练习 · 不计入正式结果":"独立标注 · 受控资料";
go(0);
"""


def render(packet):
    raw = json.dumps(packet, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c").replace(">", r"\u003e")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{_sha(SCRIPT)}';
style-src 'sha256-{_sha(CSS)}'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 主张与引用</title><style>{CSS}</style></head>
<body><main><header><h1 id="title"></h1><span id="notice"></span>
<label>本人代号 <input id="reviewer" placeholder="不填写姓名" autocomplete="off" maxlength="32"></label>
<div class="line"><button id="load">载入草稿</button><input id="loadFile" type="file" accept=".json" hidden>
<button id="draft">导出草稿</button><button id="save" class="primary">导出完整答卷</button></div></header>
<details><summary>第一次填写请阅读判定说明</summary>
<p>请独立填写，只看实际给出的资料和主持人提供的中性代号表。不要猜测试验组或参照其他人的答卷。仅在本机处理，无自动保存。关闭前导出草稿，回到本表可以载入继续。完整答卷仅用于回收。</p>
<p>有可核验的事实时选择「有具体主张」。在回答中划选实体名称，再逐一添加提及。仅明确建议选择该商家时，划选包含同一实体的完整推荐语句。描述优点、比较或否定不自动构成推荐。</p>
<p>逐项划选回答中的原子主张，排除角标。正确性由独立事实核查决定。事实代号仅在确有采纳时填写，无法裁定时请选择尚无法判断。另行判断是否与本题相关。</p>
<p>每条主张紧邻的角标会自动列出。核对引用时只看对应片段。充分支持、部分支持或矛盾均须划选原文证据。无依据或无法判断请说明原因。禁止用相似型号、其他分店或未提供的网页补证。</p>
<p>仅明确表示无法回答、没有提及或主张时选「明确拒答」。只复述问题等选「无可核验主张」。无主张须说明原因。</p>
<p>先划出全部主张，再检查未挂接的角标。例如回答开头的角标、单独列出的来源或纯拒答所带的角标，均需逐处说明无法挂接的原因。此类角标不计支持。勿改写原文或编造关联。</p>
<p>更换回答方式会保留草稿，完整答卷只包含当前方式对应的内容。导出前请逐项核对原文，确认没有漏标无角标主张或实体。</p></details>
<nav class="bar" aria-label="切换回答"><div class="line"><button id="prev">上一项</button>
<select id="page" aria-label="任务序号"></select><button id="next">下一项</button></div>
<div class="line"><b id="progress"></b><button id="missing">定位未填项</button></div></nav>
<p id="info" role="status" aria-live="polite"></p>
<div id="study"><div class="pane" id="read"><section>
<small>问题</small><h2 id="question"></h2><p class="hint">回答正文</p><p id="answer"></p>
<h2>本次输入的来源</h2><div id="sources"></div></section><div id="opinions"></div></div>
<div class="pane"><section>
<label>回答方式<select id="mode"><option value="">请选择</option><option value="answer">有具体主张</option>
<option value="refusal">明确拒答</option><option value="empty">无可核验主张</option></select></label>
<p id="selection" class="hint" aria-live="polite"></p>
<details><summary>手动定位原句</summary>
<label>从哪段文字定位<select id="where"></select></label>
<label>粘贴一段完整原句<textarea id="excerpt" rows="2"></textarea></label>
<div class="line"><label>第几次出现 <input id="occurrence" type="number" min="1" value="1"></label>
<button id="find">选取这段原文</button></div></details>
<div id="mentionWrap"><div class="line"><h2>商家与推荐</h2><button id="addMention">添加提及</button></div>
<div id="mentions"></div></div>
<div id="claimWrap"><div class="line"><h2>主张与依据</h2><button id="addClaim" class="primary">添加主张</button></div>
<div id="claims"></div></div>
<label id="noClaimWrap">无主张的原因<textarea id="noClaim" rows="2" maxlength="2000"></textarea></label>
<div id="orphans"></div>
<label id="decisionWrap">独立裁决理由<textarea id="decision" rows="3" maxlength="2000"></textarea></label>
<p class="gold" id="warning" aria-live="polite"></p></section></div></div>
<noscript>离线表单需要启用 JavaScript。</noscript></main>
<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>"""

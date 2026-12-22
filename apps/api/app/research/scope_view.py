"""Self-contained, read-only explorer of synthetic retrieval observations."""

import base64
from hashlib import sha256
import json


_METHODS = ("keyword", "vector", "hybrid", "prev", "trial")
_SCENES = ("covered", "extract_gap", "retrieve_gap", "missing_site", "crawl_gap", "insufficient")


def _public_rows(report):
    """Only expose the display contract. Document IDs belong to a single scene."""
    rows, seen = [], set()
    for source in report["rows"]:
        row = {key: source[key] for key in (
            "split", "group", "case", "sector", "merchant", "question", "check", "scene"
        )}
        key = (row["split"], row["case"], row["scene"])
        if (key in seen or row["split"] not in ("fresh", "seen") or row["scene"] not in _SCENES
                or row["sector"] not in ("dining", "mouse")):
            raise ValueError("invalid or repeated scope scene")
        seen.add(key)
        docs = row["documents"] = []
        indexed, ids = set(), set()
        for doc in source["documents"]:
            if (doc["id"] in ids or type(doc["indexed"]) is not bool or doc["layer"] not in ("site", "kb")
                    or doc["role"] not in ("target", "foil", "unrelated")):
                raise ValueError("invalid scope source")
            ids.add(doc["id"])
            if doc["indexed"]:
                indexed.add(doc["id"])
            docs.append({k: doc[k] for k in ("id", "text", "indexed", "role", "layer")})
        methods = row["methods"] = {}
        for name in _METHODS:
            item = source["methods"][name]
            hits = item["hits"]
            if (len(hits) != len(set(hits)) or len(hits) > 3 or not set(hits) <= indexed
                    or len(hits) != len(item["scores"]) or len(hits) != len(item["match_methods"])):
                raise ValueError("invalid ranked evidence")
            methods[name] = {k: item[k] for k in (
                "hits", "scores", "match_methods", "elapsed_ms", "reason", "route", "attempts"
            )}
        rows.append(row)
    if not rows:
        raise ValueError("empty scope report")
    return rows


def render(report: dict) -> str:
    """Render previously scored traces. No files, queries or model calls."""
    data = json.dumps(_public_rows(report), separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    # A JSON script block is still parsed by the HTML tokenizer.
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    digest = base64.b64encode(sha256(_SCRIPT.encode()).digest()).decode()
    return (_PAGE.replace("@SCRIPT_HASH@", digest) + data
            + '</script><script>' + _SCRIPT + '</script></body></html>\n')


_PAGE = """<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-@SCRIPT_HASH@'; base-uri 'none'; form-action 'none'">
<title>首条证据的适用条件 · 见引</title>
<style>
:root{--pine:#154939;--ink:#1e352e;--muted:#52665f;--line:#d5dfd6;--mint:#e3f1e7;--sand:#f6f5ee;--rust:#944116;--amber:#fff0dc;--white:#fffefa}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--sand);color:var(--ink);font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{width:min(1140px,94%);margin:0 auto;padding:25px 0}
header,.row,.actions,.metric,.bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,.bar,.metric{justify-content:space-between}
header{padding:0 0 15px;border-bottom:1px solid var(--line)}
.logo{display:flex;align-items:center;gap:12px;color:var(--pine);font-weight:700;letter-spacing:.04em}
.logo b{font:700 23px Georgia,serif;letter-spacing:.09em}
.logo i{border:2px solid var(--pine);border-radius:50% 50% 5px 50%;height:26px;width:26px;background:linear-gradient(140deg,transparent 53%,#dbad64 54% 61%,transparent 62%)}
h1,h2,p,blockquote{margin:0}h1,h2{color:var(--pine);line-height:1.45}
h1{font-size:clamp(22px,2.7vw,31px);margin:18px 0 5px}
h2{font-size:clamp(18px,2.2vw,23px);line-height:1.55}
small,.secondary,.hint{color:var(--muted);font-size:13px}
.hint{margin-top:6px}
button,select{font:inherit;font-size:14px;color:var(--pine);background:var(--white);border:1px solid #a8bbb0;padding:8px 12px;border-radius:10px;cursor:pointer;max-width:100%}
button:hover:not(:disabled),select:hover,summary:hover{background:var(--mint)}
button:disabled{cursor:default;opacity:.6}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #b97522;outline-offset:2px}
label{font-size:13px;color:var(--muted);display:flex;align-items:center;gap:9px}
select{font-weight:600;text-overflow:ellipsis}
#split{background:var(--pine);color:#fff;min-width:155px}
#metrics,.selectors,#comparison,.numbers{display:grid;gap:14px}
#metrics{grid-template-columns:repeat(5,1fr);margin:14px 0 10px}
.stat{padding:12px 16px;background:#fffdfa;border:1px solid var(--line);border-radius:15px}
.stat.active{background:var(--mint);border-color:#97bda8}
.stat strong{font-size:25px;color:var(--pine)}
.metric{gap:3px 5px;font-size:14px}
progress{appearance:none;display:block;height:5px;width:100%;background:#dde5db;border:0;border-radius:10px;overflow:hidden;margin:7px 0}
progress::-webkit-progress-bar{background:#d8e4da}progress::-webkit-progress-value{background:#36775d}progress::-moz-progress-bar{background:#36775d}
summary{color:var(--pine);cursor:pointer;font-size:14px;font-weight:600;padding:5px 0}
#details{margin-top:3px}
.selectors{margin:15px 0 10px;grid-template-columns:minmax(0,1fr) minmax(230px,.6fr)}
.selectors label{display:block}.selectors select{display:block;margin-top:4px;width:100%}
.box{padding:19px 22px;border-radius:18px;background:var(--white);border:1px solid var(--line)}
#focus{margin-top:17px}
.actions{gap:7px;margin-top:8px}
.actions button{font-size:13px;padding:6px 10px}
#question{margin:15px 0 4px}#check{margin:3px 0 10px}
.state{font-size:14px;border-left:3px solid #6d947e;padding:7px 12px;background:#f3f7f1}
.state.empty{border-color:#b47327;background:var(--amber)}
#comparison{grid-template-columns:repeat(2,minmax(0,1fr));margin:14px 0}
article.box{padding:17px 20px}
article .bar{padding-bottom:10px;border-bottom:1px solid var(--line)}
.result{margin-top:13px}
.pill{display:inline-block;font-size:13px;font-weight:650;border-radius:8px;padding:3px 9px;background:#ecefe9;color:#4a6056}
.target{color:#13513b;background:#ddf3e4}.foil{color:var(--rust);background:var(--amber)}
blockquote{font-size:16px;line-height:1.8;white-space:pre-wrap;margin:8px 0}
.evidence{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}
.evidence blockquote{font-size:14px}
.route{font-size:13px;color:var(--muted);padding:10px 0 4px}
.numbers{grid-template-columns:1.1fr 1fr 1fr 1fr;align-items:center;text-align:center;padding:9px 0;gap:4px;font-size:14px}
.numbers+.numbers{border-top:1px solid var(--line)}
.numbers span:first-child{text-align:left}
#summary details{padding:0 4px}
footer{margin:19px 0 6px;color:var(--muted);font-size:13px}
footer p+p{margin-top:6px}
@media(max-width:860px){#metrics{grid-template-columns:repeat(3,1fr);gap:8px}.box,article.box{padding:15px}.stat{padding:10px 12px}}
@media(max-width:660px){
main{width:calc(100% - 28px);padding:16px 0}
header{gap:9px}.logo{font-size:13px;gap:8px}.logo b{font-size:19px}.logo i{width:21px;height:21px}
header label{width:100%;justify-content:space-between}#split{min-width:0}
#metrics{grid-template-columns:repeat(2,minmax(0,1fr));margin:11px 0 6px}
.stat:last-child{grid-column:span 2;display:flex;align-items:center;justify-content:space-between;gap:10px}
.stat:last-child progress{display:none}
.stat:last-child .metric{gap:12px}
.stat strong{font-size:22px}.metric{font-size:13px}
#comparison,.selectors{grid-template-columns:1fr;gap:10px}
.actions{gap:5px}.actions button{padding:7px 9px}.row{gap:5px 10px}
.numbers{font-size:12px}#focus{margin-top:12px}.selectors{margin:8px 0 12px}
article .bar{gap:7px}label{gap:5px}select{padding:9px 8px}
}
</style></head><body><main>
<header><div class="logo"><i aria-hidden="true"></i><b>见引</b>离线检索对照</div>
<label>合成开发实验<select id="split" aria-label="题组"></select></label></header>
<noscript>请使用支持 JavaScript 的本地浏览器查看已保存的检索记录。</noscript>
<section id="summary" aria-label="本组汇总">
<h1>首条证据，条件对得上吗？</h1>
<p id="population" class="secondary"></p>
<div id="metrics"></div>
<details><summary>查看可检索范围与前三条结果</summary>
<p class="hint">首条命中要求第一条就是本题的直接依据。无可用依据或无返回也在上方分母内，按未命中计。错取近似项指首条属于另一条件的资料。</p>
<div id="details"></div>
<p class="hint">第一列比例只计有直接依据可检索的场景。第二列按资料条数计算，网页与知识分开计。最后一列显示没有可检索依据时仍返回线索的场景比例。分母为零时显示横线。</p></details>
</section>
<section id="focus" class="box" aria-label="逐题复核">
<div class="bar"><b>逐题复核</b><small id="delta"></small></div>
<div class="selectors">
<label>基础题 · 括号内为右侧比左侧多命中的场景数<select id="case" aria-label="基础题"></select></label>
<label>资料状态 · 按实验设置<select id="scene" aria-label="资料状态"></select></label>
</div>
<div class="actions"><button type="button" id="gain"></button><button type="button" id="loss"></button><button type="button" id="wrong"></button></div>
<div aria-live="polite"><h2 id="question"></h2><p id="check"></p><p id="state" class="state"></p></div>
</section>
<section id="comparison" aria-label="同题检索对照">
<article class="box"><div class="bar"><label>左侧<select id="left" aria-label="左侧方法"></select></label><small id="leftTime"></small></div><div id="leftResult" class="result"></div></article>
<article class="box"><div class="bar"><label>右侧<select id="right" aria-label="右侧方法"></select></label><small id="rightTime"></small></div><div id="rightResult" class="result"></div></article>
</section>
<details id="inventory" class="box"><summary>核对本场景的全部原文与索引状态</summary><div id="sources"></div></details>
<footer><p>这里回放本机保存的检索结果。每题各状态共享商家与问法，不能当作独立抽样。网页与知识采用不同检索通道。各次耗时包含实际补查，检索分只供同一方法内参考。</p>
<p>商家与资料均为虚构。新题由 AI 在检索规则冻结后编写，尚无真人独立判读。检索命中无法证明模型回答正确、网页修改有效或真实平台推荐增加。</p></footer>
</main><script type="application/json" id="data">"""


_SCRIPT = r"""
"use strict";
const el = id => document.getElementById(id);
const rows = JSON.parse(el("data").textContent);
const splits = {fresh:"冻结后新题", seen:"原开发题"};
const names = {keyword:"固定关键词", vector:"固定向量", hybrid:"固定混合", prev:"原自适应", trial:"新自适应"};
const scenes = {
  covered:["已覆盖","网页和已入索引的知识都有直接依据。"],
  extract_gap:["漏抽取","网页有直接依据，知识库未收录该事实。"],
  retrieve_gap:["索引滞后","网页有直接依据，对应知识已录入但尚未进入检索索引。"],
  missing_site:["网页缺口","网页已采集但缺少该事实，已入索引的知识能回答。"],
  crawl_gap:["未采集","没有采集网页，仅知识可检索，无法推断原网页是否缺少该事实。"],
  insufficient:["证据不足","网页与知识均缺少直接依据。"]
};
const routes = {keyword:"关键词",vector:"向量",hybrid:"混合",graph:"知识图谱",combined:"图谱与关键词",comparison:"逐家对照"};
const roles = {target:"直接依据",foil:"相近条件",unrelated:"其他属性"};
const firstRoles = {target:"首条命中",foil:"首条错取相近条件",unrelated:"首条为其他属性",empty:"未返回资料"};
const layer = {kb:"知识",site:"网页"};
function node(tag, text, cls="") {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.textContent = text;
  return n;
}
function options(id, items, chosen) {
  el(id).replaceChildren(...items.map(([v,t]) => new Option(t,v)));
  el(id).value = chosen;
}
function lookup(r, id) { return r.documents.find(d => d.id === id); }
function first(r, name) { return lookup(r,r.methods[name].hits[0])?.role || "empty"; }
function ok(r, name) { return first(r,name) === "target"; }
function total(list, pred) { return list.filter(pred).length; }
function target(r) { return r.documents.filter(d => d.role === "target" && d.indexed); }
function signed(v) { return v > 0 ? "+" + v : String(v); }
function ratio(n,d) { return d ? n + " / " + d : "—"; }
function showPath(path) { return path.map(key => routes[key] || key).join(" → "); }
let data, cases, current, left = "prev", right = "trial";
const gain = r => ok(r,right) && !ok(r,left);
const loss = r => ok(r,left) && !ok(r,right);
const wrong = r => first(r,right) === "foil" || first(r,left) === "foil";
const difference = list => total(list,gain)-total(list,loss);
function numbers(values) {
  const line = node("div","","numbers");
  line.append(...values.map(value => node("span",value)));
  el("details").append(line);
}
function summary() {
  const size = data.length, available = total(data,r => target(r).length), noTarget = size-available;
  const docs = data.reduce((n,r) => n+target(r).length,0);
  el("population").textContent = cases.length+" 道基础题，共 "+size+" 个场景，其中 "+available+
    " 个有直接依据可检索。下方按全部场景计算首条命中。";
  el("metrics").replaceChildren();
  el("details").replaceChildren();
  numbers(["检索方式","有依据时首条命中","前三条召回","无依据仍返回"]);
  for (const [method,name] of Object.entries(names)) {
    const hits = total(data,r => ok(r,method));
    const card = node("div","","stat"+([left,right].includes(method)?" active":""));
    const heading = node("div",name,"metric");
    const result = node("span","");
    result.append(node("strong",hits),node("small"," / "+size));
    heading.append(result);
    const bar = node("progress","");
    bar.max = size;
    bar.value = hits;
    bar.setAttribute("aria-label", name+"首条命中");
    card.append(heading,bar,node("small","错取近似项 "+total(data,r => first(r,method)==="foil")+" 次"));
    el("metrics").append(card);
    const recall = data.reduce((n,r) => n+total(target(r),d => r.methods[method].hits.includes(d.id)),0);
    const returned = total(data,r => !target(r).length && r.methods[method].hits.length);
    numbers([name,ratio(hits,available),ratio(recall,docs),ratio(returned,noTarget)]);
  }
  const deltas = cases.map(id => difference(data.filter(r => r.case===id)));
  el("delta").textContent = names[right]+" 相对 "+names[left]+" · "+total(deltas,n=>n>0)+" 题提高 · "+
    total(deltas,n=>n===0)+" 题持平 · "+total(deltas,n=>n<0)+" 题下降";
  for (const [id,pred,label] of [["gain",gain,"仅右侧命中"],["loss",loss,"仅左侧命中"],["wrong",wrong,"首条错取近似项"]]) {
    const hits = data.filter(pred);
    el(id).textContent = label+" · "+hits.length;
    el(id).disabled = !hits.length;
    el(id).onclick = () => {
      const match = hits.find(row => data.indexOf(row)>data.indexOf(current)) || hits[0];
      if (match) pick(match);
    };
  }
}
function evidence(doc, title, suffix) {
  const part = node("div","","evidence");
  const line = node("div","","row");
  line.append(node("span",title,"pill "+doc.role),node("small",layer[doc.layer]+" "+doc.id+" · "+suffix));
  part.append(line,node("blockquote",doc.text));
  return part;
}
function trace(side, method) {
  const result = el(side+"Result"), info = current.methods[method], status = first(current,method);
  el(side+"Time").textContent = "耗时 "+info.elapsed_ms+" ms";
  const title = node("div","","row");
  title.append(node("span",firstRoles[status],"pill "+status));
  result.replaceChildren(title);
  if (info.hits.length) {
    const doc = lookup(current,info.hits[0]);
    title.append(node("small",layer[doc.layer]+" "+doc.id+" · 已入索引"));
    result.append(node("blockquote",doc.text));
  } else {
    result.append(node("p","本次检索为空，未补入其他资料。","hint"));
  }
  const path = showPath(info.attempts);
  result.append(node("p","检索路径　"+(path || showPath([info.route])),"route"),node("p",info.reason,"secondary"));
  if (!info.hits.length) return;
  const details = node("details","");
  details.append(node("summary","查看排名与分数（"+info.hits.length+" 条）"));
  info.hits.forEach((id,i) => {
    const doc = lookup(current,id);
    const suffix = showPath([info.match_methods[i]]) + " · 得分 "+info.scores[i];
    details.append(evidence(doc, "第 "+(i+1)+" 条 · "+roles[doc.role],suffix));
  });
  result.append(details);
}
function pick(r) {
  current = r;
  options("case",cases.map(id => {
    const group = data.filter(row => row.case === id), one = group[0];
    const label = one.sector==="mouse"?"无线鼠标":"餐饮";
    return [id,id.toUpperCase()+" · "+label+" · "+one.merchant+"（"+signed(difference(group))+"）"];
  }),r.case);
  options("scene",data.filter(x=>x.case===r.case).map(x => {
    const status = gain(x)?"仅右侧命中":loss(x)?"仅左侧命中":ok(x,left)?"均命中":target(x).length?"均未命中":"无依据";
    return [x.scene,scenes[x.scene][0]+" · "+status];
  }),r.scene);
  el("question").textContent = r.question;
  el("check").textContent = "核对条件　"+r.check;
  const count = target(r).length;
  el("state").className = "state"+(count?"":" empty");
  el("state").textContent = scenes[r.scene][1]+(count?" 可检索直接依据 "+count+" 条。":" 本场景不可作答，检索线索不能代替依据。");
  trace("left",left);
  trace("right",right);
  el("sources").replaceChildren(...r.documents.map(doc =>
    evidence(doc,roles[doc.role],doc.indexed?"已入索引，可检索":"未入索引，不可检索")));
}
function setSplit() {
  data = rows.filter(r => r.split===el("split").value);
  const order = Object.keys(scenes);
  data.sort((a,b) => a.case.localeCompare(b.case,"en",{numeric:true}) || order.indexOf(a.scene)-order.indexOf(b.scene));
  cases = [...new Set(data.map(r => r.case))];
  summary();
  pick(data.find(r=>wrong(r) && (gain(r)||loss(r))) || data.find(r=>gain(r)||loss(r)) || data.find(wrong) || data[0]);
}
const groups = Object.entries(splits).filter(([key]) => rows.some(r=>r.split===key));
options("split",groups,groups[0][0]);
options("left",Object.entries(names),left);
options("right",Object.entries(names),right);
el("split").onchange = setSplit;
el("case").onchange = () => {
  const group = data.filter(r=>r.case===el("case").value);
  pick(group.find(r=>r.scene===current.scene) || group[0]);
};
el("scene").onchange = () => pick(data.find(r=>r.case===current.case && r.scene===el("scene").value));
for (const side of ["left","right"]) {
  el(side).onchange = () => {
    if (el("left").value === el("right").value) {
      if (side==="left") el("right").value = left;
      else el("left").value = right;
    }
    left = el("left").value;
    right = el("right").value;
    summary();
    pick(current);
  };
}
setSplit();
"""

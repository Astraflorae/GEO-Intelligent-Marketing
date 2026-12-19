"""Render the recorded before/after QA routing decisions offline. Never run the app."""

import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import check_scoped_qa as source

REPLAY = source.BASE.parent / "scoped_qa"
OUTCOMES = {
    "generation_requested": "请求生成",
    "quote": "引用原文",
    "conflicting_evidence": "资料冲突",
    "insufficient_scoped_evidence": "条件待核",
    "conflicting_scoped_evidence": "条件冲突",
    "no_knowledge": "未找到资料",
}
KINDS = {"products": "产品", "hours": "营业时间", "faq": "常见问题", "contact": "联系", "address": "地址"}
EXAMPLES = {
    "d02": ("周五接单", ["a03", "a02"], "停止接单和打烊是两个时间。核对周五的接单说明，再看同店的营业时间。"),
    "m02": ("型号连接", ["x01", "x02"], "K2 与 K5 属于同一系列。K5 的接收器说明不能用来判断 K2 的连接方式。"),
    "m09": ("整机保修", ["z01", "z02"], "型号、购买月份、渠道和起算日相同，两处资料分别写了 12 个月和 24 个月。"),
    "d05": ("周二打烊", ["b02", "b03"], "同店周二的打烊时间有两种说法，两版都保留冲突供核对。"),
    "m01": ("连接与重量", ["x02", "x04"], "两条资料分别说明 K5 可单独用接收器、装入原配电池后重 84 克。资料已返回，修订版仍未回答这道复合题。"),
    "m10": ("直连与静音", ["z03", "z05"], "两条资料分别说明 V5 可免接收器直连、左右键均为静音按键。资料已返回，修订版仍未回答这道复合题。"),
}


def _read(stage, items, questions):
    check = source.require
    doc = json.loads((REPLAY / (stage + ".json")).read_text(encoding="utf-8"))
    version = source.REVISION if stage == "before" else "current"
    check(doc["version"] == version and doc["protocol"] == source.VERSION, "unexpected replay")
    check(doc["script"] == source.digest(source.SCRIPT) and re.fullmatch("[0-9a-f]{64}", doc["code"]),
          "replay metadata drift")
    check(doc["inputs"] == {f: source.digest(source.BASE / f) for f in ("dining.json", "mouse.json")},
          "different development inputs")
    check(doc["flagged"] == sorted(set(doc["flagged"])) and set(doc["flagged"]) <= items.keys(),
          "unknown conflict marker")
    rows = doc.pop("rows")
    check([r["id"] for r in rows] == list(questions), "question inventory or order changed")
    check(doc["counts"] == dict(Counter(r["outcome"] for r in rows)), "incorrect outcome counts")
    for row in rows:
        scope, prompt = questions[row["id"]]
        outcome, refs, candidates = row["outcome"], row["cited"], row["sources"]
        check(row["question"] == prompt and outcome in OUTCOMES, "wrong question or outcome")
        check(all(i in items and i.startswith(scope) for i in candidates)
              and candidates == sorted(set(candidates)) and refs == sorted(set(refs))
              and set(refs) <= set(candidates), "citation or merchant mismatch")
        if outcome == "generation_requested":
            check(not row["text"] and not refs and row["trust"] == "not_applicable", "unexpected generation")
        elif outcome == "quote":
            check(row["trust"] == "grounded" and len(refs) == 1 and items[refs[0]]["text"] in row["text"],
                  "untraceable quote")
        else:
            check(row["text"] and row["trust"] != "grounded", "invalid abstention")
    return doc, {r["id"]: r for r in rows}


def payload():
    merchants, items, questions = source.documents()
    before, old = _read("before", items, questions)
    after, new = _read("after", items, questions)
    for key in ("m01", "m10"):
        source.require(new[key]["outcome"] == "insufficient_scoped_evidence"
                       and set(EXAMPLES[key][1]) <= set(new[key]["sources"]), "check compound examples")
    for key in ("d02", "m02"):
        source.require(new[key]["outcome"] == "quote" and new[key]["cited"] == EXAMPLES[key][1][:1],
                       "check quote example")
    for key, row in (("d05", old["d05"]), ("d05", new["d05"]), ("m09", new["m09"])):
        source.require(row["outcome"] == "conflicting_evidence" and row["cited"] == EXAMPLES[key][1],
                       "check conflict example")
    records = []
    for qid, (scope, prompt) in questions.items():
        name, sector = merchants[scope]
        docs = [dict(id=i, kind=KINDS[d["kind"]], text=d["text"])
                for i, d in items.items() if i.startswith(scope)]
        source.require(len(docs) == 5, "merchant inventory")
        records.append(dict(id=qid, question=prompt, merchant=name, docs=docs,
                            sector="餐饮" if sector == "餐饮" else "无线鼠标", before=old[qid], after=new[qid]))
    labels = {k: v for k, v in OUTCOMES.items() if k in before["counts"] or k in after["counts"]}
    return dict(before=before, after=after, records=records, labels=labels, examples=EXAMPLES)


_HTML = """<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-@CSSHASH@'; script-src 'sha256-@JSHASH@'; base-uri 'none'; form-action 'none'">
<title>见引 · 问答分流回放</title><style>@CSS@</style></head><body>
<header><div class="wrap line">
 <div class="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#135948"/>
 <path d="M8 22h4c4 0 3-12 8-12h4m-4-3 4 3-4 3M8 10h3m7 10 2 2h4m-4-3 4 3-4 3" stroke="#f3f9ee" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>
  见引<span>研发记录</span></div>
 <div class="quiet">合成开发集<span class="sep">/</span>离线回放</div>
</div></header>
<main class="wrap">
<noscript>请在支持 JavaScript 的浏览器中离线打开此页。</noscript>
<section class="overview">
 <div class="intro">
  <p class="kicker">餐饮与无线鼠标 · 6 家虚构商户</p><h1>问答在生成前如何分流</h1>
  <p>同一批 24 道题分别走过两版问答流程。检测到生成请求就停止，<b>未运行模型</b>。数量只描述处理路径，不代表回答准确率或真实商家效果。</p>
 </div>
 <div class="chart" aria-label="两版分流计数">
  <div class="line"><h2>每版 24 题</h2><span class="quiet">单位为题</span></div>
  <div id="bars" aria-hidden="true"></div><div id="legend"></div>
 </div>
</section>
<section class="reader">
 <div class="toolbar">
  <div class="picker">
   <label for="question">逐题回放</label>
   <select id="question" aria-label="选择一道题"></select>
   <div class="nav"><button id="prev" aria-label="上一题">‹</button><span id="index"></span><button id="next" aria-label="下一题">›</button></div>
  </div>
  <div class="choices">
   <div class="shortcuts" id="focus"><span>重点案例</span></div>
   <div class="shortcuts" id="gaps"><span>有证据仍未作答</span></div>
  </div>
 </div>
 <div class="columns">
  <section class="reply" aria-live="polite">
   <div class="meta"><span id="qid"></span><span id="identity"></span></div>
   <h2 id="claim"></h2>
   <div id="stages"></div>
   <section id="guide"><h3>核对要点</h3><p id="hint"></p><div id="compareRefs"></div></section>
  </section>
  <section class="library" aria-label="同店资料">
   <div class="line"><h2 id="inventory">同店资料</h2>
    <button id="expand" aria-expanded="false" aria-controls="docs"></button></div>
   <p class="quiet">按编号展示，顺序不代表检索排名。点选编号可定位原文。</p>
   <div id="docs"></div>
  </section>
 </div>
</section>
<details><summary>回放条件与版本记录</summary>
 <p>临时数据库中每家录入 5 条结构化资料，模拟已审核、新鲜且可信度为 80 的状态。停用向量嵌入，逐题新建对话。程序在模型入口停止，保留检索来源和规则响应。前后两版使用同一批已知开发题，不能替代独立留出评测。</p>
 <p>“候选”表示返回给用户查看的条目。“引用”表示规则摘录了原句。“核对”表示系统保留冲突来源供复查。模型未接收本次请求，页面没有推测模型会怎样作答。</p>
 <dl id="hashes"></dl>
</details>
</main>
<script type="application/json" id="payload">@DATA@</script>
<script>@JS@</script></body></html>
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#17312c;--green:#135948;--muted:#576e67;--line:#dbe3df;--soft:#f4f7f5;
 --gold:#906019;--rose:#a9493f;--slate:#576b7a}
body{margin:0;background:#f4f6f3;color:var(--ink);font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,2.6vw,35px);line-height:1.35;letter-spacing:-.035em;margin:7px 0 11px}
h2{font-size:17px}h3{font-size:14px}p,.line,article{overflow-wrap:anywhere}
.wrap{max-width:1240px;padding:0 36px;margin:auto}
header{background:white;border-bottom:1px solid var(--line)}header .wrap{height:65px}
.line,.brand,.nav,.choices,.shortcuts,.meta,.refs{display:flex;align-items:center;gap:10px}
.line{justify-content:space-between}.brand{font-size:20px;font-weight:700;letter-spacing:.04em}
.brand svg{width:32px;height:32px}.brand span{font-size:14px;font-weight:500;border-left:1px solid var(--line);padding-left:15px;margin-left:5px}
.quiet,.brand span,.intro p,details{color:var(--muted)}.quiet,.kicker,.meta,details{font-size:13px}
.sep{margin:0 11px;color:#9aaeaa}.overview{display:grid;grid-template-columns: .93fr 1.07fr;gap:50px;align-items:center;margin:26px 0}
.intro p{max-width:485px}.intro b,.intro .kicker{color:var(--green);font-weight:650}
.chart,.reader{background:white;border:1px solid var(--line);border-radius:17px;box-shadow:0 3px 6px #122c2104}
.chart{padding:16px 22px}.chart h2{font-size:15px}
#bars{margin:11px 0 13px;display:grid;gap:9px}.bar{display:flex;gap:14px;align-items:center;font-size:13px;color:var(--muted)}
.stack{display:flex;flex:1;overflow:hidden;height:13px;border-radius:4px;gap:2px}
.stack svg{display:block;width:100%;height:100%}
#legend{display:flex;gap:8px;justify-content:space-between;font-size:13px;flex-wrap:wrap}
.generation_requested{--color:var(--slate);--dot:#98aab5;--bg:#eef2f5}
.quote{--color:#0d644a;--dot:#238262;--bg:#e4f3ec}
.conflicting_evidence,.conflicting_scoped_evidence{--color:var(--rose);--dot:#cc6956;--bg:#fcedea}
.insufficient_scoped_evidence,.no_knowledge{--color:var(--gold);--dot:#d4a045;--bg:#fcf4de}
.key{color:var(--muted)}.key strong{display:block;color:var(--ink);font-variant-numeric:tabular-nums;font-size:16px;margin-left:14px;line-height:1.4}
.key strong span{font-weight:400;color:var(--muted)}.key i,.status:before{content:"";display:inline-block;width:8px;height:8px;border-radius:3px;background:var(--dot);margin-right:6px}
.segment{fill:var(--dot);stroke:white;stroke-width:.4}
button,select{font:inherit;color:inherit;cursor:pointer;background:white;border:1px solid #ccd9d3;border-radius:8px}
button:hover,select:hover{border-color:var(--green);background:var(--soft)}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #278368;outline-offset:3px}
button:disabled{opacity:.4;cursor:default}.toolbar{padding:19px 26px 16px;border-bottom:1px solid var(--line)}
.picker{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:20px}
label{font-size:18px;font-weight:700}select{width:100%;min-width:0;height:42px;padding:0 12px;text-overflow:ellipsis}
.nav{font-size:14px;font-variant-numeric:tabular-nums}.nav button{font:25px/1 Arial;width:37px;height:37px}
.choices{flex-wrap:wrap;gap:12px 22px;margin-top:13px}.shortcuts{gap:7px;flex-wrap:wrap}
.shortcuts span{font-size:13px;color:var(--muted);margin-right:4px}#gaps span{color:var(--gold)}
.shortcuts button{font-size:13px;padding:5px 9px;border:1px solid var(--line);background:white}
.shortcuts small{font:12px Consolas,monospace;opacity:.87;margin-right:6px}
.shortcuts button[aria-pressed=true]{background:var(--green);color:white;border-color:var(--green)}
.shortcuts button:hover{border-color:var(--green)}
.columns{display:grid;grid-template-columns:1.1fr 1fr}.columns>section{min-width:0;padding:24px 26px}
.meta{color:var(--muted)}#qid,.docid,.ref{font:600 14px/1.5 Consolas,monospace}
#qid{color:white;background:var(--green);padding:1px 8px;border-radius:5px}
#claim{margin:11px 0 18px;font-size:clamp(19px,1.8vw,23px);line-height:1.5;overflow-wrap:anywhere}
.stage{border-top:1px solid var(--line);padding:14px 0}
.stage p{white-space:pre-line;margin:8px 0 0;line-height:1.75}
.stage.generation_requested p{color:var(--muted);font-size:14px}
.status{color:var(--color);background:var(--bg);border-radius:6px;padding:2px 9px;font-size:13px;font-weight:600}
.refs,#compareRefs{font-size:13px;color:var(--muted);margin-top:8px;gap:6px;display:flex;align-items:center;flex-wrap:wrap}
.ref,.docid{color:var(--green)}.ref{border:1px solid #bdd6ca;background:#f8fcfa;font-size:13px}
#guide{padding:14px 16px;background:#f2f7f4;border-radius:10px;font-size:14px;line-height:1.7}
#guide h3{color:var(--green);margin-bottom:4px}#guide[hidden]{display:none}
.library{background:#fafbf9;border-left:1px solid var(--line);border-radius:0 0 17px 0}
.library>.quiet{margin:4px 0 13px}#expand{padding:4px 10px;font-size:13px}
#docs{display:grid;gap:10px}article{background:white;border:1px solid var(--line);border-radius:11px;padding:13px 15px;scroll-margin:24px}
article[data-priority=true]{border-left:4px solid #348368;padding-left:12px}
article:focus{outline:3px solid var(--green);outline-offset:2px}
article .line{gap:7px;flex-wrap:wrap;justify-content:start}article .line .quiet{margin-right:auto}
article p{margin-top:6px;font-size:14px;line-height:1.75}
.badge{font-size:12px;line-height:1.5;padding:2px 6px;border-radius:4px;color:var(--color);background:var(--bg)}
.badge.none{color:#6b736e;background:#fafafa}
details{padding:16px 0 34px}summary{cursor:pointer;width:fit-content}details p{margin-top:12px;max-width:90ch}
dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:5px 14px}dd{font-family:Consolas,monospace;overflow-wrap:anywhere;margin:0}
@media(max-width:910px){
 .wrap{padding:0 22px}.overview{gap:22px}.intro p{font-size:14px}.chart{padding:13px 15px}
 .columns>section,.toolbar{padding:18px}.choices{gap:9px}.shortcuts{gap:6px}
}
@media(max-width:775px){
 .overview,.columns{grid-template-columns:minmax(0,1fr)}.overview{margin:18px 0;gap:14px}
 .intro p{max-width:none}.library{border:0;border-top:1px solid var(--line);border-radius:0 0 17px 17px}
 .picker{grid-template-columns:1fr auto;gap:10px}.picker select{grid-column:1/-1;grid-row:2;font-size:14px}
 .nav button{width:34px;height:34px}.toolbar{padding:14px 16px}.columns>section{padding:18px 16px}
}
@media(max-width:540px){
 .wrap{padding:0 13px}header .wrap{height:52px}.brand{font-size:17px;gap:7px}.brand svg{width:27px;height:27px}
 .brand span{font-size:12px;padding-left:10px;margin-left:2px}header .quiet,.intro .kicker{font-size:12px}.sep{margin:0 6px}
 h1{font-size:25px;margin:4px 0 7px}.chart,.reader{border-radius:13px}.chart{padding:12px 14px}
 #bars{margin:7px 0;gap:5px}.stack{height:11px}#legend{font-size:12px;gap:4px}.key strong{font-size:14px}
 .shortcuts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));width:100%}
 .shortcuts span{grid-column:1/-1}.shortcuts button{padding:6px 3px}.choices{margin-top:11px}
 .stage{padding:12px 0}#claim{margin:9px 0 12px}.ref{padding:4px 9px}
}
"""


_JS = """
'use strict';
const el = id => document.getElementById(id);
const put = (id, content) => {el(id).textContent = content;};
function node(tag, text, cls) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}
const data = JSON.parse(el('payload').textContent);
const {records, labels, examples} = data;
const pairs = [['before','基线'], ['after','修订']];
const svgNS = 'http://www.w3.org/2000/svg';
for (const [key,name] of pairs) {
  const row = node('div',name,'bar');
  const stack = node('div',null,'stack');
  const svg = document.createElementNS(svgNS,'svg');
  svg.setAttribute('viewBox','0 0 100 8');
  svg.setAttribute('preserveAspectRatio','none');
  let start = 0;
  for (const id of Object.keys(labels)) {
    const n = data[key].counts[id] ?? 0;
    if (!n) continue;
    const block = document.createElementNS(svgNS,'rect');
    block.setAttribute('class','segment ' + id);
    block.setAttribute('x',100 * start / records.length);
    block.setAttribute('width',100 * n / records.length);
    block.setAttribute('height',8);
    svg.append(block);
    start += n;
  }
  stack.append(svg); row.append(stack); el('bars').append(row);
}
for (const [id,title] of Object.entries(labels)) {
  const box = node('div',null,'key ' + id);
  const a = data.before.counts[id] ?? 0, b = data.after.counts[id] ?? 0;
  const value = node('strong');
  value.append(node('span',a + ' → '),String(b));
  box.append(node('i'),title,value);
  box.setAttribute('aria-label',title + '，基线 ' + a + ' 题，修订 ' + b + ' 题');
  el('legend').append(box);
}
const select = el('question');
const buttons = new Map();
for (const r of records) {
  select.add(new Option([r.id,r.merchant,r.question].join(' · '),r.id));
}
for (const [id,[name]] of Object.entries(examples)) {
  const b = node('button');
  b.append(node('small',id),name);
  b.onclick = () => show(id);
  buttons.set(id,b);
  el(['m01','m10'].includes(id) ? 'gaps' : 'focus').append(b);
}
let current, expanded;
function refButton(id) {
  const btn = node('button',id,'ref');
  btn.setAttribute('aria-label','核对原文 ' + id);
  btn.onclick = () => {
    const doc = el('doc-' + id);
    doc.focus({preventScroll:true});
    doc.scrollIntoView({block:'nearest'});
  };
  return btn;
}
function displayDocs() {
  const r = current;
  const related = new Set([...r.before.sources, ...r.after.sources, ...(examples[r.id]?.[1] ?? [])]);
  const docs = expanded ? r.docs : r.docs.filter(d => related.has(d.id));
  put('inventory','同店资料 · ' + docs.length + ' / ' + r.docs.length);
  el('expand').hidden = related.size === r.docs.length;
  el('expand').setAttribute('aria-expanded',String(expanded));
  put('expand', expanded ? '仅看相关' : '展开全部');
  el('docs').replaceChildren();
  for (const d of docs) {
    const card = node('article');
    card.tabIndex = -1; card.id = 'doc-' + d.id;
    const top = node('div',null,'line');
    top.append(node('span',d.id,'docid'),node('span',d.kind,'quiet'));
    card.dataset.priority = String(r.after.cited.includes(d.id));
    for (const [key,name] of pairs) {
      const s = r[key];
      if (!s.sources.includes(d.id)) continue;
      const cited = s.cited.includes(d.id);
      const value = !cited ? '候选' : s.outcome === 'quote' ? '引用' : '核对';
      top.append(node('span',name + ' · ' + value,'badge ' + (cited ? s.outcome : 'generation_requested')));
    }
    if (top.childElementCount === 2) top.append(node('span','两版未返回','badge none'));
    card.append(top,node('p',d.text));
    el('docs').append(card);
  }
}
function show(id) {
  select.value = id;
  const i = select.selectedIndex;
  const r = current = records[i];
  expanded = false;
  put('index',(i+1) + ' / ' + records.length);
  el('prev').disabled = i === 0; el('next').disabled = i === records.length-1;
  for (const [qid,btn] of buttons) btn.setAttribute('aria-pressed',String(id === qid));
  put('qid',id); put('identity',r.sector + '　/　' + r.merchant); put('claim',r.question);
  el('stages').replaceChildren();
  for (const [key,name] of pairs) {
    const s = r[key];
    const card = node('div',null,'stage ' + s.outcome);
    const top = node('div',null,'line');
    top.append(node('h3',name + '版本'),node('span',labels[s.outcome],'status'));
    card.append(top,node('p',s.text || '已在模型入口停止，未生成回答。'));
    const refs = node('div','返回 ' + s.sources.length + ' 条','refs');
    if (s.cited.length) {
      refs.append(s.outcome === 'quote' ? ' · 引用' : ' · 需核对');
      refs.append(...s.cited.map(refButton));
    }
    card.append(refs); el('stages').append(card);
  }
  const guide = examples[id];
  el('compareRefs').replaceChildren();
  put('hint','');
  el('guide').hidden = !guide;
  if (guide) {
    put('hint',guide[2]);
    el('compareRefs').replaceChildren('对照资料', ...guide[1].map(refButton));
  }
  displayDocs();
}
el('expand').onclick = () => {expanded = !expanded; displayDocs();};
select.onchange = () => show(select.value);
el('prev').onclick = () => show(records[select.selectedIndex - 1].id);
el('next').onclick = () => show(records[select.selectedIndex + 1].id);
show('d02');
const info = (k,v) => el('hashes').append(node('dt',k),node('dd',v));
info('协议',data.before.protocol);
info('基线提交',data.before.version);
for (const [key,name] of pairs) {
  info(name + '代码摘要',data[key].code);
  info(name + '冲突条目',data[key].flagged.join('、') || '无');
}
info('回放脚本摘要',data.before.script);
for (const [file,hash] of Object.entries(data.before.inputs)) info(file,hash);
"""


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode()


def render() -> str:
    data = json.dumps(payload(), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    safe = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return (_HTML.replace("@CSSHASH@", _hash(_CSS)).replace("@JSHASH@", _hash(_JS))
            .replace("@CSS@", _CSS).replace("@JS@", _JS).replace("@DATA@", safe))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="a new offline HTML file")
    args = parser.parse_args()
    html = render()
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(html)
    except FileExistsError:
        parser.error("output already exists; choose a new filename")
    print(args.output)


if __name__ == "__main__":
    main()

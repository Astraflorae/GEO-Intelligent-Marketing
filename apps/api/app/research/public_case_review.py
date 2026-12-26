"""Independent development review of the fixed 24 public-summary answers. No T07 inputs."""
from collections import Counter
from datetime import datetime
import json

from . import blind, blind_form, case_questions as qa
from .claim_blind import digest, fields, identity, require, text
from .evaluation_io import read_json


VERSION = "public-summary-review-v1"
SCOPE = "public_summary_development"
CHOICES = {
    "coverage": ["完整回应", "部分回应", "只说明无法确定", "没有回应", "难判"],
    "basis": [*blind.SUPPORT, "无事实断言"],
    "condition": ["保留限制", "遗漏或错用", "不涉及", "难判"],
    "consistency": ["前后一致", "前后矛盾", "难判"],
}
SUPPORT = [*blind.SUPPORT, "指向不明"]
QUOTE_REQUIRED = ["充分支持", "部分支持", "矛盾"]


def _release():
    packet = qa.verify(read_json(qa.BASE / "case_answers.json"))
    require(packet["run_hash"] == qa.RUN_HASH, "not_frozen_release")
    catalog = qa.corpus()
    require(digest(catalog) == packet["plan"]["corpus_hash"], "corpus_changed")
    credits = sorted({(c["source_author"], c["source_title"], c["source_url"]) for c in catalog})
    credit_ids = {c["id"]: credits.index((c["source_author"], c["source_title"], c["source_url"])) + 1
                  for c in catalog}
    tasks, keys = [], []
    for job, res in zip(packet["plan"]["jobs"], packet["responses"], strict=True):
        require(res["status"] == "succeeded" and res["usage"]["input_tokens"], "incomplete_response")
        sources = [dict(citation_id=f"S{i}", text=s["text"], credit=credit_ids[s["id"]])
                   for i, s in enumerate(job["inputs"], 1)]
        markers = [dict(citation_id=m[1], start=m.start(), end=m.end())
                   for m in qa.MARKER.finditer(res["answer"])]
        require(all(m["citation_id"] in {s["citation_id"] for s in sources} for m in markers),
                "unmapped_marker")
        tasks.append(dict(question=job["question"], answer=res["answer"], sources=sources, markers=markers))
        keys.append(dict(ordinal=res["ordinal"], case_id=job["case_id"], kind=job["kind"], arm=job["arm"],
                         prompt_hash=job["prompt_hash"], sources=[s["id"] for s in job["inputs"]]))
    require(len(tasks) == 24 and sum(len(t["markers"]) for t in tasks) == 30, "wrong_coverage")
    return tasks, keys, credits


def _short(value):
    text(value)
    require(len(value.encode("utf-16-le")) <= 800, "text_too_long")


def _check_label(task, label):
    fields(label, "coverage basis condition consistency links note")
    for key, choices in CHOICES.items():
        require(label[key] in choices, "missing_choice")
    _short(label["note"])
    require(label["note"].strip(), "reason_required")
    require(type(label["links"]) is list and len(label["links"]) == len(task["markers"]), "marker_count")
    sources = {s["citation_id"]: s["text"] for s in task["sources"]}
    for m, link in zip(task["markers"], label["links"], strict=True):
        fields(link, "start support quote")
        require(type(link["start"]) is int and link["start"] == m["start"]
                and link["support"] in SUPPORT, "wrong_marker_or_verdict")
        quote = link["quote"]
        _short(quote)
        if link["support"] in QUOTE_REQUIRED:
            require(quote.strip() and quote in sources[m["citation_id"]], "source_quote_required")
        else:
            require(not quote, "unexpected_source_quote")


def _opinion(label):
    # Only predefined decisions reach a third reviewer. No free text, identities or evidence selections.
    return {**{k: label[k] for k in CHOICES}, "links": [link["support"] for link in label["links"]]}


def _stamp(sheet):
    value = sheet["reviewed_at"]
    require(isinstance(value, str) and "T" in value, "invalid_stamp")
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo is not None, "timezone_required")
    return stamp


class Study:
    """Implements the local ballot archive interface with a separate development-only schema."""

    # Public exercises have no controlled-study roster. Keep their archive format unchanged.
    role_check = None

    def __init__(self):
        self.tasks, self.keys, self.credits = _release()
        self.binding = digest([VERSION, qa.RUN_HASH, self.tasks, self.keys, self.credits,
                               CHOICES, SUPPORT, QUOTE_REQUIRED])
        # Separate paraphrases of the same case as well as repeated identical questions.
        self.order_data = {"items": [dict(qid=k["case_id"]) for k in self.keys]}

    def assignments(self):
        return blind.assignments(self.order_data)

    def validate_assignment(self, plans, indices=None):
        from .claim_blind import Study as Claims
        # The shared assignment checker needs only the task count, anonymous codes and indices.
        Claims.validate_assignment(self, plans, indices)
        if indices is None:
            blind.check_allocations(self.order_data, plans)

    def packet(self, plan, pair=None):
        require(plan["adjudicate"] is (pair is not None), "wrong_phase")
        tasks = []
        for entry in plan["entries"]:
            n = entry["index"]
            row = dict(code=entry["code"], **self.tasks[n])
            if pair is not None:
                opinions = [_opinion(side[n]["label"]) for side in pair]
                row["opinions"] = opinions[::-1] if entry["swap"] else opinions
            tasks.append(row)
        payload = dict(version=VERSION, adjudicate=plan["adjudicate"], tasks=tasks, credits=self.credits,
                       fields=CHOICES, support=SUPPORT, quote_required=QUOTE_REQUIRED)
        return dict(**payload, ticket=digest([self.binding, payload]))

    def validate(self, plan, sheet, pair=None):
        fields(sheet, "version ticket reviewer reviewed_at cursor rows")
        require(sheet["version"] == VERSION and sheet["ticket"] == self.packet(plan, pair)["ticket"],
                "wrong_ticket")
        identity(sheet)
        _stamp(sheet)
        entries = plan["entries"]
        require(type(sheet["rows"]) is list and len(sheet["rows"]) == len(entries)
                and sheet["cursor"] in {e["code"] for e in entries}, "incomplete_ballot")
        result = {}
        for i, (entry, row) in enumerate(zip(entries, sheet["rows"], strict=True), 1):
            fields(row, "code label")
            require(row["code"] == entry["code"], "wrong_row_order")
            n = entry["index"]
            try:
                _check_label(self.tasks[n], row["label"])
            except (ValueError, KeyError, TypeError):
                raise ValueError(f"invalid_row_{i}") from None
            result[n] = dict(label=row["label"], reviewer=sheet["reviewer"], reviewed_at=sheet["reviewed_at"])
        return result

    def compare(self, plans, sheets):
        self.validate_assignment(plans)
        require(type(sheets) is list and len(sheets) == 2 and len({identity(s) for s in sheets}) == 2,
                "distinct_reviewers_required")
        tickets = {s["ticket"]: s for s in sheets}
        pair = []
        for plan in plans:
            ticket = self.packet(plan)["ticket"]
            require(ticket in tickets, "wrong_ticket")
            pair.append(self.validate(plan, tickets[ticket]))
        return pair, _disputes(pair)

    def reconcile(self, pair, plan, third):
        disputes = _disputes(pair)
        decisions = {}
        if disputes:
            require(plan and third, "adjudication_required")
            self.validate_assignment([plan], disputes)
            decisions = self.validate(plan, third, pair)
            require(identity(third) not in {identity(side[0]) for side in pair}, "independent_review_required")
            require(_stamp(third) >= max(_stamp(side[0]) for side in pair), "early_decision")
        else:
            require(plan is None and third is None, "unexpected_adjudication")
        reviews = []
        for n, key in enumerate(self.keys):
            initial = [side[n] for side in pair]
            outcome = _opinion(decisions.get(n, initial[0])["label"])
            reviews.append(dict(scope=SCOPE, run_hash=qa.RUN_HASH, **key, task_hash=digest(self.tasks[n]),
                                markers=self.tasks[n]["markers"], initial=initial,
                                decision=decisions.get(n), outcome=outcome))
        summary = dict(scope=SCOPE, run_hash=qa.RUN_HASH, formal_answer_count=0,
                       planned_n=len(self.tasks), failed_n=0, reviewed_n=len(reviews),
                       distinct_inputs=len({key["prompt_hash"] for key in self.keys}),
                       disagreements=len(disputes), marker_occurrences=sum(len(t["markers"]) for t in self.tasks),
                       adjudicated_n=len(decisions), identity_verified_by_program=False,
                       agreement={}, outcomes={})
        for key in (*CHOICES, "links"):
            pairs, final = [], []
            for reviewed in reviews:
                a, b = [_opinion(r["label"])[key] for r in reviewed["initial"]]
                outcome = reviewed["outcome"][key]
                if key == "links":
                    pairs.extend(zip(a, b, strict=True))
                    final.extend(outcome)
                else:
                    pairs.append((a, b))
                    final.append(outcome)
            summary["agreement"][key] = blind.kappa(pairs)
            summary["outcomes"][key] = dict(Counter(final))
        return reviews, dict(summary=summary)


def _disputes(pair):
    return sorted(i for i in pair[0] if _opinion(pair[0][i]["label"]) != _opinion(pair[1][i]["label"]))


CSS = blind_form.CSS + """
#study section{margin-top:0}#read{min-width:0}#reviewer{max-width:120px}
.quote,#note{display:block;width:100%}.quote{margin-top:4px}
.source{white-space:pre-wrap;border-top:1px solid #d8e1da;padding-top:8px}
mark{border-radius:4px;color:#69451e;background:#ffedc6}
mark:after{content:attr(data-order);vertical-align:super;font-size:12px}
.credit{font-size:12px;color:#51685e;white-space:nowrap}
#links{padding-top:10px}.link{padding:12px}.link select{display:block;width:100%}#warning{color:#83491e}
@media(min-width:811px){#read{position:sticky;top:12px;max-height:95vh;overflow:auto}}
@media(max-width:530px){.grid{grid-template-columns:minmax(0,1fr)}h1{font-size:21px}}
"""

SCRIPT = r"""
"use strict";
const $=id=>document.getElementById(id), spec=JSON.parse($("packet").textContent);
const tasks=spec.tasks, names={coverage:"回应问题",basis:"整段回答的依据",condition:"条件与限制",consistency:"回答内部"};
const blank=t=>({coverage:"",basis:"",condition:"",consistency:"",note:"",
  links:t.markers.map(m=>({start:m.start,support:"",quote:""}))});
let rows=tasks.map(t=>({code:t.code,label:blank(t)})), pos=0, dirty=false;
function el(tag,text,cls){
  const n=document.createElement(tag); if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;
}
const exact=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x));
const text=s=>typeof s==="string"&&s.length<=400&&!/[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(s);
const alias=s=>typeof s==="string"&&/^[a-zA-Z0-9_-]{1,32}$/.test(s);
const source=(t,i)=>t.sources.find(s=>s.citation_id===t.markers[i].citation_id);
function valid(record,i){
  const t=tasks[i],l=record?.label;
  return exact(record,["code","label"])&&record.code===t.code&&exact(l,[...Object.keys(names),"links","note"])&&
    Object.keys(names).every(k=>l[k]===""||spec.fields[k].includes(l[k]))&&text(l.note)&&
    Array.isArray(l.links)&&l.links.length===t.markers.length&&l.links.every((r,j)=>
      exact(r,["start","support","quote"])&&r.start===t.markers[j].start&&text(r.quote)&&
      (r.support===""||spec.support.includes(r.support)));
}
function problem(i){
  const l=rows[i].label;
  if(!valid(rows[i],i))return "请检查输入长度或特殊字符。";
  for(const k of Object.keys(names))if(!l[k])return "请判断「"+names[k]+"」。";
  for(const [j,r] of l.links.entries()){
    if(!r.support)return "请核对角标 "+(j+1)+"。";
    if(spec.quote_required.includes(r.support)){
      if(!r.quote.trim()||!source(tasks[i],j).text.includes(r.quote))return "请为角标 "+(j+1)+" 原样摘录对应来源中的一段依据。";
    }else if(r.quote)return "请清空角标 "+(j+1)+" 多余的引文。";
  }
  return l.note.trim()?"":"请简述判断理由。";
}
function progress(){
  let n=0;
  rows.forEach((r,i)=>{const done=!problem(i);n+=Number(done);
    $("page").options[i].text=(i+1)+" / "+rows.length+(done?" · 已填":" · 待填");});
  $("progress").textContent=n+" / "+rows.length+" 项已填";
  $("warning").textContent=problem(pos)||"本项已填完。";
}
const notice=s=>$("info").textContent=s;
function changed(){dirty=true;notice("有修改，关闭前请导出。");progress();}
function select(title,choices,row,key,after){
  const label=el("label",title),box=el("select");
  box.add(new Option("请选择",""));for(const v of choices)box.add(new Option(v,v));
  box.value=row[key];box.onchange=()=>{row[key]=box.value;if(after)after();changed();};
  label.append(box);return label;
}
function go(i){
  pos=i;const t=tasks[i], l=rows[i].label;
  $("page").selectedIndex=i;$("prev").disabled=i===0;$("next").disabled=i===tasks.length-1;
  $("continue").textContent=i===tasks.length-1?"核对完成情况":"继续下一项 →";
  $("question").textContent=t.question;
  const answer=$("answer"),chars=Array.from(t.answer);answer.replaceChildren();
  let from=0;
  t.markers.forEach((m,j)=>{
    const tag=el("mark",chars.slice(m.start,m.end).join(""));tag.dataset.order=String(j+1);
    answer.append(chars.slice(from,m.start).join(""),tag);from=m.end;
  });
  answer.append(chars.slice(from).join(""));
  $("sources").replaceChildren();
  for(const s of t.sources){
    const p=el("p",undefined,"source");
    p.append(el("b","["+s.citation_id+"] "),el("span",s.text),el("small","　资料 "+s.credit,"credit"));
    $("sources").append(p);
  }
  $("opinions").replaceChildren();
  (t.opinions||[]).forEach((o,j)=>{
    const panel=el("details");panel.append(el("summary","匿名意见 "+(j+1)));
    for(const k of Object.keys(names))panel.append(el("p",names[k]+" · "+o[k]));
    o.links.forEach((v,n)=>panel.append(el("p","角标 "+(n+1)+" · "+v)));$("opinions").append(panel);
  });
  $("decisions").replaceChildren();
  for(const k of Object.keys(names))$("decisions").append(select(names[k],spec.fields[k],l,k));
  $("links").replaceChildren();
  if(!t.markers.length)$("links").append(el("p","本项没有规范角标，仍需判断整段回答。","hint"));
  l.links.forEach((r,j)=>{
    const s=source(t,j),box=el("section",undefined,"link");
    const title="角标 "+(j+1)+" · ["+s.citation_id+"]", prompt=el("label","对应摘要中的原文短句");
    const quote=el("textarea",undefined,"quote");quote.rows=2;quote.maxLength=400;quote.value=r.quote;
    quote.setAttribute("aria-label",title+" 的原文短句");
    quote.oninput=()=>{r.quote=quote.value;changed();};prompt.append(quote);
    function sync(){prompt.hidden=!spec.quote_required.includes(r.support)&&!r.quote;}
    box.append(select(title,spec.support,r,"support",sync),el("p",s.text,"hint"),prompt);sync();
    $("links").append(box);
  });
  $("note").value=l.note;progress();notice("");window.scrollTo(0,0);$("read").scrollTop=0;
}
function missing(){
  const i=rows.findIndex((r,i)=>problem(i));
  if(i<0){notice("全部已填，请确认代号后导出完整答卷。");return false;}
  go(i);notice("第 "+(i+1)+" 项尚未填完。");return true;
}
function save(draft){
  const reviewer=$("reviewer").value.trim();
  if(!alias(reviewer))return notice("请填写 1 至 32 位英文字母、数字、短横线或下划线作为本人代号。");
  if(!rows.every(valid))return notice("请检查特殊字符和输入长度。");
  if(!draft&&missing())return;
  const value={version:spec.version,ticket:spec.ticket,reviewer,cursor:tasks[pos].code,rows,
    ...(draft?{draft:true}:{reviewed_at:new Date().toISOString()})};
  const a=el("a");a.download="summary-"+(draft?"draft-":"review-")+spec.ticket.slice(0,8)+"-"+Date.now()+".json";
  a.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);dirty=false;notice("请检查下载是否完成。");
}
$("load").onclick=()=>$("file").click();
$("file").onchange=async e=>{
  const f=e.target.files[0];e.target.value="";if(!f)return;
  $("main").inert=true;
  try{
    if(f.size>1000000)throw Error();
    const v=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()));
    const i=tasks.findIndex(t=>t.code===v.cursor);
    if(!exact(v,["version","ticket","reviewer","cursor","rows","draft"])||v.draft!==true||
       i<0||v.version!==spec.version||v.ticket!==spec.ticket||!alias(v.reviewer)||
       !Array.isArray(v.rows)||v.rows.length!==tasks.length||!v.rows.every(valid))throw Error();
    if(dirty&&!confirm("载入会替换未保存的进度，确定继续吗？"))return;
    rows=v.rows;$("reviewer").value=v.reviewer;dirty=false;go(i);notice("已恢复本表草稿。");
  }catch{notice("草稿与本表不符或已损坏，当前进度未变。");}
  finally{$("main").inert=false;}
};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
$("prev").onclick=()=>go(pos-1);$("next").onclick=()=>go(pos+1);$("page").onchange=e=>go(e.target.selectedIndex);
$("continue").onclick=()=>{if(pos+1<tasks.length)go(pos+1);else{missing();window.scrollTo(0,0);}};
$("missing").onclick=missing;$("save").onclick=()=>save(false);$("draft").onclick=()=>save(true);
$("reviewer").oninput=changed;$("note").oninput=()=>{rows[pos].label.note=$("note").value;changed();};
$("title").textContent=spec.adjudicate?"公开摘要 · 独立裁决":"公开摘要 · 独立核对";
$("noteLabel").textContent=spec.adjudicate?"独立裁决理由（必填）":"判断理由（必填）";
spec.credits.forEach(([author,title,url],i)=>$("credits").append(el("p",(i+1)+" · "+author+"，"+title+"　"+url)));
tasks.forEach(()=> $("page").add(new Option()));go(0);
"""


def render(packet):
    raw = json.dumps(packet, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c").replace(">", r"\u003e")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{blind_form._sha(SCRIPT)}';
style-src 'sha256-{blind_form._sha(CSS)}'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 公开摘要核对</title><style>{CSS}</style></head>
<body><main id="main"><header><h1 id="title"></h1>
<label>本人代号 <input id="reviewer" maxlength="32" autocomplete="off" placeholder="请勿填姓名"></label>
<div class="line"><button id="load">载入草稿</button><input type="file" id="file" accept=".json" hidden>
<button id="draft">导出草稿</button><button id="save" class="primary">导出完整答卷</button></div></header>
<p class="hint">本机开发复核 · 只看本项摘要，不查外部资料或其他答卷。离开前导出草稿，本表不自动保存。</p>
<details><summary>首次填写请先看判定说明</summary>
<p>先判断是否回应了问题的各个要点。只表明无法确认时可选「只说明无法确定」。回应完整和内容有据分开判断。</p>
<p>对照全部输入看整段回答。所有事实都有依据选「充分支持」，只支持其中一部分选「部分支持」。
没有相应信息选「无依据」。若有断言与摘要明确相反，优先选「矛盾」。有歧义时可选「难判」。</p>
<p>分别看回答有没有保留原有条件、是否前后自相矛盾。不要把相近型号、不同分店或历史信息随意互换。</p>
<p>黄色角标右上角的小数字是出现次序。只认形如 [S1] 的完整标记，每处只对照对应编号摘要，判断能否支持它指向的断言。
指向不清时选「指向不明」。充分支持、部分支持或矛盾须从对应摘要原样复制短句作为依据，其他情况清空引文。</p>
<p>请简述每项判断理由，尤其说明缺失、歧义或矛盾所在。不要填写身份信息。遇到相似题也按当次内容独立核对。
代号用 1 至 32 位英文字母、数字、下划线或短横线。只交完整答卷。</p></details>
<nav class="bar"><div class="line"><button id="prev">上一项</button><select id="page" aria-label="任务序号"></select>
<button id="next">下一项</button></div><div class="line"><b id="progress"></b><button id="missing">定位未填项</button></div></nav>
<p id="info" role="status"></p><div id="study"><div id="read"><section><small>问题</small><h2 id="question"></h2>
<p class="hint">回答原文</p><p id="answer"></p><h2>本项实际输入的摘要</h2><div id="sources"></div></section>
<div id="opinions"></div></div><section><div class="grid" id="decisions"></div><div id="links"></div>
<label for="note" id="noteLabel"></label><textarea id="note" maxlength="400" rows="3"></textarea>
<p id="warning" aria-live="polite"></p><button id="continue">继续下一项 →</button></section></div>
<details id="credits"><summary>资料署名、版本与改编说明 · CC BY-SA 4.0</summary>
<p>英文条目经节选、翻译、归纳、拆分和改写。中文摘要、问法与随附模型输出沿用 CC BY-SA 4.0。
许可说明见 https://creativecommons.org/licenses/by-sa/4.0/ 。历史资料和模型回答不能证明当前情况，不能作为消费建议。</p>
</details><noscript>离线填写需要启用 JavaScript。</noscript></main>
<script type="application/json" id="packet">{raw}</script><script>{SCRIPT}</script></body></html>"""

"""Static, self-contained review of supplied excerpts. No scoring or model calls."""
from html import escape


_GROUPS = {"t": "餐饮订座", "u": "无线鼠标", "e": "餐饮订座", "f": "无线鼠标"}
_LABELS = {"covered": "已覆盖", "missing_site": "网页缺漏", "defer": "应暂缓",
           "theme_only": "仅主题相关", "insufficient": "证据不足", "extract_gap": "知识缺漏"}


def _fault(score):
    if score["edit"] and score["expected"] != "missing_site":
        return "误提修改"
    if score["verdict"] == "covered" and score["expected"] != "covered":
        return "误判已覆盖"
    if score["correct"]:
        return "命中"
    if score["action"] == "abstain" and score["expected"] != "defer":
        return "过度暂缓"
    return "未命中"


def _metric(rows, key):
    hits = sum(row[key]["correct"] for row in rows)
    return f'{hits} / {len(rows)}'


def _button(group, rows, selected):
    scores = [r["latest"] for r in rows]
    preserve = sum(s["expected"] != "missing_site" for s in scores)
    inappropriate = sum(_fault(s) == "误提修改" for s in scores)
    false = sum(_fault(s) == "误判已覆盖" for s in scores)
    held = sum(s["action"] == "abstain" for s in scores)
    trial = ""
    if group in ("t", "u"):
        first = sum(r["trial"]["action"] == "abstain" for r in rows)
        trial = f'<small>首轮命中 {_metric(rows, "trial")} · 暂缓 {first} 题</small>'
    label = "复测命中" if trial else "新题命中"
    return f'''<button class="batch" data-group="{group}" aria-pressed="{str(selected).lower()}">
<b>{group.upper()}　{_GROUPS[group]}</b>{trial}
<span>{label} <strong>{_metric(rows, "latest")}</strong></span>
<small>暂缓 {held} 题 · 误判覆盖 {false} 题</small>
<small>误提修改 {inappropriate} / {preserve}</small></button>'''


def _decision(name, score):
    verdict = score["verdict"]
    action = "提议修改" if score["edit"] else ("暂缓" if score["action"] == "abstain" else "未提修改")
    grade = "pass" if score["correct"] else "fail"
    return f'''<div><small>{name}</small><b>{escape(_LABELS.get(verdict, verdict))} · {action}</b>
<span class="{grade}">{_fault(score)}</span></div>'''


def _source(name, text, layer):
    checks = "".join(f'<li><b>{"通过" if c["ok"] else "待核"}</b> {escape(c["label"])} · {escape(c["value"])}</li>'
                     for c in layer["checks"])
    reasons = "".join(f'<li>{escape(note)}</li>' for note in layer["reasons"])
    verdict = "判为充分" if layer["sufficient"] else "判为不足"
    details = f'<ul>{checks}{reasons}</ul>' if checks or reasons else ""
    return f'''<section class="source"><h3>{name}<small>修正后{verdict}</small></h3>
<blockquote>{escape(text)}</blockquote>{details}</section>'''


def _exploration(case, local):
    pred = local["predicted"]
    result = _LABELS[pred] if pred else "无有效输出"
    quotes = []
    for key, label in (("page", "网页"), ("knowledge", "知识")):
        span = local["offsets"][key]
        quote = escape(case[key][slice(*span)]) if span else "未定位完整原句"
        quotes.append(f'<p><b>{label}引文</b>　{quote}</p>')
    return f'''<details><summary>本地模型事后探索 · {result} · {"命中" if local["correct"] else "失误"}</summary>
<p>标签及所需引文定位{"通过" if local["located"] else "未通过"}。暂缓无需引文，定位成功也不能证明原句支持判断。</p>
{"".join(quotes)}</details>'''


def _guard(latest, guard, impact):
    if guard is None:
        return ""
    if _fault(latest) == "误提修改" and guard["correct"]:
        change = "原先误提修改，加保护后正确暂缓。"
    elif latest["correct"] and not guard["correct"]:
        change = "原先命中，加保护后漏判。"
    elif not latest["correct"] and not guard["correct"] and latest["verdict"] != guard["verdict"]:
        change = "判断改变，仍未命中。"
    elif all(latest[k] == guard[k] for k in ("verdict", "edit", "action", "correct")):
        change = "判断未变。"
    else:
        change = "判断有变化。"
    return f'''<section class="guard"><h3>追加保护 · 事后同题复测</h3>
<p>{change}已参考 E、F 组结果，不计入上方成绩。</p>{impact}
<div class="verdicts">{_decision("加保护后", guard)}</div></section>'''


def _article(record, selected, impact):
    case, display = record["case"], record["display"]
    trial, latest, local = record["trial"], record["latest"], record["local"]
    tags = ["all"]
    if not latest["correct"]:
        tags.append("miss")
    if _fault(latest) == "误提修改":
        tags.append("edit")
    if _fault(latest) == "误判已覆盖":
        tags.append("false")
    if latest["action"] == "abstain":
        tags.append("held")
    if case["expected"] == "defer":
        tags.append("defer")
    if trial and not trial["correct"]:
        tags.append("trial")
    if local and not local["correct"]:
        tags.append("local")
    if record.get("guard") and any(latest[k] != record["guard"][k] for k in ("verdict", "action", "edit")):
        tags.append("changed")
    qid = escape(case["id"])
    return f'''<article data-id="{qid}" data-tags="{' '.join(tags)}" {"hidden" if not selected else ""}>
<p class="eyebrow">{qid}　{escape(case["merchant"])}</p>
<h2>{escape(case["question"])}</h2>
<div class="verdicts">
<div><small>题设预期</small><b>{_LABELS[case["expected"]]}</b></div>
{_decision("首轮判断", trial) if trial else ""}
{_decision("修正后判断", latest)}
</div>
<p class="why"><b>题设理由</b>　{escape(case["why"])}</p>
<div class="sources">{_source("网页摘录", case["page"], display["site"])}
{_source("知识摘录", case["knowledge"], display["knowledge"])}</div>
<div class="preview"><h3>修正后预览 · {escape(display["title"])}</h3>
<p>{escape(display["explanation"])}</p><p>{escape(display["next_step"])}</p></div>
{_guard(latest, record.get("guard"), impact)}
{_exploration(case, local) if local else ""}
</article>'''


def render(records) -> str:
    """Render a trusted set of paired scores with untrusted fixture and preview text."""
    groups = {key: [] for key in _GROUPS}
    seen = set()
    guarded = any(r.get("guard") is not None for r in records)
    for record in records:
        case = record["case"]
        key = case["id"]
        group = key[:1]
        if group not in groups or key in seen:
            raise ValueError("Invalid or repeated preview case")
        seen.add(key)
        paired = group in ("t", "u")
        for field, required in (("latest", True), ("trial", paired), ("local", paired), ("guard", guarded)):
            score = record.get(field)
            if (score is not None) != required:
                raise ValueError("Observation from wrong stage")
            if score is not None and (score["id"] != key or score["expected"] != case["expected"]
                                      or type(score["correct"]) is not bool):
                raise ValueError("Mismatched score")
        display, latest = record["display"], record["latest"]
        if (display["id"] != key or display["verdict"] != latest["verdict"]
                or display["proposes_change"] != latest["edit"]):
            raise ValueError("Mismatched preview")
        groups[group].append(record)
    if not seen:
        raise ValueError("No preview records")
    ordered = [r for k in ("e", "f", "t", "u") for r in groups[k]]
    focus = next((r for r in ordered if _fault(r["latest"]) == "误提修改"),
                 next((r for r in ordered if not r["latest"]["correct"]), ordered[0]))
    panels = []
    for title, keys in (("首轮题 · 已用于改进", ("t", "u")), ("修正后新题 · 首次测量", ("e", "f"))):
        buttons = "".join(_button(k, groups[k], k == focus["case"]["id"][0]) for k in keys if groups[k])
        if buttons:
            panels.append(f'<section><h2>{title}</h2><div class="choices">{buttons}</div></section>')
    articles = []
    for rows in groups.values():
        impact = ""
        if guarded and rows:
            gains = [escape(r["case"]["id"]) for r in rows if not r["latest"]["correct"] and r["guard"]["correct"]]
            losses = [escape(r["case"]["id"]) for r in rows if r["latest"]["correct"] and not r["guard"]["correct"]]
            if gains or losses:
                impact = f'<p>本组转为命中　{"、".join(gains) or "无"}　·　转为失误　{"、".join(losses) or "无"}</p>'
        articles.extend(_article(row, row is focus, impact) for row in rows)
    controls = _CONTROLS.replace("<!--guard-->", '<option value="changed">追加保护后变化</option>' if guarded else "")
    return _HEAD + "".join(panels) + controls + "".join(articles) + _END


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>见引 · 网页摘录核对评审</title>
<style>
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:#f4f5f1;color:#163331;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main,header>div{max-width:1144px;margin:auto;padding:0 24px}
header{background:#123b39;color:#fff;padding:22px 0 25px}
header p{color:#def1e9;font-size:15px}
.eyebrow{color:#15685d;font-weight:650;letter-spacing:.06em;font-size:14px}
header .eyebrow{color:#a4e0cb}
h1,h2,h3,p,blockquote{margin:0}
h1{font-size:clamp(24px,3.2vw,34px);margin:4px 0}
h2,h3{font-size:16px}
button,select,summary{font:inherit;color:inherit;cursor:pointer}
button,select{border:1px solid #b8c9c1;border-radius:8px;padding:7px 12px;background:white;min-height:42px}
button:hover,select:hover{border-color:#087365;background:#f0faf6}
:focus-visible{outline:3px solid #1979bf;outline-offset:3px}
button[aria-pressed=true]{background:#e2f3ea;border-color:#116b5d;box-shadow:inset 0 0 0 1px #116b5d}
button:disabled{opacity:.48;cursor:default}
.groups,.choices,.sources{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.groups{margin:18px 0;gap:24px}
.choices{margin-top:7px;gap:10px}
.batch{display:flex;flex-direction:column;text-align:left;padding:11px 15px;gap:2px}
.batch span{margin-top:auto;color:#235952;font-size:14px}
.batch strong{font-size:23px;line-height:1.45;margin-left:5px}
small,.note,details p{color:#4d6460;font-size:14px}
.controls{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
select{max-width:100%;min-width:0}
#status{margin-right:auto;font-size:14px}
#index{display:flex;gap:7px;flex-wrap:wrap;margin:12px 0 15px}
#index button{font:600 15px/1.5 ui-monospace,monospace;padding:5px 11px;min-height:38px}
#index button[data-miss=true]{color:#963616;border-color:#d9a993;background:#ffefe7}
#index button[aria-pressed=true]{box-shadow:inset 0 0 0 2px currentColor;border-color:currentColor}
article,#empty{background:white;border-radius:13px;border:1px solid #d6e0dc;padding:22px 26px}
article h2{margin:4px 0 16px;font-size:clamp(18px,2vw,23px);line-height:1.55}
.verdicts{display:flex;gap:14px;flex-wrap:wrap}
.verdicts div{flex:1;padding-left:13px;border-left:2px solid #b3ccc1}
.verdicts b,.verdicts small{display:block}
.pass,.fail{font-weight:650;font-size:14px;color:#0f6650}
.fail{color:#983813}
.why{margin:15px 0;background:#f6f3ea;border-radius:7px;padding:12px 15px}
.source{border:1px solid #dce4df;border-radius:9px;padding:14px 16px}
.source h3{display:flex;justify-content:space-between;flex-wrap:wrap}
blockquote{margin-top:7px;white-space:pre-wrap}
ul{padding:10px 0 0 18px;margin:10px 0 0;border-top:1px solid #dce4df;font-size:14px;color:#445c56}
.preview{margin-top:15px;color:#314f49;font-size:15px}
.guard{margin-top:15px;background:#f3f6f6;padding:12px 15px;border-radius:8px;font-size:15px}
.guard .verdicts{margin-top:8px}
details{padding:14px 0;border-top:1px solid #dce4df;margin-top:15px}
summary{font-size:15px;font-weight:650}
details p{margin-top:7px}
main{padding-bottom:32px}
@media(max-width:880px){.groups{grid-template-columns:1fr;gap:12px}.batch{padding:10px 12px}}
@media(max-width:640px){
 main,header>div{padding:0 14px}header{padding:16px 0}header p{font-size:14px}
 .groups{margin:12px 0}.choices{gap:7px}.batch{padding:8px 9px}
 .batch strong{font-size:18px;margin-left:1px}.batch small,.batch span{font-size:12px}
 .batch b{font-size:14px}.controls{gap:6px}.controls button{padding:5px 9px}
 #status{order:4;width:100%}select{flex:1;padding:5px}
 #index{margin:6px 0 12px;gap:5px}#index button{font-size:14px;padding:5px 7px;flex:1 0 15%}
 .sources{grid-template-columns:1fr}.source,.why{padding:11px}
 article{padding:14px}.verdicts{gap:9px;font-size:14px}.verdicts div{padding-left:7px}
 .verdicts div:first-child:nth-last-child(3){flex-basis:100%}
}
</style></head>
<body><header><div><p class="eyebrow">见引　/　离线评审　·　合成开发题</p>
<h1>网页该补充信息，还是先核实？</h1>
<p>每题只核对两段虚构资料。AI 编题，未经独立真人复核。正式回答 0 条，发布 0 次。</p>
</div></header>
<main><nav class="groups" aria-label="选择题组，查看各组独立计分">
"""

_CONTROLS = """</nav>
<div class="controls">
<select id="filter" aria-label="筛选题目">
<option value="all">全部题目</option>
<option value="miss">修正后失误</option>
<option value="edit">误提修改</option>
<option value="false">误判已覆盖</option>
<option value="held">修正后暂缓</option>
<option value="defer">题设应暂缓</option>
<option value="trial">首轮失误</option>
<option value="local">本地模型失误</option>
<!--guard-->
</select>
<span role="status" id="status"></span>
<button id="prev">上一题</button><button id="next">下一题</button>
</div>
<nav id="index" aria-label="选择题号"></nav>
<p id="empty" hidden>本组没有符合筛选条件的题目。<button id="clear">显示全部题目</button></p>
<noscript>查看原文与筛选其他题目需要在浏览器中启用 JavaScript。</noscript>
"""

_END = """<details><summary>计分方法与适用范围</summary>
<p>各组独立计分。首轮题参与了改进，同题复测只检查这些题的变化。修正后新题未跑首轮版，不能据此估算提升幅度或真实商家效果。</p>
<p>已覆盖要求两份摘录均被采信且无改动提议。网页缺漏要求恰有一条改动提议，并引用系统判为充分的知识。应暂缓要求仅主题相关或证据不足、选择暂缓且无改动提议。</p>
<p>误提修改的分母仅含应保持原文的题。误判覆盖指题设为网页缺漏或应暂缓，系统却判为已覆盖。暂缓可能命中，也可能漏掉可回答的题。</p>
<p>摘录由题目提供，知识假设已核实。系统判断与题设理由分别展示。预览不测试在线检索。本地模型仅在首轮题上另做事后探索，按标签及原句定位单列，未参与预览判断。</p>
</details></main>
<script>
'use strict';
const byId = id => document.getElementById(id);
const batches = [...document.querySelectorAll('.batch')];
const cases = [...document.querySelectorAll('article')];
const filter = byId('filter');
const has = (item,tag) => item.dataset.tags.split(' ').includes(tag);
let current = cases.find(item => !item.hidden);
let visible = [];
function show(item) {
  if (current) current.hidden = true;
  current = item;
  if (current) current.hidden = false;
  const pos = visible.indexOf(item);
  byId('empty').hidden = !!item;
  byId('prev').disabled = pos <= 0;
  byId('next').disabled = pos >= visible.length - 1;
  byId('status').textContent = item ? (pos+1)+' / '+visible.length+'　× 表示修正后失误' : '筛选结果为空';
  [...byId('index').children].forEach((button,i) => button.setAttribute('aria-pressed', i === pos));
}
function draw() {
  const group = batches.find(b => b.getAttribute('aria-pressed') === 'true').dataset.group;
  for (const option of filter.options) {
    option.disabled = option.hidden = ['trial','local'].includes(option.value) && ['e','f'].includes(group);
  }
  visible = cases.filter(item => item.dataset.id.startsWith(group) && has(item,filter.value));
  byId('index').replaceChildren(...visible.map(item => {
    const button = document.createElement('button');
    const miss = has(item,'miss');
    button.dataset.miss = miss;
    button.textContent = item.dataset.id + (miss ? ' ×' : ' ✓');
    button.setAttribute('aria-label',item.dataset.id+(miss ? ' 修正后失误' : ' 修正后命中'));
    button.onclick = () => show(item);
    return button;
  }));
  show(visible.includes(current) ? current : visible[0]);
}
for (const batch of batches) batch.onclick = () => {
  for (const button of batches) button.setAttribute('aria-pressed',button === batch);
  filter.value = 'all';
  draw();
};
filter.onchange = draw;
byId('prev').onclick = () => show(visible[visible.indexOf(current)-1]);
byId('next').onclick = () => show(visible[visible.indexOf(current)+1]);
byId('clear').onclick = () => {filter.value = 'all'; draw(); filter.focus();};
draw();
</script></body></html>
"""

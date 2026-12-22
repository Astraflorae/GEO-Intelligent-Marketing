"""Self-contained, unscored citation review for one blinded packet."""

from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import re


def _hash(text: str) -> str:
    return b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")


def _packet(data: dict) -> str:
    """Fail closed if an unblinded column or a duplicate task slips in."""
    if (type(data) is not dict or set(data) != {"protocol", "form", "binding", "tasks"}
            or data["protocol"] != "open-links-human-1"
            or not isinstance(data["form"], str) or not re.fullmatch("[0-9a-f]{16}", data["form"])
            or not isinstance(data["binding"], str) or not re.fullmatch("[0-9a-f]{64}", data["binding"])
            or type(data["tasks"]) is not list or not data["tasks"]):
        raise ValueError("复核表标识、绑定或题目无效。")
    seen = set()
    for task in data["tasks"]:
        if (type(task) is not dict or set(task) != {"code", "question", "sentence", "evidence"}
                or not all(isinstance(value, str) for value in task.values())
                or not re.fullmatch("[0-9a-f]{10}", task["code"]) or task["code"] in seen):
            raise ValueError("复核题字段无效或题号重复。")
        seen.add(task["code"])
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")


STYLE = """
:root{font:16px/1.65 "PingFang SC","Microsoft YaHei",sans-serif;color:#183831;background:#f5f5ef;
--pine:#175444;--muted:#546b63;--line:#d4ded6;--mint:#e7f3ed;--gold:#915124;--paper:#fffefa}
*{box-sizing:border-box;min-width:0}
body,h1,h2,p,blockquote,fieldset{margin:0}
main{width:min(1140px,94%);margin:auto;padding:20px 0 38px}
header,.row,.actions,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.row,nav{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding-bottom:14px}
header strong{letter-spacing:2px}
.seal{display:inline-block;vertical-align:middle;width:22px;height:22px;background:var(--pine);
border-radius:6px 6px 6px 1px;margin-right:9px;box-shadow:inset 0 0 0 5px var(--pine),inset 0 0 0 7px #edf6d2}
h1,h2{font-family:"Songti SC",SimSun,serif;line-height:1.35}
h1{font-size:clamp(24px,3vw,34px);margin:21px 0 6px}
h2{font-size:21px}
small,footer,summary,.muted,code{font-size:14px;color:var(--muted)}
code{font:14px/1.4 Consolas,monospace;letter-spacing:.4px}
.bar,.sheet{border:1px solid var(--line);background:var(--paper);border-radius:18px}
.bar{margin:17px 0 13px;padding:13px 18px}
.progress{flex:1 1 135px}
#progress{font-variant-numeric:tabular-nums}
progress{display:block;width:100%;height:7px;margin-top:6px;border:none;border-radius:6px;
overflow:hidden;background:#dde8e0;accent-color:var(--pine)}
progress::-webkit-progress-bar{background:#dde8e0}
progress::-webkit-progress-value{background:var(--pine)}
button,select,input,textarea{font:inherit;color:inherit;max-width:100%;accent-color:var(--pine)}
button,select,input[type=text],textarea{border:1px solid #b9ccc0;border-radius:10px;background:white;
min-height:42px;padding:8px 12px}
button,select,summary,.choices label,input[type=radio]{cursor:pointer}
button,.actions label,select{font-size:14px;font-weight:600}
button:hover:enabled,.choices label:hover{border-color:var(--pine);background:#f3f8f5}
button.primary{color:white;background:var(--pine);border-color:var(--pine)}
button.primary:hover:enabled{background:#0d4034}
button:disabled{opacity:.48;cursor:default}
:focus-visible{outline:3px solid #b87035;outline-offset:3px}
#reviewer{width:150px;padding:6px 9px}
#notice{margin-top:8px;font-size:13px;color:var(--muted)}
#notice[data-error=true],.warn,[aria-invalid=true]+small{color:#993e1e}
[aria-invalid=true]{border-color:#b6502d!important}
.work{display:grid;grid-template-columns:1.05fr 1fr;gap:14px;align-items:start}
.sheet{padding:clamp(16px,2.2vw,26px);overflow-wrap:anywhere}
#reading{scroll-margin-top:12px}
#reading .row{border-bottom:1px solid var(--line);padding-bottom:14px}
.eyebrow{display:block;font-size:14px;letter-spacing:1px;margin:16px 0 6px;color:var(--muted)}
#question,blockquote,footer p{white-space:pre-wrap;overflow-wrap:anywhere}
#question{line-height:1.75}
blockquote{font-size:17px;line-height:1.85}
.passage{border-radius:12px;padding:14px 17px;margin-top:16px}
.passage b{display:block;font-size:14px;margin-bottom:5px}
.sentence{background:#f8efe0}.sentence b{color:var(--gold)}
.evidence{background:var(--mint)}.evidence b{color:var(--pine)}
details{margin-top:14px}
summary{font-weight:600;color:var(--pine);padding:5px 0}
details p{font-size:14px;margin:6px 0 0}
fieldset{border:0;padding:0}
legend{font-size:18px;font-weight:700;padding:0}
.choices{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0 5px}
.choices label{display:grid;grid-template-columns:18px 1fr;align-content:start;gap:3px 8px;
border:1px solid var(--line);border-radius:12px;padding:11px}
.choices label:has(:checked){background:var(--mint);border-color:var(--pine);box-shadow:inset 0 0 0 1px var(--pine)}
input[type=radio]{width:17px;height:17px;margin:5px 0 0}
.choices small{grid-column:2;font-size:13px;line-height:1.55}
.compact{font-size:13px;min-height:36px;border:0;background:transparent;padding:4px 6px;color:var(--pine)}
.note{display:block;font-weight:700;margin-top:9px}
#note{display:block;resize:vertical;width:100%;margin:6px 0;min-height:90px}
#length{font-variant-numeric:tabular-nums}
nav{margin-top:16px;border-top:1px solid var(--line);padding-top:15px;gap:8px}
#jump{flex:1}
footer{margin-top:14px;padding:0 5px}
footer p{font-size:13px}
dialog{width:min(430px,92%);padding:24px;border:1px solid var(--line);border-radius:18px;color:inherit;background:var(--paper)}
dialog::backdrop{background:rgba(15,44,37,.46)}
dialog p{margin:14px 0}
dialog .actions{justify-content:flex-end}
@media(max-width:930px){.work{grid-template-columns:1fr}.bar>.row{align-items:flex-start}.progress{flex-basis:100%}}
@media(max-width:640px){
 main{padding-top:12px;width:94%}header{padding-bottom:10px}h1{margin-top:15px}
 header small,code{font-size:12px}.bar{padding:12px;margin-top:13px}.bar .actions{display:grid;
 grid-template-columns:1fr 1fr 1.3fr;width:100%;gap:6px}
 .actions label{grid-column:span 2}#reviewer{width:100%}
 .actions button,nav button{font-size:14px;padding:7px}
 .actions label,.actions input{align-self:center}
 .sheet{padding:14px}.choices label{padding:9px;gap:4px 5px}
 .choices small{grid-column:1/-1}.passage{padding:12px;margin-top:12px}
 .work{gap:10px}blockquote{font-size:16px}
 nav button{flex:1 0 auto}#jump{flex-basis:100%}nav{gap:6px}
}
@media(max-width:360px){.choices{grid-template-columns:1fr}.choices small{grid-column:2}}
"""

BODY = """
<main>
<header><strong><span class="seal" aria-hidden="true"></span>见引　/　独立复核</strong>
<small>离线表单　<code id="form"></code></small></header>
<h1>这条摘要能支持整句话吗？</h1>
<p class="muted">每题独立判断。问句只用来辨认对象和指代，依据仅限当题摘要。请勿查阅其他资料或讨论答案。</p>
<section class="bar" aria-label="进度与文件">
 <div class="row">
  <div class="progress"><strong id="progress" aria-live="polite"></strong>
   <progress id="meter" aria-label="复核进度"></progress></div>
  <div class="actions">
   <label for="reviewer">核查人代号</label>
   <input id="reviewer" type="text" autocomplete="off" autocapitalize="off" spellcheck="false"
          aria-describedby="identity" placeholder="2–16 位代号">
   <button id="restore">恢复草稿</button><input type="file" id="file" hidden accept=".json,application/json">
   <button id="save">保存草稿</button><button class="primary" id="export" disabled>导出完整复核</button>
  </div>
 </div>
 <p id="notice" role="status"></p>
</section>
<div class="work">
 <section id="reading" class="sheet" aria-label="本题材料">
  <div class="row"><h2 id="number"></h2><code id="code"></code></div>
  <b class="eyebrow">顾客问句</b><p id="question"></p>
  <div class="passage sentence"><b>待核对的整句</b><blockquote id="sentence"></blockquote></div>
  <div class="passage evidence"><b>角标指向的来源摘要</b><blockquote id="evidence"></blockquote></div>
  <details><summary>判断顺序与边界</summary>
   <p>先看原句能否还原对象和具体事实。即便只说了一个参数，其余都建议核实，仍要核对参数。原句明确说的是别的产品时，以句中产品为准。</p>
   <p>对象不同，即使数字或品牌相同也选「对象错位」。对象相同，任何明确冲突都优先选「明确矛盾」。摘要没提到某种功能，不能据此认定功能不存在。</p>
   <p>再逐一核对各个分句、条件和推论。允许等义转述、顺序和单位格式变化。忽略列表编号、标点、口头引导和对问题的复述。请勿自行补足时间、版本或实际营业状态。</p>
   <p>蓝牙属于无线通信。单凭 RF 字样无法确认或否认蓝牙直连。互斥的电池数量属于明确矛盾。</p>
  </details>
 </section>
 <section class="sheet" aria-label="填写复核">
  <fieldset><legend>选择一项判断</legend>
   <div class="choices" id="choices"></div>
   <div class="row"><small id="state"></small><button id="clear" class="compact">清除选择</button></div>
  </fieldset>
  <label class="note" for="note">判断理由</label>
  <textarea id="note" rows="3" autocomplete="off" spellcheck="false" aria-describedby="hint length"
            placeholder="指出摘要支持、缺失或冲突的具体内容"></textarea>
  <div class="row"><small id="hint">首尾空白不计，需 4–240 字。请勿填写个人信息。</small><small id="length"></small></div>
  <nav aria-label="题目导航">
   <select id="jump" aria-label="选择题目"></select>
   <button id="prev">上一题</button><button id="next">下一题</button>
   <button id="pending" class="primary">下一未完成</button>
  </nav>
 </section>
</div>
<footer>
 <p id="identity">代号仅用 2–16 位英文字母、数字、下划线或短横线。请勿使用姓名、学号、联系方式等个人信息。</p>
 <p>本页不联网、不自动评分。内容仅在当前页面暂存，离开前请保存 JSON 文件。恢复时请使用同一份表单。</p>
"""

END = """
</footer>
<dialog id="confirm" aria-labelledby="confirmTitle" aria-describedby="confirmText">
 <h2 id="confirmTitle">替换本页的复核内容？</h2>
 <p id="confirmText"></p>
 <div class="actions"><button id="cancel" autofocus>取消恢复</button>
 <button id="replace" class="primary">确认替换</button></div>
</dialog>
</main>
"""

SCRIPT = r"""
"use strict";
const $ = id => document.getElementById(id);
const {protocol, form, binding, tasks} = JSON.parse($("packet").textContent);
const choices = [
  ["full", "充分支持", "全部实质事实和推论均有依据。"],
  ["partial", "部分支持", "至少一项事实有依据，仍有内容缺乏支持。"],
  ["contradicts", "明确矛盾", "同一对象，至少一项事实明确冲突。"],
  ["other", "对象错位", "说的是另一家店或另一型号。"],
  ["absent", "缺乏依据", "同一对象，无事实获支持，也没有明确反证。"],
  ["unclear", "无法判断", "只有存疑等表态，无可核对的事实，或无法还原对象。"],
];
const radios = choices.map(([value, name, hint]) => {
  const item = document.createElement("label"), radio = document.createElement("input");
  const title = document.createElement("b"), text = document.createElement("small");
  title.textContent = name;
  text.id = "hint-" + value;
  text.textContent = hint;
  radio.type = "radio";
  radio.name = "label";
  radio.value = value;
  radio.autocomplete = "off";
  radio.setAttribute("aria-label", name);
  radio.setAttribute("aria-describedby", text.id);
  radio.onchange = () => { entries[index].label = value; changed(); };
  item.append(radio, title, text);
  $("choices").append(item);
  return radio;
});
const empty = () => tasks.map(({code}) => ({code, label:"", note:""}));
let entries = empty(), index = 0, dirty = false, staged = null;
const validId = value => typeof value === "string" && /^[A-Za-z0-9_-]{2,16}$/.test(value);
// Match Python str.strip() and len(), including non-BMP characters.
const clean = text => text.replace(/^[\p{White_Space}\x1c-\x1f]+|[\p{White_Space}\x1c-\x1f]+$/gu, "");
const size = text => Array.from(clean(text)).length;
const validText = text => typeof text === "string" && !/[\u0000\uD800-\uDFFF]/u.test(text) && size(text) <= 240;
const complete = row => row.label !== "" && validText(row.note) && size(row.note) >= 4;
const started = row => row.label !== "" || clean(row.note) !== "";
function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").dataset.error = String(error);
}
function update() {
  const row = entries[index], reviewer = $("reviewer").value;
  const done = entries.filter(complete).length;
  entries.forEach((entry, i) => {
    const status = complete(entry) ? "已完成" : started(entry) ? "未填完" : "待核对";
    $("jump").options[i].textContent = "第 " + (i + 1) + " 题 · " + status;
  });
  $("progress").textContent = "已完成 " + done + " / " + tasks.length;
  $("meter").value = done;
  $("clear").disabled = !row.label;
  $("pending").disabled = done === tasks.length;
  $("state").textContent = complete(row) ? "本题已填完" : !row.label ? "请选择一项判断" : "请补充或检查理由";
  $("length").textContent = size(row.note) + " / 240";
  $("length").classList.toggle("warn", !validText(row.note));
  $("note").setAttribute("aria-invalid", String(!validText(row.note)));
  const badId = reviewer !== "" && !validId(reviewer);
  $("reviewer").setAttribute("aria-invalid", String(badId));
  const invalid = entries.findIndex(e => !validText(e.note));
  $("save").disabled = badId || invalid >= 0;
  $("export").disabled = done !== tasks.length || !validId(reviewer);
  if (badId) notice("代号只能包含 2–16 位英文字母、数字、下划线或短横线。请勿填写个人信息。", true);
  else if (invalid >= 0) notice("请检查第 " + (invalid + 1) + " 题的理由，最多 240 字且不能含无效字符。", true);
  else if (done === tasks.length) notice(reviewer ? "全部填完，请导出完整复核文件。" : "全部填完，请填写核查人代号后导出。");
  else notice(dirty ? "本页有未保存的修改。离开前请保存草稿。" : "可随时保存草稿。未填完的题目可稍后继续。");
}
function changed() {
  dirty = true;
  update();
}
function show(i, scroll = true) {
  index = i;
  const task = tasks[i], row = entries[i];
  $("number").textContent = "第 " + (i + 1) + " 题";
  for (const key of ["code","question","sentence","evidence"]) $(key).textContent = task[key];
  $("jump").selectedIndex = i;
  $("prev").disabled = i === 0;
  $("next").disabled = i === tasks.length - 1;
  radios.forEach(r => { r.checked = r.value === row.label; });
  $("note").value = row.note;
  update();
  if (scroll && $("reading").getBoundingClientRect().top < 0) $("reading").scrollIntoView();
}
$("form").textContent = form;
$("meter").max = tasks.length;
tasks.forEach((_, i) => $("jump").add(new Option("", String(i + 1))));
$("jump").onchange = () => show($("jump").selectedIndex);
$("prev").onclick = () => show(index - 1);
$("next").onclick = () => show(index + 1);
$("pending").onclick = () => {
  for (let offset = 1; offset <= tasks.length; offset++) {
    const i = (index + offset) % tasks.length;
    if (!complete(entries[i])) return show(i);
  }
};
$("clear").onclick = () => {
  entries[index].label = "";
  radios.forEach(r => { r.checked = false; });
  changed();
};
$("note").oninput = () => { entries[index].note = $("note").value; changed(); };
$("reviewer").oninput = changed;
window.addEventListener("beforeunload", e => {
  if (dirty) { e.preventDefault(); e.returnValue = true; }
});

function save(final) {
  const reviewer = $("reviewer").value;
  if ((reviewer !== "" && !validId(reviewer)) || !entries.every(e => validText(e.note))) return;
  if (final && (!validId(reviewer) || !entries.every(complete))) return;
  const rows = entries.filter(started).map(({code,label,note}) => ({code,label,note:clean(note)}));
  const content = JSON.stringify({protocol,form,binding,reviewer,entries:rows}, null, 2);
  const url = URL.createObjectURL(new Blob([content], {type:"application/json;charset=utf-8"}));
  const link = document.createElement("a");
  link.download = "links-" + form + (final ? "-review-" : "-draft-") + Date.now() + ".json";
  link.href = url;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
  dirty = false;
  notice((final ? "已请求下载完整复核。" : "已请求下载草稿。") + "请确认文件已保存后再关闭本页。");
}
$("save").onclick = () => save(false);
$("export").onclick = () => save(true);

function shape(obj, keys) {
  return obj !== null && typeof obj === "object" && !Array.isArray(obj) &&
    Object.keys(obj).length === keys.length && keys.every(k => Object.hasOwn(obj, k));
}
function parse(source) {
  const value = JSON.parse(source);
  if (!shape(value, ["protocol","form","binding","reviewer","entries"]) || value.protocol !== protocol ||
      value.form !== form || value.binding !== binding || !Array.isArray(value.entries) ||
      value.entries.length > tasks.length || (value.reviewer !== "" && !validId(value.reviewer))) throw Error();
  // JSON.parse keeps only the last duplicate key. Count key tokens as well as checking each shape.
  let keys = 0;
  for (const token of source.matchAll(/"(?:[^"\\]|\\.)*"\s*(:)?/g)) if (token[1]) keys++;
  if (keys !== 5 + 3 * value.entries.length) throw Error();
  const rows = empty(), available = new Map(rows.map(row => [row.code, row]));
  for (const entry of value.entries) {
    if (!shape(entry, ["code","label","note"]) || !available.has(entry.code) ||
        !(entry.label === "" || radios.some(r => r.value === entry.label)) ||
        !validText(entry.note) || !started(entry)) throw Error();
    const row = available.get(entry.code);
    row.label = entry.label;
    row.note = clean(entry.note);
    available.delete(entry.code);
  }
  return {reviewer:value.reviewer, rows};
}
function applyDraft() {
  entries = staged.rows;
  $("reviewer").value = staged.reviewer;
  staged = null;
  dirty = false;
  show(Math.max(0, entries.findIndex(row => !complete(row))), false);
  notice("已恢复草稿。请核对代号和进度，再继续复核。");
}
$("restore").onclick = () => $("file").click();
$("file").onchange = async () => {
  const file = $("file").files[0];
  $("file").value = "";
  if (!file || $("restore").disabled || staged) return;
  $("restore").disabled = true;
  try {
    if (file.size > 16384 + tasks.length * 4096) throw Error();
    const source = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
    staged = parse(source);
    if (dirty || $("reviewer").value !== "" || entries.some(started)) {
      $("confirmText").textContent = "文件含 " + staged.rows.filter(started).length +
        " 道已填写题目。确认后会替换代号和本页全部记录。如需保留当前内容，请先取消并保存草稿。";
      $("confirm").showModal();
    } else applyDraft();
  } catch {
    staged = null;
    notice("无法恢复，请核对文件格式、表单绑定、代号、题号和填写内容。本页数据未更改。", true);
  } finally {
    $("restore").disabled = false;
  }
};
$("replace").onclick = () => { $("confirm").close(); applyDraft(); };
$("cancel").onclick = () => $("confirm").close();
$("confirm").onclose = () => {
  if (staged) {
    staged = null;
    notice("已取消恢复。本页数据未更改。");
  }
};
$("reviewer").value = "";
show(0, false);
"""


def render(packet: dict, credits: str) -> str:
    """Render only the public task fields and a plain-text attribution."""
    return (
        '<!doctype html><html lang="zh-CN" translate="no"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; '
        f'style-src \'sha256-{_hash(STYLE)}\'; script-src \'sha256-{_hash(SCRIPT)}\'; '
        'form-action \'none\'; base-uri \'none\'">'
        '<title>见引 · 独立引文复核</title>'
        f'<style>{STYLE}</style></head><body>{BODY}'
        f'<details><summary>材料来源与署名</summary><p>{escape(credits)}</p></details>{END}'
        f'<script type="application/json" id="packet">{_packet(packet)}</script>'
        f'<script>{SCRIPT}</script></body></html>'
    )

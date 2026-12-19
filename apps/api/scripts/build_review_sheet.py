"""Build one offline, read-only worksheet from the pinned public candidate metadata.

Run with Python -I. No input or output paths, database, browser, API or network access.
Notes are separate downloads and are never consumed by the research pipeline.
"""

import argparse
import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[3]
TABLES = ("merchants", "products", "documents", "facts")
# Canonical JSON of the four published metadata tables, including order within each.
# Review this allowlist before a new snapshot. Never pick up private tables or full text.
SNAPSHOT = "c65b59bb4cf7e312a9c9d9589c192d1bad5e8af40bb213fc6ce740fe4b7d25e8"
HOSTS = {"rapoo": "www.rapoo.cn", "ugreen": "www.lulian.cn", "logitech": "www.logitech.com"}
ATTRIBUTES = {
    "weight_g": "重量", "dpi_steps": "预设 DPI 档位", "dpi_min": "DPI 下限", "dpi_max": "DPI 上限",
    "adjustable_dpi": "DPI 调节", "bluetooth": "蓝牙连接", "bluetooth_version": "蓝牙版本",
    "wireless_2_4ghz": "2.4 GHz 无线连接", "connected_device_count": "可切换设备数量",
    "device_switching": "设备切换", "battery_type": "电池类型", "rechargeable": "可充电",
    "receiver_type": "接收器类型",
}
CONDITIONS = {
    "battery_included": "含电池", "receiver_included": "含接收器", "cable_included": "含数据线",
    "approximate": "约值", "variant": "版本", "sku_binding": "型号绑定", "scope": "范围",
    "specific_variant": "具体配置", "count_semantics": "数量含义", "simultaneous_control": "同时控制",
    "driver_required": "需要驱动", "adjustment_increment_dpi": "调节步长（DPI）", "bound": "数量限制",
}
VALUES = {
    True: "是", False: "否", "unknown": "未知", "pending_identity_resolution": "待确认",
    "listed_steps": "列出的档位", "family_page": "系列页", "unresolved": "未区分",
    "switchable_devices": "切换使用", "at_most": "至多",
}


def _local(path: Path) -> Path:
    if path.resolve() != path or not path.is_relative_to(ROOT):
        raise ValueError("仅接受项目内固定位置的文件，不能使用目录联接或符号链接。")
    return path


def _tables():
    base = ROOT / "research/datasets/wireless_mouse_v1"
    result = {}
    for name in TABLES:
        path = _local(base / (name + ".jsonl"))
        if not path.is_file() or path.stat().st_size > 100_000:
            raise ValueError("找不到对应的候选元数据。")
        result[name] = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if hashlib.sha256(encoded.encode()).hexdigest() != SNAPSHOT:
        raise ValueError("候选表与已核定的公开快照不符，已停止生成。请保留现有数据并核查版本。")
    return result


def _source(merchant, url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or merchant not in HOSTS or parts.netloc != HOSTS[merchant]
            or "\\" in url or any(ord(c) < 33 for c in url)):
        raise ValueError("候选页链接异常。")
    return url


def _fact(fact):
    attr = fact["attribute"]
    qualifiers = fact["condition"]
    value = fact["normalized_value"]
    if isinstance(value, bool):
        value = "支持" if value else "不支持"
    elif isinstance(value, list):
        value = " / ".join(map(str, value))
    prefix = "约 " if qualifiers.get("approximate") else "至多 " if qualifiers.get("bound") == "at_most" else ""
    unit = "台" if attr == "connected_device_count" else fact["unit"] or ""
    return {
        "id": fact["fact_id"], "label": ATTRIBUTES[attr],
        "value": f"{prefix}{value} {unit}".strip(),
        "quote": fact["evidence_span"]["quote"],
        "conditions": [f"{CONDITIONS[key]}：{VALUES.get(v, v)}" for key, v in qualifiers.items()],
    }


def pages():
    tables = _tables()
    merchants = {m["merchant_id"]: m for m in tables["merchants"]}
    products = {p["product_id"]: p for p in tables["products"]}
    result = []
    for doc in tables["documents"]:
        mid = doc["merchant_id"]
        product = products[doc["product_id"]]
        facts = [_fact(f) for f in tables["facts"] if f["document_id"] == doc["document_id"]]
        notes = [product.get("identity_note"), *doc.get("notes", [])]
        if product["variant"] == "2025版":
            notes.append("只核对 2025 版，不能混用其他年份。")
        if not any(notes):
            notes.append("请核对型号后缀、地区和配置。未提及的条件保持未知。")
        result.append({
            "id": doc["document_id"], "model": product["model"], "brand": merchants[mid]["name"],
            "title": product["product_name"], "observed": doc["observed_at"],
            "source": _source(mid, doc["source_url"]), "excerpt": doc["excerpt"],
            "license": merchants[mid]["license_note"], "risks": list(filter(None, notes)), "facts": facts,
        })
    return result


CSS = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#153d34;--dim:#536760;--line:#dce4de;--green:#116149;--tint:#e3f1e9;--paper:#f5f7f3}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif}
button,input,select{font:inherit;color:inherit}
button,select,a,label:has(input[type=radio]){cursor:pointer}
button,input,select{background:white;border:1px solid #cad6cf;border-radius:9px;padding:8px 13px}
button:hover,select:hover{background:#edf5ee}
:focus-visible,input[type=radio]:focus-visible+span{outline:3px solid #bd7c25;outline-offset:3px}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(23px,2vw,29px);font-weight:650}
h2{font-size:25px;font-weight:600}
h3{font-size:16px}
small,.sub,summary,.meta{color:var(--dim);font-size:13px}
.wrap{max-width:1240px;margin:auto;padding:0 30px}
header{background:white;border-bottom:1px solid var(--line)}
.bar,.row,.tools,.counts,.control{display:flex;align-items:center;gap:12px}
.bar,.row{justify-content:space-between;flex-wrap:wrap}
.bar{padding:18px 0}
.mark{display:inline-block;background:var(--ink);color:#eff7ef;font-family:serif;font-size:17px;border-radius:3px 10px;padding:4px 9px;letter-spacing:1px}
.tools{flex-wrap:wrap;gap:8px}
.tools label{font-size:14px}
#reviewer{width:130px;font-size:14px;margin-left:8px}
.primary{background:var(--ink);border-color:var(--ink);color:white}
.primary:hover{background:var(--green)}
.notice{padding:12px 0 15px;font-size:14px;background:var(--paper)}
.notice b{font-weight:600;color:#126347}
#message[data-error=true]{color:#a6341d;font-weight:600}
.layout{display:grid;grid-template-columns:238px minmax(0,1fr);gap:24px;align-items:start}
aside,.card{background:#fff;border:1px solid var(--line);border-radius:16px}
aside{padding:17px 12px}
.counts{justify-content:space-between;gap:4px;padding:0 6px}
.counts span{display:grid;font-size:13px;color:var(--dim);text-align:center}
.counts b{font:600 23px/1.25 "Segoe UI",sans-serif;color:var(--ink)}
progress{width:100%;accent-color:var(--green);display:block;height:9px;margin:14px 0 19px}
.directory{padding:0 6px 7px}
nav{display:grid;gap:3px}
nav button{display:flex;align-items:center;justify-content:space-between;gap:6px;text-align:left;border:none;padding:9px 8px;font-size:14px}
nav button[aria-current=page]{background:var(--tint);color:#064e36;font-weight:600}
nav span{font-size:12px;font-variant-numeric:tabular-nums;color:var(--dim)}
#jump{width:100%;font-size:14px;margin-top:13px}
#mobile{display:none}
main{min-width:0}
.card{padding:20px 23px}
.source{color:var(--green);text-underline-offset:4px}
.meta{margin-top:3px;overflow-wrap:anywhere}
.warning{margin-top:14px;background:#fcf5e7;border-radius:9px;padding:9px 13px;color:#79511d;font-size:14px}
details{margin-top:11px}
summary{cursor:pointer;width:fit-content}
details p{padding:8px 0;white-space:pre-line}
.divider{margin:18px 3px 10px}
.facts{display:grid;gap:12px}
.fact{padding:17px 21px}
.fact h3{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px}
.fact strong{font-size:18px;color:#116149}
.fact[data-state="退回"]{border-left:4px solid #be703e}
.fact[data-state="核对过"]{border-left:4px solid #388264}
.quote{margin:12px 0 6px;padding-left:12px;border-left:2px solid #a6baab;white-space:pre-wrap;overflow-wrap:anywhere}
.quote span{font-size:12px;color:var(--dim);margin-right:12px}
.comment{width:100%;background:#fafbf9;margin-top:11px;color:var(--ink);font-size:14px}
.control{border:1px solid var(--line);padding:3px;gap:1px;background:#f5f7f4;border-radius:10px}
.control label{position:relative}
.control input{position:absolute;width:1px;height:1px;opacity:0}
.control span{display:block;padding:4px 14px;border-radius:6px;color:var(--dim);font-size:14px}
.control input:checked+span{background:white;color:var(--ink);box-shadow:0 1px 4px #183f3020;font-weight:600}
.control input[value="核对过"]:checked+span{background:var(--green);color:white}
.control input[value="退回"]:checked+span{background:#924522;color:white}
footer{padding:18px 2px 34px}
footer p{max-width:560px}
.fact:focus{outline:2px solid var(--green);outline-offset:3px}
@media(max-width:940px){
 .layout{grid-template-columns:1fr;gap:12px}
 aside{padding:12px 16px}
 nav,.directory{display:none}
 #mobile{display:block;flex:1;width:100%;min-width:0}
 .jumpbar{display:flex;gap:6px;align-items:center}
 #jump{width:auto;margin:0}
 progress{margin:8px 0 12px}
 .counts span{display:flex;align-items:center;gap:7px}
}
@media(max-width:640px){
 .wrap{padding:0 13px}
 .bar{padding:13px 0;gap:9px}
 .tools{display:grid;width:100%;grid-template-columns:1fr 1fr}
 .tools label{grid-column:1/-1;display:flex;align-items:center}
 #reviewer{flex:1;min-width:0}
 button,select{font-size:14px;padding:8px 9px}
 .card{padding:15px}
 .divider{margin-top:11px;gap:3px}
 .control{width:100%}
 .control label{flex:1;text-align:center}
 .control span{padding:6px 4px}
 .counts b{font-size:20px}
}
"""

JS = r"""
"use strict";
const $ = id => document.getElementById(id);
const {pages, snapshot} = JSON.parse($("candidates").textContent);
const format = "jianyin-mouse-notes/v1";
const states = ["待核","退回","核对过"];
const ids = pages.flatMap(p => p.facts.map(f => f.id));
const rows = new Map(ids.map(id => [id,{fact_id:id,status:states[0],note:""}]));
const validCode = s => typeof s === "string" && /^[\p{L}\p{N}._-]{1,32}$/u.test(s) && s.length <= 32;
const validNote = s => typeof s === "string" && s.length <= 280 && !/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(s);
let current = pages[0], dirty = false;
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function message(text,error=false) {
  $("message").textContent = text;
  $("message").dataset.error = String(error);
}
function edited() {
  dirty = true;
  message("本次笔记有改动。关闭前请导出 JSON，页面不会自动保存。");
}
function counts() {
  const notes = [...rows.values()];
  const totals = states.map(s => notes.filter(r => r.status === s).length);
  totals.forEach((n,i) => $("count"+i).textContent = n);
  $("progress").value = ids.length - totals[0];
  pages.forEach((p,i) => {
    const count = p.facts.filter(f => rows.get(f.id).status !== states[0]).length;
    const progress = count + "/" + p.facts.length;
    const title = p.brand+" "+p.model;
    const button = $("nav").children[i];
    button.lastChild.textContent = progress;
    button.setAttribute("aria-label",title+"，已标 "+progress);
    button.setAttribute("aria-current",p === current ? "page" : "false");
    $("mobile").options[i].text = title+" · "+progress;
  });
  $("mobile").selectedIndex = pages.indexOf(current);
}
function card(fact) {
  const item = rows.get(fact.id);
  const box = node("section",undefined,"fact card");
  box.id = fact.id;
  box.tabIndex = -1;
  box.dataset.state = item.status;
  const line = node("div",undefined,"row");
  const title = node("h3",fact.label);
  title.id = fact.id+"-title";
  title.append(node("strong",fact.value));
  const group = node("div",undefined,"control");
  group.setAttribute("role","radiogroup");
  group.setAttribute("aria-labelledby",title.id);
  for (const state of states) {
    const label = node("label");
    const radio = node("input");
    radio.type = "radio";
    radio.name = fact.id;
    radio.value = state;
    radio.checked = state === item.status;
    radio.onchange = () => {
      if (!radio.checked) return;
      box.dataset.state = item.status = state;
      edited();
      counts();
    };
    label.append(radio,node("span",state));
    group.append(label);
  }
  line.append(title,group);
  const excerpt = node("p",undefined,"quote");
  excerpt.append(node("span","原摘录"),fact.quote);
  const note = node("input",undefined,"comment");
  note.maxLength = 280;
  note.placeholder = "记录依据或退回原因（可选，最多 280 字）";
  note.setAttribute("aria-label",fact.label+"备注");
  note.autocomplete = "off";
  note.value = item.note;
  note.oninput = () => {item.note = note.value; edited();};
  box.append(line,excerpt,node("p",fact.conditions.join("　") || "摘录未注明其他条件，请勿自行推断。","sub"),note);
  return box;
}
function show(page) {
  current = page;
  $("model").textContent = page.brand+" "+page.model;
  $("meta").textContent = [page.title,"中国区","记录于 "+page.observed.slice(0,10)].join("　·　");
  $("source").href = page.source;
  $("source").title = page.source;
  $("risks").textContent = page.risks.join(" ");
  $("details").open = false;
  $("excerpt").textContent = page.excerpt;
  $("license").textContent = page.license;
  $("pageCount").textContent = "第 "+(pages.indexOf(page)+1)+" / "+pages.length+" 页 · "+page.facts.length+" 条";
  $("facts").replaceChildren(...page.facts.map(card));
  $("next").textContent = page === pages.at(-1) ? "回到首页 ↑" : "下一页 →";
  counts();
}
for (const p of pages) {
  const btn = node("button",p.brand+" "+p.model);
  btn.append(node("span"));
  btn.onclick = () => {show(p);window.scrollTo(0,0);};
  $("nav").append(btn);
  $("mobile").add(new Option());
}
$("mobile").onchange = e => show(pages[e.target.selectedIndex]);
$("next").onclick = () => {
  show(pages[(pages.indexOf(current)+1)%pages.length]);
  window.scrollTo(0,0);
  $("model").focus({preventScroll:true});
};
$("jump").onclick = () => {
  const at = pages.indexOf(current);
  for (const page of [...pages.slice(at),...pages.slice(0,at)]) {
    const first = page.facts.find(f => rows.get(f.id).status === states[0]);
    if (first) {
      if (current !== page) show(page);
      $(first.id).scrollIntoView({block:"center"});
      $(first.id).focus({preventScroll:true});
      return;
    }
  }
  message("所有候选事实都已标记。请导出笔记，研究准入状态保持不变。");
};
$("reviewer").oninput = edited;
$("save").onclick = () => {
  const reviewer = $("reviewer").value.trim();
  if (!validCode(reviewer)) {
    message("请填写复核人代号，仅限 1–32 个文字、数字、点、下划线或短横线。",true);
    $("reviewer").focus();
    return;
  }
  const notes = [...rows.values()];
  if (notes.some(r => !validNote(r.note))) {
    message("备注过长或含有控制字符，请修改后再试。",true);
    return;
  }
  const data = {format,snapshot,reviewer,page:current.id,notes};
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const link = node("a");
  link.href = url;
  link.download = "mouse-notes-"+new Date().toISOString().replace(/\D/g,"")+".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url),30000);
  dirty = false;
  message("已请求下载笔记。关闭前请确认下载完成，下次用「载入笔记」继续。");
};
function exact(obj, keys) {
  return obj && typeof obj === "object" && !Array.isArray(obj) &&
    Object.keys(obj).length === keys.length && keys.every(k => Object.hasOwn(obj,k));
}
function parseNotes(text) {
  const data = JSON.parse(text);
  if (!exact(data,["format","snapshot","reviewer","page","notes"]) ||
      data.format !== format || data.snapshot !== snapshot || !validCode(data.reviewer) ||
      !pages.some(p => p.id === data.page) || !Array.isArray(data.notes) ||
      data.notes.length !== ids.length || !data.notes.every((r,i) =>
        exact(r,["fact_id","status","note"]) && r.fact_id === ids[i] &&
        states.includes(r.status) && validNote(r.note))) throw Error();
  return data;
}
$("load").onclick = () => $("file").click();
$("file").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  $("app").inert = true;
  try {
    if (file.size > 131072) throw Error();
    const raw = new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
    const data = parseNotes(raw);
    if (dirty && !confirm("载入会替换尚未导出的笔记。确定继续吗？")) return;
    for (const note of data.notes) rows.set(note.fact_id,note);
    $("reviewer").value = data.reviewer;
    show(pages.find(p => p.id === data.page));
    dirty = false;
    message("已载入复核笔记，请核对代号后继续。候选数据保持不变。");
  } catch {
    message("无法载入。请使用当前候选版本导出的完整 JSON 笔记，大小不超过 128 KiB。",true);
  } finally {
    $("app").inert = false;
  }
};
window.addEventListener("beforeunload",e => {
  if (dirty) {e.preventDefault(); e.returnValue = true;}
});
$("version").textContent = snapshot.slice(0,12);
show(current);
"""


def _json_script(data):
    # An HTML parser can end a script element before a JSON parser sees the string.
    return json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace(
        "<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")


def _integrity(value):
    return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()


def render():
    data = _json_script({"snapshot": SNAPSHOT, "pages": pages()})
    return f"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none';
  script-src 'sha256-{_integrity(JS)}'; style-src 'sha256-{_integrity(CSS)}';
  form-action 'none'; base-uri 'none'; object-src 'none'">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>无线鼠标资料复核 · 见引</title>
<style>{CSS}</style></head>
<body><div id="app">
<header><div class="wrap"><div class="bar">
  <div class="control-title row"><span class="mark">见引</span><h1>无线鼠标资料复核</h1></div>
  <div class="tools">
    <label>复核人代号<input id="reviewer" maxlength="32" placeholder="仅填代号" autocomplete="off"></label>
    <input hidden type="file" id="file" accept=".json,application/json" aria-label="选择笔记文件">
    <button id="load">载入笔记</button><button class="primary" id="save">导出 JSON</button>
  </div>
</div></div></header>
<div class="wrap">
  <div class="notice"><b>离线笔记</b>　<span id="message" role="status">先对照摘录和条件，再标记事实。离开前请导出，页面不会自动保存。</span></div>
  <noscript>复核表需要浏览器在本地运行 JavaScript。</noscript>
  <div class="layout">
    <aside aria-label="复核进度">
      <div class="counts"><span><b id="count0"></b>待核</span><span><b id="count1"></b>退回</span><span><b id="count2"></b>核对过</span></div>
      <progress id="progress" aria-label="已标事实" max="45" value="0"></progress>
      <div class="directory sub row">11 个产品页<span>已标 / 总数</span></div>
      <nav id="nav" aria-label="产品页"></nav>
      <div class="jumpbar"><select id="mobile" aria-label="选择产品页"></select><button id="jump">定位待核项 ↓</button></div>
    </aside>
    <main>
      <section class="card">
        <div class="row"><h2 id="model" tabindex="-1"></h2>
          <a class="source" id="source" target="_blank" rel="noopener noreferrer nofollow">查看来源（需联网） ↗</a>
        </div>
        <p id="meta" class="meta"></p>
        <div class="warning"><b>核对提示　</b><span id="risks"></span></div>
        <details id="details"><summary>查看整段摘录与使用限制</summary><p id="excerpt"></p><p class="sub" id="license"></p></details>
      </section>
      <div class="row divider"><h3>候选事实 <small id="pageCount"></small></h3>
        <small>核对标记仅作笔记，不授予使用许可，不改变研究准入。</small></div>
      <div class="facts" id="facts"></div>
      <footer class="row"><p class="sub">候选版本 <code id="version"></code> · 仅限本地核对。请勿填入隐私、密钥或授权原件。导出的笔记单独保管。</p>
        <button id="next">下一页 →</button></footer>
    </main>
  </div>
</div></div>
<script type="application/json" id="candidates">{data}</script>
<script>{JS}</script></body></html>
"""


def write_sheet():
    content = render().encode()
    destination = _local(ROOT / ".local/goal/review/wireless_mouse_review.html")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.read_bytes() != content:
            raise FileExistsError("已有不同内容，请先另存并移走旧复核表。")
    else:
        with destination.open("xb") as stream:
            stream.write(content)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(write_sheet())

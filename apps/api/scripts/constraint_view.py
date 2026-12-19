"""Render development replay rows as an offline, read-only Chinese evidence viewer."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys


_STYLE = """
:root{color-scheme:light;--ink:#18362f;--mute:#536b65;--edge:#d2dfd9;--accent:#086453;--tint:#e6f4ee;--warn:#973f21}
*{box-sizing:border-box}
body{margin:0;background:#f3f6f3;color:var(--ink);font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:1260px;margin:auto;padding:28px 30px 50px}
h1,h2,h3,p{margin:0}h1{font-size:clamp(25px,3vw,34px);letter-spacing:.04em}h2{font-size:19px}h3{font-size:16px}
button,input,select{font:inherit;color:inherit;border:1px solid var(--edge);background:#fff;border-radius:8px;min-width:0;padding:8px 10px}
button,select,summary{cursor:pointer}button:hover{background:var(--tint)}button:disabled{cursor:default;opacity:.45}
:focus-visible,article:focus{outline:3px solid #ce731d;outline-offset:1px}
header,.line,nav,.tags{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header,.line,nav{justify-content:space-between}
header{margin-bottom:18px}.kicker{font-size:13px;font-weight:700;letter-spacing:.13em;color:var(--accent)}
small,.note,summary,footer{font-size:13px;color:var(--mute)}
.panel{background:white;border:1px solid var(--edge);border-radius:16px;padding:18px 22px;margin-bottom:14px}
.filters{display:grid;grid-template-columns:2fr 1fr 1.4fr 1fr 1.5fr auto;gap:10px;align-items:end}
label{display:grid;gap:4px;min-width:0;color:var(--mute);font-size:13px}
label input,label select{color:var(--ink);font-size:15px;width:100%}
nav{margin-top:15px;padding-top:15px;border-top:1px solid var(--edge)}
#question{flex:1;max-width:100%;text-overflow:ellipsis}#count{font-variant-numeric:tabular-nums}
#context{background:#153e35;color:#fff}
#context .note{color:#c9e4da}#claim{font-size:clamp(19px,2vw,24px);margin:8px 0}
.badge,.flag{display:inline-block;border-radius:5px;padding:2px 8px;font-weight:600;background:var(--tint);color:var(--accent);font-size:13px}
.flag,.bad{color:var(--warn)}.flag{background:#fff1e5}.ok{color:var(--accent)}
#reference{font-size:14px;color:#e1f2ea}
#grid{margin:10px 0;border:1px solid var(--edge);border-radius:9px}
.row{display:grid;grid-template-columns:2fr repeat(4,1fr);align-items:center;text-align:center;width:100%;gap:5px;padding:9px 13px}
.row>:first-child{text-align:left}
.head{color:var(--mute);font-size:13px;background:#f6f8f6;border-radius:8px 8px 0 0}
.method{border:0;border-top:1px solid var(--edge);border-radius:0;font-size:14px;position:relative}
.method:last-child{border-radius:0 0 8px 8px}.method[aria-pressed=true]{background:var(--tint);box-shadow:inset 4px 0 var(--accent);font-weight:700}
.method .flag{font-size:12px;margin-left:6px;padding:1px 5px}
#inspection{display:grid;grid-template-columns:2fr 3fr;gap:14px}
#inspection>section{min-width:0;align-self:start}
#explain,#error{margin:8px 0;font-size:14px}#citations{margin:10px 0}
.cite,article{margin-top:10px;padding:12px 14px;background:#f5f8f6;border:1px solid var(--edge);border-radius:10px}
.cite button{font-size:13px;color:var(--accent);padding:4px 8px}
.cite p,article p{margin-top:6px;white-space:pre-wrap}
article.required{border-color:#72a99a}article:focus{background:#fff9e9}
details{margin-top:14px}summary{font-weight:600;padding:4px 0}
#run{font-size:13px;color:var(--mute);white-space:pre-wrap;margin:6px 0}
#empty{text-align:center;padding:32px}
[hidden]{display:none!important}
@media(max-width:880px){
 main{padding:18px 14px}.panel{padding:15px}.filters{grid-template-columns:1.6fr 1fr 1.3fr}
 #inspection{grid-template-columns:1fr;gap:0}#count{width:100%}
}
@media(max-width:560px){
 main{padding:14px 10px}.panel{padding:13px 12px}.filters{grid-template-columns:1fr 1fr;gap:7px}
 .filters label:first-child,.filters button{grid-column:1/-1}button,input,select{padding:8px}
 .row{grid-template-columns:1.65fr repeat(4,1fr);padding:11px 6px 11px 9px;gap:2px;font-size:13px}
 .method .flag{display:block;margin:3px 0 0;width:max-content}
 #count{font-size:13px}#question{font-size:14px}.wide{display:none}
 h2{font-size:17px}.line{gap:4px}
}
"""

_BODY = """
<main>
 <header><div><div class="kicker">合成开发集　/　离线核查</div><h1>检索与判断逐题对照</h1></div><span id="total" class="note"></span></header>
 <noscript>请在允许本地 JavaScript 的浏览器中打开本页。</noscript>
 <section class="panel" aria-label="筛选与选题">
  <div class="filters">
   <label>搜索<input id="search" type="search" placeholder="题号、门店或陈述"></label>
   <label>行业<select id="sector"><option value="">全部行业</option><option value="dining">餐饮</option><option value="mouse">无线鼠标</option></select></label>
   <label>方法<select id="method"><option value="">全部方法</option></select></label>
   <label>参考判断<select id="gold"><option value="">全部判断</option><option>支持</option><option>反驳</option><option>未知</option><option>冲突</option></select></label>
   <label>结果<select id="outcome"><option value="">全部结果</option><option value="strict">严格得分</option><option value="miss">严格未得分</option><option value="pending">引文待核</option><option value="mismatch">标签不符</option><option value="evidence">标签一致但依据集不符</option><option value="wrong">错误断言</option><option value="failure">执行失败</option></select></label>
   <button id="reset">清空筛选</button>
  </div>
  <nav aria-label="逐题浏览">
   <button id="prev">上一题</button><select id="question" aria-label="选择题目"></select><button id="next">下一题</button>
   <span class="note" id="count" role="status"></span>
  </nav>
 </section>
 <p id="empty" class="panel" hidden>没有匹配的结果，请调整筛选条件。</p>
 <div id="detail" hidden>
  <section class="panel" id="context">
   <div class="tags"><span id="identity" class="note"></span><span class="badge" id="goldLabel"></span></div>
   <h2 id="claim"></h2><p id="reference"></p>
  </section>
  <section class="panel" aria-label="方法比较">
   <div class="line"><h2>同题比较</h2><p class="note">筛选定位到题目后保留同题所有方法。选择一行查看引文与原文。</p></div>
   <div id="grid">
    <div class="row head"><span>方法</span><span><span class="wide">原始</span>判断</span><span><span class="wide">结构与</span>引文</span><span>标签<span class="wide">对照</span></span><span>严格<span class="wide">得分</span></span></div>
    <div id="comparison"></div>
   </div>
   <p class="note">引文核查只检查结构、编号和摘录，无法证明语义支持。待核与执行失败均计 0 分。资料和参考标签仅用于合成开发验证，不能推断真实商家的表现。</p>
   <details id="rules"><summary>查看核查与计分规则</summary>
    <p class="note">“未知”必须没有引文。“支持”和“反驳”至少引用一条，“冲突”至少两条。来源编号按送入顺序从 1 起算，须有效且不重复。每条引文去掉两端空白后，须从对应原文连续摘录至少四个字符。</p>
    <p class="note">原始判断与参考标签相同、结构与引文核查通过、所引资料编号集合恰好等于参考所需集合，三项都满足才得 1 分。“未知”两边的集合均为空也可得分。错误断言指模型原始判断是“支持”或“反驳”且与参考不符。</p>
   </details>
  </section>
  <div id="inspection">
   <section class="panel">
    <div class="line"><h2 id="selected"></h2><span id="status" class="badge"></span></div>
    <p id="explain"></p><p id="error" class="bad"></p>
    <h3>模型引文</h3><div id="citations"></div>
    <details id="runInfo"><summary>查看本条用量与提示词摘要值</summary><p id="run"></p></details>
   </section>
   <section class="panel">
    <div class="line"><h2>同店资料原文</h2><span id="sent" class="note"></span></div>
    <p class="note">先按送入模型的顺序列出，再列出未送入的资料。参考所需编号单独标记。</p>
    <div id="sources"></div>
   </section>
  </div>
 </div>
 <footer>本地只读页面 · 无网络请求 · 筛选和选题不会改写原始记录</footer>
</main>
"""

_SCRIPT = """
'use strict';
const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
const rows = JSON.parse($('payload').textContent);
const methods = new Map([
  ['direct', '直接判断'], ['vector', '向量检索'], ['keyword', '关键词检索'],
  ['hybrid', '混合检索'], ['adaptive_no_graph', '自适应（无图谱）'], ['adaptive', '自适应']
]);
const sector = r => r.sector === 'dining' ? '餐饮' : '无线鼠标';
const method = r => methods.get(r.method) ?? r.method;
const key = r => JSON.stringify([r.sector, r.qid]);
const failed = r => r.decision === '失败';
const passed = r => !failed(r) && r.gate === true;
const scored = r => passed(r) && r.correct && r.strict;
const checks = new Map([
  ['strict', scored], ['miss', r => !scored(r)],
  ['pending', r => !failed(r) && !passed(r)],
  ['mismatch', r => !failed(r) && !r.correct],
  ['evidence', r => passed(r) && r.correct && !r.strict],
  ['wrong', r => r.wrong_assertion], ['failure', failed]
]);
const groups = new Map();
for (const r of rows) {
  if (!groups.has(key(r))) groups.set(key(r), []);
  groups.get(key(r)).push(r);
}
const order = Array.from(methods.keys());
for (const g of groups.values()) g.sort((a,b) => order.indexOf(a.method) - order.indexOf(b.method));
for (const [id, name] of methods) {
  if (rows.some(r => r.method === id)) $('method').add(new Option(name, id));
}
put('total', groups.size + ' 道题 · ' + rows.length + ' 条方法记录');

function showSources(r) {
  const refs = new Map();
  const unsent = Object.keys(r.docs).filter(id => !r.ids.includes(id));
  put('sent', '送入 ' + r.ids.length + ' 条 / 同店 ' + Object.keys(r.docs).length + ' 条');
  $('sources').replaceChildren();
  [...r.ids, ...unsent].forEach((id, i) => {
    const sent = i < r.ids.length;
    const required = r.requires.includes(id);
    const card = el('article', null, required ? 'required' : '');
    card.tabIndex = -1;
    card.dataset.doc = id;
    const tags = el('div', null, 'tags');
    tags.append(el('strong', id), el('span', sent ? '送入 #' + (i+1) : '未送入', 'note'));
    if (required) tags.append(el('span', '参考所需', 'badge'));
    const exists = Object.hasOwn(r.docs, id);
    card.append(tags, el('p', exists ? r.docs[id] : '找不到该资料原文', exists ? '' : 'bad'));
    if (sent && exists) refs.set(i + 1, card);
    $('sources').append(card);
  });
  $('citations').replaceChildren();
  if (!r.citations.length) $('citations').append(el('p', '本条没有引文。', 'note'));
  for (const cite of r.citations) {
    const item = el('div', null, 'cite');
    const card = refs.get(cite.source);
    if (card) {
      const jump = el('button', '#' + cite.source + ' → ' + card.dataset.doc + '　核对原文');
      jump.dataset.source = cite.source;
      jump.onclick = () => {
        card.focus({preventScroll:true});
        card.scrollIntoView({block:'center'});
      };
      item.append(jump);
    } else item.append(el('strong', '来源编号未匹配 · ' + (cite.source ?? '缺失'), 'bad'));
    item.append(el('p', cite.quote));
    $('citations').append(item);
  }
}

function selectRow(r) {
  for (const button of $('comparison').children) {
    button.setAttribute('aria-pressed', String(button.dataset.method === r.method));
  }
  put('selected', method(r) + ' · 逐条核查');
  put('status', failed(r) ? '执行失败' : !passed(r) ? '待核 · 0 分' : scored(r) ? '严格得 1 分' : '严格得 0 分');
  $('status').className = scored(r) ? 'badge' : 'flag';
  put('error', r.error ?? '');
  put('explain', failed(r) ? '本次执行失败，未得分。' : !passed(r) ? '结构或引文核查未通过，原始判断仅供核对。'
    : !r.correct ? '结构与引文通过，原始判断与参考标签不符。'
    : !r.strict ? '原始判断一致，所引资料集合与参考所需集合不符。'
    : '原始判断一致，结构与引文通过，所引资料集合与参考所需集合一致。');
  put('run', ['方法 ' + r.method, '通道 ' + (r.channel || '—'),
    '输入 token ' + (r.prompt_tokens ?? '—') + ' · 输出 token ' + (r.completion_tokens ?? '—'),
    '耗时（毫秒） ' + (r.elapsed_ms ?? '—'), '提示词 SHA-256', r.prompt || '—'].join('\\n'));
  showSources(r);
}

function methodButton(r) {
  const b = el('button', null, 'row method');
  b.dataset.method = r.method;
  const name = el('span', method(r));
  if (r.wrong_assertion) name.append(el('span', '错误断言', 'flag'));
  const gate = failed(r) ? '—' : passed(r) ? '通过' : '待核';
  const label = failed(r) ? '—' : r.correct ? '一致' : '不符';
  const score = scored(r) ? '1 分' : '0 分';
  b.setAttribute('aria-label', [name.textContent, '判断' + r.decision, '结构与引文' + gate, '标签' + label, '严格得' + score].join('，'));
  b.append(name, el('span', r.decision), el('span', gate, passed(r) ? 'ok' : 'bad'),
    el('span', label, !r.correct ? 'bad' : ''), el('strong', score, scored(r) ? 'ok' : ''));
  b.onclick = () => selectRow(r);
  return b;
}

let visible = [];
let index = 0;
let matches = new Set();
function showQuestion(i) {
  index = i;
  $('question').selectedIndex = i;
  $('prev').disabled = i <= 0;
  $('next').disabled = i >= visible.length - 1;
  $('question').disabled = !visible.length;
  $('empty').hidden = !!visible.length;
  $('detail').hidden = !visible.length;
  put('count', (visible.length ? i + 1 : 0) + ' / ' + visible.length + ' 题 · 匹配 ' + matches.size + ' 条记录');
  if (!visible.length) return;
  const group = visible[i];
  const r = group.find(row => matches.has(row));
  put('identity', [r.qid, sector(r), r.merchant, '范围 ' + r.scope].join(' · '));
  put('goldLabel', '参考 · ' + r.gold);
  put('claim', r.claim);
  put('reference', r.reason + '　参考所需资料 ' + (r.requires.join('、') || '无'));
  $('comparison').replaceChildren(...group.map(methodButton));
  selectRow(r);
}
function filter() {
  const previous = $('question').value;
  const query = $('search').value.trim().toLowerCase();
  const check = checks.get($('outcome').value);
  matches = new Set(rows.filter(r =>
    ['sector','gold','method'].every(k => !$(k).value || r[k] === $(k).value) &&
    (!check || check(r)) && [r.qid, r.merchant, r.claim].join(' ').toLowerCase().includes(query)));
  visible = [...groups.values()].filter(g => g.some(r => matches.has(r)));
  $('question').replaceChildren(...visible.map(([r]) =>
    new Option([r.qid, r.merchant, r.claim].join(' · '), key(r))));
  showQuestion(Math.max(0, visible.findIndex(([r]) => key(r) === previous)));
}
$('search').oninput = filter;
for (const id of ['sector','method','gold','outcome']) $(id).onchange = filter;
$('question').onchange = () => showQuestion($('question').selectedIndex);
$('prev').onclick = () => showQuestion(index - 1);
$('next').onclick = () => showQuestion(index + 1);
$('reset').onclick = () => {
  for (const id of ['search','sector','method','gold','outcome']) $(id).value = '';
  filter();
};
filter();
"""


def _allow(code: str) -> str:
    digest = hashlib.sha256(code.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def render(rows) -> str:
    """Serialize trusted replay fields as inert text, including arbitrary source excerpts."""
    payload = json.dumps(list(rows), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # A script element's raw text must never contain a user-controlled closing tag.
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    policy = (
        f"default-src 'none'; script-src {_allow(_SCRIPT)}; style-src {_allow(_STYLE)}; "
        "base-uri 'none'; form-action 'none'; connect-src 'none'"
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>合成开发集 · 检索与判断逐题对照</title>'
        f'<style>{_STYLE}</style></head><body>{_BODY}'
        f'<script type="application/json" id="payload">{payload}</script>'
        f'<script>{_SCRIPT}</script></body></html>\n'
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="导出合成开发集的离线逐题核查页。")
    parser.add_argument("--output", required=True, type=Path, help="新建 HTML 文件路径")
    args = parser.parse_args()
    target = args.output
    if target.exists() or target.is_symlink():
        parser.error("输出已存在，请使用新路径。")
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.constraint_score import replay

    rows = replay()
    html = render(rows)
    try:
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(html)
    except OSError as exc:
        parser.error(str(exc))
    print(f"已导出离线逐题核查页 {target}")


if __name__ == "__main__":
    main()

"""Build a stand-alone, read-only view of the recorded fictional restaurant pilot."""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts import pilot_qa as qa, pilot_report

# The examples and the reading guide below describe this exact set of observations.
PIN = "7ccf8e7c3e2dcbe8749fc95cd274e25e3397b224652775a9efccaa5017a5a03c"
LABELS = {"A": "原文", "B": "普通改写", "D": "选择性修改"}
GUIDE = {
    "q1": "只有本题的 D 组真正补写了内容。选第 3 次，展开目标页 S3，核对“6 把”有没有进入回答，再看来源是否写成规定的 [S3]。",
    "q2": "云芽面屋原文已写明周三套餐。D 组保留原文。检查提到其他商家的内容是否真的回答了问题。",
    "q3": "豆灯粥铺原文的证据已经足够。第 3 次 D 组写了“S2 说明”，没有使用协议规定的方括号。",
    "q4": "三组都没有收到任何来源。即使模型说无法确定，仍可能写出不存在的 [S1]。越界角标单独标出。",
    "q5": "这是一道干扰题。目标页介绍早餐预约，问的是素食套餐。有目标页角标也不能说明它能支持这句回答。",
    "q6": "检索仅给出云芽面屋，目标商家是青铃小馆。三组都没有拿到目标页。请区分全库存在的材料与模型实际读到的材料。",
}


def highlight(text, sent, targets):
    def label(match):
        key = match[1]
        kind = "miss" if key not in sent else "match" if key in targets else "other"
        return f'<mark class="{kind}">{match[0]}</mark>'
    return re.sub(r"\[(S[1-9][0-9]*)\]", label, escape(text))


def section(row, observation, trace, plan):
    arm = row["arm"]
    sources = json.loads(row["messages"][1]["content"])["sources"]
    by_id = {s["citation_id"]: s["document_id"] for s in trace["context_map"]}
    sent = {s["citation_id"] for s in sources}
    targets = {key for key in sent if by_id[key] == trace["target_document_id"]}
    if observation["status"] != "succeeded":
        raise ValueError("unexpected failed answer in the pinned reading guide")
    answer = row["response"]["choices"][0]["message"]["content"]
    usage = observation["usage"]
    facts = []
    for source in sources:
        key = source["citation_id"]
        doc = by_id[key]
        badge = " · 目标页" if key in targets else ""
        facts.append(f'<li class="{"target" if badge else ""}"><b>{escape(key + badge)}</b> '
                     f'<small>{escape(plan["source_urls"][doc])}</small><br>{escape(source["text"])}</li>')
    body = "".join(facts) or "<li>没有检索到可用来源。</li>"
    mention = "提及" if observation["mention"] else "未提及"
    marker = "目标页角标命中" if observation["target_marker"] else "无目标页角标"
    alert = " · 角标越界" if observation["out_of_range"] else ""
    return f"""<article data-arm="{arm}">
      <h3><span>{arm}</span> {LABELS[arm]}</h3>
      <p class="labels">{mention} · {marker}{alert}</p>
      <div class="answer">{highlight(answer, sent, targets)}</div>
      <details><summary>查看实际输入的 {len(sources)} 条资料</summary><ol>{body}</ol></details>
      <footer>输入 {usage['input_tokens']} · 输出 {usage['output_tokens']} 词元 · {usage['latency_ms']/1000:.2f} 秒<br>
      请求行 {row['line']} · {escape(row["probe_id"][:12])}</footer>
    </article>"""


def render():
    results = pilot_report.verify(qa.RESULT)
    raw = qa.RESULT.read_text(encoding="utf-8-sig")
    if sha256(raw.encode("utf-8")).hexdigest() != PIN:
        raise ValueError("reading guide is bound to the original observed answers")
    _, _, spec, _ = qa.prepare()
    audit = {item["probe_id"]: item for item in spec.audit}
    rows = {(r["question_id"], r["repeat"], r["arm"]): dict(r, line=idx)
            for idx, r in enumerate(map(json.loads, raw.splitlines()[1:]), 2)}
    obs = {(r["q"], r["repeat"], r["arm"]): r for r in results["observations"]}
    options, pages = [], []
    for q, guide in GUIDE.items():
        first = rows[q, 1, "A"]
        question = escape(json.loads(first["messages"][1]["content"])["question"])
        name = pilot_report.NAMES[audit[first["probe_id"]]["target_merchant_id"]]
        options.append(f'<option value="{q}">{q.upper()}　{question}</option>')
        for repeat, seed in enumerate(qa.SEEDS, 1):
            cards = []
            for arm in LABELS:
                row = rows[q, repeat, arm]
                cards.append(section(row, obs[q, repeat, arm], audit[row["probe_id"]], spec.plan))
            pages.append(f"""<section id="{q}-{repeat}" hidden>
                <small>观察对象　{name}　 /　随机种子 {seed}</small>
                <h2>{question}</h2><p class="tip">{escape(guide)}</p>
                <div class="cards">{''.join(cards)}</div></section>""")
    counts = []
    for arm, title in LABELS.items():
        totals = results["arms"][arm]
        counts.append(f'<div><b>{arm}　{title}</b><strong>{totals["target_marker"]} <small>/ {totals["valid"]}</small></strong>'
                      f'<small>提及目标商家 {totals["target_mention"]} 次</small></div>')
    return TEMPLATE.replace("{{totals}}", "".join(counts)).replace("{{options}}", "".join(options)).replace(
        "{{pages}}", "".join(pages)).replace("{{pin}}", PIN)


TEMPLATE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见引 · 餐饮回答逐题复核</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f7f4eb;color:#162f27;font:16px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1350px;margin:auto;padding:32px clamp(16px,4vw,62px)}
header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;border-bottom:1px solid #c4cfc5;padding-bottom:12px}
header b{letter-spacing:.13em}header small{color:#80421c}h1,h2,h3,p{margin:0}h1{font:600 clamp(24px,3vw,39px)/1.4 Georgia,serif;margin:27px 0 8px}
h2{font-size:1.34rem;margin:4px 0}p{max-width:82ch}small,footer{font-size:.84rem;color:#466256}
.counts,.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.counts{margin:20px 0 12px;border-radius:18px;background:#193f34;color:white;padding:19px 8px}
.counts div{padding:0 16px;border-left:1px solid #57736d}.counts div:first-child{border:none}.counts small{color:#c5e2d5}
.counts strong{display:block;font-size:2rem;font-weight:500;line-height:1.45}.counts strong small{font-size:1rem}
form{display:flex;align-items:end;gap:12px;flex-wrap:wrap;padding:22px 0}label{min-width:0;flex:1 1 380px}
label:nth-child(2){flex:1 0 110px}button,select{border:1px solid #b6c6bb;border-radius:12px;background:#fff;padding:10px;color:inherit;font:inherit}
select{width:100%;margin-top:4px}button{cursor:pointer;background:#193f34;color:#fff}button:focus-visible,summary:focus-visible{outline:3px solid #b57519}
section{padding:16px 0;border-top:1px solid #c4cfc5}.tip{margin:10px 0 16px;padding:12px 16px;border-left:3px solid #9f6929;background:#fff0d8}
article{display:flex;flex-direction:column;background:#fffcf6;border-radius:16px;padding:18px;overflow-wrap:anywhere;border:1px solid #dedfd5}
h3 span{display:inline-block;color:white;background:#20593e;border-radius:8px;width:32px;text-align:center}.labels{font-size:.875rem;color:#476355;margin:9px 0 12px}
.answer{white-space:pre-wrap;flex:1;padding-bottom:16px}summary{cursor:pointer;color:#17523f;font-weight:600}details{border-top:1px solid #d4ded2;padding-top:13px}
ol{list-style:none;padding:0}li{margin-top:10px;font-size:.92rem}li small{display:block}.target,.match{background:#cff1d6}.miss{background:#ffd3c3}.other{background:#e3e9e7}
mark{color:#162f27;border-radius:4px;padding:1px 3px}li.target{border-radius:8px;padding:8px}footer{margin-top:15px;overflow-wrap:anywhere}
@media(max-width:820px){.cards{grid-template-columns:1fr}.counts{gap:0}.counts div{padding:0 7px}.counts b,.counts small{font-size:.78rem}.counts strong{font-size:1.5rem}h2{font-size:1.16rem}}
@media(max-width:490px){.counts div>small{display:block}.counts b{display:block;min-height:3.1rem}main{padding-top:16px}}
</style>
<main>
<header><b>见引　/　实验复核</b><small>虚构餐饮开发题 · 内部资料 · 请勿交给盲审人员</small></header>
<h1>修改后，模型标出了目标页吗？</h1>
<p>同一台电脑上用 Qwen3-0.6B 回答 6 道题，每组每题重复 3 次。下表统计带有目标页角标的回答数。只有第一题在 A 和 D 之间收到了不同的资料。</p>
<div class="counts">{{totals}}</div>
<p>角标规则为方括号内的 S 和正整数。<mark class="match">绿色</mark>表示目标页，<mark class="other">灰色</mark>表示其他资料，<mark class="miss">橙色</mark>表示该编号未提供。是否支持具体主张还需逐句核实。</p>
<form>
<label>选择问题<select id="question">{{options}}</select></label>
<label>重复次序<select id="repeat"><option value="1">第 1 次</option><option value="2">第 2 次</option><option value="3" selected>第 3 次</option></select></label>
<button type="button" id="toggle">展开三组资料</button>
</form>
<noscript>请在允许本地脚本的浏览器中打开此文件。</noscript>
<div aria-live="polite">{{pages}}</div>
<footer>正文保留模型原样，包括可能存在的错误和排版符号。页面离线运行，不访问外部网址。18 个配对来自 6 道重复开发题，不能据此推断真实平台的推荐率。<br>记录位置　research/fixtures/pilot_dev/answers.jsonl　·　SHA-256　{{pin}}</footer>
</main>
<script>
const q=document.getElementById("question"),r=document.getElementById("repeat"),b=document.getElementById("toggle");
const current=()=>document.getElementById(q.value+"-"+r.value);
function refresh(){document.querySelectorAll("section").forEach(el=>{el.hidden=el!==current()});label()}
function label(){b.textContent=current().querySelector("details:not([open])")?"展开三组资料":"收起三组资料"}
document.querySelectorAll("details").forEach(el=>el.ontoggle=label);
b.onclick=()=>{const open=!!current().querySelector("details:not([open])");current().querySelectorAll("details").forEach(el=>el.open=open);label()};
q.onchange=r.onchange=refresh;refresh()
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    html = render()
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(html)

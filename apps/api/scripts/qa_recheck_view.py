"""Render the frozen follow-up as a self-contained, script-free reading copy."""
import argparse
import base64
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import score_qa_recheck as audit

SUMMARY = "d18b3f507b78debb9eac52c6cdaaa5b473bd540070b8c4234e527b3d81a4ef93"
GAPS = {"d06": "满额免配送费", "d07": "满额仍收费", "d11": "套餐饮料",
        "d12": "包间预订", "m08": "蓝牙配对", "m11": "充电线操作"}
CSS = """
*{box-sizing:border-box}
body{margin:0;color:#183832;background:#f4f6f3;font:16px/1.68 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:1120px;margin:auto;padding:0 28px 40px}
header,.line,.meta,.refs,nav{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.line,header{justify-content:space-between}
header{padding:22px 0;color:#385c53}
.brand{color:#124e41;font-size:20px;font-weight:800;letter-spacing:.08em}
header small,small,summary,footer,.meta{font-size:14px;color:#526b65}
h1,h2,p{margin:0}
.hero{padding:26px 32px;background:#124c41;color:#fff;border-radius:20px}
.hero small{color:#c5e9dc}
h1{font-size:clamp(26px,3vw,38px);line-height:1.35;margin:5px 0 10px}
.hero p{color:#ecfaf5}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid #55887a;margin-top:20px;padding-top:15px;gap:12px}
.metrics strong{display:block;font-size:23px;font-variant-numeric:tabular-nums}
a{color:#145a4a;text-underline-offset:4px}
a:hover,summary:hover{text-decoration:underline}
a:focus-visible,summary:focus-visible{outline:3px solid #b36012}
.gaps{padding:20px 2px;border-bottom:1px solid #d4dfda}
.gaps p{margin:2px 0 10px;color:#526b65;font-size:15px}
.gaps a,nav a,.label,.refs a{display:inline-block;border-radius:7px;padding:4px 10px;font-size:14px;text-decoration:none;font-weight:600}
.gaps a,.missing{background:#ffead6;color:#904014}
.new{background:#d8f2e6;color:#12503c}
.both{background:#e4edf8;color:#294f7d}
.none{background:#e7ebe9;color:#526660}
nav{margin:14px 0}
nav b{font-size:14px;min-width:68px}
nav a{text-align:center;flex:1}
.gaps a:hover,nav a:hover,.refs a:hover{box-shadow:inset 0 0 0 2px currentColor}
article{scroll-margin-top:12px;background:white;border:1px solid #d6e0dc;border-radius:18px;margin-top:22px;padding:24px}
article:target{border-color:#2e876d}
.meta b{font-size:16px;color:#17594a}
h2{font-size:21px;margin:10px 0 16px;line-height:1.5}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
section{min-width:0;background:#f3f5f4;padding:16px;border-radius:12px;display:flex;flex-direction:column}
section+section{background:#eef8f3}
section p{white-space:pre-wrap;margin:12px 0;flex:1}
code{font-size:14px}
.refs{border-top:1px solid #d2e0da;padding-top:10px;gap:6px;font-size:14px}
.refs a{background:white;border:1px solid #c3d8ce;padding:1px 9px}
blockquote{margin:8px 0;padding:7px 12px;border-left:3px solid #8bbbaa;scroll-margin-top:160px}
blockquote:target{background:#fff3d7}
blockquote b{margin-right:10px;font-size:14px}
.guide{margin:15px 0 10px}
.guide b{margin-right:10px}
summary{cursor:pointer}
details{margin-top:10px}
footer{margin:22px 0}
footer code{display:block}
@media(max-width:720px){
main{padding:0 12px 20px}
header{padding:14px 2px}
.hero,article{padding:16px;border-radius:14px}
.metrics{grid-template-columns:1fr 1fr;gap:8px}
.metrics strong{font-size:19px}
nav{display:grid;grid-template-columns:repeat(6,1fr);gap:6px}
nav b{grid-column:1/-1}
nav a{padding:6px 0}
.pair{grid-template-columns:1fr}
section{padding:12px}
h2{font-size:19px}
.gaps .meta{gap:5px}
.gaps a{font-size:13px;padding:6px 8px}
}
@media print{body{background:white}article{break-inside:avoid}nav,.gaps,.line>a{display:none}}
"""


def _answer(row, title, revision):
    calls = len(row["requests"])
    path = f"模型请求 {calls} 次" if calls else "本地处理"
    refs = "".join(f'<a href="#{escape(row["question_id"])}-{escape(k)}">{escape(k)}</a>'
                   for k in row["cited"]) or "无"
    return (f'<section><div class="line"><b>{title}　<code>{revision}</code></b><small>{path}</small></div>'
            f'<p>{escape(row["content"])}</p><div class="refs">实际引用　{refs}</div></section>')


def _status(change):
    if not change["required"]:
        return "none", "无需引文"
    if set(change["required"]) - set(change["now"]):
        return "missing", "仍漏答"
    if set(change["required"]) - set(change["before"]):
        return "new", "新补齐"
    return "both", "两版均齐"


def _card(change, previous, current, gold, items, merchant):
    qid = escape(change["id"])
    kind, label = _status(change)
    required = change["required"]
    focus = set(required + change["before"] + change["now"])
    audit.require(focus <= set(current["sources"]) and change["sources_equal"], "incorrect source scope")

    def source(k):
        name = "必要原文" if k in required else "其他原文"
        return (f'<blockquote id="{qid}-{escape(k)}"><b>{name} · {escape(k)}</b>'
                f'{escape(items[k]["text"])}</blockquote>')

    excerpts = "".join(source(k) for k in sorted(focus))
    other = [k for k in current["sources"] if k not in focus]
    if other:
        sources = "".join(source(k) for k in other)
        excerpts += (f'<details><summary>两版另检索到 {len(other)} 条未引用资料</summary>{sources}</details>'
                     if focus else sources)
    return f"""<article id="{qid}">
<div class="line"><div class="meta"><b>{qid}　{escape(merchant)}</b><span class="label {kind}">{label}</span></div>
<a href="#index">返回索引 ↑</a></div>
<h2>{escape(current["question"])}</h2>
<div class="pair">{_answer(previous, "修复前", "aabd69f")}{_answer(current, "复测", "c484943")}</div>
<p class="guide"><b>参考判断 · {escape(gold["decision"])}</b>{escape(gold["reason"])}</p>
{excerpts}</article>"""


def render() -> str:
    summary = audit.summarize()
    score = audit.score
    audit.require(audit.digest(summary) == audit.digest(score.read(audit.HERE / "summary.json")) == SUMMARY,
                  "unexpected recheck summary")
    old = {r["question_id"]: r for r in score.verify().values() if r["stage"] == "after"}
    rows = [json.loads(line, object_pairs_hook=score.unique)
            for line in (audit.OBS / "recheck.jsonl").read_bytes().splitlines()]
    gold = {q["id"]: q for sector in ("dining", "mouse")
            for q in score.read(score.GOLD / (sector + "_gold.json"))["judgments"]}
    merchants, items, questions = score.run.replay.documents()
    changes = summary["changes"]
    audit.require(set(GAPS) == {c["id"] for c in changes if _status(c)[0] == "missing"}, "changed gaps")
    cards, links = [], {"d": [], "m": []}
    for change, row in zip(changes, rows, strict=True):
        qid = change["id"]
        scope, question = questions[qid]
        audit.require(qid == row["question_id"] and row["question"] == question == old[qid]["question"]
                      and row["cited"] == change["now"] and old[qid]["cited"] == change["before"],
                      "incorrect pairing")
        kind, label = _status(change)
        links[qid[0]].append(f'<a class="{kind}" href="#{qid}" title="{label}">{qid}</a>')
        cards.append(_card(change, old[qid], row, gold[qid], items, merchants[scope][0]))
    gaps = "".join(f'<a href="#{qid}">{qid} · {name}</a>' for qid, name in GAPS.items())
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 问答修复复测</title><style>{CSS}</style></head>
<body><main>
<header><span class="brand">见引　/　问答修复复测</span><small>离线存档　·　24 道合成开发题</small></header>
<div class="hero"><small>餐饮与无线鼠标　/　6 家虚构商户　/　aabd69f → c484943</small>
<h1>18 道需要引文的题，复测有 12 道引齐</h1>
<p>比修复前多 7 道。引齐只表示答复关联了所有必要原文，包含 2 道列出冲突双方的题。修复时已知这些题目，不能据此计算回答准确率或推断真实平台表现。</p>
<div class="metrics">
<div><small>引齐题数 / 18 题</small><strong>5 → 12</strong></div>
<div><small>必要引文 / 22 处</small><strong>7 → 16</strong></div>
<div><small>模型请求次数</small><strong>17 → 8</strong></div>
<div><small>模型用量 / token</small><strong>11,264 → 4,702</strong></div>
</div></div>
<div class="gaps" id="index"><b>仍漏答的 6 题</b>
<p>两版都检索到了所需原文，但都未引用。复测仍答“当前知识库没有找到可靠资料。”点击题号对照。</p>
<div class="meta">{gaps}</div></div>
<nav aria-label="餐饮题目"><b>餐饮</b>{''.join(links['d'])}</nav>
<nav aria-label="无线鼠标题目"><b>无线鼠标</b>{''.join(links['m'])}</nav>
<div class="meta"><span class="label new">新补齐 7</span><span class="label both">两版均齐 5</span>
<span class="label missing">仍漏答 6</span><span class="label none">无需引文 6</span></div>
{''.join(cards)}
<footer>两版每道题检索到的条目编号相同。实际引用按应用记录的关联编号展示，可点击编号定位原文。
参考判断来自开发集，未知题没有指定必要引文。历史答复保留当时的文字和内部编号，未用后续修补回写。
原始记录见 research/fixtures/qa_generation 和 research/fixtures/qa_recheck。
<code>复测摘要 SHA-256　{SUMMARY}</code></footer>
</main></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    target = parser.parse_args().output
    page = render().encode("utf-8")
    with target.open("xb") as output:
        output.write(page)
    print(target, sha256(page).hexdigest())


if __name__ == "__main__":
    main()

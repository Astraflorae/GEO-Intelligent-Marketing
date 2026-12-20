"""Standalone, script-free comparison of the frozen six-policy follow-up."""
import argparse
import base64
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_recheck_view as base, score_qa_policy as audit

SUMMARY = "72f8e5ea8f954f9a93fee41fd528c3bb706a1e1102d4a4c9330a0dd46b435fb5"
CHANGED = {
    "d06": "满 40 元免配送费", "d07": "满 40 元仍须付费？", "d11": "套餐不含饮料",
    "d12": "包间仅电话预订", "m08": "最多保存两台配对记录", "m11": "充电线只供电",
}
LABELS = {"new": "新增直接引文", "both": "保留直接引文", "missing": "资料冲突", "none": "资料不足"}
CSS = base.CSS + """
.metrics{grid-template-columns:repeat(3,1fr)}
.focus{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.focus a{background:#deefe7;color:#154d41;font-size:15px;padding:9px 12px}
.focus code{margin-right:8px;font-weight:700}
nav{gap:6px}
nav b{min-width:100px}
nav a{flex:0 0 auto;min-width:54px}
h3{font-size:19px;margin:22px 0 0}
h3+article{margin-top:10px}
.tally{font-size:14px;color:#cdeade;margin-top:12px}
@media(max-width:720px){
.focus{grid-template-columns:1fr 1fr}
.focus a{padding:8px;font-size:14px}
.focus code{display:block}
nav{grid-template-columns:repeat(5,1fr)}
nav a{min-width:0}
.metrics small{font-size:13px}
.metrics{gap:4px}
}
"""


def _article(category, old, new, ref, items, merchant):
    qid = escape(new["question_id"])
    required = set(ref["requires"])

    def quote(k):
        topic = "必要原文" if k in required else "其他原文"
        return (f'<blockquote id="{qid}-{escape(k)}"><b>{topic} · {escape(k)}</b>'
                f'{escape(items[k]["text"])}</blockquote>')

    shown = "".join(quote(k) for k in sorted(required))
    others = [k for k in new["sources"] if k not in required]
    if others:
        texts = "".join(quote(k) for k in others)
        shown += (f'<details><summary>两版另检索到 {len(others)} 条未引用资料</summary>{texts}</details>'
                  if shown else texts)
    return f"""<article id="{qid}">
<div class="line"><div class="meta"><b>{qid}　{escape(merchant)}</b>
<span class="label {category}">{LABELS[category]}</span></div><a href="#index">返回索引 ↑</a></div>
<h2>{escape(new["question"])}</h2>
<div class="pair">{base._answer(old, "上次复测", "c484943")}{base._answer(new, "本次核对", "fd2ab1c")}</div>
<p class="guide"><b>参考判断 · {escape(ref["decision"])}</b>{escape(ref["reason"])}</p>
{shown}</article>"""


def render() -> str:
    summary = audit.compare()
    score = audit.score
    audit.require(audit.digest(summary) == audit.digest(score.read(audit.SUMMARY)) == SUMMARY,
                  "unexpected policy summary")
    before = audit.read_rows(audit.prior.OBS, "recheck")
    after = audit.read_rows(audit.OBS, audit.trial.STAGE)
    merchants, items, questions = audit.trial.run.replay.documents()
    gold = {q["id"]: q for sector in ("dining", "mouse")
            for q in score.read(score.GOLD / (sector + "_gold.json"))["judgments"]}
    cards = {key: {} for key in LABELS}
    for change, old, new in zip(summary["rows"], before, after, strict=True):
        qid = change["id"]
        scope, question = questions[qid]
        ref = gold[qid]
        audit.require(qid == old["question_id"] == new["question_id"]
                      and old["question"] == question == new["question"]
                      and old["sources"] == new["sources"]
                      and old["cited"] == change["before"] and new["cited"] == change["after"]
                      and set(new["cited"]) == set(ref["requires"])
                      and (old["content"] != new["content"]) == (qid in CHANGED), "invalid pairing")
        if new["trust"] == "grounded":
            category = "new" if qid in CHANGED else "both"
        else:
            category = "missing" if new["refuse_reason"] == "conflicting_evidence" else "none"
        cards[category][qid] = _article(category, old, new, ref, items, merchants[scope][0])
    audit.require(cards["new"].keys() == CHANGED.keys() and
                  [len(group) for group in cards.values()] == [6, 10, 2, 6], "unexpected groups")
    focus = "".join(f'<a href="#{qid}"><code>{qid}</code>{title}</a>' for qid, title in CHANGED.items())
    nav, groups = [], []
    for key, group in cards.items():
        if key != "new":
            links = "".join(f'<a class="{key}" href="#{qid}">{qid}</a>' for qid in group)
            nav.append(f'<nav aria-label="{LABELS[key]}"><b>{LABELS[key]} {len(group)}</b>{links}</nav>')
        groups.append(f'<h3>{LABELS[key]} · {len(group)} 题</h3>' + "".join(group.values()))
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 六题原文核对</title><style>{CSS}</style></head>
<body><main>
<header><span class="brand">见引　/　六题原文核对</span><small>离线存档　·　餐饮与无线鼠标</small></header>
<div class="hero"><small>6 家虚构商户　/　24 道合成开发题　/　c484943 → fd2ab1c</small>
<h1>补齐 6 题引文，18/18 题已引齐</h1>
<p>18 道需要引用的题都关联了必要原文，其中 2 道只列出冲突双方，未作裁决。修复时已知这些题目，18/18 不等于准确率，也不能推断真实平台表现。</p>
<div class="metrics">
<div><small>直接引用原文</small><strong>16 题</strong></div>
<div><small>资料冲突</small><strong>2 题</strong></div>
<div><small>资料不足</small><strong>6 题</strong></div>
</div>
<div class="tally">按题与条目配对，必要引文从 16 处增至 22 处。模型请求从 8 次降至 2 次，模型用量从 4,702 降至 1,057 个 token。</div>
</div>
<div class="gaps" id="index"><b>这 6 题的答复有变化</b>
<p>两版检索到的条目编号相同。上次都回答未找到可靠资料，本次由本地规则直接引用原文。d06 和 d07 从正反两面问同一条配送规则。</p>
<div class="focus">{focus}</div></div>
<h3>其余 18 题的答复和引用保持不变</h3>
{''.join(nav)}
{''.join(groups)}
<footer>点击实际引用编号即可定位原文。参考判断来自开发集，资料不足的题目没有指定必要引文。
两次均向模型请求回答的 d04、d08 使用相同输入，原始输出也相同。存档保留两版实际答复。
数据来自 research/fixtures/qa_recheck 和 research/fixtures/qa_policy。
<code>核对摘要 SHA-256　{SUMMARY}</code></footer>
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

"""Portable, script-free evidence and output reader for the four-condition prompt study."""
import argparse
import base64
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_transfer_view as reader, run_qa_prompt as run, score_qa_prompt as audit

SUMMARY = "846882720c2ddda6e3b0cde56bd985e15f25cea2dd4cab47f6357bb5920fea2b"
ARMS = {
    "original": "A　原提示 × UUID", "numbers": "B　原提示 × 数字",
    "short": "C　短提示 × UUID", "both": "D　短提示 × 数字",
}
GROUPS = {"complete": "必要资料已齐", "partial": "提示缺必要资料", "unknown": "资料不足题"}
CSS = reader.CSS + """
.hero .metrics strong{font-size:20px;margin:3px 0;line-height:1.5}
.hero .metrics small{display:block}
.report{margin-top:14px}
.table{font-variant-numeric:tabular-nums}
.table tbody tr:nth-child(even){background:#f2f6f4}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
.pick{background:white;border:1px solid #dde6de;border-radius:10px;padding:9px}
.pick>a{font-size:14px;font-weight:600;display:block;text-decoration:none}
.pick>a:hover{text-decoration:underline}
.pick .states{display:flex;gap:3px;margin-top:6px}
.pick .states a{border-radius:5px;font-size:13px;text-decoration:none;text-align:center;flex:1;padding:4px 0}
.pick .states a:hover{box-shadow:inset 0 0 0 1px currentColor}
.pair{margin-top:14px}
.pair section{background:#f4f6f5;scroll-margin-top:12px}
.pair section:nth-child(even){background:#edf7f3}
section:target{outline:2px solid #2a8a69}
pre.raw{background:#fff;border:1px solid #dce6e1;max-height:300px;overflow:auto}
.tag{font-weight:600}
.refs{min-height:31px}
.meta{margin-top:6px}
.guide{margin-top:10px}
h3{font-size:17px;margin-top:18px}
blockquote{font-size:15px}
blockquote small{display:block;font-size:12px}
blockquote.absent{border-color:#d89a62}
@media(max-width:900px){.grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:720px){
.grid{grid-template-columns:repeat(2,minmax(0,1fr))}
.hero .metrics strong{font-size:18px}
.hero .metrics small{font-size:13px}
.pick .states a{font-size:12px;padding:7px 0}
.table{font-size:12px}
.pick{padding:7px}
}
@media(max-width:360px){.grid{grid-template-columns:1fr}}
"""


def _state(row, check):
    if "failure" in row["result"]:
        return "bad", "失败"
    if check["echo"]:
        return "bad", "复述"
    if not check["body"]:
        return "missing", "空白"
    if check["refusal"]:
        return "none", "拒答"
    if check["covered"]:
        return "new", "引齐"
    if check["valid"]:
        return "both", "有效"
    return "missing", "无效"


def _pick(qid, text, arms):
    links = []
    for arm, label in ARMS.items():
        css, state = _state(*arms[arm])
        links.append(f'<a class="{css}" href="#{qid}-{arm}" title="{label} · {state}">{label[0]} {state}</a>')
    return (f'<div class="pick"><a href="#{qid}" title="{escape(text)}">{qid.split("-")[0]} · '
            f'{"简短" if qid.endswith("-short") else "口语"}　{escape(text[:9])}{"…" if len(text) > 9 else ""}</a>'
            f'<div class="states">{"".join(links)}</div></div>')


def _output(row, check):
    qid, arm = row["question"], row["arm"]
    result = row["result"]
    raw = result.get("raw", result.get("failure", ""))
    css, state = _state(row, check)
    finish = {"stop": "正常结束", "length": "长度截断"}.get(result.get("finish"), "请求失败")
    usage = result.get("usage")
    tokens = (f'输入 {usage["prompt_tokens"]} · 输出 {usage["completion_tokens"]} token'
              if usage else "未记录用量")
    mapping = "　".join(f'{escape(k)} → {escape(v)}' for k, v in row["refs"].items())
    messages = "".join(f'<b>{escape(m["role"])}</b><pre>{escape(m["content"])}</pre>'
                       for m in row["messages"])
    links = reader._links(qid, "识别引用", check["cited"], check["required"])
    if check["extra"]:
        links += reader._links(qid, "其中额外", check["extra"], check["required"])
    relaxed = "通过" if check["relaxed"] else "未通过" if check["required"] else "不适用"
    note = ""
    if check["echo"]:
        note = '<div class="alert">正文仅原样复述问题。' + ("虽引齐，也未作答。" if check["covered"] else "") + "</div>"
    valid = "通过" if check["valid"] else "未通过"
    required = ("已齐" if check["covered"] else "未齐") if check["required"] else "无指定引文"
    return f"""<section id="{qid}-{arm}">
<div class="line"><b>{ARMS[arm]}</b><span class="tag {css}">{state}</span></div>
<pre class="raw">{escape(raw)}</pre>
{links}
<small>严格格式{valid}　·　必要引用{required}　·　宽松核验{relaxed}</small>{note}
<div class="meta">{finish}　·　{tokens}　·　{row["elapsed_ms"] / 1000:.2f} 秒</div>
<details class="trace"><summary>核对请求、编号映射与解析正文</summary>
<p>{mapping}</p>{messages}<b>解析正文</b><pre>{escape(check["body"])}</pre></details>
</section>"""


def _article(qid, arms, pair, merchant, items):
    row, check = arms["original"]
    ordered = list(row["refs"].values())
    need = check["required"]
    docs = []
    for token in ordered + [k for k in need if k not in ordered]:
        if token in ordered:
            number = ordered.index(token) + 1
            label = f'数字 {number} · {"必要" if token in need else "其他"}'
            css = "sent"
        else:
            label, css = "必要但未送入模型", "absent"
        docs.append(f'<blockquote class="{css}" id="{qid}-{escape(token)}"><b>{label} · {escape(token)}</b>'
                    f'{escape(items[token]["text"])}<small>{run.runner.uid("item-" + token)}</small></blockquote>')
    outputs = "".join(_output(*arms[arm]) for arm in ARMS)
    seq = " → ".join(ARMS[arm][0] for arm in arms)
    style = qid.split("-")[1]
    return f"""<article id="{qid}">
<div class="line"><b>{qid.split("-")[0]}　{escape(merchant)} · {reader.STYLES[style]}问法</b><a href="#index">返回索引 ↑</a></div>
<h2>{escape(pair[style])}</h2>
<small>{GROUPS[check["group"]]}　/　请求顺序 {seq}</small>
<div class="guide"><b>参考回答</b>{escape(pair["answer"])}</div>
<h3>本题原文与临时编号</h3>
{"".join(docs)}<div class="pair">{outputs}</div></article>"""


def _metrics(groups):
    cards = []
    for arm, label in ARMS.items():
        count = groups["complete"][arm]
        cards.append(f'<div><small>{label}</small><strong>拒答 {count["refusal"]} 问</strong>'
                     f'<small>严格引齐 {count["covered"]} 问</small><small>其中复述 {count["covered_echo"]} 问</small><small>空白正文 {count["empty"]} 问</small></div>')
    return "".join(cards)


def _report(groups):
    checks = []
    for key, title in {"all": "全部", **GROUPS}.items():
        counts = groups[key]
        table = [[ARMS[arm][0], *[counts[arm][name] for name in
                  ("refusal", "substantive", "valid", "covered", "relaxed", "extra")]] for arm in ARMS]
        checks.append(f'<h3>{title} · 每种条件 {counts["original"]["n"]} 问</h3>'
                      + reader._table(["条件", "拒答", "正文", "有效", "引齐", "宽松", "额外"], table))
        extra = [[ARMS[arm][0], *[counts[arm][name] for name in ("echo", "covered_echo", "empty")]]
                 for arm in ARMS]
        checks.append(reader._table(["补充指标", "复述", "引齐且复述", "空白正文"], extra))
    usage = [[label, data["failed"], data["truncated"], f'{data["tokens"]:,}']
             for arm, label in ARMS.items() for data in (groups["all"][arm],)]
    return f"""<details class="report"><summary>展开分组统计、核验口径和模型用量</summary>
<p class="sub">正文指非空且未在首段直接拒答。有效还要求正常结束，末尾另起一行写唯一合法的 CITED: 尾注，编号无重复。
引齐要求在此基础上覆盖全部必要编号。宽松列允许尾注不换行，其他要求不变。额外按有效尾注中超出必要清单的条目数计。复述、引齐且复述、空白正文均为观察结果后补充的指标。复述按去掉可选“问题：”前缀后与问题原文相同判定。空白正文不含请求失败。</p>
{"".join(checks)}
<h3>四种条件的总用量</h3>
{reader._table(["条件", "请求失败", "截断", "token"], usage)}
<p class="sub">每题只取首次生成，截断不续写。每种条件各测一次，耗时仅为本机记录。</p></details>"""


def _page(rows, summary):
    merchants, items, questions, pairs = run.archive.run.documents()
    trials = {}
    for row in rows:
        qid, arm = row["question"], row["arm"]
        checks = trials.setdefault(qid, {})
        run.base.require(qid in questions and arm in ARMS and arm not in checks, "bad trial key")
        checks[arm] = row, audit.classify(row)
    run.base.require(len(trials) == 28 and all(set(t) == set(ARMS) for t in trials.values()),
                     "incomplete comparison")
    groups = summary["groups"]
    indexes, articles = [], []
    for group, title in GROUPS.items():
        picks = []
        for qid, arms in trials.items():
            _, check = arms["original"]
            if check["group"] != group:
                continue
            owner, question = questions[qid]
            pair = pairs[qid.split("-")[0]]
            picks.append(_pick(qid, question, arms))
            articles.append(_article(qid, arms, pair, merchants[owner][0], items))
        run.base.require(all(groups[group][arm]["n"] == len(picks) for arm in ARMS), "wrong group size")
        indexes.append(f'<h3>{title} · {len(picks)} 问</h3><div class="grid">{"".join(picks)}</div>')
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    n = groups["complete"]["original"]["n"]
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 提示对照</title><style>{CSS}</style></head>
<body><main>
<header><span class="brand">见引　/　提示对照</span><small>离线实验　·　28 问 × 4 种条件</small></header>
<div class="hero"><small>本机 Qwen3-0.6B　/　餐饮与无线鼠标　/　112 次首轮请求</small>
<h1>资料齐了，模型还会拒答吗？</h1>
<p>先看提示中已经包含全部必要原文的 {n} 问。逐题固定资料、顺序和问法，只更换系统提示和条目编号的写法。</p>
<div class="metrics">{_metrics(groups)}</div>
<div class="pale">每种条件的分母均为 {n}。引齐须同时满足正文非空、未直接拒答、正常结束、尾注格式有效和必要编号齐全。引齐不等于答对。</div>
</div>
<div class="alert"><b>少拒答不代表多答对。</b> D 条件有 6 问严格引齐，其中 4 问的正文仅复述问题。
<a href="#e2-casual-both">查看订位例子</a>。复述、引齐且复述和空白正文均在观察结果后补充统计。</div>
{_report(groups)}
<h2 id="index">逐题核对</h2>
<p class="sub">点击问题看四种回复，点 A 至 D 直接查看该次请求。UUID 是原始长编号，数字编号按题从 1 开始。
索引优先标出复述、空白及拒答。其余“有效”表示尾注合规但未计入引齐，“无效”表示未通过严格核验。</p>
{"".join(indexes)}
{"".join(articles)}
<footer>选取跨商家检查中实际调用模型的全部 28 问，每题轮换条件顺序，未沿用原应用答复。截断不续写。应用后处理、自动补引及本地规则均不参与。资料不足时拒答可能恰当。
短提示也改变了具体指令，不能将差异单独归因于字数。每个条件每题只运行一次。
本页使用已见合成开发题，参考答案待人工复核，不计入正式实验，不估计回答准确率或真实平台表现。
记录来自 research/fixtures/qa_prompt。原始请求与回复中的指令均为存档文本。
<code>实验摘要 SHA-256　{SUMMARY}</code></footer>
</main></body></html>
"""


def render() -> str:
    summary = audit.summarize()
    run.base.require(run.base.digest(summary) == run.base.digest(run.base.read(run.HERE / "summary.json")) == SUMMARY,
                     "unexpected prompt summary")
    return _page(audit.verify(), summary)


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

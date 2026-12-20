"""Read-only, offline inspection of two different development cohorts on one build."""
import argparse
import base64
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_transfer_view as reader, run_qa_fresh as run, score_qa_fresh as audit, score_qa_transfer as scoring

LEDGER = "cf559aebf517cd0493ac0ef9908fe371661b1feeab3563dabb2563595f49b6a0"
REVIEWS = "c9edf312ca7c727daa71cc691e050c94615f0e91cf9ee8595a984b5674200e93"
GROUPS = {"abxy": "已见组", "efcd": "新增组"}
TOPICS = {
    **reader.TOPICS,
    "e1": "儿童餐椅", "e2": "周日订位", "e3": "炖饭送达总价", "e4": "例汤单点",
    "f1": "外卖截止时间", "f2": "团餐预约", "f3": "馄饨起送门槛", "f4": "儿童餐具",
    "c1": "含电池重量", "c2": "接收器位置", "c3": "配对与切换", "c4": "侧键自定义",
    "d1": "保修起算日", "d2": "滚轮静音", "d3": "电池与充电线", "d4": "充满电续航",
}
CSS = reader.CSS + """
.boards{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:15px 0}
.board{background:white;border:1px solid #d3e0db;border-radius:15px;padding:16px 20px}
.board h2{margin:0}
.board .line a{font-weight:600}
.board strong{font-size:28px;color:#135849;font-variant-numeric:tabular-nums}
.board .numbers{display:flex;justify-content:space-between;gap:6px;margin-top:10px}
.numbers small{display:block}
.board .line{border-bottom:1px solid #e0e8e4;padding-bottom:8px}
.board .sub{margin:10px 0 0}
.owner{margin:8px 0;color:#4b685f;font-size:14px}
section h3{margin:8px 0 12px;line-height:1.5}
section:target{outline:2px solid #358470}
section{scroll-margin-top:12px}
.answer{border-block:1px solid #d3e0db;padding-block:12px}
.index{padding-top:15px;scroll-margin-top:10px}
.index .line h2{margin:0}
.index .line{margin-bottom:8px}
.report tbody tr:nth-child(even){background:#f4f7f6}
@media(max-width:760px){
.boards{grid-template-columns:1fr;gap:10px}
.board{padding:12px}
.board strong{font-size:22px}
.numbers small{font-size:13px}
.board .sub{font-size:14px}
}
"""


def _stats(rows, pairs, items, owners):
    sample = {k: v for k, v in rows.items() if k[0] in owners}
    objectives = {k: v for k, v in pairs.items() if k[0] in owners}
    data = scoring.breakdown(sample, objectives, items)
    data["unverified_complete"] = [
        qid for qid, row in sample.items()
        if (required := objectives[qid.split("-")[0]]["requires"])
        and set(required) <= set(row["cited"]) and row["trust"] != "grounded"
    ]
    return data


def _board(group, stats):
    name = GROUPS[group]
    values = [("双问召回齐", stats["paired_candidates"]["both"], 12),
              ("双问引齐", stats["paired_refs"]["both"], 12), ("单问引齐", stats["complete_refs"], 24)]
    cards = "".join(f'<div><small>{label}</small><strong>{n}/{total}</strong></div>'
                    for label, n, total in values)
    return f"""<div class="board"><div class="line"><h2>{name}</h2><a href="#{group}">查看 32 问 ↓</a></div>
<div class="numbers">{cards}</div>
<p class="sub">8 个资料不足问题中，{stats["unknown_with_citations"]} 个带引用。
有 {len(stats["unverified_complete"])} 个可答问题引齐后仍未获应用核实。</p></div>"""


def _reviews(rows):
    labels = audit.reviews(rows)
    order = scoring.read(run.HERE / "order.json")
    cards = [scoring.read(run.HERE / f"review_{j}.json") for j in scoring.JUDGES]
    scoring.require(scoring.digest([order, *cards]) == REVIEWS, "unexpected reviews")
    marks = {qid: {} for qid in rows}
    for judge, cards_by_judge in zip(scoring.JUDGES, cards, strict=True):
        for n, qid in enumerate(order[judge], 1):
            mark = cards_by_judge["ratings"][f"{n:02d}"]
            scoring.require(mark["label"] == labels[judge][qid], "incorrect rating")
            marks[qid][judge] = mark
    return marks


def _report(groups, rows, items, pairs, marks):
    sectors, usage, warnings, ratings = [], [], [], []
    for owners, name in GROUPS.items():
        for tag, prefix in (("餐饮", owners[:2]), ("鼠标", owners[2:])):
            data = _stats(rows, pairs, items, prefix)
            sectors.append([f"{name} {tag}", f'{data["paired_candidates"]["both"]}/6',
                            f'{data["paired_refs"]["both"]}/6', f'{data["complete_refs"]}/12',
                            data["extras"], f'{data["unknown_with_citations"]}/4'])
        all_rows = groups[owners]
        for known, split in ((True, "可答"), (False, "未知")):
            for judge in scoring.JUDGES:
                votes = [m[judge]["label"] for qid, m in marks.items()
                         if qid[0] in owners and bool(pairs[qid.split("-")[0]]["requires"]) == known]
                ratings.append([f"{name} {split} {judge}", *(votes.count(k) for k in reader.LABELS)])
        usage.append([name, all_rows["generation_questions"], all_rows["calls"], all_rows["failed_requests"],
                      all_rows["truncated_requests"], f'{all_rows["tokens"]["total_tokens"]:,}',
                      all_rows["unknown_usage"]])
        for qid in all_rows["unverified_complete"]:
            key, style = qid.split("-")
            warnings.append(f'<a href="#{qid}">{name} {key} {reader.STYLES[style]}</a>')
    return f"""<details class="report"><summary>查看行业统计、助手判读和模型用量</summary>
<h3>行业与引文</h3>
{reader._table(["范围", "双召回", "双引齐", "单引齐", "额外", "未知带引"], sectors)}
<p class="sub">双召回和双引齐按意图计，单引齐按问法计。额外按问题与条目配对，统计所有不在必要清单中的引用。未知带引为资料不足却关联了引用的问法。</p>
<div class="diff">引齐但应用未核实　{"　".join(warnings) or "无"}</div>
<h3>两位同类助手分别判读正文</h3>
{reader._table(["组别与助手", *reader.LABELS.values()], ratings)}
<p class="sub">每组有 24 个可答问题和 8 个资料不足问题。两位助手各自查看打乱的问题、同店资料和最终答复，资料不足时恰当保留不确定也可判为正确。对
<a href="#d3-short">d3 简短问法</a> 有分歧。判读未经独立人工复核，展开每条答复可查理由。</p>
<h3>每组 32 问的模型用量</h3>
{reader._table(["组别", "题数", "请求", "失败", "截断", "token", "未知"], usage)}
<p class="sub">题数指调用模型的问题数。请求包含续写。未知列为未返回用量的请求数，总量仅累加已记录的用量。</p>
</details>"""


def _tile(key, pair, rows):
    links = []
    for style, label in reader.STYLES.items():
        qid = key + "-" + style
        css, status = reader._state(rows[qid], pair["requires"])
        links.append(f'<a class="{css}" href="#{qid}">{label}·{status}</a>')
    return (f'<div class="tile"><a href="#{key}"><code>{key}</code>{TOPICS[key]}</a>'
            f'<div>{"".join(links)}</div></div>')


def _answer(key, style, row, required, items, marks):
    css, status = reader._state(row, required)
    calls = row["requests"]
    path = f"模型请求 {len(calls)} 次" if calls else "本地处理"
    if row["status"] == "failed":
        path += " · 失败"
    links = reader._links(key, "召回", row["sources"], required)
    if calls:
        links += reader._links(key, "送入模型", scoring.prompt_refs(row, items), required)
    links += reader._links(key, "实际引用", row["cited"], required)
    extra = sorted(set(row["cited"]) - set(required))
    missing = sorted(set(required) - set(row["cited"]))
    if extra:
        links += reader._links(key, "其中额外", extra, required)
    if missing:
        links += reader._links(key, "仍缺原文", missing, required)
    labels = "　".join(f"{j} {reader.LABELS[m['label']]}" for j, m in marks.items())
    notes = "".join(f'<p><b>{j}</b>　{escape(m["reason"])}</p>' for j, m in marks.items())
    return f"""<section id="{key}-{style}">
<div class="line"><b>{reader.STYLES[style]}问法</b><small>{path}</small></div>
<h3>{escape(row["question"])}</h3>
<p class="answer">{escape(row["content"])}</p>
{links}
<div class="line"><span class="tag {css}">{status}</span><small>{escape(row["trust"])} {escape(row["refuse_reason"])}</small></div>
<details class="trace"><summary>助手判读　{labels}</summary>{notes}</details>
{reader._calls(calls)}</section>"""


def _article(group, key, pair, rows, merchant, items, marks):
    required = pair["requires"]
    need = "、".join(escape(k) for k in required) or "资料不足，无指定引文"
    answers = "".join(_answer(key, style, rows[key + "-" + style], required, items, marks[key + "-" + style])
                      for style in reader.STYLES)
    quotes = []
    for source, item in items.items():
        if source.startswith(key[0]):
            css, role = ("needed", "必要") if source in required else ("extra", "同店")
            quotes.append(f'<blockquote class="{css}" id="{key}-{escape(source)}"><b>{role} · {escape(source)}</b>'
                          f'{escape(item["text"])}<small>{run.base.uid("item-" + source)}</small></blockquote>')
    return f"""<article id="{key}">
<div class="line"><h2>{key}　{TOPICS[key]}</h2><a href="#{group}">返回{GROUPS[group]} ↑</a></div>
<small>{GROUPS[group]}　/　{escape(merchant)}　/　必要原文　{need}</small>
<div class="guide"><b>参考回答</b>{escape(pair["answer"])}</div>
<div class="pair">{answers}</div>
<div class="facts"><div class="line"><b>同店 6 条资料原文</b>
<div class="back"><a href="#{key}-short">简短</a>　<a href="#{key}-casual">口语</a>　<a href="#start">概览 ↑</a></div></div>
{"".join(quotes)}</div></article>"""


def _page(rows):
    merchants, items, questions, pairs = run.documents()
    scoring.require(rows.keys() == questions.keys() and pairs.keys() == TOPICS.keys(), "missing fresh records")
    for qid, (owner, question) in questions.items():
        row = rows[qid]
        scoring.require(row["question_id"] == qid and row["question"] == question and row["stage"] == "fresh"
                        and set(row["cited"]) <= set(row["sources"])
                        and all(k in items and k.startswith(owner) for k in row["sources"]), "bad merchant pairing")
    marks = _reviews(rows)
    groups = {g: _stats(rows, pairs, items, g) for g in GROUPS}
    boards = "".join(_board(g, groups[g]) for g in GROUPS)
    indexes, articles = [], []
    for group, name in GROUPS.items():
        tiles = []
        for key, pair in pairs.items():
            if key[0] in group:
                tiles.append(_tile(key, pair, rows))
                articles.append(_article(group, key, pair, rows, merchants[key[0]][0], items, marks))
        names = "　·　".join(escape(merchants[k][0]) for k in group)
        indexes.append(f'<div class="index" id="{group}"><div class="line"><h2>{name}逐题索引</h2>'
                       f'<a href="#start">概览 ↑</a></div><div class="owner">{names}</div>'
                       f'<div class="map">{"".join(tiles)}</div></div>')
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 跨商家复核</title><style>{CSS}</style></head>
<body><main id="start">
<header><span class="brand">见引　/　跨商家复核</span><small>本机应用 ea91b0b　·　离线存档</small></header>
<div class="hero"><small>8 家虚构商户　/　餐饮与无线鼠标　/　64 问</small>
<h1>换家店，还能引齐资料吗？</h1>
<p>同一版应用分别回答已见组和新增组的问题。每组 12 个可答意图，各有简短和口语两种问法。双问召回齐看两次是否都找到必要资料，双问引齐看两次是否都附上这些引用。</p>
<div class="pale">两组商家、资料和问题不同，不逐题配对。引齐不等于答对，不能据此估计准确率或真实平台推荐效果。</div></div>
<div class="boards">{boards}</div>
<div class="alert"><b>新增组的 24 个可答问题</b>　6 问未找齐候选，15 问找齐但没有引齐。其余 3 问引齐，其中
<a href="#d2-casual">d2 滚轮静音的口语问法</a> 仍被应用标为未核实。</div>
{_report(groups, rows, items, pairs, marks)}
<p class="sub">点问法查看答复和模型过程。漏召回表示可见来源不全，缺引文表示召回齐但未引齐。未知题没有指定引文。点编号查看同店原文，绿色为必要资料。</p>
{"".join(indexes)}
{"".join(articles)}
<footer>已见组沿用 qa_transfer 开发题。新增组由两位助手按事先指定的主题、数量与结构分行业编写，未参与本版调参。
同一空库载入两组资料，每题新建会话，使用本机 CPU 模型 Qwen3-0.6B Q8_0。模拟已审核资料和出题助手给出的参考回答仍需独立人工复核。
这是开发验证，不计入正式实验。两组差异不支持因果推断。原始记录见 research/fixtures/qa_fresh。
<code>问答记录 SHA-256　{scoring.digest(rows)}</code></footer>
</main></body></html>
"""


def render() -> str:
    rows = audit.verify()
    scoring.require(scoring.digest(rows) == LEDGER, "unexpected fresh ledger")
    return _page(rows)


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

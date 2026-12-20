"""Offline reader for the frozen two-style question pairs. No model or database."""
import argparse
import base64
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_recheck_view as base, score_qa_transfer as audit

SUMMARY = "3fa4c477480881b12f4ab8b8053bfb6a603150bea0bc11a6ffd9941ffb1bcb73"
# The score digest covers labels. Bind the displayed review explanations too.
REASONS = "fbe10c9be7def75ff717afa1d95575cd8b7e5c774a9207c0b8effcd2a7cdd741"
TOPICS = {
    "a1": "蒸菜接单时间", "a2": "餐椅借用费", "a3": "双人套餐", "a4": "儿童餐具",
    "b1": "两份餐配送费", "b2": "午餐截止时间", "b3": "包间预订", "b4": "包间订金",
    "x1": "装电池后重量", "x2": "配对与切换", "x3": "接收器位置", "x4": "滚轮静音",
    "y1": "充电线长度", "y2": "侧键默认功能", "y3": "两项保修期", "y4": "边充边用",
}
STYLES = {"short": "简短", "casual": "口语"}
VERSIONS = {"earlier": "旧版", "later": "新版"}
LABELS = {"correct": "正确", "partial": "部分", "wrong": "错误", "abstain": "弃答"}
CSS = base.CSS + """
.map{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.tile{padding:12px;background:white;border:1px solid #d5dfdb;border-radius:12px}
.tile>a{display:block;font-size:16px;text-decoration:none;font-weight:bold;margin-bottom:7px}
.tile code{margin-right:8px}
.tile div{display:flex;gap:6px}
.tile div a{flex:1;font-size:14px;padding:5px 0;border-radius:6px;text-align:center;text-decoration:none}
.tile a:hover{box-shadow:inset 0 0 0 2px currentColor;border-radius:6px}
.hero .metrics{margin-top:16px;padding-top:10px}
.metrics strong{font-size:24px}
.pale{color:#d6f2e8;margin-top:8px;font-size:14px}
.bad{background:#f7dad9;color:#8c2922}
h2{margin:20px 0 8px}
h3{margin:12px 0 8px;font-size:18px}
.sub{font-size:15px;color:#49635c;margin:5px 0 14px}
.table{width:100%;border-collapse:collapse;text-align:center;font-size:14px}
th,td{padding:6px 2px;border-bottom:1px solid #d7e1de}
th:first-child,td:first-child{text-align:left}
.report{background:white;border-radius:12px;padding:10px 16px}
.report>summary{font-size:16px;color:#145744;font-weight:bold}
article h2{margin:4px 0}
.guide{background:#fbf6eb;padding:12px;border-radius:10px}
.guide small{color:#695934}
.prompt{scroll-margin-top:16px}
.prompt:target h3{background:#fdf0d8}
section{display:block}
section p{white-space:pre-wrap}
.tag{padding:1px 6px;border-radius:5px;display:inline-block;font-size:14px}
.refs{border:0;padding:3px 0;gap:4px}
.refs small{min-width:62px}
.refs a{font-size:13px;padding:1px 6px}
.refs a.needed{border-color:#21856a;background:#dcf5ea}
.trace{background:white;padding:10px;border-radius:8px;font-size:14px}
pre{background:#eff2f0;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 system-ui,sans-serif;padding:10px;border-radius:6px}
.refs+.line{margin-top:12px}
.facts{margin-top:14px}
.facts blockquote{font-size:15px}
.facts blockquote.extra{border-color:#dce3e0}
blockquote small{font-size:12px;display:block}
.back{font-size:14px}
.diff{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center;font-size:14px}
.alert{border-left:4px solid #b7601d;background:#fff1df;padding:10px 14px;margin:14px 0 8px;border-radius:8px;color:#72401b;font-size:15px}
.alert a{font-weight:700;color:inherit}
@media(max-width:880px){.map{grid-template-columns:1fr 1fr}}
@media(max-width:550px){
.map{gap:7px}
.tile{padding:9px 7px}
.tile div{gap:4px}
.tile div a{font-size:12px;padding:8px 0}
.tile>a{font-size:14px}
.table{font-size:13px}
.report{padding:9px}
.hero h1{font-size:24px}
.metrics strong{font-size:21px}
}
@media(max-width:360px){.tile div{flex-direction:column}}
"""


def _state(row, required):
    if not required:
        return ("bad", "有引用") if row["cited"] else ("none", "未知")
    if not set(required) <= set(row["sources"]):
        return "missing", "漏召回"
    if not set(required) <= set(row["cited"]):
        return "both", "缺引文"
    return "new", "引齐"


def _reasons(rows):
    groups = audit.distinct(rows)
    result = {key: {} for key in rows}
    for judge, order in audit.read(audit.HERE / "order.json").items():
        ratings = audit.read(audit.HERE / ("review_" + judge + ".json"))["ratings"]
        for n, token in enumerate(order, 1):
            for key in groups[token]:
                result[key][judge] = ratings[f"{n:02d}"]
    return result


def _tile(key, pair, rows):
    links = []
    for style, name in STYLES.items():
        qid = key + "-" + style
        css, status = _state(rows["later/" + qid], pair["requires"])
        links.append(f'<a class="{css}" href="#{qid}">{name}·{status}</a>')
    return (f'<div class="tile"><a href="#{key}"><code>{key}</code>{TOPICS[key]}</a>'
            f'<div>{"".join(links)}</div></div>')


def _links(key, title, ids, required):
    links = []
    for source in ids:
        css = "needed" if source in required else "extra"
        links.append(f'<a class="{css}" href="#{key}-{escape(source)}">{escape(source)}</a>')
    return f'<div class="refs"><small>{title}</small>{"".join(links) or "无"}</div>'


def _calls(calls):
    if not calls:
        return ""
    parts = []
    for i, call in enumerate(calls):
        usage = call.get("usage")
        used = (f'输入 {usage["prompt_tokens"]} · 输出 {usage["completion_tokens"]} token'
                if usage else "未记录用量")
        outcome = {"stop": "正常结束", "length": "长度截断"}.get(call.get("finish"), "请求失败")
        label = f"续写 {i}" if i else "首次生成"
        parts.append(f'<b>{label} · {outcome}</b><br>{used}')
        messages = "".join(f'<b>{escape(m["role"])}</b><pre>{escape(m["content"])}</pre>'
                           for m in call["messages"])
        parts.append(f'<details><summary>完整输入</summary>{messages}</details>')
        raw = call.get("raw", call.get("failure", ""))
        parts.append(f'原始返回<pre>{escape(raw)}</pre>')
    return ('<details class="trace"><summary>查看模型输入、原始返回与用量</summary>'
            + "".join(parts) + "</details>")


def _answer(key, row, reviews, required, items):
    stage = row["stage"]
    css, state = _state(row, required)
    calls = row["requests"]
    path = f"模型请求 {len(calls)} 次" if calls else "本地处理"
    if row["status"] == "failed":
        path += " · 失败"
    refs = _links(key, "召回", row["sources"], required)
    if calls:
        refs += _links(key, "送入模型", audit.prompt_refs(row, items), required)
    refs += _links(key, "最终引用", row["cited"], required)
    marks, notes = [], []
    for judge in audit.JUDGES:
        mark = reviews[judge]
        grade = LABELS[mark["label"]]
        marks.append(f"{judge} {grade}")
        notes.append(f'<p><b>{judge} · {grade}</b>　{escape(mark["reason"])}</p>')
    reason = escape(row["refuse_reason"])
    return f"""<section>
<div class="line"><b>{VERSIONS[stage]} · {audit.run.REVISIONS[stage][:7]}</b><small>{path}</small></div>
<p class="answer">{escape(row["content"])}</p>
{refs}
<div class="line"><span class="tag {css}">{state}</span><b>{"　".join(marks)}</b></div>
<details class="trace"><summary>两位助手的判读理由</summary>{"".join(notes)}</details>
{_calls(calls)}
<small>应用标记　{escape(row["trust"])} {reason}</small>
</section>"""


def _article(key, pair, rows, marks, merchants, items):
    need = pair["requires"]
    ref_list = "、".join(escape(k) for k in need) or "资料不足，无指定引文"
    blocks = []
    for style, label in STYLES.items():
        qid = key + "-" + style
        answers = []
        for stage in VERSIONS:
            token = stage + "/" + qid
            answers.append(_answer(key, rows[token], marks[token], need, items))
        blocks.append(f'<div class="prompt" id="{qid}"><h3>{label}　{escape(pair[style])}</h3>'
                      f'<div class="pair">{"".join(answers)}</div></div>')
    docs = []
    for code, item in items.items():
        if code.startswith(key[0]):
            css, topic = ("needed", "必要") if code in need else ("extra", "同店")
            docs.append(f'<blockquote class="{css}" id="{key}-{escape(code)}"><b>{topic} · {escape(code)}</b>'
                        f'{escape(item["text"])}<small>{audit.run.uid("item-" + code)}</small></blockquote>')
    merchant, _ = merchants[key[0]]
    return f"""<article id="{key}">
<div class="line"><h2>{key}　{TOPICS[key]}</h2><a href="#index">返回索引 ↑</a></div>
<small>{escape(merchant)}　/　必要原文　{ref_list}</small>
<div class="guide"><b>参考回答</b>{escape(pair["answer"])}</div>
{"".join(blocks)}
<div class="facts"><div class="line"><b>同店的 6 条原文</b>
<div class="back"><a href="#{key}-short">简短</a>　<a href="#{key}-casual">口语</a>　<a href="#index">索引 ↑</a></div></div>
{"".join(docs)}</div></article>"""


def _table(columns, rows):
    heads = "".join(f'<th scope="col">{title}</th>' for title in columns)
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>" for values in rows)
    return f'<table class="table"><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table>'


def _reports(summary):
    stats = {key: summary["versions"][key]["all"] for key in VERSIONS}
    coverage, resources, marks = [], [], []
    for stage, data in stats.items():
        for style, label in STYLES.items():
            group = data["by_style"][style]
            coverage.append([VERSIONS[stage] + " " + label, group.get("candidate_complete", 0),
                             group.get("requested", 0), group.get("prompt_complete", 0),
                             group.get("citation_complete", 0)])
        resources.append([VERSIONS[stage], data["calls"], data["failed_requests"], data["truncated_requests"],
                          f'{data["tokens"]["total_tokens"]:,}', data["unknown_usage"]])
        for split, name in (("answerable", "可答"), ("unknown", "未知")):
            for judge in audit.JUDGES:
                counts = data["judgments"][judge][split]
                marks.append([f"{VERSIONS[stage]} {name} {judge}", *(counts.get(k, 0) for k in LABELS)])
    diffs = []
    for token in summary["disagreements"]:
        stage, qid = token.split("/")
        key, style = qid.split("-")
        diffs.append(f'<a href="#{qid}">{VERSIONS[stage]} {key} {STYLES[style]}</a>')
    return f"""<details class="report"><summary>查看召回、模型请求与正文判读</summary>
<h3>每行 12 个可答问题</h3>
{_table(["问法", "召回齐", "调模型", "输入齐", "引齐"], coverage)}
<p class="sub">召回按界面可见来源计算。调模型按问题计数，输入齐只看首次请求中是否含全部必要原文。最终引用也包括本地直接处理的答复。</p>
<p class="sub">引齐允许附加其他条目。两版各有 13 处引用不在题目指定的必要原文中，资料不足的 8 种问法中各有 2 种带引用。附加引用是否恰当需对照正文判断。</p>
<h3>每版 32 个问题的模型用量</h3>
{_table(["版本", "次数", "失败", "截断", "token", "未知"], resources)}
<p class="sub">次数包含续写。未知列为未返回用量的请求数，未返回的用量不按零计。</p>
<h3>只按最终正文判读</h3>
{_table(["版本与助手", *LABELS.values()], marks)}
<p class="sub">每位助手每版判读可答 24 份、未知 8 份。未知题恰当说明资料不足也记正确。只答一部分或含糊记部分，错误事实或无依据推断记错误，资料足够却没有有效回答记弃答。</p>
<p class="sub">同一问法下两版相同答复合并后有 {summary["unique_cards"]} 张卡。两个同类助手各自按打乱顺序判读，隐藏版本、路径、附链、编号、用量和参考结论，但措辞仍可能透露来源。两位助手在 {summary["card_disagreements"]} 张卡上有分歧。这里将每张卡的判断映射回相应版本。</p>
<div class="diff">判读分歧　{"　".join(diffs) or "无"}</div>
</details>"""


def _page(summary, rows, marks):
    merchants, items, _, pairs = audit.run.documents()
    audit.require(pairs.keys() == TOPICS.keys(), "unexpected topics")
    tiles = "".join(_tile(key, pair, rows) for key, pair in pairs.items())
    articles = "".join(_article(key, pair, rows, marks, merchants, items) for key, pair in pairs.items())
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    old, new = (summary["versions"][k]["all"] for k in VERSIONS)
    metrics = "".join(
        f'<div><small>{label}</small><strong>{old["paired_refs"][k]} → {new["paired_refs"][k]}</strong></div>'
        for k, label in (("both", "两种都引齐"), ("short_only", "仅简短引齐"),
                         ("casual_only", "仅口语引齐"), ("neither", "两种都没引齐")))
    changed = [c["id"] for c in summary["comparisons"] if not c["same_content"]]
    audit.require(changed == ["b3-short"] and all(c["same_sources"] for c in summary["comparisons"])
                  and all((v["extras"], v["unknown_with_citations"]) == (13, 2) for v in (old, new)),
                  "unexpected comparison")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 换个问法</title><style>{CSS}</style></head>
<body><main>
<header><span class="brand">见引　/　换个问法</span><small>离线复核　·　4 家虚构商户　·　32 种问法</small></header>
<div class="hero"><small>旧版 c484943 → 新版 ff2c5b3　/　餐饮与无线鼠标</small>
<h1>换成口语，还能引齐原文吗？</h1>
<p>12 个有资料可答的意图中，新版有 {new["paired_refs"]["both"]} 个能在两种问法下都引齐必要原文。
另 4 个意图的资料不足，单独核对。引文覆盖不等于回答准确率。</p>
<div class="metrics">{metrics}</div>
<div class="pale">两种问法都召回必要资料的意图有 {old["paired_candidates"]["both"]} → {new["paired_candidates"]["both"]} 个。两版 32 组问法的可见来源编号均相同。</div>
</div>
<div class="alert"><a href="#b3-short">唯一的正文变化 · b3 简短问法</a>　两版都找到了晚餐包间规则。旧版通过模型给出预订方式和联系期限，新版在本地返回无法核实，丢失了这条引用。</div>
<div class="sub">两位助手都判错的资料不足题　<a href="#x4-short">x4 简短</a>　<a href="#x4-casual">x4 口语</a>　<a href="#y4-casual">y4 口语</a>。页面保留两版历史结果，后续修补不回写。</div>
{_reports(summary)}
<h2 id="index">新版逐题索引</h2>
<p class="sub">点击问法对照两版。漏召回表示可见资料不全，缺引文表示已召回但最终未引齐。未知题没有指定必要原文，若仍关联引用则标为“有引用”。</p>
<div class="map">{tiles}</div>
<p class="sub">前两组商户经营餐饮，后两组销售无线鼠标。每题的绿色编号指向必要资料，灰色编号指向其他同店资料。展开可看助手判读和模型原始输出。</p>
{articles}
<footer>这是合成开发题压力测试。两版冻结后由助手另编问题，每版在独立临时库各跑一次，每题新建会话。
模型为本机 CPU 上的 Qwen3-0.6B Q8_0，温度 0，种子 42，单次最多生成 256 个 token。
参考回答和必要编号未输入应用。判读来自两个同类助手，未经独立人工审核。此组不计入正式留出题，不能由此推断真实平台的推荐表现。
存档保留应用输出的原文与内部编号。以下摘要核对 research/fixtures/qa_transfer 的评分结果。
<code>评分摘要 SHA-256　{SUMMARY}</code></footer>
</main></body></html>
"""


def render() -> str:
    summary = audit.summarize()
    audit.require(audit.digest(summary) == audit.digest(audit.read(audit.HERE / "summary.json")) == SUMMARY,
                  "unexpected transfer summary")
    rows = audit.verify()
    marks = _reasons(rows)
    audit.require(audit.digest(marks) == REASONS, "unexpected transfer reviews")
    return _page(summary, rows, marks)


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

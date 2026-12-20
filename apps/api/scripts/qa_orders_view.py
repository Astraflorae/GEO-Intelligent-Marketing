"""Read both frozen answer ledgers and render a standalone development comparison."""
import argparse
import base64
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_transfer_view as reader, score_qa_orders as audit, score_qa_transfer as transfer

VERSIONS = ("旧版 ff2c5b3", "新版 b370047")
LEDGERS = "d6dd6c939018f47bdccf35c013405a3fa0341a2bd0a14a257f65b714a572f94e"
CSS = reader.CSS + """
.check{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0}
.check>a{display:block;border:1px solid #cdded6;border-radius:14px;text-decoration:none;background:#fff;padding:16px 20px}
.check>a:hover{border-color:#15523f}
.check b{color:#245e50;font-size:16px}
.check strong{display:block;color:#173b34;font-size:20px;line-height:1.4;margin:4px 0}
.check small{display:block}
.tile .diff{margin:0}
.prompt h3{margin-top:20px}
.delta{margin-bottom:8px}
.delta small{color:#456358}
.meta .tag{font-weight:600}
section .answer{border-bottom:1px solid #cbd9d4;padding-bottom:12px}
tr:nth-child(even){background:#f4f7f6}
@media(max-width:720px){
.check{grid-template-columns:1fr;gap:8px}
.check>a{padding:10px 12px}
.check strong{font-size:17px}
.check b,.check small{font-size:13px}
}
"""


def _answer(key, row, required, items, version):
    css, state = reader._state(row, required)
    calls = row["requests"]
    path = f"模型请求 {len(calls)} 次" if calls else "本地处理"
    if row["status"] == "failed":
        path += " · 失败"
    links = reader._links(key, "召回", row["sources"], required)
    if calls:
        links += reader._links(key, "送入模型", transfer.prompt_refs(row, items), required)
    links += reader._links(key, "实际引用", row["cited"], required)
    extra = sorted(set(row["cited"]) - set(required))
    missing = sorted(set(required) - set(row["cited"]))
    if extra:
        links += reader._links(key, "其中额外", extra, required)
    if missing:
        links += reader._links(key, "仍缺原文", missing, required)
    return f"""<section>
<div class="line"><b>{version}</b><small>{path}</small></div>
<p class="answer">{escape(row["content"])}</p>
{links}
<div class="line"><span class="tag {css}">{state}</span><small>{escape(row["trust"])} {escape(row["refuse_reason"])}</small></div>
{reader._calls(calls)}</section>"""


def _article(key, pair, before, after, merchant, items):
    required = pair["requires"]
    need = "、".join(escape(k) for k in required) or "资料不足，无指定引文"
    prompts = []
    for style, title in reader.STYLES.items():
        qid = key + "-" + style
        old, new = before[qid], after[qid]
        changes = [name for name, field in (("正文", "content"), ("召回", "sources"), ("引用", "cited"))
                   if old[field] != new[field]]
        note = "、".join(changes) + "有变化" if changes else "正文、召回与引用不变"
        answers = "".join(_answer(key, row, required, items, v)
                          for row, v in zip((old, new), VERSIONS, strict=True))
        prompts.append(f'<div class="prompt" id="{qid}"><h3>{title}　{escape(pair[style])}</h3>'
                       f'<div class="delta"><small>{note}</small></div><div class="pair">{answers}</div></div>')
    quotes = []
    for source, item in items.items():
        if source.startswith(key[0]):
            css, role = ("needed", "必要") if source in required else ("extra", "同店")
            quotes.append(f'<blockquote class="{css}" id="{key}-{escape(source)}"><b>{role} · {escape(source)}</b>'
                          f'{escape(item["text"])}<small>{transfer.run.uid("item-" + source)}</small></blockquote>')
    return f"""<article id="{key}">
<div class="line"><h2>{key}　{reader.TOPICS[key]}</h2><a href="#index">返回索引 ↑</a></div>
<small>{escape(merchant)}　/　必要原文　{need}</small>
<div class="guide"><b>参考回答</b>{escape(pair["answer"])}</div>
{"".join(prompts)}
<div class="facts"><div class="line"><b>同店 6 条资料原文</b>
<div class="back"><a href="#{key}-short">简短</a>　<a href="#{key}-casual">口语</a>　<a href="#index">索引 ↑</a></div></div>
{"".join(quotes)}</div></article>"""


def _stats(rows, pairs, items):
    result = []
    for prefix in ("ab", "xy", "abxy"):
        sample = {k: v for k, v in rows.items() if k[0] in prefix}
        subset = {k: v for k, v in pairs.items() if k[0] in prefix}
        result.append(transfer.breakdown(sample, subset, items))
    return result


def _reports(before, after):
    sectors = []
    for name, denominator, old, new in zip(("餐饮", "无线鼠标", "合计"), (6, 6, 12), before, after, strict=True):
        for version, stats in (("旧版", old), ("新版", new)):
            sectors.append([f"{name} {version}", f'{stats["paired_refs"]["both"]}/{denominator}',
                            f'{stats["complete_refs"]}/{denominator * 2}', stats["extras"],
                            f'{stats["unknown_with_citations"]}/{stats["answers"] - stats["reference_questions"]}'])
    resources = [[name, stats["generation_questions"], stats["calls"], stats["failed_requests"],
                  stats["truncated_requests"], f'{stats["tokens"]["total_tokens"]:,}', stats["unknown_usage"]]
                 for name, stats in (("旧版", before[-1]), ("新版", after[-1]))]
    return f"""<details class="report"><summary>分行业看引用、额外条目与模型用量</summary>
<h3>引用覆盖</h3>
{reader._table(["范围", "双问齐", "单问齐", "额外", "未知带引"], sectors)}
<p class="sub">双问齐按可答意图计，两种问法都需引齐。单问齐按每种问法分别计。额外按问题与条目配对，包含所有超出必要清单的引用。未知带引单列资料不足却带引用的问题。额外引用是否合适仍要读原文。</p>
<h3>每版 32 题的模型用量</h3>
{reader._table(["版本", "题数", "请求", "失败", "截断", "token", "未知"], resources)}
<p class="sub">请求包含续写。未知列为未返回用量的请求数。模型总量仅累加已返回的记录。</p></details>"""


def _page(before, after):
    merchants, items, questions, pairs = transfer.run.documents()
    transfer.require(before.keys() == after.keys() == questions.keys()
                     and pairs.keys() == reader.TOPICS.keys(), "incomplete orders comparison")
    for qid, (owner, text) in questions.items():
        for row in (before[qid], after[qid]):
            transfer.require(qid == row["question_id"] and text == row["question"] and
                             set(row["cited"]) <= set(row["sources"]) and
                             all(k in items and k.startswith(owner) for k in row["sources"]), "mismatched answer")
    left, right = (_stats(rows, pairs, items) for rows in (before, after))
    old, new = left[-1], right[-1]
    numbers = (("两种问法都引齐", old["paired_refs"]["both"], new["paired_refs"]["both"], 12),
               ("单问引齐", old["complete_refs"], new["complete_refs"], 24),
               ("必要引用覆盖", old["covered_refs"], new["covered_refs"], new["required_refs"]),
               ("资料不足却带引用", old["unknown_with_citations"], new["unknown_with_citations"], 8))
    metrics = "".join(f'<div><small>{label} / {total}</small><strong>{x} → {y}</strong></div>'
                      for label, x, y, total in numbers)
    index = {"later/" + qid: row for qid, row in after.items()}
    tiles = "".join(reader._tile(k, pair, index) for k, pair in pairs.items())
    articles = "".join(_article(k, pair, before, after, merchants[k[0]][0], items)
                       for k, pair in pairs.items())
    changed = sum(before[k]["content"] != after[k]["content"] for k in questions)
    css_hash = base64.b64encode(sha256(CSS.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'">
<title>见引 · 餐饮联合核算</title><style>{CSS}</style></head>
<body><main>
<header><span class="brand">见引　/　餐饮联合核算</span><small>离线复核　·　餐饮与无线鼠标</small></header>
<div class="hero"><small>旧版 ff2c5b3 → 新版 b370047　/　4 家虚构商户</small>
<h1>换两种问法，能否引齐所需资料？</h1>
<p>同一组 32 道已见开发题，{changed} 道答复有变化。12 个可答意图各问两次，另有 8 问资料不足。
引齐只表示最终答复关联了全部必要原文，不等于回答正确。这里不计算准确率或推断真实平台表现。</p>
<div class="metrics">{metrics}</div>
<div class="pale">餐饮双问引齐 {left[0]["paired_refs"]["both"]} → {right[0]["paired_refs"]["both"]} 个意图，
无线鼠标 {left[1]["paired_refs"]["both"]} → {right[1]["paired_refs"]["both"]} 个意图。每个行业各有 6 个可答意图。</div>
</div>
<div class="check">
<a href="#b1"><b>b1　两份砂锅饭的配送费 ↘</b><strong>24 元 × 2 份 ＝ 48 元</strong>
<small>参考核算　距离 2 公里，在 3 公里范围内。餐费未满 50 元，配送费为 6 元。对照 b02 和 b03。</small></a>
<a href="#a1"><b>a1　周末蒸菜接单截止时间 ↘</b><strong>21:30 − 40 分钟 ＝ 20:50</strong>
<small>参考核算　周末晚市打烊前 40 分钟停止接蒸菜订单。需同时对照 a01 和 a02。</small></a>
</div>
{_reports(left, right)}
<div class="alert">新版有两问引齐了原文，应用仍标为未核实。请对照
<a href="#x2-casual">x2 配对与切换</a> 和 <a href="#y3-casual">y3 两项保修期</a> 的口语答复。</div>
<h2 id="index">新版逐题索引</h2>
<p class="sub">点题目看两版答复，点问法直接定位。漏召回表示可见来源不全，缺引文表示召回齐但未引齐。未知题没有指定必要原文，若带引用则单独标出。</p>
<div class="map">{tiles}</div>
<p class="sub">前两家为餐饮，后两家销售无线鼠标。点击编号可看原文，绿色为必要资料。每个意图保留两种问法、两版答复及模型调用记录。</p>
{articles}
<footer>本页对照 qa_transfer 与 qa_orders 的冻结应用记录。同店资料、问题顺序及本机模型参数沿用换问法试验，新版单次重跑。
这批题已用于开发，不沿用上一轮的正文判读，也不能分离各项修改的因果效果。参考回答仅供人工对照。
<code>两版问答记录 SHA-256　{transfer.digest([before, after])}</code></footer>
</main></body></html>
"""


def render() -> str:
    before, after = audit.verify()
    transfer.require(transfer.digest([before, after]) == LEDGERS, "unexpected orders ledgers")
    return _page(before, after)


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

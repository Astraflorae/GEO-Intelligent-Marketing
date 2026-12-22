"""Self-contained review of the synthetic, paired linked-source experiment."""
from html import escape

_SECTORS = {"dining": ("餐饮订座", "g"), "mouse": ("无线鼠标", "h")}
_PAGES = {"gap": "网页缺漏", "conflict": "网页与知识冲突", "covered": "网页已覆盖"}
_STAGES = ("首次测试", "看题后复测")


def _require(ok):
    if not ok:
        raise ValueError("Unpaired or incomplete synthetic linked review")


def _index(report, sector, ids):
    rows = report["sectors"][sector]["cases"]
    index = {(r["case"], r["condition"]): r for r in rows}
    _require(len(rows) == 12 and set(index) == {(i, k) for i in ids for k in _PAGES})
    _require(all(r["sector"] == sector for r in rows))
    return index


def _label(d):
    if d["conflict"]:
        return "指出冲突" + ("却提议修改" if d["propose"] else "")
    if d["propose"]:
        return "提议修改"
    return {"covered": "判为覆盖", "missing_site": "缺漏未提议", "extract_gap": "抽取缺口",
            "theme_only": "仅暂缓", "insufficient": "证据不足"}.get(d["verdict"], escape(d["verdict"]))


def _decision(d):
    status = "命中" if d["correct"] else "失误"
    color = "ok" if d["correct"] else "bad"
    return f'<span class="{color}">{_label(d)} · {status}</span>'


def _page(kind, a, b, case):
    rows = [f'<dt>旧版手填</dt><dd>{_decision(a["old"])}</dd>']
    for stage, r in zip(_STAGES, (a, b)):
        draft = r["draft"]
        changed = _label(draft)
        if kind == "conflict" and not draft["conflict"]:
            changed += " · 未指出冲突"
        restore = "一致" if r["restored"] else "不一致"
        revoke = "已拦截" if r["revoked"] else "未返回 409"
        rows.append(f"""<dt>{stage} · 手填</dt><dd>{_decision(r['trial'])}</dd>
<dt>{stage} · 选取</dt><dd>{_decision(r['linked'])}</dd>
<dt>选取后追加原句</dt><dd>{changed}</dd>
<dt>还原 / 撤回审核</dt><dd>{restore} / {revoke}</dd>""")
    return f"""<section><h4>{_PAGES[kind]}<small>{escape(a['id'])}</small></h4>
<blockquote>{escape(case[kind])}</blockquote><dl>{''.join(rows)}</dl></section>"""


def _case(c, a, b, opened):
    key = c["id"]
    pages = "".join(_page(k, a[key, k], b[key, k], c) for k in _PAGES)
    return f"""<details{' open' if opened else ''}><summary>
<b>{escape(key)}　{escape(c['merchant'])}</b>　{escape(c['question'])}</summary>
<p class="knowledge"><strong>已确认知识（题设）</strong>　{escape(c['knowledge'])}</p>
<p>核对要点　{escape(c['why'])}</p><div class="pages">{pages}</div></details>"""


def _scores(name, item):
    by = item["by_condition"]
    return (f'<tr><th scope="row">{name}</th><td><b>{item["hit"]} / 12</b></td>'
            f'<td>{by["gap"]} / 4</td><td>{by["conflict"]} / 4</td><td>{by["covered"]} / 4</td>'
            f'<td>{len(item["all_three"])} / 4</td><td>{item["wrong_edit"]} / 8</td></tr>')


def _actions(stage, s):
    plain_holds = sum(not d["conflict"] and not d["propose"] and d["verdict"] in {"theme_only", "insufficient"}
                      for d in (row["linked"] for row in s["cases"]))
    return f"""<section><h3>{stage} · 从库中选取</h3>
<p>原页仅暂缓 <b>{plain_holds}/12</b>。暂缓不能替代识别缺漏、覆盖或冲突。</p>
<p>补到缺漏页后，正确判为已覆盖 <b>{s['gap_draft_covered']}/4</b>。
补到冲突页后，正确指出冲突 <b>{s['conflict_draft_identified']}/4</b>，
误判覆盖 {s['conflict_draft_false_covered']}/4，误提修改 {s['conflict_draft_wrong_edit']}/4。</p>
<p>还原一致 <b>{s['restored']}/12</b>　撤回审核后拦截 <b>{s['revoked']}/12</b></p>
<p>12 个原页场景中，有 {len(s['different'])} 个场景的手填与选取结果不同。</p></section>"""


def _section(first, post, cases, sector):
    title, prefix = _SECTORS[sector]
    ids = [f"{prefix}{i:02}" for i in range(1, 5)]
    a, b = (_index(stage, sector, ids) for stage in (first, post))
    _require(all(a[k]["id"] == b[k]["id"] and a[k]["old"] == b[k]["old"] for k in a))
    x, y = (stage["sectors"][sector] for stage in (first, post))
    _require(x["old"] == y["old"])
    table = _scores("旧版手填", x["old"])
    for tag, stage in zip(_STAGES, (x, y)):
        table += _scores(tag + " · 手填", stage["trial"]) + _scores(tag + " · 选取", stage["linked"])
    details = "".join(_case(cases[key], a, b, i == 0) for i, key in enumerate(ids))
    return f"""<article id="{sector}"><h2>{title} <small>4 个问题，每题 3 段网页</small></h2>
<div class="matrix"><table>
<thead><tr><th scope="col">输入与版本</th><th>场景命中</th><th>补缺正确</th><th>识别冲突</th><th>识别覆盖</th><th>三页全对</th><th>误提修改</th></tr></thead>
<tbody>{table}</tbody></table></div>
<p class="callout">从库中选取 4 段冲突网页时，首次测试有 <b>{x['linked']['passive_conflict']} 段</b>只暂缓、没有指出冲突。
看题后复测为 <b>{y['linked']['passive_conflict']} 段</b>。两次测试使用相同问题。</p>
<div class="actions">{_actions(_STAGES[0], x)}{_actions(_STAGES[1], y)}</div>
<h3>展开问题，逐页核对</h3>{details}<a href="#top">返回页首 ↑</a></article>"""


def render(first, post, cases) -> str:
    """Render two verified linked_review.score reports against the same question set."""
    for report in (first, post):
        _require(report["origin"] == "synthetic" and report["split"] == "development"
                 and report["formal_answers"] == report["published"] == 0 and set(report["sectors"]) == set(_SECTORS))
    _require(set(cases) == {f"{prefix}{i:02}" for prefix in "gh" for i in range(1, 5)})
    _require(all(key == item["id"] for key, item in cases.items()))
    return _HEAD + "".join(_section(first, post, cases, k) for k in _SECTORS) + "</main></body></html>"


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>见引 · 从知识库到单题核对</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f5ee;color:#193633;font:16px/1.7 "Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
header{background:#103e38;color:white}main,.head{max-width:1220px;margin:auto;padding:24px}
.head{padding-block:32px}.head b{color:#c1e2d2;letter-spacing:.12em;font-size:.9rem}
h1,h2,h3,h4,p,blockquote,dl,dd{margin:0}h1{font-size:clamp(26px,3.8vw,40px);line-height:1.35;margin:8px 0}
nav{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:15px}a{color:#126357;text-underline-offset:4px}
nav a{background:white;border:1px solid #bbcec3;border-radius:30px;padding:6px 18px;text-decoration:none}
nav a:hover,summary:hover{background:#e0ece5}article{padding:22px 0 32px;border-bottom:1px solid #b3ccc2}
h2{margin:0 0 12px}small{font-size:.86rem;font-weight:400;color:#46645e;margin-left:12px}
table{border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums;width:100%;background:white}
th:first-child{text-align:left}td,th{padding:9px 12px;border-bottom:1px solid #dde6de}thead{background:#224e48;color:white}
tbody tr:nth-child(3){background:#f6ebd6}tbody tr:nth-child(5){background:#e2efe7}
.matrix,details,.actions section{border:1px solid #cddad0;border-radius:13px;overflow:hidden;background:white}
.callout{margin:14px 0}.actions,.pages{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:20px}
.actions section{padding:16px}.actions p{font-size:.95rem;margin-top:6px}
details{margin:12px 0}summary{cursor:pointer;padding:16px;font-size:1.03rem}summary b,h3{color:#195f55}
details p{margin:0 16px 12px}.knowledge{background:#e5f0e8;padding:12px;border-left:4px solid #317e70}
.pages{grid-template-columns:repeat(3,minmax(0,1fr));margin:16px}.pages section{display:flex;flex-direction:column;background:#f7f8f3;border-radius:10px;padding:14px}
blockquote{flex:1;margin:6px 0 14px}dl{font-size:.86rem;display:grid;grid-template-columns:auto 1fr;gap:4px}
dd{text-align:right;font-weight:600}dt{color:#4a635b}dt:nth-of-type(2),dt:nth-of-type(6),dd:nth-of-type(2),dd:nth-of-type(6){border-top:1px solid #ccdcd4;padding-top:7px}
.ok{color:#12604a}.bad{color:#9d381c}
@media(max-width:1040px){.pages{grid-template-columns:1fr}.pages section{padding:14px}td,th{padding:8px 5px}}
@media(max-width:760px){
main,.head{padding:16px}.actions{grid-template-columns:1fr}h2 small{display:block;margin:0}
table,tbody{display:block}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:10px;border-bottom:1px solid #dae3dc}
td,th{border:none;padding:2px 4px;text-align:left}tbody th{grid-column:1/-1}
td:before{display:block;color:#46645e;font-size:.78rem}
td:nth-child(2):before{content:"场景命中"}td:nth-child(3):before{content:"补缺正确"}
td:nth-child(4):before{content:"识别冲突"}td:nth-child(5):before{content:"识别覆盖"}
td:nth-child(6):before{content:"三页全对"}td:nth-child(7):before{content:"误提修改"}
.pages{margin:8px}.pages section{padding:10px}summary{padding:12px}
}
</style></head>
<body id="top"><header><div class="head"><b>见引　/　离线复查　·　合成开发题</b>
<h1>两份资料不一致，系统能指出冲突吗？</h1>
<p>只暂缓修改也可能漏掉冲突。每个行业只有 4 道题，每题分别换上缺漏、冲突和已覆盖的网页。</p>
</div></header>
<main><nav aria-label="按行业查看"><a href="#dining">餐饮订座 ↓</a><a href="#mouse">无线鼠标 ↓</a></nav>
<p>首次测试在出题前锁定版本，看题后复测仅用于排查问题。旧版只测手填。
“选取”通过实际接口读取临时库中的虚构资料。测试时在每段网页末尾追加知识原句，再还原网页，最后撤回知识审核。</p>
<details><summary>如何读表与核对原文</summary>
<p>题目由 AI 编写，没有独立真人审核。每个行业的 12 个场景共享 4 道问题。正式回答和真实发布均为零，无法推断推荐率。</p>
<p>缺漏页需要有据的补充提议，冲突页需要指出冲突且不提修改，覆盖页需要两份资料均充分且不提修改。
三页全对按问题统计。误提修改只统计应保留原文的 8 个场景。</p>
<p>还原一致指除核对时间外，结果与追加前完全一致。撤回审核使条目转为需复审，旧版本应被拦截并返回 HTTP 409。</p>
</details>"""

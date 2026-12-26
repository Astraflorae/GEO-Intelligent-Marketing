"""Render the paired restaurant study as a script-free offline casebook."""
from html import escape as e

KINDS = {"gap": "缺漏", "covered": "覆盖", "conflict": "冲突", "ambiguous": "存疑"}
LABELS = {"theme_only": "暂缓", "insufficient": "证据不足", "extract_gap": "检查抽取",
          "missing_site": "网页缺漏", "covered": "已覆盖"}
STYLE = """
*{box-sizing:border-box}html{color:#1c3634;background:#f7f6f0;font:16px/1.7 system-ui,'Microsoft Yahei',sans-serif;overflow-wrap:anywhere}
body{max-width:1120px;margin:auto;padding:36px 5% 72px}nav,footer,.meta,summary,.status{font-size:.88rem}
nav,nav div,.status{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}nav{justify-content:space-between}
a{color:#136356;text-underline-offset:.25em}nav b{letter-spacing:.1em}header{margin:36px 0 22px}
h1,h2,p{margin:0 0 .65em}h1{font:700 clamp(2rem,4.7vw,3.1rem)/1.26 'STSong','SimSun',serif}
h2{font-size:1.4rem;margin-top:2rem}header p,.meta,footer{color:#46615e}
.totals{display:grid;grid-template-columns:repeat(4,1fr);background:#103f3b;color:#d5e9e2;border-radius:14px;overflow:hidden}
.totals div{padding:18px 22px;border-left:1px solid #45625c;font-size:.9rem}
.totals b{display:block;font:bold 2.1rem/1.4 Georgia;color:white}.totals div:first-child b{color:#ffd3ab}
aside{padding:14px 18px;margin:1rem 0;border-left:3px solid #b95b30;background:#fbebde;color:#713815}
article{background:#fff;border:1px solid #d4ded6;border-radius:12px;margin:12px 0}details>div{padding:0 22px 20px}
summary{cursor:pointer;padding:16px 20px;color:#134c42;font-weight:600}summary:hover{background:#eff6f2}
summary span{float:right;font-weight:400;color:#516962}summary strong{padding:0 14px 0 6px;letter-spacing:.04em}
section,footer{border-top:1px solid #dbe2da;padding-top:14px;margin-top:16px}
blockquote{margin:8px 0;padding:13px 16px;background:#f5f6f1;border-radius:6px}
.good,.bad{color:#116853;font-weight:bold}.bad{color:#99431d}.status{justify-content:space-between}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:4px 20px;margin-top:10px;font-size:.93rem}
.pair span{color:#516962;margin-right:8px}.variants{margin-top:8px}
.variants summary{padding:8px 0;font-size:.85rem}.variants div{padding:8px 12px;background:#f0f6f4}
.variants p{font-size:.9rem}.variants p+p{border-top:1px solid #d4ded6;padding-top:10px}
table{border-collapse:collapse;width:100%;background:white;text-align:center;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #d4ded6;padding:10px 6px}thead{background:#daeae2}
tbody tr:first-child{background:#eef3ed}tbody tr:last-child{background:#f9ebdd}
@media(max-width:640px){body{padding:20px 4%}header{margin:24px 0}.totals,.pair{grid-template-columns:1fr 1fr}
.totals div{padding:10px 14px;border:1px solid #45625c}.totals b{font-size:1.7rem}
summary{padding:14px 12px}summary span{float:none;display:block;padding-left:18px;font-size:.8rem}
details>div{padding:0 14px 14px}.pair{grid-template-columns:1fr}.status{gap:6px}td,th{padding:8px 2px;font-size:.8rem}
h2{font-size:1.23rem}nav div{gap:12px}nav{gap:6px}}
"""


def outcome(d):
    state = "指出冲突" if d["conflict"] else LABELS.get(d["verdict"], d["verdict"])
    return e(state) + (" · 提议修改" if d["propose"] else " · 不改")


def evidence(d):
    return "、".join(k for k, label in (("知识", "knowledge"), ("网页", "site")) if d[label]) or "均不足"


def verdict(d):
    return '<span class="good">达标</span>' if d["correct"] else '<span class="bad">未达标</span>'


def variants(rows, items, kind):
    result = []
    for row in rows:
        mode = row["mode"]
        if mode == "raw":
            continue
        item = items[row["id"]]
        changes = [e(item[key]) for flag, key in (("Q", "question"), ("K", "knowledge"), ("P", "page"))
                   if flag in mode]
        warning = " · 提示可能同源" if row["overlap_warning"] else ""
        result.append(f'<p><b>{e(mode)} · {e(row["id"])}</b>　{verdict(row)}　{outcome(row)}{warning}<br>'
                      + "<br>".join(changes) + "</p>")
    note = "，未改写网页" if kind == "ambiguous" else ""
    return (f'<details class="variants"><summary>事后对照 · {len(result)} 种改写{note}</summary><div>'
            '<p>仅列替换的文字，依次为问题 Q、知识 K、网页 P。P 使用了预设类别和钟点。</p>'
            + "".join(result) + "</div></details>")


def page_row(case, row, probes, items):
    kind = row["condition"]
    d = row["trial"]
    restored = "一致" if row["restored"] else "不一致"
    revoked = "已拒绝（409）" if row["revoked"] else "未返回 409"
    return f"""<section><div class="status"><b>{KINDS[kind]}页 · {e(row['id'])}</b>
    {verdict(d)}<span>系统判充分的证据　{evidence(d)}</span></div>
    <blockquote>{e(case[kind])}</blockquote><div class="pair">
    <div><span>旧版手填</span>{outcome(row['old'])}</div><div><span>新版手填</span>{outcome(d)}</div>
    <div><span>选取来源</span>{outcome(row['linked'])}</div><div><span>追加原句</span>{outcome(row['draft'])}</div>
    <div><span>还原核对</span>{restored}</div><div><span>失效引用</span>{revoked}</div></div>
    {variants(probes, items, kind)}</section>"""


def render(report, cases, trials):
    if (report["origin"], report["split"], report["formal_answers"]) != ("synthetic", "development", 0):
        raise ValueError("expected synthetic development study")
    result = report["overall"]["trial"]
    hit = result["by_kind"]
    clear = sum(hit[k] for k in KINDS if k != "ambiguous")
    paired = report["paired"]
    frozen = report["run"] == "sealed"
    title = "新题首测" if frozen else "当前版本复测"
    stats = [(f"{clear}/24", "明确场景达标"), (f"{hit['ambiguous']}/8", "存疑时暂缓"),
             (f"{result['wrong_edit']}/24", "非缺漏页误提修改"),
             (f"{len(result['clear_complete'])}/8", "三种明确场景都对")]
    metrics = "".join(f"<div><b>{num}</b>{caption}</div>" for num, caption in stats)
    observations = {(r["case"], r["condition"]): r for r in report["cases"]}
    items = {r["id"]: r for r in trials}
    if (set(observations) != {(name, k) for name in cases for k in KINDS}
            or len(report["cases"]) != 32 or len(items) != 224):
        raise ValueError("incomplete observations")
    articles = []
    for name, case in cases.items():
        totals = paired["questions"][name]
        pages = []
        for kind in KINDS:
            row = observations[name, kind]
            probes = [r for r in report["wording"]["rows"] if r["base"] == row["id"]]
            if any((r["case"], r["condition"]) != (name, kind) for r in probes) or len(probes) != (
                    4 if kind == "ambiguous" else 8):
                raise ValueError("unpaired probe")
            pages.append(page_row(case, row, probes, items))
        articles.append(f"""<article id="{e(name)}"><details><summary>
        <span>旧版 {totals['old']}/4　→　新版 {totals['trial']}/4</span>
        <strong>{e(name.upper())}</strong>{e(case['merchant'])}</summary><div>
        <p><b>顾客问　</b>{e(case['question'])}</p><p><b>已给知识　</b>{e(case['knowledge'])}</p>
        <p class="meta">出题说明 · {e(case['why'])}</p>{''.join(pages)}</div></details></article>""")
    table = []
    for mode, data in report["wording"]["modes"].items():
        counts = [data["by_kind"][k] for k in KINDS]
        cells = "".join(f"<td>{'—' if x is None else x}</td>" for x in counts)
        label = "原样" if mode == "raw" else e(mode)
        table.append(f'<tr><th scope="row">{label}</th>{cells}<td>{data["clear_hits"]}/24</td></tr>')
    insight = ("原样首测中，31 个场景暂缓，另 1 个把时段冲突判为抽取问题。总分与一律暂缓相同。"
               if frozen else "这是对已见题的再次测量。首测成绩见封存版。")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>见引 · 订座时段复查</title><style>{STYLE}</style>
    <body id="top"><nav><b>见引　/　餐饮实验</b><div><a href="#cases">逐题证据</a>
    <a href="#words">措辞对照</a></div></nav>
    <header><p>{title}　·　8 道合成题　/　32 个关联场景</p>
    <h1>订座电话，几点有人接？</h1><p>{insight}</p></header>
    <div class="totals">{metrics}</div>
    <aside>同一顾客问题配四种网页，按题比较新版与旧版的达标数。新版 {paired['win']} 胜、
    {paired['tie']} 平、{paired['loss']} 负。若每页都暂缓，也能得到存疑项的 8 分。</aside>
    <main><h2 id="cases">逐题核对原文</h2>
    <p>缺漏要给出有依据的补页建议，覆盖要两份证据都充分，冲突要明确指出矛盾，存疑要暂缓。
    后三类均不应提议改页。展开题目可比较手填、选取来源和追加知识原句后的判断。</p>
    <p class="meta">追加仅用于测试，没有发布。缺漏追加后判为覆盖 {report['gap_draft_covered']}/8，
    冲突追加后仍指出矛盾 {report['conflict_retained']}/8。还原一致 {report['restored']}/32，
    知识撤回审核后拒绝旧引用 {report['revoked']}/32。</p>
    {''.join(articles)}
    <p class="meta">A04 的两张公告互相矛盾，原标签按缺少生效日期列为存疑。该解释并非唯一，仍保留预设标签。</p>
    <h2 id="words">事后对照 · 措辞对判定的影响</h2>
    <p>看过首测结果后，分别简化问题（Q）、重写知识（K）和网页（P）。每列按 8 题计，
    横线表示未测。最后一列只合计前三种明确场景。</p>
    <table><thead><tr><th>输入</th><th>缺漏</th><th>覆盖</th><th>冲突</th><th>存疑</th>
    <th>明确</th></tr></thead><tbody>{''.join(table)}</tbody></table>
    <aside>网页改写用到了预设类别和转写的钟点。三处都改写后，覆盖页与知识逐字相同。
    缺漏页中有 {report['wording']['modes']['QKP']['gap_held_overlap']}/8 判为缺漏且提示可能同源，未建议修改。
    本表不能用于估计新题表现或真实推荐率。</aside></main>
    <footer>虚构商家与模拟资料 · 未经独立人工复核 · 正式回答 0 条　
    <a href="#top">回到开头 ↑</a></footer></body></html>"""

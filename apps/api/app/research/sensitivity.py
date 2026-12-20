"""Descriptive stress tests for one validated T08 report. No sampling inference."""
from collections import defaultdict

from .evaluation import ARMS, PRIMARY

BINARY = (PRIMARY, "target_citation", "mention", "recommendation", "refusal")


def _pp(total, n):
    return 100 * total / n if n else None


def _binary(rows, base, key):
    eligible = [r for r in rows if key != "recommendation" or r["D"]["eligible"]]
    planned = len(eligible)
    arms = {}
    for arm in ARMS:
        valid = [r[arm] for r in eligible if r[arm]["status"] == "succeeded"]
        arms[arm] = dict(positive=sum(v[key] for v in valid), missing=planned - len(valid),
                         unknown=sum(v["support_unknown"] for v in valid) if key == PRIMARY else 0)
    pair = [r for r in eligible if all(r[a]["status"] == "succeeded" for a in ("D", base))]
    triple = [r for r in pair if all(r[a]["status"] == "succeeded" for a in ARMS)]
    diffs = [r["D"][key] - r[base][key] for r in pair]
    n = len(pair)
    delta = sum(diffs)
    # Unknown support is zero in the registered strict metric. Show separately
    # what happens when unresolved labels may change on the *same* paired rows.
    unknown = {a: sum(r[a]["support_unknown"] for r in pair) if key == PRIMARY else 0
               for a in ("D", base)}
    d, b = arms["D"], arms[base]
    total = d["positive"] - b["positive"]
    return dict(
        planned_n=planned, arms=arms, paired_n=n, gains=diffs.count(1), losses=diffs.count(-1),
        ties=diffs.count(0), paired_pp=_pp(delta, n),
        paired_label_bounds_pp=[_pp(delta - unknown[base], n), _pp(delta + unknown["D"], n)],
        complete_abd_n=len(triple),
        complete_abd_pp=_pp(sum(r["D"][key] - r[base][key] for r in triple), len(triple)),
        planned_missing_bounds_pp=[_pp(total - b["missing"], planned), _pp(total + d["missing"], planned)],
        planned_joint_bounds_pp=[_pp(total - b["missing"] - b["unknown"], planned),
                                 _pp(total + d["missing"] + d["unknown"], planned)],
    )


def _accuracy(rows, base):
    # A failed answer has no known claim count. Never give it a fictitious claim.
    pair = [r for r in rows if all(r[a]["status"] == "succeeded" for a in ("D", base))]
    arms = {}
    for a in ("D", base):
        counts = {k: sum(r[a][k] for r in pair) for k in ("correct", "judged", "unjudged")}
        n = counts["judged"] + counts["unjudged"]
        arms[a] = dict(**counts, total=n, lower=_pp(counts["correct"], n),
                       upper=_pp(counts["correct"] + counts["unjudged"], n))
    d, b = arms["D"], arms[base]
    bounds = ([d["lower"] - b["upper"], d["upper"] - b["lower"]]
              if d["total"] and b["total"] else [None, None])
    return dict(successful_pairs=len(pair), arms=arms, observed_claim_bounds_pp=bounds)


def describe(report):
    """Called immediately after evaluation.evaluate, never on uploaded summaries."""
    index = defaultdict(dict)
    for row in report["cases"]:
        index[row["question_id"]][row["arm"]] = row
    groups = []
    for group in report["groups"]:
        merchant = group["target_merchant_id"]
        rows = [r for r in index.values() if merchant is None or r["D"]["target_merchant_id"] == merchant]
        comparisons = {}
        for base in ("B", "A"):
            comparisons["D-" + base] = {
                **{k: _binary(rows, base, k) for k in BINARY},
                "fact_accuracy": _accuracy(rows, base),
            }
        groups.append(dict(target_merchant_id=merchant, comparisons=comparisons))
    return {**{k: report[k] for k in ("mode", "scoring_version", "scope_hash", "data_hash", "primary",
                                       "primary_comparison", "planned_n", "valid_n")},
            "version": "t08-sensitivity-1", "confidence_intervals": False,
            "unit": "percentage_points", "groups": groups}


def _value(x):
    return "—" if x is None else f"{x:+.2f}"


def _range(bounds):
    return "—" if None in bounds else " 至 ".join(map(_value, bounds))


def markdown(result):
    """Only fixed headings, row ordinals and numeric summaries enter the text."""
    mode = "合成练习，不能作为真实效果证据" if result["mode"] == "synthetic" else "受控记录，须另核验封存和独立审核"
    lines = ["# 三组对照中漏答和待定标签的影响", "", f"**{mode}**。全表有效回答 {result['valid_n']}/{result['planned_n']}。",
             "", "D 为 DE-GEO，B 为普通改写，A 为原文。主比较为 D−B 的有支持目标页引用。"
             "差值单位为百分点，正值表示该事件更多。拒答增加不代表改善。所有范围均为极端取值下的描述性边界，不是置信区间。",
             "", "配对列只看两组均成功的题。三组齐全列只看三组均成功的题。"
             "仅漏答列按全部适用题计算，把缺失回答分别取为 0 或 1。合并列再允许尚未判明支持度的引用变为支持。"
             "破折号表示没有分母。商家序号对应 evaluation.json 的 groups 下标。"]
    names = ("有支持目标页引用", "目标页引用", "提及", "正向推荐", "拒答")
    for i, group in enumerate(result["groups"]):
        lines.extend(["", "## " + (f"商家 {i}" if i else "全部商家")])
        for label in ("D-B", "D-A"):
            metrics = group["comparisons"][label]
            lines.extend(["", "### " + label, "",
                          "| 指标 | 适用题 | 配对题 | 配对差 | 三组齐全题 | 三组齐全差 | 仅漏答 | 漏答与待定合并 |",
                          "|---|---:|---:|---:|---:|---:|---:|---:|"])
            for key, name in zip(BINARY, names, strict=True):
                r = metrics[key]
                lines.append(f"| {name} | {r['planned_n']} | {r['paired_n']} | {_value(r['paired_pp'])} | "
                             f"{r['complete_abd_n']} | {_value(r['complete_abd_pp'])} | "
                             f"{_range(r['planned_missing_bounds_pp'])} | {_range(r['planned_joint_bounds_pp'])} |")
            m, f = metrics[PRIMARY], metrics["fact_accuracy"]
            lines.extend(["", f"有支持目标页引用在配对题中新增 {m['gains']} 题，消失 {m['losses']} 题，"
                          f"不变 {m['ties']} 题。仅改变配对题的待定标签，差值范围为 {_range(m['paired_label_bounds_pp'])}。",
                          "", f"事实准确率只统计两组均成功的 {f['successful_pairs']} 题中的已生成主张。"
                          + "，".join(f"{a} 组共 {v['total']} 条，待判 {v['unjudged']} 条" for a, v in f["arms"].items())
                          + f"。将待判主张分别按全错和全对计算，差值范围为 {_range(f['observed_claim_bounds_pp'])}。"])
    lines.extend(["", f"计划摘要 `{result['scope_hash']}`", "", f"数据摘要 `{result['data_hash']}`", ""])
    return "\n".join(lines)

"""Post-hoc concentration of the T08 paired primary endpoint. Standard library only."""
from collections import defaultdict
from fractions import Fraction
from math import isclose

from . import evaluation as ev

VERSION = "t08-page-sensitivity-1"


def _equal(deltas):
    # A page/merchant without a complete pair has no rate, not a zero rate.
    if not deltas:
        return None
    return float(100 * sum(Fraction(sum(v), len(v)) for v in deltas.values()) / len(deltas))


def _summarize(rows):
    """Each tuple represents one planned question with a matched D and baseline cell."""
    pages, merchants = defaultdict(list), defaultdict(list)
    d_only = base_only = neither = wins = losses = d_n = base_n = 0
    for page, merchant, d, base in rows:
        if d is None and base is None:
            neither += 1
        elif d is None:
            d_only += 1
        elif base is None:
            base_only += 1
        else:
            pages[page].append(d - base)
            merchants[merchant].append(d - base)
            d_n += d
            base_n += base
            wins += d > base
            losses += d < base
    paired = len(rows) - d_only - base_only - neither
    return dict(planned_n=len(rows), paired_n=paired,
                missing_d_only=d_only, missing_baseline_only=base_only, missing_both=neither,
                d_positive=d_n, baseline_positive=base_n, gains=wins, losses=losses,
                ties=paired - wins - losses,
                planned_pages=len({r[0] for r in rows}), paired_pages=len(pages),
                planned_merchants=len({r[1] for r in rows}), paired_merchants=len(merchants),
                paired_pp=100 * (wins - losses) / paired if paired else None,
                page_equal_pp=_equal(pages), merchant_equal_pp=_equal(merchants))


def _leave_one(rows, keys, column):
    values = []
    for index, key in enumerate(keys, 1):
        inside = _summarize([r for r in rows if r[column] == key])
        outside = _summarize([r for r in rows if r[column] != key])
        values.append(dict(index=index, inside=inside, remaining=outside))
    ranges = {}
    for k in ("paired_pp", "page_equal_pp", "merchant_equal_pp"):
        valid = [x["remaining"][k] for x in values if x["remaining"][k] is not None]
        ranges[k] = dict(valid_n=len(valid), missing_n=len(values) - len(valid),
                         minimum=min(valid, default=None), maximum=max(valid, default=None))
    return dict(groups=values, ranges=ranges)


def _compare(ledger, targets, qids, base, reference):
    merchants = sorted({t["target_merchant_id"] for t in targets.values()})
    docs = sorted(targets, key=lambda d: (targets[d]["target_merchant_id"], d))
    changed = {doc for doc, t in targets.items() if t["versions"]["D"] != t["versions"]["A"]}
    rows = []
    for q in qids:
        case = ledger[q, "D"]
        pair = [ledger[q, a] for a in ("D", base)]
        values = [r[ev.PRIMARY] if r["status"] == "succeeded" else None for r in pair]
        rows.append((case["target_document_id"], case["target_merchant_id"], *values))
    overall = _summarize(rows)
    for key in ("paired_n", "missing_d_only", "missing_baseline_only", "missing_both"):
        ev._require(overall[key] == reference[key], "T08 pair coverage mismatch")
    delta = reference["difference_pp"]
    ev._require((delta is None and overall["paired_pp"] is None) or
                (delta is not None and overall["paired_pp"] is not None and
                 isclose(delta, overall["paired_pp"], abs_tol=1e-10)), "T08 paired difference mismatch")
    pages = _leave_one(rows, docs, 0)
    for doc, entry in zip(docs, pages["groups"], strict=True):
        versions = targets[doc]["versions"]
        entry.update(merchant_index=merchants.index(targets[doc]["target_merchant_id"]) + 1,
                     d_text_changed=doc in changed, baseline_text_changed=versions[base] != versions["A"],
                     same_text=versions["D"] == versions[base])
    return dict(overall=overall, pages=pages, merchants=_leave_one(rows, merchants, 1),
                d_text_changed=_summarize([r for r in rows if r[0] in changed]),
                d_text_unchanged=_summarize([r for r in rows if r[0] not in changed]))


def describe(plan, results, repairs, verified_score):
    """Require the raw T08 inputs and the full matching, independently verified report."""
    report = ev.evaluate(plan, results, repairs)
    ev._require(ev.canonical_hash(report) == ev.canonical_hash(verified_score), "T08 score mismatch")
    cases = ev._index(report["cases"], "question_id", "arm")
    targets = ev._index(plan["targets"], "target_document_id")
    qids = sorted(q["question_id"] for q in plan["questions"])
    comparisons = {}
    for base in ("B", "A"):
        label = "D-" + base
        reference = report["groups"][0]["pairs"][label][ev.PRIMARY]
        comparisons[label] = _compare(cases, targets, qids, base, reference)
    return dict(version=VERSION, mode=report["mode"], post_hoc=True, confidence_intervals=False,
                unit="percentage_points", primary=ev.PRIMARY, primary_comparison="D-B",
                planned_answers=report["planned_n"], valid_answers=report["valid_n"],
                comparisons=comparisons)


def _pp(v):
    return "—" if v is None else f"{v:+.2f}"


def _brief(r):
    return (f"{r['paired_n']}/{r['planned_n']} | {r['paired_pages']}/{r['planned_pages']} | "
            f"{r['paired_merchants']}/{r['planned_merchants']} | "
            f"{r['gains']}/{r['losses']}/{r['ties']} | {_pp(r['paired_pp'])} | "
            f"{_pp(r['page_equal_pp'])} | {_pp(r['merchant_equal_pp'])}")


def markdown(result):
    """Render fixed labels and aggregates. No source text, document names or aliases."""
    intro = "合成开发演练。正式样本为零。" if result["mode"] == "synthetic" else "受控记录。"
    if not result["valid_answers"]:
        intro += " 没有成功回答，未进行盲审，无法估计差值。"
    elif result["mode"] == "controlled":
        intro += " 人工独立性仍需核实。"
    if result.get("review_roles", {}).get("status") == "role_overlap":
        intro += " 审核代号与已登记角色重叠，不能据此宣称独立盲审。"
    lines = ["# 一页或一家商户能否改变总体方向？", "", intro, "",
             "本表是事后补充分析。主指标为目标页被引用且充分支持至少一条相关主张。"
             "仅同一题两组均成功时配对。单位为百分点，正数表示 D 较高，横线表示没有可算的配对。", "",
             "三个分数分别按题、按目标页、按商家等权。后两项先算每个单位内部的题均差值，"
             "再对有配对的单位取平均。没有配对的单位仍计入计划数。剔除时同时去掉两组中该单位的全部问题。"
             "范围只反映样本构成变化，不能据此推断显著性。"]
    for label in ("D-B", "D-A"):
        x = result["comparisons"][label]
        lines += ["", "## " + label, "",
                  "|范围|配对题/计划|有配对页/计划|有配对商家/计划|增/失/平|按题|按页|按商家|",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for key, title in (("overall", "全部"), ("d_text_changed", "D 改正文"),
                           ("d_text_unchanged", "D 保留正文")):
            lines.append(f"|{title}|{_brief(x[key])}|")
        all_rows = x["overall"]
        lines += ["", f"仅 D 失败 {all_rows['missing_d_only']} 题，仅对照失败 "
                  f"{all_rows['missing_baseline_only']} 题，双方失败 {all_rows['missing_both']} 题。"
                  "改动以相对原版的规范化正文版本为准。D 保留正文时，组间差异不能归因于 D 改稿。"]
        for group, title in (("pages", "页"), ("merchants", "商家")):
            stats = x[group]["ranges"]["paired_pp"]
            lines += ["", f"### 每次去掉一个单位（{title}）", "",
                      f"按题计算的剩余差值最小 {_pp(stats['minimum'])}，最大 {_pp(stats['maximum'])}。"
                      f"可计算 {stats['valid_n']} 次，缺失 {stats['missing_n']} 次。", "",
                      "|去掉的单位|本组题数（配对/计划）|本组差值|剩余配对/计划|剩余按题|剩余按页|剩余按商家|",
                      "|---|---:|---:|---:|---:|---:|---:|"]
            for entry in x[group]["groups"]:
                unit = f"{title} {entry['index']}"
                if group == "pages":
                    d = "改" if entry["d_text_changed"] else "留"
                    b = "改" if entry["baseline_text_changed"] else "留"
                    unit += f"（商家 {entry['merchant_index']}，D {d}，对照{b}）"
                r, s = entry["inside"], entry["remaining"]
                lines.append(f"|{unit}|{r['paired_n']}/{r['planned_n']}|{_pp(r['paired_pp'])}|"
                             f"{s['paired_n']}/{s['planned_n']}|{_pp(s['paired_pp'])}|"
                             f"{_pp(s['page_equal_pp'])}|{_pp(s['merchant_equal_pp'])}|")
    return "\n".join(lines) + "\n"

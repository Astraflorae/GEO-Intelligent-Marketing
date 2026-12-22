"""Plan dev evidence reviews within the target-page budget. No intake, model or approvals."""

import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import dataset, intake_evidence as semantics
from scripts import mouse_workshop as desk
from app.research.manifest import canonical_hash


VERSION = "mouse-page-options-1"
REVISIONS = {
    desk.rules.LINK: {
        "id": "p01", "family": "bluetooth-and-receiver-label",
        "text": "我平时用蓝牙，换电脑时想查清接收器类型。哪些办公鼠标既能蓝牙连接，又明确列出了接收器类型？",
        "needs": [dict(attribute="bluetooth", operator="eq", value=True),
                  dict(attribute="receiver_type", operator="known")],
        "why": "旧题问两种方式任选其一，原结构只核蓝牙。改为两个条件同时成立，仍不能说明配件随附或接口形状。",
    },
    desk.rules.WEIGHT: {
        "id": "p02", "family": "charging-and-stated-weight",
        "text": "我想找能充电的办公鼠标。哪些产品的参数栏把重量标为 80 克且没写约值，同时明确写了可以充电？",
        "needs": [dict(attribute="weight_g", operator="eq", value=80, unit="g", condition={"approximate":False}),
                  dict(attribute="rechargeable", operator="eq", value=True)],
        "why": "原题缺少是否计入电池的证据，留作拒判练习。新题只核参数栏数值与充电说明。",
    },
}


def assess(needs, facts, product, doc):
    """Only propose a near miss if all but one constraint are positively covered."""
    rows = [f for f in facts if f["product_id"] == product and f["document_id"] == doc]
    if not rows:
        return None
    desk.rules._one_scope(rows)
    used, counter = {}, []
    for index, need in enumerate(needs):
        matches = [f for f in rows if f["attribute"] == need["attribute"]]
        if len(matches) != 1:
            return None
        fact, = matches
        if (fact.get("conflict_status") == "conflict" or not semantics._check_raw(fact)
                or fact["fact_id"] == "fact-ugreen-m520-connected_device_count"):
            return None
        ok = semantics.compare(need, fact)
        if ok is None:
            return None
        if not ok:
            counter.append(index)
        used[fact["fact_id"]] = fact
    if len(counter) > 1:
        return None
    status = semantics.coverage(needs, sorted(used), used, product)
    if status != ("contradicted" if counter else "supported"):
        return None
    return dict(product=product, document=doc, ids=sorted(used), counter=counter)


def options(questions, products, target_n, brands_n):
    """Enumerate every page set. Keep the original assignment if it fits."""
    feasible, examined = [], 0
    for group in combinations(sorted(products), target_n):
        examined += 1
        if len({products[p]["brand"] for p in group}) != brands_n:
            continue
        eligible = [[p for p in group if p in q["matches"]] for q in questions]
        if not all(eligible):
            continue
        # A page set must actually cover each selected page at least once.
        # Dynamic programming minimizes moves, independent of any retrieval outcome.
        brands = sorted({products[p]["brand"] for p in group})
        choices = {(frozenset(), (0,) * len(brands)): (0, ())}
        for q, possible in zip(questions, eligible, strict=True):
            updated = {}
            for (used, counts), (cost, assigned) in choices.items():
                for p in possible:
                    brand = products[p]["brand"]
                    key = used | {p}, tuple(n + (brand == b) for n, b in zip(counts, brands, strict=True))
                    value = cost + (p != q["initial"]), assigned + (p,)
                    if key not in updated or value < updated[key]:
                        updated[key] = value
            choices = updated
        full = {counts: value for (used, counts), value in choices.items() if used == frozenset(group)}
        if not full:
            continue
        cost, assigned = min(full.values())
        # Show whether moving more questions could improve brand balance.
        balanced = min(full, key=lambda c: (max(c) - min(c), full[c]))
        best_cost, best_assignment = full[balanced]
        ids = [q["id"] for q in questions]
        feasible.append(dict(pages=list(group), not_target=sorted(set(products)-set(group)), moves=cost,
                             assignments=dict(zip(ids, assigned, strict=True)),
                             ranges={b: [min(c[i] for c in full), max(c[i] for c in full)]
                                     for i, b in enumerate(brands)},
                             balanced=dict(moves=best_cost, brand_questions=dict(zip(brands, balanced, strict=True)),
                                           assignments=dict(zip(ids, best_assignment, strict=True))),
                             brand_pages=dict(Counter(products[p]["brand"] for p in group)),
                             brand_questions=dict(Counter(products[p]["brand"] for p in assigned))))
    return examined, sorted(feasible, key=lambda a: (a["moves"], a["pages"]))


def build():
    inventory = desk.build()
    tables = desk.intake._tables(desk.intake.DEFAULT)
    drafts = desk.intake.read_json(desk.DRAFTS)
    config = desk.intake.read_json(desk.intake.CONFIG)
    desk.require(canonical_hash(tables) == inventory["records"] and canonical_hash(drafts) == inventory["drafts"]
                 and canonical_hash(config) == inventory["config"], "inventory drift")
    goals = config["goals"]
    constraints = {row["question_id"]: row["constraints"] for row in tables["queries_dev"]}
    constraints.update({q["id"]: q["needs"] for q in drafts})
    docs = {d["product_id"]: d["document_id"] for d in tables["documents"]}
    by_id = {d["document_id"]: d for d in tables["documents"]}
    desk.require(all(semantics._check_raw(f, by_id[f["document_id"]]) for f in tables["facts"]
                     if f["attribute"] == "dpi_steps"), "preset field needs review")
    products = {p["product"]: dict(name=p["name"], brand=p["brand"], document=docs[p["product"]])
                for p in inventory["questions"][0]["rows"]}
    desk.require(len(set(docs.values())) == len(docs) == len(tables["documents"]) == len(products),
                 "requires one candidate page per product")
    questions = []
    for src in inventory["questions"]:
        old = src["id"]
        revision = REVISIONS.get(old)
        q = (dict(id=src["id"], family=src["family"], text=src["text"], needs=constraints[old], why="")
             if not revision else dict(revision))
        q.update(initial=src["target"], original_id=old, matches={}, counterexamples={})
        for product in sorted(products):
            row = assess(q["needs"], tables["facts"], product, docs[product])
            if row:
                q["counterexamples" if row["counter"] else "matches"][product] = row
        desk.require(q["initial"] in q["matches"], "unmatched candidate question")
        q["brands"] = sorted({products[p]["brand"] for p in q["matches"]})
        questions.append(q)
    draft_checks = [dict(question_id=q["id"], text=q["text"], query_family_id=q["family"]) for q in questions]
    desk.require(len(questions) == goals["dev_questions"] == len({q["family"] for q in questions})
                 and not dataset.question_issues(draft_checks, [], tables["merchants"]), "invalid proposed drafts")
    examined, feasible = options(questions, products, goals["target_pages"], goals["merchants"])
    report = dict(version=VERSION, scope="dev_review_only", generation_allowed=False, approved=0, formal=0,
                  source=inventory["digest"], goals=goals, products=products, questions=questions,
                  initial_pages=len({q["initial"] for q in questions}), examined=examined, options=feasible,
                  brand_coverage={str(n): sum(len(q["brands"]) == n for q in questions)
                                  for n in range(1, goals["merchants"] + 1)},
                  single_difference_questions=sum(bool(q["counterexamples"]) for q in questions))
    return dict(report, digest=canonical_hash(report))


def markdown(report):
    names = {p: v["name"] for p, v in report["products"].items()}
    qs = report["questions"]
    goals = report["goals"]
    lines = ["# 无线鼠标开发题的目标页选择", "", "仅供团队核查。没有选定商家、获得许可、批准事实或封存试题。", "",
             f"原候选线索涉及 {report['initial_pages']} 页。按计划只选 {goals['target_pages']} 页，"
             f"共检查 {report['examined']} 种组合，{len(report['options'])} 种能为全部 {len(qs)} 道拟题找到同页候选依据。",
             "表中每个型号只用自己的页面。备查反例要求同页只差一个条件，其余条件逐一满足。"
             "它只表示待审的条件差异，是否足够相近仍需人工判断。缺档位、未知及冲突不算反证。", "",
             "## 还缺哪些依据", "",
             "按全部候选页统计，" + "，".join(f"{n} 个品牌有同页依据的题有 {count} 道"
                                            for n, count in report["brand_coverage"].items()) + "。"
             f"只有 {report['single_difference_questions']} 道找到仅一项不同的备查型号。"
             "优先补查同一问题在其他品牌上的证据，以及能明确核实差异的相近型号。", "",
             "## 需要另审的两道替代题", ""]
    for q in qs:
        if q["why"]:
            lines.extend([f"**{q['id']}**　{q['text']}", "", q["why"], ""])
    for number, option in enumerate(report["options"], 1):
        changes = [q["id"] for q in qs if q["initial"] != option["assignments"][q["id"]]]
        bal = option["balanced"]
        lines.extend([f"## 方案 {number}", "", "不作目标页的型号为" + "、".join(names[p] for p in option["not_target"])
                      + "。需要重新核对目标的题有 " + "、".join(changes) + "。", "",
                      "尽量少改目标时，各品牌目标页和题目数量为" + "，".join(
                          f"{b} {count} 页 {option['brand_questions'][b]} 题"
                          for b,count in option["brand_pages"].items()) + "。", "",
                      "在九页都至少用一次的前提下，各品牌可分配题数的范围为"
                      + "，".join(f"{b} {lo} 至 {hi} 题" for b, (lo, hi) in option["ranges"].items())
                      + "。各自上限不能同时达到。若优先缩小最多与最少题数的差距，需要重核 "
                      + str(bal["moves"]) + " 个目标，可分为"
                      + "，".join(f"{b} {n} 题" for b, n in bal["brand_questions"].items()) + "。", "",
                      "| 题号 | 少改目标时拟核查的型号 | 本页候选事实编号 | 有线索的品牌数 | 仅一项不同的型号 |",
                      "|---|---|---|---:|---|"])
        for q in qs:
            p = option["assignments"][q["id"]]
            ref = "、".join(q["matches"][p]["ids"])
            negatives = "、".join(names[i] for i in q["counterexamples"]) or "待找"
            lines.append(f"| {q['id']} | {names[p]} | {ref} | {len(q['brands'])} | {negatives} |")
        lines.extend(["", "若优先缩小题数差距，相对上表调整以下目标。", "",
                      "| 题号 | 拟改核型号 | 本页候选事实编号 |", "|---|---|---|"])
        for q in qs:
            p = bal["assignments"][q["id"]]
            if p != option["assignments"][q["id"]]:
                lines.append(f"| {q['id']} | {names[p]} | {'、'.join(q['matches'][p]['ids'])} |")
        lines.append("")
    lines.extend(["## 如何判读", "", "两道替代题改变了问题，须单独审核。原题、原七表和历史报告保留。"
                  "型号不作目标页也不代表该页已可用作背景。每页还需核对具体版本、地区、资料来源与权限。",
                  "", "各品牌的页数和题量不均衡。未选定三家，尚无一道具备三家已审证据和困难干扰项。"
                  "目标页的候选匹配不代表准入，不能据此开展正式生成。"
                  "另需独立封存 30 题，每家 10 题。不得把这些拟题或变体放入留出题库。", "",
                  "## 拟题原文", ""])
    for q in qs:
        lines += [f"- **{q['id']}**　{q['text']}"]
    return "\n".join(lines) + "\n"


def export(folder):
    report = build()
    folder.mkdir(exist_ok=False, parents=True)
    for filename, content in (("候选目标页核查.md", markdown(report)),
                              ("options.json", json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n")):
        with (folder/filename).open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new team-only local directory")
    args = parser.parse_args()
    result = export(args.out) if args.out else build()
    print(json.dumps(dict(digest=result["digest"], examined=result["examined"], options=len(result["options"]),
                          generation_allowed=False, approved=0, formal=0)))

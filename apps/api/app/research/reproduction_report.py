"""Human-readable T10 views of T08 estimates. Keep all denominators visible."""

from collections import Counter

from .evaluation import PRIMARY


STAGES = {
    "failed": "模拟请求失败", "retrieval_miss": "前十未命中目标页",
    "context_miss": "未送入目标页", "uncited": "送入但未引目标页",
    "no_support": "目标页未支持相关主张", "supported": "目标页支持相关主张",
}
NAMES = {"jia": "青铃小馆", "yi": "云芽面屋", "bing": "豆灯粥铺", None: "全部"}


def ratio(metric):
    if metric["estimate"] is None:
        return "NA"
    return f"{metric['numerator']}/{metric['denominator']}"


def _delta(pair):
    return "NA" if pair["difference_pp"] is None else f"{pair['difference_pp']:+.2f}"


def render(score, cases, summary, probe):
    lines = [
        "# 虚构餐饮样例的离线复算",
        "",
        "仅验证程序和分母。开发题、手写对照、摘录首句的模拟器及预写合成标注，均不计入正式实验。"
        "两份标签为测试副本，不提供人工一致性证据。没有发布网页。切勿从本例推断平台推荐效果。",
        "",
        f"共有 {probe['page_count']} 页、{probe['question_count']} 题。"
        f"A/A 排序一致 {probe['aa_matches']} 题。计划 {score['planned_n']} 个单元，"
        f"有效 {score['valid_n']} 个，含 {sum(c.get('refusal', 0) for c in cases)} 个明确拒答。"
        f"模型调用 {summary['model_calls']} 次，真实回答 {summary['actual_answer_count']} 条，"
        f"合成编辑及回答的模型计费 {score['resources']['cost_cny']:g} 元。未测量模型延迟。",
        "",
        "## 按商家和组别核对分母",
        "",
        "A 为原页，B 为手写改写，D 为按证据处理的副本。主指标要求回答引用实际送入的目标页，"
        "且该页支持至少一条与问题相关的主张。拒答保留在有效分母，失败仅退出受影响的指标。"
        "检索发生在模拟请求前，检索指标仍覆盖失败单元。",
        "",
        "|商家|组|有效/计划|前五命中|提及|正向推荐|事实准确|事实采纳|目标页引用|有支持的目标页引用|拒答|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for group in score["groups"]:
        name = NAMES[group["target_merchant_id"]]
        for arm, result in group["arms"].items():
            metrics = result["metrics"]
            values = [ratio(metrics[k]) for k in ("target_hit_at_5", "mention", "recommendation",
                      "fact_accuracy", "fact_adoption", "target_citation", PRIMARY, "refusal")]
            lines.append(f"|{name}|{arm}|{result['valid_n']}/{result['planned_n']}|" + "|".join(values) + "|")
    lines += [
        "",
        "事实准确按已判定的摘录句计数，依据仅为虚构设定。它不能反映问题是否答全。"
        "未预登记推荐题和事实采纳机会，零分母显示 NA。机器可读分子、分母、缺失原因和费用见 [metrics.json](metrics.json)。",
        "",
        "## 有支持的目标页引用配对差异",
        "",
        "同一题两侧都有效才算配对。差异以百分点表示，不做显著性推断。每家题数很少且不均衡。",
        "",
        "|商家|比较|配对题数|仅 D 缺失|仅对照缺失|均缺失|差异（百分点）|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for group in score["groups"]:
        for comparison, metrics in group["pairs"].items():
            pair = metrics[PRIMARY]
            lines.append(f"|{NAMES[group['target_merchant_id']]}|{comparison}|{pair['paired_n']}|"
                         f"{pair['missing_d_only']}|{pair['missing_baseline_only']}|{pair['missing_both']}|"
                         f"{_delta(pair)}|")
    groups = {}
    for row in cases:
        groups.setdefault(row["question_id"], {})[row["arm"]] = row
    lines += ["", "以下只列有效配对中主指标不同的题目。"]
    differences = 0
    for q, arms in sorted(groups.items()):
        d = arms["D"]
        for base in ("B", "A"):
            other = arms[base]
            if d["status"] == other["status"] == "succeeded" and d[PRIMARY] != other[PRIMARY]:
                differences += 1
                same = d["target_version_hash"] == arms["A"]["target_version_hash"]
                lines += ["", f"- {q}（{NAMES[d['target_merchant_id']]}）D 组 {d[PRIMARY]}，"
                         f"{base} 组 {other[PRIMARY]}。D 组{'沿用原文' if same else '修改过页面'}。"
                         + ("这项差异不能归因于 D 组改写。" if same else "")]
    if not differences:
        lines.append("没有主指标不同的配对题目。")
    lines += [
        "", "## 副本修改与反例", "",
        "修改判断来自[预写标签](inputs/edit_reviews.jsonl)。有效修改只指补齐指定缺口。"
        "普通改写也按相同的应改页面清单评分。[候选](proposals.jsonl)和[副本](variants.jsonl)保留原始依据。",
        "",
        "|组|错修/已改页|漏修/应改页|无支持/新增主张|误改/内部故障页|",
        "|---|---:|---:|---:|---:|",
    ]
    for arm in ("B", "D"):
        metrics = score["groups"][0]["arms"][arm]["diagnostics"]["metrics"]
        values = [ratio(metrics[k]) for k in ("wrong_repair", "missed_repair", "unsupported_claim",
                                               "internal_intervention")]
        lines.append(f"|{arm}|" + "|".join(values) + "|")
    lines.append("")
    for change in probe["changes"]:
        doc = change["document_id"]
        usable = [row for row in cases if row["target_document_id"] == doc
                  and row["arm"] == "D" and row["status"] == "succeeded"]
        lines.append(f"- {doc} 的 D 组动作是 {change['action']}，"
                     f"依据为 {change['reason']}，改动 {change['changed_blocks']} 个块。"
                     f"有效回答 {len(usable)} 条，其中有支持的目标页引用 {sum(r[PRIMARY] for r in usable)} 条。")
    counts = Counter(row["stage"] for row in cases)
    lines += ["", "## 失败与逐题追踪", "",
              "每单元只列首个未通过环节，故障优先。未命中包含刻意构造的干扰题。", "",
              "，".join(f"{label} {counts[stage]} 次" for stage, label in STAGES.items()) + "。", ""]
    for row in cases:
        if "reason" in row:
            lines.append(f"- 第 {row['ordinal']} 项 {row['question_id']}/{row['arm']}，"
                         f"{row['reason']}。保留失败，不补跑。")
    lines += [
        "",
        "用探针 ID 连接[逐题记录](cases.jsonl)、[检索](trial/audit.jsonl)、[实际请求及回答](trial/journal.jsonl)、"
        "[引用证据](evidence.jsonl)和[评分输入](results.jsonl)。正文偏移从零起、末端不含，按 NFKC 及空白归一化后的字符计算。",
        "",
        "|序号|题目|组|目标页|排名|送入的目标角标|所引页面|判定|探针 ID|",
        "|---:|---|---|---|---:|---|---|---|---|",
    ]
    for row in cases:
        cited = [l["document_id"] for c in row["claims"] for l in c["links"] if l["mapped"]]
        lines.append(f"|{row['ordinal']}|{row['question_id']} {row['question']}|{row['arm']}|"
                     f"{row['target_document_id']}|{row['target_rank'] or '—'}|"
                     f"{', '.join(row['actual_target_ids']) or '—'}|{', '.join(cited) or '—'}|"
                     f"{STAGES[row['stage']]}|{row['probe_id']}|")
    lines += ["", f"运行指纹 {summary['run_hash']}", "", f"评分数据指纹 {score['data_hash']}", ""]
    return "\n".join(lines)

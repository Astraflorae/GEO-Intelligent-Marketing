"""Supplement to T08 for a replayed T07 ledger. Never changes the primary endpoint.

T07 stores one label per (claim, source) pair in results. A repeated attached
marker for that pair cannot be counted again from these records. Unattached
markers retain their positions, so only those are counted by occurrence.
"""
from collections import Counter

from . import evaluation as ev


def _cell(case, row):
    ev._require(all(case[k] == row[k] for k in ("status", "target_merchant_id", "target_document_id", "usage")),
                "support case mismatch")
    rank, target = ev._retrieval(row, row["target_document_id"], row["target_version_hash"])
    ev._require(case["target_rank"] == rank, "support retrieval mismatch")
    if row["status"] != "succeeded":
        ev._require(row["status"] in ev.FAILURES and case["reason"] == row["reason"], "support failure mismatch")
        return None

    labels = [label for claim in row["claims"] for key, label in claim["citations"].items() if key in target]
    relevant = [label for claim in row["claims"] if claim["relevant"]
                for key, label in claim["citations"].items() if key in target]
    primary = "supported" in relevant
    orphans = row.get("unattached_markers", [])
    target_orphans = sum(m["citation_id"] in target for m in orphans)
    ev._require(all(label in ev.SUPPORT for label in labels)
                and case[ev.PRIMARY] == primary and case["target_citation"] == bool(labels)
                and case["support_unknown"] == ("unknown" in relevant and not primary)
                and case["refusal"] == row["refused"] and case.get("unattached_markers", 0) == len(orphans),
                "support labels mismatch")
    fully = all(label == "supported" for label in labels)
    return dict(primary=primary, all_supported=primary and fully and not target_orphans,
                target_citation=bool(labels), mixed="supported" in labels and not fully,
                unknown="unknown" in labels, refusal=row["refused"], labels=labels,
                unattached_markers=len(orphans), target_unattached_markers=target_orphans)


def _arm(rows, arm, reference):
    cells = [r[arm] for r in rows if r[arm] is not None]
    counts = {k + "_n": sum(c[k] for c in cells)
              for k in ("primary", "all_supported", "target_citation", "mixed", "unknown", "refusal")}
    labels = Counter(label for c in cells for label in c["labels"])
    metrics = reference["metrics"][ev.PRIMARY]
    ev._require(len(rows) == reference["planned_n"] and len(cells) == reference["valid_n"] == metrics["denominator"]
                and counts["primary_n"] == metrics["numerator"], "support arm mismatch")
    return dict(planned_n=len(rows), valid_n=len(cells), failed_n=len(rows) - len(cells), **counts,
                primary_only_n=counts["primary_n"] - counts["all_supported_n"],
                unattached_markers=sum(c["unattached_markers"] for c in cells),
                target_unattached_markers=sum(c["target_unattached_markers"] for c in cells),
                target_pairs={label: labels[label] for label in ev.SUPPORT})


def _compare(rows, base, reference):
    pairs = [(r["D"], r[base]) for r in rows if r["D"] is not None and r[base] is not None]
    n = len(pairs)
    ev._require(n == reference["paired_n"], "support paired count mismatch")

    def metric(key):
        shifts = [d[key] - b[key] for d, b in pairs]
        return dict(d_n=sum(d[key] for d, _ in pairs), baseline_n=sum(b[key] for _, b in pairs),
                    gains=shifts.count(1), losses=shifts.count(-1), ties=shifts.count(0),
                    difference_pp=100 * sum(shifts) / n if n else None)

    primary, strict = metric("primary"), metric("all_supported")
    ev._require(reference["d"] == ev._ratio(primary["d_n"], n)
                and reference["baseline"] == ev._ratio(primary["baseline_n"], n), "support paired rate mismatch")
    delta = (strict["d_n"] - strict["baseline_n"]) - (primary["d_n"] - primary["baseline_n"])
    return dict(paired_n=n, excluded_n=len(rows) - n, primary=primary, all_supported=strict,
                change_pp=100 * delta / n if n else None)


def describe(report, results, *, repairs=None):
    """Use the checked T08 report and the very same T07 results, not uploaded summaries.

    Passing the matching repair rows also verifies the complete T08 data hash.
    The summary exposes no row IDs, source text, adjudicator names or hashes.
    """
    cases = ev._index(report["cases"], "question_id", "arm")
    ledger = ev._index(results, "question_id", "arm")
    ev._require(report["scoring_version"] == ev.VERSION and report["primary"] == ev.PRIMARY
                and report["mode"] in ("controlled", "synthetic") and ev._digest(report["scope_hash"])
                and cases and cases.keys() == ledger.keys() and len(cases) == report["planned_n"]
                and sum(r["status"] == "succeeded" for r in results) == report["valid_n"],
                "support report mismatch")
    if repairs is not None:
        edits = ev._index(repairs, "target_document_id", "arm")
        ev._require(report["data_hash"] == ev.canonical_hash(
            [[table[k] for k in sorted(table)] for table in (ledger, edits)]), "support data hash mismatch")
    by_question, owners = {}, {}
    for (q, arm), row in ledger.items():
        owner = (row["target_merchant_id"], row["target_document_id"])
        ev._require(row["scope_hash"] == report["scope_hash"] and owners.setdefault(q, owner) == owner,
                    "support scope mismatch")
        if report["mode"] == "controlled":
            ev._require(row.get("synthetic") is False and row.get("split") == "holdout",
                        "support holdout mismatch")
        else:
            ev._require(row.get("synthetic", True) is True, "support synthetic mismatch")
        by_question.setdefault(q, {})[arm] = _cell(cases[q, arm], row)
    ev._require(all(set(r) == set(ev.ARMS) for r in by_question.values()), "support arm coverage mismatch")
    merchants = [None, *sorted({owner[0] for owner in owners.values()})]
    ev._require([g["target_merchant_id"] for g in report["groups"]] == merchants, "support groups mismatch")
    groups = []
    for index, reference in enumerate(report["groups"]):
        rows = [r for q, r in by_question.items() if index == 0 or owners[q][0] == merchants[index]]
        arms = {a: _arm(rows, a, reference["arms"][a]) for a in ev.ARMS}
        comparisons = {"D-" + b: _compare(rows, b, reference["pairs"]["D-" + b][ev.PRIMARY]) for b in ("B", "A")}
        groups.append(dict(merchant_index=index, arms=arms, comparisons=comparisons))
    return dict(version="target-support-1", mode=report["mode"], planned_n=report["planned_n"],
                valid_n=report["valid_n"], groups=groups)


def _pp(value):
    return "—" if value is None else f"{value:+.2f}"


def markdown(result):
    """Render counts from describe(). Keep raw data and merchant identities out."""
    mode = "合成练习，不能用于估计实际效果" if result["mode"] == "synthetic" else "受控记录，须另核实授权与审核"
    lines = ["# 目标页引用的逐项支持核查", "", f"**{mode}**。有效回答 {result['valid_n']}/{result['planned_n']}。",
             "", "A 为原文，B 为普通改写，D 为选择性修改。主指标要求实际入模的目标页充分支持至少一条相关主张。"
             "辅助指标在此基础上要求所有引用该页的主张均获充分支持，且没有指向该页的孤立角标。"
             "两者分母都是成功回答数，含拒答。零分母时无法估计比例。",
             "", "混合指同一回答中目标页同时有充分和未达充分的判定。待定指至少一项标为未知，可能与混合重叠。"
             "孤立角标按出现次数计算，均不贡献支持。主张与来源按配对计数，同一主张重复标同一来源只算一对。",
             "", "差值按 D 减对照组计算，单位为百分点。两种口径均只看双方都成功的同一批题。"
             "变化为辅助差值减主差值。空配对用“—”表示。商家按主报告顺序编号。"]
    for group in result["groups"]:
        index = group["merchant_index"]
        heading = f"商家 {index}" if index else "全部商家"
        lines += ["", "## " + heading, "", "| 组 | 计划 | 成功 | 失败 | 拒答 | 挂接目标页 | 主指标 | 辅助指标 | 仅主指标 | 混合 | 待定 |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for a in ev.ARMS:
            arm = group["arms"][a]
            values = [arm[k + "_n"] for k in ("planned", "valid", "failed", "refusal", "target_citation",
                                              "primary", "all_supported", "primary_only", "mixed", "unknown")]
            lines.append(f"| {a} | " + " | ".join(map(str, values)) + " |")
        lines += ["", "| 组 | 目标页主张与来源对数 | 充分 | 部分 | 无支持 | 矛盾 | 未知 | 全部孤立角标 | 其中指向目标页 |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for a in ev.ARMS:
            arm = group["arms"][a]
            pairs = arm["target_pairs"]
            values = [sum(pairs.values()), *(pairs[k] for k in ev.SUPPORT),
                      arm["unattached_markers"], arm["target_unattached_markers"]]
            lines.append(f"| {a} | " + " | ".join(map(str, values)) + " |")
        lines += ["", "| 比较 | 口径 | 配对 | 未配对 | D 达标 | 对照达标 | 改善 | 退步 | 不变 | 差值 | 变化 |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for key in ("D-B", "D-A"):
            comp = group["comparisons"][key]
            for field, title in (("primary", "主指标"), ("all_supported", "辅助指标")):
                row = comp[field]
                change = _pp(comp["change_pp"]) if field == "all_supported" else ""
                lines.append(f"| {key} | {title} | {comp['paired_n']} | {comp['excluded_n']} | {row['d_n']} | "
                             f"{row['baseline_n']} | {row['gains']} | {row['losses']} | {row['ties']} | "
                             f"{_pp(row['difference_pp'])} | {change} |")
    return "\n".join(lines) + "\n"

"""Offline T08 runner. Keeps detailed case records out of the console."""

import argparse
import csv
import io
import json
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import evaluation, sensitivity
from app.research.evaluation_io import read_json, read_jsonl


def write_csv(stream, report):
    columns = (
        "mode", "target_merchant_id", "arm", "section", "metric_id",
        "numerator", "denominator", "estimate", "planned_n", "valid_n", "coverage",
        "missing_by_reason", "lower", "upper", "unjudged_claims", "paired_n", "d",
        "baseline", "d_denominator", "baseline_denominator", "difference_pp", "relative_percent",
        "direction", "missing_d_only", "missing_baseline_only", "missing_both",
        "scoring_version", "scope_hash", "data_hash",
    )
    writer = csv.DictWriter(stream, columns)
    writer.writeheader()
    for group in report["groups"]:
        merchant = group["target_merchant_id"] or ""
        if merchant.startswith(("=", "+", "-", "@")):
            merchant = "'" + merchant  # Avoid formula parsing in a spreadsheet.
        base = {field: report[field] for field in ("mode", "scoring_version", "scope_hash", "data_hash")}
        base["target_merchant_id"] = merchant
        for arm, summary in group["arms"].items():
            for section, metrics in (("answers", summary["metrics"]), ("repairs", summary["diagnostics"]["metrics"])):
                for metric in metrics.values():
                    missing = json.dumps(metric["missing_by_reason"], ensure_ascii=False, sort_keys=True)
                    writer.writerow({**base, **metric, "arm": arm, "section": section, "missing_by_reason": missing})
            for key, resources in summary["resources"].items():
                for name, value in resources.items():
                    writer.writerow({**base, "arm": arm, "section": "resources_" + key,
                                     "metric_id": name, "estimate": value})
        for comparison, metrics in group["pairs"].items():
            for name, values in metrics.items():
                writer.writerow({**base, "arm": comparison, "section": "paired", "metric_id": name, **values})


def _candidates(report):
    lines = ["## 编辑候选的处理结果", "", "B 为普通改写，D 为 DE-GEO。未应用包含主动保留、人工驳回和生成失败等情况。"
             "各类数量按目标页统计，与回答数分开。具体失败原因见 evaluation.json 中的 candidate_outcomes。",
             "", "| 范围 | 组 | 计划 | 已用 | 未用 | 人工驳回 | 主动跳过 | 拦截 | 生成失败 | 模型拒绝 | 取消 | 中断 |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for i, group in enumerate(report["groups"]):
        label = f"商家 {i}" if i else "全部"
        for arm in ("B", "D"):
            outcomes = group["arms"][arm]["diagnostics"]["candidate_outcomes"]
            row = [outcomes[k] for k in ("slots", "applied", "not_applied", "human_rejected")]
            row.extend(outcomes["status_counts"].get(k, 0)
                       for k in ("skipped", "blocked", "failed", "refused", "cancelled", "incomplete"))
            lines.append(f"| {label} | {arm} | " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines) + "\n"


def artifacts(report):
    """Render the four T08 files from a single in-memory evaluation."""
    def pretty(data):
        return json.dumps(data, allow_nan=False, ensure_ascii=False, sort_keys=True, indent=2) + "\n"

    analysis = sensitivity.describe(report)
    summary = sensitivity.markdown(analysis)
    if report["mode"] == "controlled":
        summary += "\n" + _candidates(report)
    csv_data = io.StringIO(newline="")
    write_csv(csv_data, report)
    return {"evaluation.json": pretty(report), "sensitivity.json": pretty(analysis),
            "sensitivity.md": summary, "metrics.csv": "\ufeff" + csv_data.getvalue()}


def main():
    parser = argparse.ArgumentParser(description="Score a complete, adjudicated A/B/D ledger offline.")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--repairs", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True, help="new private directory, never overwrites")
    args = parser.parse_args()
    try:
        plan = read_json(args.plan)
        report = evaluation.evaluate(plan, read_jsonl(args.results), read_jsonl(args.repairs))
        products = artifacts(report)
        args.out_dir.mkdir(parents=True, exist_ok=False)
        for name, content in products.items():
            with (args.out_dir / name).open("x", encoding="utf-8", newline="") as stream:
                stream.write(content)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: report[key] for key in ("mode", "planned_n", "valid_n", "scope_hash", "data_hash")}))


if __name__ == "__main__":
    main()

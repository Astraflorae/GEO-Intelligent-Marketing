"""Offline T08 runner. Keeps detailed case records out of the console."""

import argparse
import csv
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
        data = json.dumps(report, allow_nan=False, ensure_ascii=False, sort_keys=True, indent=2)
        analysis = sensitivity.describe(report)
        bounds = json.dumps(analysis, allow_nan=False, ensure_ascii=False, sort_keys=True, indent=2)
        summary = sensitivity.markdown(analysis)
        args.out_dir.mkdir(parents=True, exist_ok=False)
        (args.out_dir / "evaluation.json").write_text(data + "\n", encoding="utf-8")
        (args.out_dir / "sensitivity.json").write_text(bounds + "\n", encoding="utf-8")
        (args.out_dir / "sensitivity.md").write_text(summary, encoding="utf-8")
        with (args.out_dir / "metrics.csv").open("x", encoding="utf-8-sig", newline="") as stream:
            write_csv(stream, report)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: report[key] for key in ("mode", "planned_n", "valid_n", "scope_hash", "data_hash")}))


if __name__ == "__main__":
    main()

"""Recompute the published open-summary study locally, without a model or network."""
import argparse
import csv
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import case_order as study, case_order_report as report
from app.research import case_order_reading as reading, case_order_view as view
from app.research.evaluation_io import read_json

BASE = study.qa.BASE / "order"
RELEASE = "6658717c7c0631966a340acd417aad7e746c8a078ecd0b609b848fd6761dd26b"


def table(stats):
    stream = io.StringIO(newline="")
    header = ("case_id", "round", "question", "contrast", "planned", "valid", "gain", "loss", "both",
              "neither", "difference_pp", "answer_changed", "left_missing", "right_missing", "both_missing")
    writer = csv.DictWriter(stream, header, extrasaction="ignore")
    writer.writeheader()
    for case_id, detail in stats["cases"].items():
        for trial in ("mixed", "uniform"):
            for kind, values in detail[trial].items():
                for axis, metrics in values["pairs"].items():
                    if metrics is not None:
                        writer.writerow(dict(case_id=case_id, round=trial, question=kind, contrast=axis, **metrics))
        writer.writerow(dict(case_id=case_id, round="uniform-minus-mixed", question="all",
                             contrast="punctuation", **detail["punctuation"]))
    return "\ufeff" + stream.getvalue()


def compute(packets, readers):
    data = report.data(*packets)
    stats = report.summary(data)
    judgment = reading.review(packets, data, readers)
    stats["developer_checks"] = judgment
    for cell, record in zip(data["cells"], judgment["cells"], strict=True):
        cell["reading"] = {k: record[k] for k in ("id", "a", "b", "state")}
    return stats, data


def replay():
    packets = [read_json(BASE / (name + ".json")) for name in ("mixed", "uniform")]
    readers = [read_json(BASE / f"reader-{name}.json") for name in ("a", "b")]
    study.qa.require(study.digest([packets, readers]) == RELEASE, "changed release inputs")
    stats, data = compute(packets, readers)
    study.qa.require(study.digest(stats) == study.digest(read_json(BASE / "summary.json")), "summary drift")
    return stats, data


def export(folder, stats, data):
    content = {"见引-位置与角标复测.html": view.render(data),
               "summary.json": json.dumps(stats, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
               "contrasts.csv": table(stats)}
    folder.mkdir(parents=True, exist_ok=False)
    for key, text in content.items():
        with (folder / key).open("xb") as out:
            out.write(text.encode("utf8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new folder for a standalone HTML reader, CSV and summary")
    args = parser.parse_args()
    metrics, bundle = replay()
    if args.out:
        export(args.out, metrics, bundle)
    print(json.dumps(dict(verified=True, cells=len(bundle["cells"]), release=RELEASE, formal_answers=0,
                          distinct_bodies=metrics["developer_checks"]["distinct"],
                          discrepancies=len(metrics["developer_checks"]["disputed_ids"]))))

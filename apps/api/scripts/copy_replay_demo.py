"""Export or recheck read-only synthetic copy archives, without database or external services."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import review

EXAMPLES = {
    "01-餐椅补充": ("jia-family", "accept"),
    "02-蓝牙补充后撤销": ("wood-bluetooth", "undo"),
    "03-外设说明驳回": ("wood-receiver", "reject"),
    "04-检索故障保留原文": ("yi-menu", "internal_fix"),
    "05-原文已有说明": ("bing-order", "noop"),
    "06-时段冲突暂缓": ("sun-hours-conflict", "abstain"),
}


def check(value, message):
    if not value:
        raise ValueError(message)


def example(material, action):
    preview = review.preview(material)
    check(preview["proposal"]["synthetic"], "exercise must be synthetic")
    bundle = dict(material=material.model_dump())
    if preview["proposal"]["action"] != "edit":
        check(preview["proposal"]["action"] == action, "unexpected decision")
        return dict(bundle, preview=preview)
    kwargs = dict(material=material, preview_id=preview["preview_id"], reviewer="synthetic-demo")
    first = review.decide(review.Decision(**kwargs, action="reject" if action == "reject" else "accept"))
    receipt = first.pop("acceptance_receipt")
    records = [first]
    if action == "undo":
        second = review.decide(review.Decision(**kwargs, action="undo", acceptance_receipt=receipt,
                                               candidate_hash=first["after"]["hash"],
                                               candidate_text=first["after"]["text"]))
        second.pop("acceptance_receipt")
        records.append(second)
    return dict(bundle, records=records)


def exercise(folder, generate=False):
    materials = {m.page["document_id"]: m for m in review.samples(extended=True)}
    if generate:
        folder.mkdir(parents=True, exist_ok=False)
    for stem, (key, operation) in EXAMPLES.items():
        path = folder / (stem + ".json")
        if generate:
            bundle = example(materials[key], operation)
            path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")
        raw = path.read_text(encoding="utf8")
        check("acceptance_receipt" not in raw, "unexpected private field")
        bundle = review.Replay.model_validate_json(raw)
        check(bundle.material == materials[key], "wrong sample")
        report = review.replay(bundle)
        check(not report["can_undo"] and report["preview"]["proposal"]["synthetic"], "unexpected authority")
        records = report["records"]
        actual = records[-1]["operation"] if records else report["preview"]["proposal"]["action"]
        check(actual == operation, "unexpected operation")
        print(key, actual, report["mode"], len(report["checks"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    exercise(args.output or args.verify, generate=args.output is not None)

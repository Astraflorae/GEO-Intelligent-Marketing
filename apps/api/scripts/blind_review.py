"""Prepare, validate and reconcile two independent offline dining answer reviews."""

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import blind, blind_form
from app.research.blind import canonical_hash, require
from app.research.evaluation_io import read_json


def _read(path):
    require(path.suffix.lower() == ".json" and path.is_file() and path.stat().st_size <= 12_000_000,
            "请选择有效的本地 JSON 文件")
    return read_json(path)


def _write(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _save(path, content):
    _write(path, json.dumps({"sha256": canonical_hash(content), "content": content},
                            ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def _load(path):
    saved = _read(path)
    require(saved["sha256"] == canonical_hash(saved["content"]), "私有记录发生变化")
    return saved["content"]


def _packet_html(data, plans):
    return [blind_form.render(blind.project(data, plan)) for plan in plans]


def prepare(folder, data):
    plans = blind.assignments(data)
    blind.check_allocations(data, plans)
    pages = _packet_html(data, plans)
    folder.mkdir(parents=True, exist_ok=False)
    private = folder / "private"
    private.mkdir()
    _save(private / "assignment.json", {"source": canonical_hash(data), "plans": plans})
    for i, page in enumerate(pages, 1):
        _write(folder / f"review-{i}.html", page)
    return verify(folder, data)


def _plans(folder, data):
    record = _load(folder / "private/assignment.json")
    require(record["source"] == canonical_hash(data), "任务不属于这批原始回答")
    plans = record["plans"]
    blind.check_allocations(data, plans)
    for i, page in enumerate(_packet_html(data, plans), 1):
        require((folder / f"review-{i}.html").read_bytes() == page.encode(), f"第 {i} 份任务内容已变动")
    return plans


def verify(folder, data):
    plans = _plans(folder, data)
    return {"folder": str(folder), "verified_forms": len(plans), "tasks_per_form": len(data["items"]),
            "source_passages": len(data["texts"]),
            "citation_links_per_form": sum(len(r["public"]["references"]) for r in data["items"])}


def check(folder, data, file):
    sheet = _read(file)
    for plan in _plans(folder, data):
        packet = blind.project(data, plan)
        if isinstance(sheet, dict) and sheet.get("ticket") == packet["ticket"]:
            review = blind.validate_sheet(sheet, plan, packet)
            return {"valid_rows": len(review), "identity_verified": False}
    raise ValueError("未匹配到本轮问卷")


def compare(folder, data, files):
    plans = _plans(folder, data)
    sheets = [_read(f) for f in files]
    pair = blind.import_pair(data, plans, sheets)
    disputed = blind.disputes(pair)
    plan = blind.allocation(data, disputed, adjudicate=True) if disputed else None
    stats = {"disputed": len(disputed), "n": len(pair[0]), "agreement": blind.agreement(pair)}
    output = folder / "comparison"
    output.mkdir(exist_ok=False)
    private = output / "private"
    private.mkdir()
    _save(private / "initial.json", {
        "sheets": sheets, "stats": stats, "plan": plan, "disputes": disputed, "plans_sha256": canonical_hash(plans),
    })
    if plan:
        _write(output / "adjudicate.html", blind_form.render(blind.project(data, plan, pair)))
    return stats


def _resolved(folder, data, third):
    plans = _plans(folder, data)
    output = folder / "comparison"
    record = _load(output / "private/initial.json")
    require(record["plans_sha256"] == canonical_hash(plans), "初审分配有变化")
    sheets, plan = record["sheets"], record["plan"]
    pair = blind.import_pair(data, plans, sheets)
    require(record["disputes"] == blind.disputes(pair) and record["stats"]["agreement"] == blind.agreement(pair),
            "初审分歧或一致性记录不符")
    if plan:
        form = blind_form.render(blind.project(data, plan, pair))
        require((output / "adjudicate.html").read_bytes() == form.encode(), "仲裁任务已变动")
    merged = blind.adjudicate(data, pair, plan, third, [sheet["reviewer"] for sheet in sheets])
    summary = blind.summarize(data, merged)
    return {
        "input_sha256": canonical_hash(record), "adjudication": third, "pre_adjudication": record["stats"],
        "scope": "synthetic_dining_development", "participant_identity_verified_by_program": False,
        "labels": [{"qid": item["qid"], "method": item["method"], "label": merged[i],
                    "adjudicated": i in record["disputes"]} for i, item in enumerate(data["items"])],
        "summary": summary,
    }


def finalize(folder, data, file):
    # Only the coordinator receives this file. Keep every individual opinion for a later audit.
    final = _resolved(folder, data, _read(file) if file is not None else None)
    _save(folder / "comparison/private/final.json", final)
    return final["summary"]


def replay(folder, data):
    saved = _load(folder / "comparison/private/final.json")
    actual = _resolved(folder, data, saved["adjudication"])
    require(canonical_hash(saved) == canonical_hash(actual), "逐项裁决或汇总与复算结果不符")
    return actual["summary"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", help="optional new private subfolder name")
    cmd = parser.add_subparsers(dest="command", required=True)
    cmd.add_parser("prepare")
    cmd.add_parser("verify")
    cmd.add_parser("replay")
    cmd.add_parser("check").add_argument("file", type=Path)
    cmd.add_parser("compare").add_argument("files", type=Path, nargs=2)
    cmd.add_parser("finalize").add_argument("file", type=Path, nargs="?")
    args = parser.parse_args()
    folder = ROOT / ".local/goal/blind"
    if args.batch is not None:
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", args.batch):
            parser.error("批次名仅允许 1–48 位字母、数字、下划线或短横线")
        folder /= "batch-" + args.batch
    try:
        for path in (folder, folder / "private", folder / "comparison", folder / "comparison/private"):
            require(path.resolve() == path, "工作目录不能是符号链接或目录联接")
        data = blind.source()
        if args.command == "prepare":
            output = prepare(folder, data)
        elif args.command == "verify":
            output = verify(folder, data)
        elif args.command == "check":
            output = check(folder, data, args.file)
        elif args.command == "compare":
            output = compare(folder, data, args.files)
        elif args.command == "replay":
            output = replay(folder, data)
        else:
            output = finalize(folder, data, args.file)
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except FileExistsError:
        parser.error("目标已存在，请保留原始记录。新轮次请用 --batch 指定新名称。")
    except (KeyError, TypeError, OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

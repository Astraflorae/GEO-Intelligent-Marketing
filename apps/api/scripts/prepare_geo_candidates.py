"""Prepare offline edit requests or import responses for human review. No provider calls."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import candidates as edits
from app.research.evaluation_io import read_json, read_jsonl


def demo_batch():
    base = ROOT / "research/fixtures"
    docs = [d for d in read_jsonl(base / "bm25/documents.jsonl") if d["role"] == "target"]
    cases = read_json(base / "patches/cases.json")
    # Also pre-register B's scope on pages where D may decline to intervene.
    extra = {"yi-menu": "门前有斜坡，迎宾区可存放婴儿车。", "bing-order": "大米粥和小米粥均可选择无糖。"}
    for case in cases:
        key = case["document_id"]
        if key in extra:
            case["anchor"] = {"block_id": key + "-service", "text": extra[key]}
    limits = edits.Budget("offline-synthetic", 1024, 128, 48, 0)
    return edits.prepare(docs, cases, limits, synthetic=True)


def demo_responses(batch):
    """Prewritten test inputs. No actual generation, labels, or approvals."""
    if batch["synthetic"] is not True:
        raise ValueError("synthetic inputs only")
    samples = {
        ("jia-family", "B"): "可为到店的小朋友提供高脚椅。",
        ("bing-order", "B"): "大米粥和小米粥都能选无糖款。",
        ("yi-menu", "B"): None,
        ("jia-family", "D"): "到店可借用小朋友的高脚椅。周末儿童餐椅数量为6把。",
    }
    rows = []
    for slot in batch["ledger"]:
        if not slot["request_id"]:
            continue
        text = samples[slot["document_id"], slot["arm"]]
        row = {"request_id": slot["request_id"], "model_id": "offline-synthetic", "synthetic": True,
               "calls": 1, "usage": {"input_tokens": 0, "output_tokens": 0, "cost_cny": 0, "latency_ms": None}}
        if text:
            facts = [slot["evidence"]["fact_id"]] if slot["arm"] == "D" else []
            row.update(status="succeeded", replacement=text, fact_ids=facts)
        else:
            row.update(status="refused", reason="synthetic_refusal")
        rows.append(row)
    return rows


def _write(folder, files, summary):
    folder = folder.resolve()
    if not any(ROOT / name in folder.parents for name in (".local/goal", "research/local")):
        raise ValueError("choose a new private directory under .local/goal or research/local")
    contents = {name + ".jsonl": "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                                          for row in rows) for name, rows in files.items()}
    contents["summary.json"] = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    if any(re.search(r"(?i)(?:sk-|github_pat_|ghp_)[\w-]{16,}|Bearer\s+\S{10,}|PRIVATE KEY-----"
                     r'|"(?:api[_-]?key|secret|headers|authorization|access[_-]?token)"\s*:', value)
           for value in contents.values()):
        raise ValueError("possible credentials; no export written")
    folder.mkdir(parents=True, exist_ok=False)
    for name, value in contents.items():
        with (folder / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, help="approved offline batch; omit for synthetic example")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--responses", type=Path, help="private JSONL file with one result per request")
    parser.add_argument("--batch-id", help="frozen export ID required for offline response import")
    parser.add_argument("--reviews", type=Path, help="optional explicit decisions for pending edits only")
    parser.add_argument("--replay", action="store_true", help="import prewritten synthetic test outputs")
    args = parser.parse_args()
    if args.replay and (args.inputs or args.responses or args.batch_id):
        parser.error("replay cannot be mixed with external inputs")
    if bool(args.responses) != bool(args.batch_id):
        parser.error("pair --responses with --batch-id")
    if args.reviews and not (args.responses or args.replay):
        parser.error("reviews require imported responses")
    try:
        if args.inputs:
            data = read_json(args.inputs)
            if data.get("mode") != "controlled":
                raise ValueError("external inputs require offline authorization")
            batch = edits.prepare(data["documents"], data["cases"], edits.Budget(**data["budget"]),
                                  approval=data.get("approval"))
        else:
            batch = demo_batch()
        summary = {k: batch[k] for k in ("synthetic", "batch_id", "scope_hash", "approval_hash")}
        summary.update(slots=len(batch["ledger"]), model_calls_by_tool=0, applied=0,
                       requests={group: len(rows) for group, rows in batch["requests"].items()})
        files = {"originals": batch["originals"], "ledger": batch["ledger"]}
        if args.responses or args.replay:
            if not args.replay and args.batch_id != batch["batch_id"]:
                raise ValueError("batch changed since export")
            rows = demo_responses(batch) if args.replay else read_jsonl(args.responses)
            pending = edits.import_responses(batch, rows)
            files.update(responses=rows, candidates=pending)
            summary["outcomes"] = dict(Counter(c["status"] for c in pending))
            if args.reviews:
                files["reviews"] = edits.record_reviews(pending, read_jsonl(args.reviews))
                summary["decisions"] = len(files["reviews"])
        else:
            files.update(requests_B=batch["requests"]["B"], requests_D=batch["requests"]["D"])
        _write(args.out_dir, files, summary)
        print(json.dumps(summary, indent=2))
    except (KeyError, ValueError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

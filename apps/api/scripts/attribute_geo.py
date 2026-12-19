"""T07 offline task export or independent review reconciliation."""

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution
from app.research.evaluation_io import read_json, read_jsonl


def demo_probe():
    """Replay one fictional question through T03 with its original A/B/D views."""
    from app.research.bm25_probe import run_probe
    inputs = ROOT / "research/fixtures/bm25"
    docs = read_jsonl(inputs / "documents.jsonl")
    questions = [q for q in read_jsonl(inputs / "queries_dev.jsonl") if q["question_id"] == "q1"]
    variants = [v for v in read_jsonl(inputs / "variants.jsonl") if v["document_id"] == "jia-family"]
    return run_probe(docs, questions, variants, {}, synthetic=True)


def _write_rows(path, records):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="replay only the synthetic engineering example")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--contexts", type=Path)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--reviews", type=Path, help="omit to export blind tasks only")
    parser.add_argument("--out-dir", type=Path, required=True, help="new private directory, never overwrites")
    args = parser.parse_args()
    paths = (args.plan, args.audit, args.contexts, args.answers)
    if args.demo and (any(paths) or args.reviews):
        parser.error("--demo does not accept other input files")
    if not args.demo and not all(paths):
        parser.error("supply --plan, --audit, --contexts and --answers or use --demo")
    try:
        if args.demo:
            fixture = ROOT / "research/fixtures/attribution"
            probe = demo_probe()
            inputs = (read_json(fixture / "plan.json"), probe.audit, probe.contexts, read_jsonl(fixture / "answers.jsonl"))
            reviews = read_jsonl(fixture / "reviews.jsonl")
        else:
            inputs = (read_json(args.plan), read_jsonl(args.audit), read_jsonl(args.contexts), read_jsonl(args.answers))
            reviews = read_jsonl(args.reviews) if args.reviews else None
        if reviews is None:
            tasks = attribution.build_review_tasks(*inputs)
            files = {"review_tasks": tasks}
            summary = {"stage": "awaiting_review", "mode": inputs[0]["mode"], "tasks_n": len(tasks)}
        else:
            report = attribution.adjudicate(*inputs, reviews)
            summary = report.pop("summary")
            files = report
        args.out_dir.mkdir(parents=True, exist_ok=False)
        for name, records in files.items():
            _write_rows(args.out_dir / (name + ".jsonl"), records)
        with (args.out_dir / "summary.json").open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, allow_nan=False, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(json.dumps(summary))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

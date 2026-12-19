import argparse
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "apps/api/app/research" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dataset_arguments(parser):
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--manifest", type=Path, help="default: DATASET/manifest.json")
    parser.add_argument("--holdout", type=Path, help="private reviewed JSONL, requires --seal")
    parser.add_argument("--seal", type=Path, help="independently created seal metadata, requires --holdout")


def read_questions(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_new(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def inspect_inputs(args, dataset, manifest):
    tables = dataset.load_dataset(args.dataset)
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    manifest.preparation_metadata(config)
    if bool(args.holdout) != bool(args.seal):
        raise ValueError("provide both --holdout and --seal, or neither")
    questions, seal = [], None
    if args.holdout:
        questions = read_questions(args.holdout)
        seal = json.loads(args.seal.read_text(encoding="utf-8-sig"))
        expected = dataset.seal_holdout(questions, tables, seal.get("reviewer_id"))
        expected["dataset_hash"] = manifest.dataset_hash(tables)
        expected["records_hash"] = manifest.canonical_hash(tables)
        if manifest.canonical_hash(seal) != manifest.canonical_hash(expected):
            raise ValueError("seal does not match this holdout and dataset")
    result = dataset.validate_dataset(tables, questions)
    if len(tables["queries_dev"]) != config["goals"].get("dev_questions"):
        result["blockers"].append(("dev_count_differs_from_plan", "check preregistered development count"))
        result["research_ready"] = False
    return tables, config, seal, result


def main():
    parser = argparse.ArgumentParser(description="Offline dataset validation without application or database imports")
    dataset_arguments(parser)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()
    dataset, manifest = load_module("dataset"), load_module("manifest")
    tables, config, seal, result = inspect_inputs(args, dataset, manifest)
    saved = json.loads((args.manifest or args.dataset / "manifest.json").read_text(encoding="utf-8-sig"))
    baseline = manifest.current_baseline(args.repo)
    worktree_hash = manifest.snapshot_worktree(args.repo)["hash"]
    result["manifest_errors"] = [] if manifest.validate_manifest(saved, tables, config, baseline) else ["manifest_invalid"]
    if saved.get("question_bank") != seal:
        result["manifest_errors"].append("seal_mismatch")
    if saved.get("approved_counts") != result.get("approved_counts"):
        result["manifest_errors"].append("approved_counts_mismatch")
    if not isinstance(saved.get("worktree"), dict) or saved["worktree"].get("hash") != worktree_hash:
        result["manifest_errors"].append("worktree_changed")
    if result["manifest_errors"]:
        result["research_ready"] = False
    result["blocker_counts"] = dict(sorted(Counter(code for code, _ in result["blockers"]).items()))
    result["inputs"] = {"baseline": baseline, "worktree_hash": worktree_hash,
                        "dataset_hash": manifest.dataset_hash(tables), "records_hash": manifest.canonical_hash(tables),
                        "config_hash": manifest.config_hash(config),
                        "holdout_sealed": bool(seal), "actual_answers": config["actual_answer_count"]}
    if args.report:
        write_new(args.report, result)
    print(json.dumps({"structurally_valid": result["structurally_valid"], "research_ready": result["research_ready"],
                      "errors": len(result["errors"]), "blockers": len(result["blockers"]),
                      "manifest_errors": result["manifest_errors"], "counts": result["counts"],
                      "approved_counts": result.get("approved_counts"), "inputs": result["inputs"]}, ensure_ascii=False, indent=2))
    return int(bool(result["errors"] or result["manifest_errors"] or (args.require_ready and not result["research_ready"])))


if __name__ == "__main__":
    sys.exit(main())

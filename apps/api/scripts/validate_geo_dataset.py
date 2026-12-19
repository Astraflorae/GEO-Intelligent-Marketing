import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "apps/api/app/research" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description="Offline dataset validation without application or database imports")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()
    dataset, manifest = load_module("dataset"), load_module("manifest")
    tables = dataset.load_dataset(args.dataset)
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    result = dataset.validate_dataset(tables)
    saved = json.loads((args.dataset / "manifest.json").read_text(encoding="utf-8-sig"))
    result["manifest_errors"] = [] if manifest.validate_manifest(saved, tables, config) else ["manifest_invalid"]
    if saved.get("worktree", {}).get("hash") != manifest.snapshot_worktree(args.repo)["hash"]:
        result["manifest_errors"].append("worktree_changed")
    if args.report:
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"structurally_valid": result["structurally_valid"], "research_ready": result["research_ready"],
                      "errors": len(result["errors"]), "blockers": len(result["blockers"]),
                      "manifest_errors": result["manifest_errors"], "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return int(bool(result["errors"] or result["manifest_errors"] or (args.require_ready and not result["research_ready"])))


if __name__ == "__main__":
    sys.exit(main())

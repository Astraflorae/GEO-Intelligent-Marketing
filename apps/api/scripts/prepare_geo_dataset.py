import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import importlib.util

SPEC = importlib.util.spec_from_file_location("validate_geo_dataset", Path(__file__).with_name("validate_geo_dataset.py"))
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)
load_module = VALIDATOR.load_module


def main():
    parser = argparse.ArgumentParser(description="Build an offline preparing manifest")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args()
    dataset, manifest = load_module("dataset"), load_module("manifest")
    tables = dataset.load_dataset(args.dataset)
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    baseline = subprocess.check_output(["git", "-C", str(args.repo), "rev-parse", "HEAD"], text=True).strip()
    saved = manifest.build_manifest(tables, config, baseline, datetime.now(timezone.utc).isoformat())
    saved["worktree"] = manifest.snapshot_worktree(args.repo)
    saved["dataset_version"] = config["dataset_version"]
    saved["safety"] = {key: config[key] for key in ("budget_approved", "generation_enabled", "external_monitoring_enabled", "actual_answer_count")}
    if not manifest.validate_manifest(saved, tables, config, baseline):
        raise ValueError("generated manifest failed validation")
    (args.dataset / "manifest.json").write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"dataset_hash": saved["dataset_hash"], "config_hash": saved["config_hash"], "worktree_hash": saved["worktree"]["hash"], "counts": saved["counts"]}, indent=2))


if __name__ == "__main__":
    main()

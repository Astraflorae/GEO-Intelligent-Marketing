import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import importlib.util

SPEC = importlib.util.spec_from_file_location("validate_geo_dataset", Path(__file__).with_name("validate_geo_dataset.py"))
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)
load_module = VALIDATOR.load_module


def main():
    parser = argparse.ArgumentParser(description="Build an offline preparing manifest")
    VALIDATOR.dataset_arguments(parser)
    args = parser.parse_args()
    dataset, manifest = load_module("dataset"), load_module("manifest")
    tables, config, seal, result = VALIDATOR.inspect_inputs(args, dataset, manifest)
    if result["errors"]:
        raise ValueError(f"dataset contains {len(result['errors'])} structural errors")
    baseline = manifest.current_baseline(args.repo)
    saved = manifest.build_manifest(tables, config, baseline, datetime.now(timezone.utc).isoformat(), seal)
    saved["worktree"] = manifest.snapshot_worktree(args.repo)
    saved["approved_counts"] = result["approved_counts"]
    if not manifest.validate_manifest(saved, tables, config, baseline):
        raise ValueError("generated manifest failed validation")
    VALIDATOR.write_new(args.manifest or args.dataset / "manifest.json", saved)
    print(json.dumps({"dataset_hash": saved["dataset_hash"], "config_hash": saved["config_hash"], "worktree_hash": saved["worktree"]["hash"], "counts": saved["counts"]}, indent=2))


if __name__ == "__main__":
    main()

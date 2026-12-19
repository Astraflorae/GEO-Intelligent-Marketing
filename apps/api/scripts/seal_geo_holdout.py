import argparse
import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("validate_geo_dataset", Path(__file__).with_name("validate_geo_dataset.py"))
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def main():
    parser = argparse.ArgumentParser(description="Validate and seal independently authored private holdout without printing question text")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--seal-output", type=Path, required=True)
    parser.add_argument("--reviewer-id", required=True)
    args = parser.parse_args()
    if args.seal_output.exists():
        raise ValueError("seal output already exists")
    dataset = VALIDATOR.load_module("dataset")
    manifest = VALIDATOR.load_module("manifest")
    tables = dataset.load_dataset(args.dataset)
    questions = VALIDATOR.read_questions(args.input)
    seal = dataset.seal_holdout(questions, tables, args.reviewer_id)
    seal["dataset_hash"] = manifest.dataset_hash(tables)
    seal["records_hash"] = manifest.canonical_hash(tables)
    VALIDATOR.write_new(args.seal_output, seal)
    print(json.dumps({"status": seal["status"], "count": seal["count"], "sha256": seal["sha256"]}))


if __name__ == "__main__":
    main()

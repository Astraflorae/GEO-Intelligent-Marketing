import argparse
import json
from pathlib import Path

from validate_geo_dataset import load_module


def main():
    parser = argparse.ArgumentParser(description="Validate and seal independently authored private holdout without printing question text")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--seal-output", type=Path, required=True)
    parser.add_argument("--reviewer-id", required=True)
    args = parser.parse_args()
    if args.seal_output.exists():
        raise ValueError("seal output already exists")
    dataset = load_module("dataset")
    tables = dataset.load_dataset(args.dataset)
    questions = [json.loads(line) for line in args.input.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    seal = dataset.seal_holdout(questions, tables, args.reviewer_id)
    args.seal_output.write_text(json.dumps(seal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": seal["status"], "count": seal["count"], "sha256": seal["sha256"]}))


if __name__ == "__main__":
    main()

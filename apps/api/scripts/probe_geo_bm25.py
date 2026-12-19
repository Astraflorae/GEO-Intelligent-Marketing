"""Run a file-only synthetic or reviewed development probe from an isolated interpreter."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import bm25, bm25_probe, dataset, manifest


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()]


def _approved_dev(folder, config):
    tables = dataset.load_dataset(folder)
    saved = json.loads((folder / "manifest.json").read_text(encoding="utf-8-sig"))
    baseline = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    if not manifest.validate_manifest(saved, tables, config, baseline):
        raise ValueError("invalid dataset/config manifest")
    if saved.get("worktree", {}).get("hash") != manifest.snapshot_worktree(ROOT)["hash"]:
        raise ValueError("worktree differs from the snapshot")
    report = dataset.validate_dataset(tables)
    # Holdout data stays with its custodian. This command only probes dev.
    issues = {code for code, _ in report["errors"] + report["blockers"] if code != "holdout_unsealed"}
    if issues:
        raise ValueError("dataset not approved for dev: " + ", ".join(sorted(issues)))
    return tables["documents"], tables["queries_dev"], {
        "baseline": baseline, "dataset_hash": saved["dataset_hash"], "worktree_hash": saved["worktree"]["hash"]
    }


def write_probe(probe, output, *, proposals=None, variants=None, repairs_pending=None):
    output = output.resolve()
    if not any(output.is_relative_to(ROOT / p) for p in (".local/goal", "research/local")):
        raise ValueError("write only to a new directory under .local/goal or research/local")
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in (("audit", probe.audit), ("contexts", probe.contexts), ("proposals", proposals),
                       ("variants", variants), ("repairs_pending", repairs_pending)):
        if rows is None:
            continue
        with (output / f"{name}.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    # Last file is the completion marker. No partial directory is reused.
    with (output / "summary.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(probe.summary, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "research/configs/wireless_mouse_v1.json")
    parser.add_argument("--dataset", type=Path, help="reviewed development dataset with matching manifest")
    parser.add_argument("--variants", type=Path, help="reviewed B/D page versions, required with --dataset")
    parser.add_argument("--out", type=Path, help="optional NEW private directory for local replay files")
    args = parser.parse_args()
    if bool(args.dataset) != bool(args.variants):
        parser.error("--dataset and --variants must be supplied together")
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if args.dataset:
            documents, queries, provenance = _approved_dev(args.dataset, config)
            variants = read_rows(args.variants)
        else:
            fixture = ROOT / "research/fixtures/bm25"
            documents = read_rows(fixture / "documents.jsonl")
            queries = read_rows(fixture / "queries_dev.jsonl")
            variants = read_rows(fixture / "variants.jsonl")
        probe = bm25_probe.run_probe(documents, queries, variants, config["retrieval"],
                                      synthetic=args.dataset is None)
        if args.dataset:
            probe.summary.update(provenance)
        probe.summary["config_hash"] = manifest.config_hash(config)
        probe.summary["source_hashes"] = {
            Path(p).name: manifest.file_hash(p) for p in
            (__file__, bm25.__file__, bm25_probe.__file__, dataset.__file__, manifest.__file__)
        }
        if args.out:
            write_probe(probe, args.out)
        print(json.dumps(probe.summary, ensure_ascii=False, indent=2))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

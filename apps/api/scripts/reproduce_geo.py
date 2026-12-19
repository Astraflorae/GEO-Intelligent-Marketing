"""One-command T10 synthetic replay and read-only verification. No external inputs or model."""

import argparse
import json
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import evaluation_io, manifest, reproduction, reproduction_report
from scripts import probe_geo_bm25, probe_geo_patches, run_geo_trial


INPUTS = (
    "configs/wireless_mouse_v1.json", "fixtures/bm25/documents.jsonl", "fixtures/bm25/queries_dev.jsonl",
    "fixtures/bm25/variants.jsonl", "fixtures/patches/cases.json", "fixtures/patches/decisions.json",
    "fixtures/trial/plan.json", "fixtures/reproduction/reviews.jsonl", "fixtures/reproduction/edit_reviews.jsonl",
)


def _inputs():
    return {Path(name).name: (ROOT / "research" / name).read_bytes() for name in INPUTS}


def build(folder):
    inputs = _inputs()
    demo = probe_geo_patches.run_demo()
    spec = run_geo_trial.scenario("restaurant", fail_at=2)
    if inputs != _inputs():
        raise ValueError("source fixture changed while rebuilding the experiment")
    code = {Path(p).name: manifest.file_hash(p) for p in (
        __file__, reproduction.__file__, reproduction_report.__file__, evaluation_io.__file__, probe_geo_bm25.__file__)}
    return spec, reproduction.write_packet(folder, spec, demo, inputs, code)


def verify(folder):
    with tempfile.TemporaryDirectory(prefix="geo-reproduction-") as temp:
        fresh = Path(temp) / "rebuilt"
        spec, _ = build(fresh)
        return reproduction.verify_packet(folder, spec, fresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out-dir", type=Path, help="new private directory, by default under research/local")
    mode.add_argument("--verify", type=Path, help="rebuild independently and compare to a previous package")
    args = parser.parse_args()
    folder = (args.verify or args.out_dir or ROOT / "research/local" / ("reproduction-" + uuid.uuid4().hex)).resolve()
    if not any(ROOT / parent in folder.parents for parent in (".local/goal", "research/local")):
        parser.error("choose a private directory under research/local or .local/goal")
    try:
        if not args.verify:
            build(folder)
        receipt = verify(folder)
        result = {key: value for key, value in receipt.items() if key not in (
            "files_sha256", "volatile_sha256", "code_sha256")}
        result.update(verified=True, report=(folder / "report.md").relative_to(ROOT).as_posix())
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

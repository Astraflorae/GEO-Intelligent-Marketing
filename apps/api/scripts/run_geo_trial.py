"""Plan or run an offline, entirely synthetic A/B/D experiment."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import bm25, bm25_probe, dataset, manifest, trial, trial_store
from app.research.evaluation_io import read_json, read_jsonl
from scripts import attribute_geo, probe_geo_patches


def scenario(name, *, seed=20261219, fail_at=None):
    fixtures = ROOT / "research/fixtures"
    replay = None
    if name == "restaurant":
        probe, _, _, _ = probe_geo_patches.run_demo()
        plan = read_json(fixtures / "trial/plan.json")
        if plan["config_hash"] != probe.summary["config_hash"]:
            raise ValueError("restaurant configuration changed")
    elif name == "attribution":
        probe = attribute_geo.demo_probe()
        plan = read_json(fixtures / "attribution/plan.json")
        replay = read_jsonl(fixtures / "attribution/answers.jsonl")
    else:
        raise ValueError("unknown synthetic fixture")
    code = dict(probe.summary.get("source_hashes", {}))
    for f in (__file__, trial_store.__file__, dataset.__file__, manifest.__file__, bm25.__file__,
              bm25_probe.__file__, attribute_geo.__file__):
        code[Path(f).name] = manifest.file_hash(f)
    return trial.prepare(plan, probe, seed=seed, replay=replay, fail_at=fail_at, source_hashes=code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("plan", "synthetic", "controlled"), default="plan")
    parser.add_argument("--scenario", choices=("restaurant", "attribution"), default="restaurant")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--fail-at", type=int, help="inject a synthetic failure at this 1-based ordinal")
    parser.add_argument("--limit", type=int, help="execute at most this many new cells this invocation")
    parser.add_argument("--resume", action="store_true", help="verify the trial and continue its journal")
    parser.add_argument("--out-dir", type=Path, help="new private output folder unless --resume")
    args = parser.parse_args()
    if args.mode == "controlled":
        parser.error(trial.DENIAL)
    if args.mode == "plan" and (args.resume or args.out_dir is not None or args.limit is not None):
        parser.error("plan is read-only; specify --mode synthetic to write files")
    if args.mode == "synthetic" and args.out_dir is None:
        parser.error("synthetic trial requires --out-dir")
    try:
        spec = scenario(args.scenario, seed=args.seed, fail_at=args.fail_at)
        if args.mode == "plan":
            report = {"state": "planned", "mode": "synthetic", "run_hash": spec.run_hash,
                      "planned": len(spec.schedule), "recorded": 0, "actual_answer_count": 0,
                      "schedule": spec.schedule, **spec.metadata()}
        else:
            folder = args.out_dir.resolve()
            if not any(ROOT / parent in folder.parents for parent in (".local/goal", "research/local")):
                parser.error("choose a private directory under .local/goal or research/local")
            report = trial_store.execute(spec, folder, resume=args.resume, limit=args.limit)
        print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

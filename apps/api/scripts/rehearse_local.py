"""Real local inference on the checked-in fictional restaurant exercise only."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import answer_ledger, attribution, evaluation, local_answer, manifest, trial, trial_store
from app.research.evaluation_io import read_json
from scripts import probe_geo_patches


def build(identity, options):
    probe, _, _, _ = probe_geo_patches.run_demo()
    plan = read_json(ROOT / "research/fixtures/trial/plan.json")
    if plan["mode"] != "synthetic" or plan["config_hash"] != probe.summary["config_hash"]:
        raise ValueError("wrong rehearsal configuration")
    code = {**probe.summary.get("source_hashes", {})}
    for path in (__file__, answer_ledger.__file__, trial.__file__, trial_store.__file__,
                 evaluation.__file__, attribution.__file__):
        code[Path(path).name] = manifest.file_hash(path)
    settings = dict(order_seed=20261219, source_chars=2400, model_identity=identity, model_options=options,
                    network_allowed=False, api_budget_cny=0, code=code, fictional_materials=True)
    return answer_ledger.assemble(plan, probe, [], settings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=ROOT / ".local/goal/llm")
    parser.add_argument("--action", choices=("plan", "run", "resume", "verify"), default="plan")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    options = dict(seed=1847, max_input_tokens=4096, max_new_tokens=256, threads=4)
    identity = local_answer.identify(args.model_dir, **options)
    spec = build(identity, options)
    if args.action == "plan":
        print(json.dumps(dict(mode="local_development", planned=len(spec.schedule), formal_answer_count=0,
                              run_hash=spec.run_hash, network_allowed=False, model=identity["model"])))
        return
    if not args.out or not any(ROOT / folder in args.out.resolve().parents
                               for folder in (".local/goal", "research/local")):
        parser.error("choose a fresh private directory for the exercise")
    def access(_):
        if spec.controlled or not all(r.get("synthetic") is True for r in spec.audit):
            raise PermissionError("development data only")
    result = answer_ledger._run(spec, args.out.resolve(), action=args.action, limit=args.limit,
                                verify_access=access, engine_factory=lambda: local_answer.OfflineModel(
                                    args.model_dir, **options))
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()

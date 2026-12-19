"""Revalidate and run a sealed, zero-API-cost local study, never a commercial provider."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import controlled_run, intake, sealed_probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("scope", "run", "resume", "verify"), default="scope")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--custody", type=Path)
    parser.add_argument("--seal", type=Path)
    parser.add_argument("--edits", type=Path)
    parser.add_argument("--config", type=Path, default=intake.CONFIG)
    parser.add_argument("--model-dir", type=Path, default=ROOT / ".local/goal/llm")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    try:
        if not all((args.bundle, args.custody, args.seal, args.edits)):
            print(json.dumps(dict(state="blocked", reason="sealed_release_and_edits_required",
                                  generation_allowed=False, actual_calls_this_invocation=0)))
            return 1
        report = controlled_run.conduct(**vars(args))
    except Exception as exc:
        # Unknown errors and private paths must not be echoed. Never assume no calls on failure.
        known = (controlled_run.AdmissionError, sealed_probe.SealedError, intake.IntakeError)
        reason = str(exc) if isinstance(exc, known) else "verify_private_inputs_and_ledger"
        print(json.dumps(dict(state="blocked", reason=reason, generation_allowed=False)))
        return 2
    print(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

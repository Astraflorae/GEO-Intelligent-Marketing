"""Read-only candidate audit or local, documented intake before independent sealing."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import intake


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="private approved metadata, permissions, proofs and snapshots")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--custody", type=Path, help="independent evaluator's separate private folder")
    parser.add_argument("--scope", choices=["permissions", "review", "custody"],
                        help="compute a binding for a subsequent human decision, never approve")
    parser.add_argument("--out", type=Path, help="new private directory for the seven tables after checks")
    args = parser.parse_args()
    if (not args.bundle and any(vars(args).values())) or (args.scope and args.out):
        parser.error("use no arguments for candidate audit, private scope calculations cannot export")
    if args.scope and (args.scope == "custody") != bool(args.custody):
        parser.error("only --scope custody requires --custody")
    try:
        if args.bundle:
            report = intake.stage(args.bundle, args.config or intake.CONFIG, custody=args.custody,
                                  out=args.out, binding=args.scope)
        else:
            report = intake.candidates()
        print(json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False))
        return 0 if args.scope or report.get("original_index_hash") else 1
    except (ValueError, OSError, KeyError, TypeError, OverflowError, AttributeError, RecursionError) as exc:
        # Never echo arbitrary data, private file names or reviewer IDs to public logs.
        reason = str(exc) if isinstance(exc, intake.IntakeError) else "invalid_private_input"
        print(json.dumps({"status": "blocked", "reason": reason, "generation_allowed": False}))
        return 2


if __name__ == "__main__":
    sys.exit(main())

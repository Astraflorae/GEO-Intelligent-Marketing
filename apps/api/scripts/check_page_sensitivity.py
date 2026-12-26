"""Explore concentration after verify-score, or reproduce only the shipped T10 simulation."""
import argparse
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import attribution, intake, page_sensitivity as analysis
from app.research.evaluation_io import read_json, read_jsonl
from scripts import claim_blind as review, reproduce_geo


def demo():
    """T10 has prewritten synthetic labels, not T07 human ballot receipts."""
    with TemporaryDirectory(prefix="t08-pages-") as tmp:
        packet = Path(tmp) / "reproduction"
        _, first = reproduce_geo.build(packet)
        verified = reproduce_geo.verify(packet)
        review.require(verified["mode"] == "synthetic" and verified["actual_answer_count"] == 0
                       and verified["reproduction_hash"] == first["reproduction_hash"], "demo_mismatch")
        report = analysis.describe(read_json(packet / "trial/plan.json"),
                                   read_jsonl(packet / "results.jsonl"), read_jsonl(packet / "repairs.jsonl"),
                                   read_json(packet / "metrics.json"))
        return report, verified["reproduction_hash"]


def checked_batch(args, destination):
    """Do not accept a detached score file as the basis for an analysis."""
    if args.mode == "rehearsal" and args.source is None:
        # Bind the default once for both the output guard and the replay.
        args = copy(args)
        args.source = review.ROOT / ".local/goal/ledger-phase4"
    if args.source:
        review.require(not destination.is_relative_to(args.source.resolve()), "output_in_existing_source")
    folder, study = review.resolve(args)
    review.require(not destination.is_relative_to(folder), "output_in_existing_batch")
    if args.mode == "controlled":
        review.require(destination.parent == intake._private(args.custody), "private_output_required")
    verified = review.score(folder, study, verify=True)
    review.require(verified["scoring_verified"], "score_verification_failed")
    # Replay the archived ballots, including any adjudication. Regenerate all
    # T08 cells and compare them to the score verified immediately above.
    if study.tasks:
        records, _, fingerprint = review._final_records(folder, study, review.assignment(folder, study), replay=True)
    else:
        records = attribution.adjudicate(*study.inputs, [])
        fingerprint = None
    base = folder / "private/score-v1"
    receipt = review.load(base / "receipt.json")
    original = review.member(base / "evaluation.json")
    review.require(receipt["binding"] == study.binding and receipt["review_receipt_hash"] == fingerprint
                   and receipt["results_hash"] == review.digest(records["results"])
                   and receipt["files"][original.name] == sha256(original.read_bytes()).hexdigest(),
                   "changed_score_source")
    report = analysis.describe(study.inputs[0], records["results"], study.repairs, read_json(original))
    if study.role_check is not None:
        report["review_roles"] = study.role_check.summary(reviewable=bool(study.tasks))
    return report, review.digest(receipt)


def execute(args):
    dest = intake._private(args.verify or args.out)
    review.require(dest == (args.verify or args.out).absolute(), "linked_output")
    if args.mode == "demo":
        review.require(not any(getattr(args, k) is not None for k in (
            "source", "bundle", "seal", "edits", "custody", "config", "extra_merchants", "model_dir", "batch")),
            "demo_takes_no_inputs")
        report, receipt = demo()
    else:
        review.require(bool(args.batch), "review_batch_required")
        report, receipt = checked_batch(args, dest)
    report["source"] = "t10_simulation" if args.mode == "demo" else "verified_" + args.mode
    products = {"pages.json": review.encode(report), "pages.md": analysis.markdown(report)}
    provenance = dict(source=report["source"], source_receipt=receipt,
                      code={Path(p).name: sha256(Path(p).read_bytes()).hexdigest()
                            for p in (__file__, analysis.__file__)},
                      files={name: sha256(text.encode()).hexdigest() for name, text in products.items()})
    if not args.verify:
        dest.mkdir(mode=0o700, exist_ok=False)
        for name, content in products.items():
            review.write(dest / name, content)
        review.store(dest / "receipt.json", provenance)
    review.require({p.name for p in dest.iterdir()} == set(products) | {"receipt.json"}
                   and review.load(dest / "receipt.json") == provenance, "invalid_supplement")
    for name, content in products.items():
        review.check_file(dest / name, content)
    return dict(source=report["source"], verified=True, post_hoc=True,
                review_roles=report.get("review_roles"), model_calls_this_invocation=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("demo", "synthetic", "rehearsal", "controlled"), required=True)
    parser.add_argument("--batch")
    for option in ("source", "bundle", "seal", "edits", "custody", "config", "extra-merchants", "model-dir"):
        parser.add_argument("--" + option, type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="new private sibling directory")
    action.add_argument("--verify", type=Path, help="existing private supplement, read only")
    try:
        result = execute(parser.parse_args())
    except FileExistsError:
        parser.error("choose_an_unused_private_directory")
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        # The underlying evaluator can include private question IDs in errors.
        parser.error("check_original_inputs_score_and_private_output")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

"""Synthetic local review simulation, reversible copies and downstream BM25."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import bm25, bm25_probe, dataset, manifest, patches
from scripts.probe_geo_bm25 import read_rows, write_probe


def run_demo():
    fixture = ROOT / "research/fixtures"
    cases = json.loads((fixture / "patches/cases.json").read_text(encoding="utf-8"))
    reviews = json.loads((fixture / "patches/decisions.json").read_text(encoding="utf-8"))
    pages = read_rows(fixture / "bm25/documents.jsonl")
    targets = {p["document_id"]: p for p in pages if p["role"] == "target"}
    queries = read_rows(fixture / "bm25/queries_dev.jsonl")
    # Hand-written B control material stays out of the diagnostic function.
    variants = [r for r in read_rows(fixture / "bm25/variants.jsonl") if r["arm"] == "B"]
    config = json.loads((ROOT / "research/configs/wireless_mouse_v1.json").read_text(encoding="utf-8"))
    proposals, pending = [], []
    for case, review in zip(cases, reviews, strict=True):
        page = targets[case["document_id"]]
        proposal = patches.propose(page, case, synthetic=True)
        variant, repair = patches.apply_review(page, case, proposal, review, synthetic=True)
        proposals.append(proposal)
        variants.append(variant)
        pending.append(repair)
    probe = bm25_probe.run_probe(pages, queries, variants, config["retrieval"], synthetic=True)
    probe.summary.update({
        "mode": "synthetic_patch_replay",
        "source_hashes": {
            Path(p).name: manifest.file_hash(p) for p in
            (__file__, bm25.__file__, bm25_probe.__file__, dataset.__file__, manifest.__file__, patches.__file__)
        },
        "config_hash": manifest.config_hash(config),
        "decisions_hash": manifest.canonical_hash(reviews),
        "review_simulated": True,
        "published_pages": 0,
        "changes": [
            {"document_id": p["document_id"], "action": repair["action"], "reason": p["reason"],
             "changed_blocks": repair["changed_blocks"],
             "rollback_checked": repair["action"] == "edit"}
            for p, repair in zip(proposals, pending, strict=True)
        ],
    })
    return probe, proposals, variants, pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="optional NEW private directory for replay files")
    args = parser.parse_args()
    try:
        probe, proposals, variants, pending = run_demo()
        if args.out:
            write_probe(probe, args.out, proposals=proposals, variants=variants, repairs_pending=pending)
        print(json.dumps(probe.summary, ensure_ascii=False, indent=2))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

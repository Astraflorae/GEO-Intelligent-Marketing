"""Collect the frozen pair only on generated development data in disposable databases."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from app.research.evaluation_io import read_json
from scripts import twin_run as trial
from scripts.twin_run import digest, require

BASE = trial.BASE.parent / "diagnosis_transfer"
SOURCE = {"before": "f2e5e6b4e0178d2a9f3938786244716bcb39f5bf05145386b0b526402e521190",
          "after": "8f0cc4183eae175d2a59573be2cf7d0c3defe6d1a59370db6689dc4d46af273d",
          "review": "f0b7fdb8c070967a726565f6d898e00d03f209c3e12d9a89ab53ccc1b296195c"}
BATCHES = ("seen", "a", "b")


def fresh():
    cases = []
    fields = set(trial.cases()[0]) - {"industry", "sector"}
    for sector, prefix, industry in (("dining", "r", "餐饮"), ("mouse", "w", "零售")):
        packet = read_json(BASE / (sector + ".json"))
        require(packet.keys() == {"origin", "split", "industry", "cases"} and
                (packet["origin"], packet["split"], packet["industry"]) == ("synthetic", "development", industry)
                and len(packet["cases"]) == 8, "synthetic development only")
        for i, item in enumerate(packet["cases"]):
            require(set(item) == fields and all(isinstance(v, str) and v.strip() for v in item.values())
                    and item["id"] == prefix + str(i+1), "bad case")
            target = ("hours", "address", "contact", "price")[i % 4] if sector == "dining" else "product"
            require(item["kind"] == target and len({item[k + layer] for k in ("", "foil_", "unrelated_")
                                                    for layer in ("site", "kb")}) == 6, "case supply")
            cases.append(dict(item, industry=industry, sector=sector))
    for field in ("id", "merchant", "question"):
        require(len({c[field] for c in cases + trial.cases()}) == 24, "overlap: " + field)
    return cases


def build(batch):
    require(batch in BATCHES, "unknown cohort")
    if batch == "seen":
        return trial.cases(), *trial.build()
    part = BATCHES.index(batch) - 1
    cases = [c for i, c in enumerate(fresh()) if i % 8 // 4 == part]
    # Reuse the sealed constructor without editing its data or changing any interventions.
    with patch.object(trial, "cases", return_value=cases):
        return cases, *trial.build()


def observe(data, root, version):
    # Each interpreter imports one (trusted local) workspace only. The worker receives
    # just the inventory, no case key or grading code.
    worker = """
import sys, json
sys.path.insert(0, sys.argv[1])
from scripts import twin_observe as obs
from scripts.twin_run import digest, require
require(digest(obs._sources()) == sys.argv[2], 'source version')
result = obs.run(json.load(sys.stdin))
print('OBSERVED ' + json.dumps(result, allow_nan=False))
"""
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", worker,
                           str(root.resolve()), SOURCE[version]], input=json.dumps(data).encode(),
                          stdout=subprocess.PIPE, check=True)
    lines = [line[9:] for line in proc.stdout.splitlines() if line.startswith(b"OBSERVED ")]
    require(len(lines) == 1, "observer output")
    traces = json.loads(lines[0])
    require(digest(traces["meta"]["sources"]) == SOURCE[version] and
            traces["meta"]["inputs_hash"] == digest(data), "wrong version or supply")
    return traces


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", choices=BATCHES, required=True)
    parser.add_argument("--baseline-api", type=Path, help="Trusted local apps/api snapshot at 0858257")
    parser.add_argument("--frozen-api", type=Path, help="Trusted local apps/api snapshot at 67a696a")
    parser.add_argument("--review-only", action="store_true", help="Run post-hoc development on the current version")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cohort, data, key = build(args.batch)
    if not args.review_only and args.batch != "seen" and not args.baseline_api:
        parser.error("need --baseline-api")
    if not args.review_only and not args.frozen_api:
        parser.error("need --frozen-api")
    args.out.mkdir(parents=True, exist_ok=False)
    versions = ("review",) if args.review_only else (("after",) if args.batch == "seen" else ("before", "after"))
    for version in versions:
        root = {"before": args.baseline_api, "after": args.frozen_api, "review": API}[version]
        traces = observe(data, root, version)
        trial.save(args.out / (version + ".json"), traces)
        print(args.batch, version, digest(cohort), digest(key), digest(traces), flush=True)

"""Recalculate source coverage of the frozen synthetic dining claim checklist."""
from collections import Counter
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import benchmark_retrieval as bench

LABELS = "06eb8feeaf748df662dfa6288f231abc72f89f4e31c7bd17a4c7e8fb118e6023"
INPUTS = {"fixture": "5725233204aef0096e5530d7575d6bf2d87a88d28c967a4a42835c315942b7b5",
          "relevance": "5c196c988c735e76f807b7eecc5d90950c17166a355df0f266cf5a3b244c1cfb"}


def _check(ok):
    if not ok:
        raise ValueError("unexpected dining development data")


def load(path):
    def unique(pairs):
        value = dict(pairs)
        _check(len(value) == len(pairs))
        return value
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)


def checklist(labels):
    data, gold, hashes = bench.load_inputs()
    _check(hashes == INPUTS and bench.digest(labels) == LABELS)
    _check((labels["version"], labels["origin"], labels["split"]) ==
           ("dining-support-v1", data["origin"], data["split"]))
    expected = {}
    for row in labels["questions"]:
        qid, claims = row["id"], row["claims"]
        _check(qid in gold and qid not in expected and claims)
        direct = set()
        for claim in claims:
            status, ids = claim["status"], claim["requires"]
            _check(len(set(ids)) == len(ids) and set(ids) <= gold[qid][1])
            if status == "supported":
                _check(bool(ids))
                direct.update(ids)
            else:
                _check((status == "unknown" and not ids) or (status == "conflict" and len(ids) >= 2))
        _check(direct == gold[qid][1])
        expected[qid] = claims
    _check(expected.keys() == gold.keys())
    return expected


def measure(rows, expected, k):
    """Coverage of annotated evidence requirements, never semantic grading of answers."""
    direct = complete = conflicts = 0
    for row in rows:
        found = set(row["evidence"][:k])
        full = True
        for item in expected[row["qid"]]:
            status = item["status"]
            if status == "unknown":
                continue
            hit = set(item["requires"]) <= found
            if status == "conflict":
                conflicts += hit
            else:
                direct += hit
                full &= hit
        complete += full
    return dict(supported_covered=direct, all_direct_covered=complete, conflict_pairs=conflicts)


def report(record, labels):
    validated = bench.check_result(record)
    expected = checklist(labels)
    counts = Counter(c["status"] for claims in expected.values() for c in claims)
    by_method = {}
    for method, rows in record["traces"].items():
        _check(all(all(type(ev) is str for ev in r["evidence"]) for r in rows))
        status = validated[method]["status"]
        by_method[method] = dict(status=status, ranks=(
            {str(k): measure(rows, expected, k) for k in range(1, bench.K+1)} if rows else None))
    return dict(scope="synthetic_development_retrieval_only", labels=LABELS, inputs=INPUTS,
                run=record["identity_hash"], traces=record["trace_hash"], methods=by_method,
                denominators=dict(questions=len(expected), supported=counts["supported"], conflicts=counts["conflict"]),
                unknown_excluded=counts["unknown"], answers_scored=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(load(args.record), load(bench.DATA / "support_v1.json")), indent=2))


if __name__ == "__main__":
    main()

"""Reconstruct every prompt and score strict and whitespace-tolerant citations."""
import argparse
import json
from functools import lru_cache
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_qa_prompt as run

base = run.base
OBS = run.HERE / "observed"
NO = "当前知识库没有找到可靠资料"
MARK = re.compile(r"(?i)cited\s*[:：]")


def verify():
    meta = base.read(OBS / "plan.json")
    base.require(meta == run.plan(), "plan mismatch")
    previous = base.digest(meta)
    lines = (OBS / "calls.jsonl").read_bytes().splitlines()
    expected = list(run.trials(run.source()))
    base.require(len(lines) == len(expected) == 112, "incomplete run")
    rows = []
    for spec, line in zip(expected, lines, strict=True):
        row = json.loads(line, object_pairs_hook=base.legacy.unique)
        base.require(row["previous"] == previous and row["sha256"] == base.digest(
            {k: v for k, v in row.items() if k != "sha256"}), "broken ledger")
        base.require({k: row[k] for k in spec} == spec, "changed trial")
        base.require(math.isfinite(row["elapsed_ms"]) and row["elapsed_ms"] >= 0, "bad timing")
        result = row["result"]
        if "failure" in result:
            base.require(set(result) == {"failure"} and result["failure"], "unrecorded failure")
        else:
            base.require(result["model"] == run.runner.SETTINGS["model"] and result["finish"] in ("stop", "length")
                         and isinstance(result["raw"], str), "response mismatch")
            if (usage := result["usage"]) is not None:
                n, m = usage["prompt_tokens"], usage["completion_tokens"]
                base.require(type(n) is int and n > 0 and type(m) is int and 0 <= m <= run.runner.SETTINGS["max_tokens"]
                             and n + m == usage["total_tokens"], "bad usage")
        rows.append(row)
        previous = row["sha256"]
    return rows


@lru_cache(maxsize=1)
def _pairs():
    return run.archive.run.documents()[3]


def classify(row):
    required = _pairs()[row["question"].split("-")[0]]["requires"]
    refs = row["refs"]
    group = "unknown" if not required else "complete" if set(required) <= set(refs.values()) else "partial"
    result = row["result"]
    raw = result.get("raw", "").strip()
    pieces = MARK.split(raw)
    body = pieces[0].strip()
    refusal = body.lstrip("- *“「").startswith(NO)
    substantive = bool(body and not refusal)
    labels = [s.strip() for s in pieces[1].split(",")] if len(pieces) == 2 else []
    legal = bool(substantive and labels and len(labels) == len(set(labels)) <= 8 and set(labels) <= set(refs)
                 and result.get("finish") == "stop" and NO not in body and "\n" not in pieces[1].strip()
                 and re.search(r"CITED:[ \t]*\S", raw))
    valid = legal and bool(re.search(r"\n[ \t]*CITED:", raw))
    cited = [refs[k] for k in labels] if valid else []
    enough = bool(legal and required and set(required) <= {refs[k] for k in labels})
    question = _pairs()[row["question"].split("-")[0]][row["question"].split("-")[1]]
    echo = body.removeprefix("问题：").strip() == question
    return dict(group=group, echo=echo, body=body, refusal=refusal, substantive=substantive, valid=valid, required=required,
                cited=cited, covered=valid and enough, relaxed=enough, extra=sorted(set(cited)-set(required)))


def summarize():
    rows = verify()
    results = [(row, classify(row)) for row in rows]
    groups = {}
    for group in ("all", "complete", "partial", "unknown"):
        groups[group] = {}
        for arm in run.ARMS:
            subset = [(r, c) for r, c in results if r["arm"] == arm and group in ("all", c["group"])]
            calls = [r["result"] for r, _ in subset]
            stats = {k: sum(c[k] for _, c in subset) for k in ("refusal", "substantive", "valid", "covered", "relaxed")}
            stats.update(echo=sum(c["echo"] for _, c in subset),
                         covered_echo=sum(c["echo"] and c["covered"] for _, c in subset),
                         empty=sum(not c["body"] and "failure" not in r["result"] for r, c in subset),
                         n=len(calls), extra=sum(len(c["extra"]) for _, c in subset),
                         failed=sum("failure" in call for call in calls),
                         truncated=sum(call.get("finish") == "length" for call in calls),
                         unknown_usage=sum(call.get("usage") is None for call in calls),
                         tokens=sum((call.get("usage") or {}).get("total_tokens", 0) for call in calls),
                         elapsed_ms=round(sum(r["elapsed_ms"] for r, _ in subset), 2))
            groups[group][arm] = stats
    return dict(terminal=rows[-1]["sha256"], groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--save", action="store_true")
    args = parser.parse_args()
    data = summarize()
    target = run.HERE / "summary.json"
    if args.save:
        base.save(target, data)
    else:
        base.require(base.digest(data) == base.digest(base.read(target)), "summary mismatch")
    print("digest", base.digest(data))
    print(data["groups"]["complete"])

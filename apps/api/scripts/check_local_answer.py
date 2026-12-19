"""Real offline engine check with pinned fictional dining prompts only."""
import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import local_answer as local, manifest
from scripts import pilot_qa


LLM = ROOT / ".local/goal/llm"
DEFAULT = dict(max_input_tokens=4096, max_new_tokens=256, seed=1847, threads=4)
TRIALS = [("q1", "D", "normal"), ("q4", "A", "normal"), ("q1", "D", "normal"),
          ("q1", "D", "limit_output"), ("q1", "D", "limit_input")]


def _prompts():
    header, jobs, *_ = pilot_qa.prepare()
    if not header["synthetic"] or header["split"] != "dev":
        raise ValueError("synthetic prompts required")
    return {(row["question_id"], row["arm"]): row["messages"] for row in jobs if row["repeat"] == 1}


def _params(label):
    overrides = {"limit_input": {"max_input_tokens": 1}, "limit_output": {"max_new_tokens": 1}, "normal": {}}
    return {**DEFAULT, **overrides[label]}


def run():
    prompts = _prompts()
    rows, identities = [], {}
    for scenario in ("normal", "limit_output", "limit_input"):
        options = _params(scenario)
        identity = local.identify(LLM, **options)
        identities[scenario] = identity
        with local.OfflineModel(LLM, **options) as engine:
            if identity != engine.identity:
                raise ValueError("runtime changed")
            for question, arm, label in TRIALS:
                if scenario != label:
                    continue
                messages = prompts[question, arm]
                start = datetime.now(UTC).isoformat()
                rows.append(dict(question=question, arm=arm, scenario=scenario, started=start,
                                 prompt_hash=manifest.canonical_hash(messages), result=engine.answer(messages)))
    data = dict(purpose="engine_check", synthetic_inputs=True, split="dev", fixture_hash=pilot_qa.FIXED,
                identities=identities, rows=rows, paid_calls=0, formal_answers=0)
    path = LLM / f"check-{uuid4().hex}.json"
    with path.open("x", encoding="utf8") as file:
        json.dump(dict(data=data, sha256=manifest.canonical_hash(data)), file,
                  indent=2, ensure_ascii=False, allow_nan=False)
    return path


def verify(path):
    saved = json.loads(path.read_text(encoding="utf8"))
    data = saved["data"]
    if (saved["sha256"] != manifest.canonical_hash(data) or data["fixture_hash"] != pilot_qa.FIXED
            or data["purpose"] != "engine_check" or data["synthetic_inputs"] is not True or data["split"] != "dev"
            or data["paid_calls"] != 0 or data["formal_answers"] != 0):
        raise ValueError("invalid engine check identity")
    prompts = _prompts()
    rows = data["rows"]
    for row, (qid, arm, scenario) in zip(rows, TRIALS, strict=True):
        identity = data["identities"][scenario]
        params = _params(scenario)
        if (identity["settings"] != local._settings(**params) or identity["engine_zip_sha256"] != local._ARCHIVE
                or identity["model_sha256"] != local._MODEL or identity["network_allowed"] is not False
                or identity["adapter_sha256"] != local._sha(Path(local.__file__))):
            raise ValueError("wrong model or parameters")
        if ((row["question"], row["arm"], row["scenario"]) != (qid, arm, scenario)
                or row["prompt_hash"] != manifest.canonical_hash(prompts[qid, arm])):
            raise ValueError("wrong prompt or order")
        result = row["result"]
        status, reason = result["status"], result["reason"]
        usage = result["usage"]
        before, after = usage["input_tokens"], usage["output_tokens"]
        if usage["cost_cny"] != 0 or usage["latency_ms"] <= 0 or type(before) is not int or type(after) is not int:
            raise ValueError("invalid usage")
        if scenario == "normal":
            if not (status == "succeeded" and not reason and result["answer"].strip()
                    and 0 < before <= params["max_input_tokens"] and 0 < after <= params["max_new_tokens"]):
                raise ValueError("incomplete answer")
        elif scenario == "limit_input":
            if (status, reason, result["answer"], before, after) != ("invalid", "input_limit", "", 0, 0):
                raise ValueError("oversized prompt not rejected")
        elif ((status, reason, result["answer"], after) != ("invalid", "output_limit", "", 1)
              or before != rows[0]["result"]["usage"]["input_tokens"]):
            raise ValueError("truncated answer not rejected")
    for key in ("answer", "input_tokens", "output_tokens"):
        left, right = (rows[i]["result"] for i in (0, 2))
        if key != "answer":
            left, right = left["usage"], right["usage"]
        if left[key] != right[key]:
            raise ValueError("repeat mismatch")
    return dict(file=path.name, sha256=saved["sha256"], verified=True, normal=3, rejected=2, formal_answers=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    path = run() if args.run else args.verify
    print(path.name, flush=True)
    print(json.dumps(verify(path)))

"""Offline restaurant A/B/D pilot. The only inputs are pinned synthetic fixtures."""

import argparse
from datetime import datetime, UTC
import http.client
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from scripts import benchmark_local_llm as llm, run_geo_trial
from app.research import trial

FIXED = "6405412875b727dde94c13a599d5614380a6ddc6fbe390f3fb60acb7ff5220b5"
SEEDS = [1847, 2531, 3361]
CONFIG = {"model": "qwen3", "temperature": 0.5, "top_p": 0.9, "top_k": 20, "max_tokens": 256,
          "cache_prompt": False, "stream": False}
RESULT = ROOT / "research/fixtures/pilot_dev/answers.jsonl"


def prepare():
    short = run_geo_trial.scenario("restaurant")
    probe, *_ = run_geo_trial.probe_geo_patches.run_demo()
    spec = trial.prepare(short.plan, probe, char_limit=256)
    spec.verify()
    if llm.digest([spec.plan, spec.audit, spec.contexts, spec.prompts]) != FIXED:
        raise ValueError("refusing any inputs other than the frozen synthetic restaurant development study")
    for context in spec.contexts:
        if sum(len(entry["text"]) for entry in context["sources"]) > 256:
            raise ValueError("truncation would obscure the intervention")
    header = dict(study="restaurant-qa-pilot-v1", synthetic=True, split="dev", fixture_hash=FIXED,
                  seeds=SEEDS, generation=CONFIG, weight=llm.WEIGHT, model_hash=llm.MODEL_HASH,
                  runtime_hash=llm.ARCHIVE_HASH, flags=llm.FLAGS, char_limit=256,
                  annotation="pending", network="loopback only", paid_calls=0)
    schedule = []
    for repeat, seed in enumerate(SEEDS, 1):
        for task in trial.interleave(spec.audit, 20261219 + repeat):
            messages = spec.prompts[task["probe_id"]]
            schedule.append({**task, "repeat": repeat, "seed": seed, "messages": messages})
    return header, schedule, spec, short


def generate(port, task):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
    try:
        body = json.dumps({**CONFIG, "seed": task["seed"], "messages": task["messages"]}).encode()
        client.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
        return json.loads(response.read())
    finally:
        client.close()


def run(path):
    header, schedule, _, _ = prepare()
    if path.exists():
        raise FileExistsError("use a new output file")
    path.parent.mkdir(parents=True, exist_ok=True)
    with llm.local_server() as port, path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(header, ensure_ascii=False) + "\n")
        for i, task in enumerate(schedule, 1):
            record = dict(task, started_at=datetime.now(UTC).isoformat(), response=None, error=None)
            start = time.perf_counter()
            try:
                record["response"] = generate(port, task)
            except (OSError, http.client.HTTPException, ValueError) as exc:
                record["error"] = type(exc).__name__ + " " + str(exc)[:100]
            record["elapsed_ms"] = round(1000 * (time.perf_counter() - start), 3)
            record["sha256"] = llm.digest(record)
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            if i % 6 == 0:
                print(f"{i}/{len(schedule)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, help="new local JSONL file for the pinned offline model")
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.run:
        run(args.run)
        return
    if args.plan:
        header, schedule, _, _ = prepare()
        print(json.dumps(dict(header, requests=len(schedule)), ensure_ascii=False))
        return
    from scripts.pilot_report import verify
    print(json.dumps(verify(args.verify), ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()

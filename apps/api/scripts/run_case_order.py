"""Generate a new local, open-summary development run, or verify its two-event audit log."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import case_order as study
from app.research.evaluation_io import read_json


def save(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def generate(folder, model, *, uniform=False):
    from app.research.local_answer import OfflineModel
    folder = folder.resolve()
    study.qa.require(any(ROOT / p in folder.parents for p in (".local/goal", "research/local")),
                     "use a new local directory")
    plan = study.inputs(uniform)
    folder.mkdir(mode=0o700, exist_ok=False)
    with OfflineModel(model, **study.qa.OPTIONS) as engine:
        study.check_model(engine.identity)
        with (folder / "input.json").open("x", encoding="utf8") as output:
            save(output, dict(plan=plan, model=engine.identity))
        with (folder / "attempts.jsonl").open("x", encoding="utf8") as stream:
            for i, job in enumerate(plan["jobs"], 1):
                key = dict(ordinal=i, prompt_hash=job["prompt_hash"])
                save(stream, dict(event="request", **key))
                result = engine.answer(study.messages(job))
                save(stream, dict(event="result", **key, **result))
                print(i, result["status"], flush=True)
    packet = study.from_log(folder, uniform=uniform)
    with (folder / "responses.json").open("x", encoding="utf8") as output:
        save(output, packet)
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path)
    mode.add_argument("--verify-log", type=Path)
    parser.add_argument("--model", type=Path, default=ROOT / ".local/goal/llm")
    parser.add_argument("--uniform", action="store_true", help="use only normalized retrieval text")
    args = parser.parse_args()
    if args.run:
        packet = generate(args.run, args.model, uniform=args.uniform)
    else:
        packet = study.from_log(args.verify_log, uniform=args.uniform)
        study.qa.require(study.digest(packet) == study.digest(read_json(args.verify_log / "responses.json")),
                         "saved packet mismatch")
    print(json.dumps(dict(run_hash=packet["run_hash"], count=len(packet["responses"]), formal_answers=0)))

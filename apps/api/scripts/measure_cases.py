"""Run the frozen open-summary questions on the pinned local CPU, or replay without inference."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import case_questions as qa

PLAN = "c489800fecb24acbfd9c6891facc8c2c5084d85e520801de2e844c6c6984e7a6"


def collect(folder, model):
    from app.research.local_answer import OfflineModel
    folder = folder.resolve()
    qa.require(any(ROOT / p in folder.parents for p in (".local/goal", "research/local")), "new private folder required")
    protocol = qa.plan()
    qa.require(qa.digest(protocol) == PLAN, "development inputs changed")
    folder.mkdir(mode=0o700, exist_ok=False)
    with OfflineModel(model, **qa.OPTIONS) as engine:
        inputs = dict(plan=protocol, model=engine.identity)
        (folder / "input.json").write_text(json.dumps(inputs, ensure_ascii=False), encoding="utf8")
        results = []
        with (folder / "attempts.jsonl").open("x", encoding="utf8", newline="\n") as journal:
            def save(row):
                journal.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                journal.flush()
                os.fsync(journal.fileno())
            for n, job in enumerate(protocol["jobs"], 1):
                prompt = qa.messages(job)
                key = dict(ordinal=n, prompt_hash=qa.digest(prompt))
                save(dict(event="request", **key))
                answer = engine.answer(prompt)
                save(dict(event="result", **key, **answer))
                results.append(dict(**key, **answer))
                print(n, answer["status"], flush=True)
    packet = {**inputs, "responses": results, "run_hash": qa.digest([protocol, inputs["model"], results])}
    qa.verify(packet)
    with (folder / "case_answers.json").open("x", encoding="utf8", newline="\n") as output:
        json.dump(packet, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write("\n")
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--run", type=Path, help="new, local, disposable output directory")
    modes.add_argument("--verify", type=Path)
    parser.add_argument("--model", type=Path, default=ROOT / ".local/goal/llm")
    args = parser.parse_args()
    if args.run:
        packet = collect(args.run, args.model)
    else:
        packet = json.loads((args.verify or qa.BASE / "case_answers.json").read_text(encoding="utf8"))
    qa.require(qa.digest(packet["plan"]) == PLAN, "wrong plan")
    if not args.run and (not args.verify or args.verify.resolve() == (qa.BASE / "case_answers.json").resolve()):
        qa.require(packet["run_hash"] == qa.RUN_HASH, "release record changed")
    print(json.dumps(qa.report(packet), indent=2, ensure_ascii=False, allow_nan=False))

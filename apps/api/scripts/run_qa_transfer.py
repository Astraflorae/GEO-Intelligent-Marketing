"""Paired paraphrase checks on synthetic merchants using fixed snapshots and a CPU model."""

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
API = SCRIPT.parents[1]
sys.path.insert(0, str(API))
from scripts import benchmark_local_llm as cpu, check_scoped_qa as replay
from scripts.isolated_check import cluster

from scripts import run_qa_generation as original

HERE = replay.BASE.parent / "qa_transfer"
REVISIONS = {"earlier": "c4849435458ebe8f12edb271b8ba03daaa1f3157",
             "later": "ff2c5b331d10f93c7e15722da2a28dcc4d2dc4a3"}
INPUTS = {
    "dining.json": "0ed9441f53e6c2f428861bc941c6d82957818a1c5cf7cfea4b3416ac5e2a32f5",
    "mouse.json": "6787ba78a92c97a966d8e0edc1a23eeb3016f8927c658b5edb7404ec45843520",
    "protocol.md": "45ab42f6a7989f48669340fdcc11263210a4e2d5aba5a1cc2625bb8bd4eb2b9c"
}
SETTINGS = original.SETTINGS
require, uid = replay.require, replay.uid


def documents():
    merchants, items, questions, pairs = {}, {}, {}, {}
    for sector, keys in (("dining", "ab"), ("mouse", "xy")):
        data = json.loads((HERE / (sector + ".json")).read_bytes())
        require(set(data["merchants"]) == set(keys) and len(data["items"]) == 12 and len(data["pairs"]) == 8,
                "unexpected sector size")
        for key in keys:
            merchants[key] = (data["merchants"][key], "餐饮" if sector == "dining" else "零售")
            for i in range(1, 7):
                token = key + f"{i:02d}"
                fact = data["items"][token]
                require(set(fact) == {"text", "kind"} and fact["kind"] in
                        ("products", "faq", "hours", "address", "contact"), "bad fact")
                items[token] = fact
            sizes = []
            for i in range(1, 5):
                prefix = key + str(i)
                pair = data["pairs"][prefix]
                refs = pair["requires"]
                require(len(set(refs)) == len(refs) and all(k in items and k.startswith(key) for k in refs),
                        "invalid evidence")
                require(pair["short"] != pair["casual"] and pair["answer"], "invalid pair")
                sizes.append(len(refs))
                pairs[prefix] = pair
                for style in (("short", "casual") if i % 2 else ("casual", "short")):
                    questions[prefix + "-" + style] = (key, pair[style])
            require(sorted(sizes) == [0, 1, 1, 2], "incorrect balance")
    return merchants, items, questions, pairs


def header(stage):
    require({k: replay.digest(HERE / k) for k in INPUTS} == INPUTS, "unexpected inputs")
    return dict(stage=stage, application=REVISIONS[stage], model=cpu.MODEL_HASH, runtime=cpu.ARCHIVE_HASH,
                flags=cpu.FLAGS, settings=SETTINGS, inputs=INPUTS, runner=replay.digest(SCRIPT),
                helper=replay.digest(replay.SCRIPT), launcher=replay.digest(Path(cpu.__file__)),
                seed=replay.digest(original.SCRIPT))


def generate(stage, output):
    require(os.getenv("GEO_ISOLATED") == "1" and os.getenv("GEO_SKIP_EMBED") == "1"
            and os.getenv("HF_HUB_OFFLINE") == "1"
            and re.fullmatch(r"postgresql\+psycopg://geo_isolated:[a-f0-9]{48}@127\.0\.0\.1:\d+/postgres",
                             os.getenv("DATABASE_URL", "")), "disposable database required")
    target = Path.cwd().resolve()
    sys.path.insert(0, str(target))
    from app.db import SessionLocal
    from app.llm.base import LanguageModel, ModelCallError
    from app.models import Conversation
    from app.qa.service import answer_events
    require(all(Path(mod.__file__).resolve().is_relative_to(target) for key, mod in sys.modules.items()
                if key.startswith("app.") and getattr(mod, "__file__", None)), "mixed app sources")

    class Local(LanguageModel):
        name, provider = "qwen3", "local_cpu"

        def __init__(self):
            self.requests = []

        def complete(self, messages):
            call = dict(messages=messages)
            self.requests.append(call)
            start = perf_counter()
            try:
                response = cpu.request(port, messages)
                choice = response["choices"][0]
                self.last_finish_reason = choice["finish_reason"]
                call.update(raw=choice["message"]["content"], finish=self.last_finish_reason,
                            usage=response.get("usage"), response_model=response["model"])
                return call["raw"]
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                call["failure"] = type(exc).__name__
                raise ModelCallError("本地生成请求失败。") from exc
            finally:
                call["elapsed_ms"] = round((perf_counter() - start)*1000, 2)

    meta = header(stage)
    require(json.loads((output.parent / "plan.json").read_bytes())[stage] == meta, "run plan drift")
    merchants, items, questions, _ = documents()
    cpu.GENERATION = dict(SETTINGS)
    with SessionLocal() as db, cpu.local_server() as port, output.open("x", encoding="utf-8", newline="\n") as out:
        ids = original.seed(db, merchants, items)
        previous = cpu.digest(meta)
        for qid, (key, question) in questions.items():
            cid = uid("chat-" + qid)
            db.add(Conversation(id=cid, merchant_id=uid(key)))
            db.commit()
            model = Local()
            start = perf_counter()
            events = list(answer_events(db, cid, question, "", False, model))
            duration = round((perf_counter() - start)*1000, 2)
            require(events[-1][0] == "done", "interrupted response")
            final = events[-1][1]
            answer = {k: final[k] for k in ("trust", "status", "content", "refuse_reason")}
            evidence = sorted(ids[h["item_id"]] for h in final["sources"])
            cited = sorted(ids[h["item_id"]] for h in final["sources"] if h["cited"])
            require(all(k[0] == key for k in evidence), "wrong merchant")
            record = dict(question_id=qid, question=question, previous=previous, stage=stage,
                          finished_at=datetime.now(UTC).isoformat(), requests=model.requests,
                          elapsed_ms=duration, sources=evidence, cited=cited, **answer)
            previous = record["sha256"] = cpu.digest(record)
            out.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            print(stage, qid, len(model.requests), final["status"], flush=True)
        print(stage, "terminal", previous, flush=True)


def run(dest):
    documents()
    dest.mkdir(exist_ok=False)
    plan = {s: header(s) for s in REVISIONS}
    (dest / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8", newline="\n")
    for stage, revision in REVISIONS.items():
        with tempfile.TemporaryDirectory(prefix="geo-local-qa-") as folder:
            archive = Path(folder) / "source.zip"
            subprocess.run(["git", "archive", "--format=zip", "-o", archive, revision, "apps/api/app",
                            "apps/api/alembic", "apps/api/alembic.ini"], cwd=replay.ROOT, check=True)
            with ZipFile(archive) as z:
                z.extractall(folder)
            target = Path(folder) / "apps/api"
            with cluster() as env:
                subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
                subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT,
                                "--worker", stage, "--output", dest / (stage + ".jsonl")],
                               cwd=target, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=REVISIONS, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.worker:
        generate(args.worker, args.output.resolve())
    else:
        run(args.output.resolve())

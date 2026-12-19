"""Two fixed local app snapshots, synthetic development inputs and a CPU-only model."""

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

HERE = replay.BASE.parent / "qa_generation"
REVISIONS = {"before": replay.REVISION, "after": "aabd69f50c8b15d70e40e648924e8932e2aec009"}
SETTINGS = dict(model="qwen3", temperature=0, seed=42, max_tokens=256, cache_prompt=False)
INPUTS = {"dining.json": "8f24968781305858e2e41031116ebbf0cbe35770f1fa73121498b27aaa95b3f7",
          "mouse.json": "3594b7ea7c7a2314ecfe6da0623725f693319708f638b1f7f0e293f87b5f8aa4"}
require = replay.require
uid = replay.uid


def header(stage):
    require({k: replay.digest(replay.BASE / k) for k in INPUTS} == INPUTS, "unexpected data")
    return dict(stage=stage, application=REVISIONS[stage], model=cpu.MODEL_HASH, runtime=cpu.ARCHIVE_HASH,
                flags=cpu.FLAGS, settings=SETTINGS, inputs=INPUTS, runner=replay.digest(SCRIPT),
                helper=replay.digest(replay.SCRIPT), launcher=replay.digest(Path(cpu.__file__)),
                protocol=replay.digest(HERE / "protocol.md"))


def seed(db, merchants, items):
    from app.knowledge.service import refresh_conflicts
    from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
    for key, (name, sector) in merchants.items():
        db.add(Merchant(id=uid(key), name=name, industry=sector, site=f"https://{key}.example.test"))
    db.flush()
    for key in merchants:
        db.add(KnowledgeLibrary(id=uid("kb-" + key), merchant_id=uid(key)))
    db.flush()
    ids = {}
    for key, row in items.items():
        iid = uid("item-" + key)
        ids[iid] = key
        db.add(KnowledgeItem(id=iid, kind=row["kind"], library_id=uid("kb-" + key[0]),
                             content=row["text"], evidence=row["text"], review_status="confirmed",
                             source_url=f"https://{key[0]}.example.test/{key}", trust_status="extracted",
                             credibility_score=80, source_class="official_site", freshness_status="fresh"))
    for key in merchants:
        refresh_conflicts(db, uid("kb-" + key))
    db.commit()
    return ids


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
    merchants, items, questions = replay.documents()
    cpu.GENERATION = dict(SETTINGS)
    with SessionLocal() as db, cpu.local_server() as port, output.open("x", encoding="utf-8", newline="\n") as out:
        ids = seed(db, merchants, items)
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

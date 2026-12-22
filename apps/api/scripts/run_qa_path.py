"""Collect evidence and saved replies from one frozen application in an empty local database."""
import argparse
from copy import deepcopy
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parents[1]))
from scripts import run_qa_fresh as fresh

base = fresh.base
cpu, uid, require, file_hash = base.cpu, base.uid, base.require, base.replay.digest
HERE = fresh.HERE.parent / "qa_path"
OLD = "20ed30013123d3b8800fb9f2521e51bc5bb669dc"
GROUPS = ("known", "new")
FIELDS = ("trust", "status", "content", "refuse_reason", "provider", "model_name", "error_message")
KINDS = ("products", "faq", "hours", "address", "contact")


def corpus(group):
    if group == "known":
        fresh.plan()
        return fresh.documents()
    require(group == "new", "unknown corpus")
    merchants, items, questions, pairs = {}, {}, {}, {}
    for filename, keys, sector in (("dining.json", "gh", "餐饮"), ("devices.json", "ij", "零售")):
        data = json.loads((HERE / filename).read_bytes())
        require(set(data["merchants"]) == set(keys) and len(data["items"]) == 12
                and len(data["pairs"]) == 8, "wrong size")
        for key in keys:
            merchants[key] = (data["merchants"][key], sector)
            for n in range(1, 7):
                token = key + f"{n:02d}"
                row = data["items"][token]
                require(set(row) == {"text", "kind"} and row["kind"] in KINDS
                        and row["text"].strip() and "\n" not in row["text"], "bad item")
                items[token] = row
            sizes = []
            for n in range(1, 5):
                token = key + str(n)
                pair = data["pairs"][token]
                refs = pair["requires"]
                require(set(pair) == {"short", "casual", "requires", "answer"} and pair["answer"].strip()
                        and pair["short"] != pair["casual"] and len(set(refs)) == len(refs)
                        and all(r in items and r.startswith(key) for r in refs), "bad question")
                pairs[token] = pair
                sizes.append(len(refs))
                for style in (("short", "casual") if n % 2 else ("casual", "short")):
                    questions[token+"-"+style] = (key, pair[style])
            require(sorted(sizes) == [0, 1, 1, 2], "wrong evidence counts")
    require(len(set(questions.values())) == 32, "duplicate question")
    return merchants, items, questions, pairs


def meta(revision, group):
    require(bool(re.fullmatch(r"[0-9a-f]{40}", revision)), "use a complete revision")
    inputs = corpus(group)
    return dict(version="qa-path-1", group=group, application=revision,
                model=cpu.MODEL_HASH, runtime=cpu.ARCHIVE_HASH, flags=cpu.FLAGS,
                settings=base.SETTINGS, corpus=cpu.digest(inputs), protocol=file_hash(HERE/"protocol.md"),
                tools={p.name: file_hash(p) for p in
                       (SCRIPT, fresh.SCRIPT, base.SCRIPT, base.replay.SCRIPT, Path(cpu.__file__),
                        base.original.SCRIPT, SCRIPT.with_name("isolated_check.py"))})


def _proof(payload, ids, owner, items):
    result = {}
    for source in payload["sources"]:
        key = ids[source["item_id"]]
        require(key.startswith(owner) and key not in result and items[key]["text"] == source["evidence"]
                and source["content"] == source["evidence"] and source["kind"] == items[key]["kind"]
                and source["source_url"] == f"https://{owner}.example.test/{key}", "bad displayed evidence")
        result[key] = source["cited"]
    return dict(sources=sorted(result), cited=sorted(k for k in result if result[k]),
                **{k: payload[k] for k in FIELDS})


def generate(dest, revision, group):
    require(os.getenv("GEO_ISOLATED") == "1" and os.getenv("GEO_SKIP_EMBED") == "1"
            and os.getenv("HF_HUB_OFFLINE") == "1"
            and re.fullmatch(r"postgresql\+psycopg://geo_isolated:[a-f0-9]{48}@127\.0\.0\.1:\d+/postgres",
                             os.getenv("DATABASE_URL", "")), "temporary local database required")
    target = Path.cwd().resolve()
    sys.path.insert(0, str(target))
    from app.db import SessionLocal
    from app.llm.base import LanguageModel, ModelCallError
    from app.models import ChatMessage, Conversation
    from app.qa import service, grounding
    require(all(Path(mod.__file__).resolve().is_relative_to(target) for key, mod in sys.modules.items()
                if key.startswith("app.") and getattr(mod, "__file__", None)), "mixed source directories")
    setup = meta(revision, group)
    require(json.loads((dest/"plan.json").read_bytes()) == setup, "plan changed")
    merchants, items, questions, _ = corpus(group)

    class Local(LanguageModel):
        name, provider = "qwen3", "local_cpu"

        def __init__(self):
            self.calls = []

        def complete(self, messages):
            call = dict(messages=deepcopy(messages), scope=len(trace["views"])-1)
            self.calls.append(call)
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

    search, prepare, finish = service.search_for_answer, service.prepare_evidence, service.finalize

    def observe_search(*args, **kwargs):
        outcome = search(*args, **kwargs)
        trace["retrieved"] = [ids[h.item_id] for h in outcome.hits]
        return outcome

    def observe_view(*args, **kwargs):
        view = prepare(*args, **kwargs)
        keys = [ids[h.item_id] for h in view.hits]
        require(all(items[key]["text"] == hit.content for key, hit in zip(keys, view.hits, strict=True)),
                "unexpected truncation in short synthetic material")
        trace["views"].append(dict(keys=keys, text=view.text))
        return view

    def observe_final(raw, scope, **kwargs):
        trace["final_input"] = dict(raw=raw, keys=[ids[h.item_id] for h in scope.hits],
                                    declared=grounding.parse_output(raw).get("cited_item_ids"))
        return finish(raw, scope, **kwargs)

    cpu.GENERATION = dict(base.SETTINGS)
    with SessionLocal() as db, cpu.local_server() as port, (dest/"answers.jsonl").open(
            "x", encoding="utf8", newline="\n") as out:
        ids = base.original.seed(db, merchants, items)
        previous = cpu.digest(setup)
        for qid, (key, question) in questions.items():
            cid = uid("qa-path-"+qid)
            db.add(Conversation(id=cid, merchant_id=uid(key)))
            db.commit()
            model = Local()
            trace = dict(views=[], final_input=None)
            with patch.object(service, "search_for_answer", observe_search), patch.object(
                    service, "prepare_evidence", observe_view), patch.object(service, "finalize", observe_final):
                start = perf_counter()
                events = list(service.answer_events(db, cid, question, "", False, model))
                elapsed = round((perf_counter()-start)*1000, 2)
            require(events[-1][0] == "done", "incomplete stream")
            final = events[-1][1]
            visible = _proof(final, ids, key, items)
            preview, = (p["sources"] for name, p in events if name == "sources")
            require(not any(s["cited"] for s in preview) and sorted(ids[s["item_id"]] for s in preview)
                    == visible["sources"], "unexpected preview")
            db.expire_all()
            saved = service.message_payload(db.get(ChatMessage, final["id"]))
            require(saved["conversation_id"] == cid and saved["role"] == "assistant"
                    and _proof(saved, ids, key, items) == visible, "reload mismatch")
            record = dict(question_id=qid, question=question, previous=previous, stage=group, **visible, **trace,
                          finished_at=datetime.now(UTC).isoformat(), requests=model.calls,
                          elapsed_ms=elapsed, reloaded=cpu.digest(visible), timings=final["timings"])
            previous = record["sha256"] = cpu.digest(record)
            out.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            print(group, qid, len(model.calls), final["status"], flush=True)
        print("terminal", previous, flush=True)


def execute(dest, revision, group):
    setup = meta(revision, group)
    dest.mkdir(exist_ok=False)
    (dest/"plan.json").write_text(json.dumps(setup, indent=2)+"\n", encoding="utf8", newline="\n")
    with tempfile.TemporaryDirectory(prefix="geo-path-") as tmp:
        path = Path(tmp)
        archive = path/"app.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", archive, revision, "apps/api/app",
                        "apps/api/alembic", "apps/api/alembic.ini"], cwd=base.replay.ROOT, check=True)
        with ZipFile(archive) as src:
            src.extractall(path)
        target = path/"apps/api"
        with base.cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT, "--worker", "--output", dest,
                            "--rev", revision, "--group", group], cwd=target, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--group", choices=GROUPS, required=True)
    parser.add_argument("--rev", default=OLD)
    args = parser.parse_args()
    (generate if args.worker else execute)(args.output.resolve(), args.rev, args.group)

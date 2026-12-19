"""Replay pre-generation QA decisions on the 24 known synthetic development claims.

Only local structured items are seeded. A tripwire stops generation, without an
answer or a model. The baseline is available from Git, never fetched remotely.
"""
from collections import Counter
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
API = SCRIPT.parents[1]
ROOT = API.parents[1]
BASE = ROOT / "research/fixtures/constraint_dev"
REVISION = "3fdaa3116158d186501494e850bed5793c3d98c3"
VERSION = "scope-replay-v1"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def documents():
    items, queries, merchants = {}, {}, {}
    for name in ("dining", "mouse"):
        doc = json.loads((BASE / (name + ".json")).read_text(encoding="utf-8"))
        require((doc["origin"], doc["split"]) == ("synthetic", "development"), "synthetic development only")
        require(len(doc["queries"]) == 12 and len(doc["evidence"]) == 15, "unexpected counts")
        for k, title in doc["merchants"].items():
            merchants[k] = (title, "餐饮" if name == "dining" else "零售")
        for row in doc["evidence"]:
            items[row["id"]] = row
        for row in doc["queries"]:
            queries[row["id"]] = (row["scope"], f"能否确认“{row['text'].rstrip('。')}”？")
    require(len(items) == 30 and len(queries) == 24 and len(merchants) == 6, "duplicate ID")
    return merchants, items, queries


def uid(key):
    return str(uuid5(NAMESPACE_URL, VERSION + "/" + key))


def measure():
    require(os.getenv("GEO_ISOLATED") == "1" and os.getenv("GEO_SKIP_EMBED") == "1"
            and os.getenv("HF_HUB_OFFLINE") == "1"
            and re.fullmatch(r"postgresql\+psycopg://geo_isolated:[a-f0-9]{48}@127\.0\.0\.1:\d+/postgres",
                             os.getenv("DATABASE_URL", "")), "disposable database required")
    # In baseline mode the application lives in a separate temporary directory.
    target = Path.cwd().resolve()
    sys.path.insert(0, str(target))
    from app.db import SessionLocal
    from app.knowledge.service import refresh_conflicts
    from app.llm.base import LanguageModel, ModelCallError
    from app.models import Conversation, KnowledgeItem, KnowledgeLibrary, Merchant
    from app.qa.service import answer_events
    require(Path(sys.modules["app.qa.service"].__file__).resolve().is_relative_to(target), "wrong app")

    class Stop(LanguageModel):
        name, provider = "stop-before-generation", "offline"
        requests = 0

        def complete(self, messages):
            self.requests += 1
            raise ModelCallError("本次检查在模型入口停止。")

    merchants, items, queries = documents()
    refs = {uid("item-" + k): k for k in items}
    rows = []
    with SessionLocal() as db:
        for key, (name, sector) in merchants.items():
            db.add(Merchant(id=uid(key), name=name, industry=sector, site=f"https://{key}.example.test"))
        db.flush()
        for key in merchants:
            db.add(KnowledgeLibrary(id=uid("kb-" + key), merchant_id=uid(key)))
        db.flush()
        for iid, k in refs.items():
            row = items[k]
            db.add(KnowledgeItem(id=iid, kind=row["kind"], library_id=uid("kb-" + k[0]),
                                 content=row["text"], evidence=row["text"], review_status="confirmed",
                                 source_url=f"https://{k[0]}.example.test/{k}", trust_status="extracted",
                                 credibility_score=80, source_class="official_site", freshness_status="fresh"))
        for key in merchants:
            refresh_conflicts(db, uid("kb-" + key))
        flags = sorted(k for iid, k in refs.items() if db.get(KnowledgeItem, iid).conflict_group_id)
        db.commit()
        for qid, (key, question) in queries.items():
            cid = uid("chat-" + qid)
            db.add(Conversation(id=cid, merchant_id=uid(key)))
            db.commit()
            stop = Stop()
            events = list(answer_events(db, cid, question, "", False, stop))
            require(events[-1][0] == "done" and not any(k in ("delta", "token") for k, _ in events),
                    "incomplete or unexpected generation")
            done = events[-1][1]
            require(stop.requests in (0, 1) and bool(stop.requests) == (done["status"] == "failed"),
                    "unexpected model entry")
            sources = sorted(refs[s["item_id"]] for s in done["sources"])
            cited = sorted(refs[s["item_id"]] for s in done["sources"] if s["cited"])
            require(all(k[0] == key for k in sources), "merchant mismatch")
            if stop.requests:
                require(not done["content"], "generated answer")
                outcome = "generation_requested"
            elif done["trust"] == "grounded":
                require(len(cited) == 1 and items[cited[0]]["text"] in done["content"], "untraceable quote")
                outcome = "quote"
            else:
                outcome = done["refuse_reason"]
                require(outcome, "unclassified result")
            rows.append(dict(id=qid, question=question, outcome=outcome, sources=sources, cited=cited,
                             text=done["content"], trust=done["trust"]))
    # Record only source files shared by the app package and repository.
    dependencies = [p for name, mod in list(sys.modules.items()) if name.startswith("app.")
                    and (p := getattr(mod, "__file__", None)) and p.endswith(".py")]
    code = {Path(p).relative_to(target).as_posix(): digest(Path(p)) for p in dependencies}
    return dict(protocol=VERSION, script=digest(SCRIPT), code=sha256(json.dumps(code, sort_keys=True).encode()).hexdigest(),
                inputs={name: digest(BASE / name) for name in ("dining.json", "mouse.json")},
                flagged=flags, counts=dict(Counter(row["outcome"] for row in rows)), rows=rows)


def run(baseline):
    sys.path.insert(0, str(API))
    from scripts.isolated_check import cluster
    with tempfile.TemporaryDirectory(prefix="geo-scope-") as folder:
        target = API
        if baseline:
            snapshot = Path(folder) / "baseline.zip"
            subprocess.run(["git", "archive", "--format=zip", "-o", snapshot, REVISION, "apps/api/app",
                            "apps/api/alembic", "apps/api/alembic.ini"], cwd=ROOT, check=True)
            with ZipFile(snapshot) as archive:
                archive.extractall(folder)
            target = Path(folder) / "apps/api"
        with cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
            output = Path(folder) / "result.json"
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT, "--worker", output],
                           cwd=target, env=env, check=True)
            data = json.loads(output.read_text(encoding="utf-8"))
    return dict(version=REVISION if baseline else "current", **data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", action="store_true")
    mode.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = measure() if args.worker else run(args.baseline)
    if args.verify:
        require(report == json.loads(args.verify.read_text(encoding="utf-8")), "replay mismatch")
    if path := args.worker or args.output:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=False))

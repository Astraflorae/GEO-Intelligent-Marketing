"""Run the packaged planner while keeping late facts invisible to both retrieval attempts."""
import argparse
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from scripts import benchmark_diagnosis as d, observe_transfer as trial, twin_observe as worker
from scripts.transfer_score import INPUTS, load
from scripts.twin_run import digest, require, save
from app.research.evaluation_io import read_json

UPDATED = "87b2dfb04e28350c1c8d93834515117cf89954aa590ba54640a25f07d1888e61"
RECORDS = {
    "before": "dd2dd387a84772a5dca0fb20f9945aa27756ebeec0ad2edd21879745d56d7e9c",
    "after": "02140026adf762a50dbed74cc1a75d356c1ef78705944f51d8fa5855b76fddb1",
}


def collect(data):
    d.guard()
    worker._validate(data)
    source = digest(worker._sources())
    require(source in {trial.SOURCE["review"], UPDATED}, "wrong application version")
    from app.db import SessionLocal
    from app.degeo import planner, retrieve, tools
    from app.models import KnowledgeItem, PagePassage
    from sqlalchemy import select
    normalized = dict(data, kb=[dict(x, kind=worker.KIND_MAP.get(x["kind"], x["kind"])) for x in data["kb"]])
    ids = {d.uid(row["id"]): row["id"] for row in data["site"] + data["kb"]}
    available = set(data["index_snapshot"]) | {row["id"] for row in data["site"]}
    results = []
    with SessionLocal() as index, SessionLocal() as supply:
        for t in (KnowledgeItem, PagePassage):
            require(index.scalar(select(t.id).limit(1)) is None, "not empty")
        worker._seed(index, normalized)
        index.commit()  # Isolated temporary database. Both transactions can see the index snapshot.
        d.seed(supply, normalized, late=True)
        require(set(index.scalars(select(KnowledgeItem.id))) == {d.uid(i) for i in data["index_snapshot"]}, "index moved")
        require(set(supply.scalars(select(KnowledgeItem.id))) == {d.uid(i["id"]) for i in data["kb"]}, "supply")
        for q in data["questions"]:
            owner = q["merchant"]
            chain = []

            def search(db, *args, **kwargs):
                # Only substitute the read transaction. No changes to routing, scores, query or limits.
                require(db is supply, "session")
                result = tools.search_knowledge(index, *args, **kwargs)
                hits = [ids[x["id"]] for x in result["hits"]]
                require(all(x[0] == owner and x in available for x in hits), "late or foreign hit")
                chain.append(dict(query=result["question"], hits=hits, route=result["diagnostics"]["route"]["channel"]))
                return result

            count = sum(x["id"][0] == owner for x in data["site"])
            crawl = dict(status="completed" if count else "never", pages_ok=count, bounded=True)
            with patch.object(planner, "search_knowledge", search), patch.object(retrieve, "search_knowledge", search):
                r = planner.plan_one(supply, d.uid(owner), {"text": q["text"], "question_type": "decision"},
                                     merchant=dict(name=data["merchants"][owner]), diagnosis={}, crawl=crawl,
                                     knowledge={}, visibility={}, enable_exposure=False)
            require(not any(a["auto_publish"] for a in r["actions"]), "publish")
            selected = [ids[doc["id"]] for k in ("site_doc", "kb_doc")
                        if (doc := r["dual_evidence"][k]) and doc["sufficient"]]
            results.append(dict(id=q["id"], verdict=r["verdict"], selected=selected, search=chain,
                                proposed=any(a["type"] == "publish_on_site" for a in r["actions"])))
        supply.rollback()
    return dict(source=source, rows=results)


def grade(batch, rows):
    cases, data, key = trial.build(batch)
    require(digest([cases, data, key]) == INPUTS[batch], "cohort drift")
    once = load(batch + "-review")["rules"]["full"]
    valid = set(data["index_snapshot"]) | {x["id"] for x in data["site"]}
    counts = dict(n=0, correct=0, strict=0, retries=0, proposals=0, wrong_proposals=0, changed=0)
    for row, old, q in zip(rows, once, data["questions"], strict=True):
        require(row["id"] == old["id"] == q["id"], "order")
        require(1 <= len(row["search"]) <= 3 and row["search"][0]["query"] == q["text"], "query")
        for call in row["search"]:
            require(all(x in valid and x[0] == q["merchant"] for x in call["hits"]), "unavailable hit")
        t = key[row["id"]]
        ok = ("insufficient" if row["verdict"] == "theme_only" else row["verdict"]) == t["expected"]
        row.update(case=t["case"], expected=t["expected"], correct=ok, support=t["support"], single=old["verdict"])
        counts["n"] += 1
        counts["correct"] += ok
        counts["strict"] += ok and set(row["selected"]) == set(t["support"].values())
        counts["retries"] += len(row["search"]) - 1
        counts["proposals"] += row["proposed"]
        counts["wrong_proposals"] += row["proposed"] and (
            t["expected"] != "missing_site" or t["support"].get("kb") not in row["selected"])
        counts["changed"] += row["verdict"] != row["single"]
    return dict(counts=counts, rows=rows)


def run():
    from scripts.isolated_check import cluster
    out = dict(source=digest(worker._sources()), observed=datetime.now(UTC).isoformat(), results={})
    for batch in trial.BATCHES:
        _, data, _ = trial.build(batch)
        with cluster() as env:
            env.update(GEO_SKIP_EMBED="1", HF_HUB_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1")
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
            proc = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(Path(__file__).resolve()), "--worker"],
                                  cwd=API, env=env, check=True, input=json.dumps(data).encode(), stdout=subprocess.PIPE)
        observed = json.loads(proc.stdout)
        require(observed["source"] == out["source"], "source changed")
        out["results"][batch] = grade(batch, observed["rows"])
        print(batch, out["results"][batch]["counts"], flush=True)
    return out


def verify():
    records, totals, changes = {}, {}, []
    for version, expected in RECORDS.items():
        record = read_json(trial.BASE / ("planner-" + version + ".json"))
        source = UPDATED if version == "after" else trial.SOURCE["review"]
        require(digest(record) == expected and record["source"] == source, "unsealed planner run")
        batches = records[version] = record["results"]
        require(set(batches) == set(trial.BATCHES), "missing cohort")
        totals[version] = {}
        for name, result in batches.items():
            checked = grade(name, deepcopy(result["rows"]))
            require(checked == result, "planner grade mismatch")
            totals[version][name] = checked["counts"]
    for batch in trial.BATCHES:
        old, new = (r[batch]["rows"] for r in records.values())
        for x, y in zip(old, new, strict=True):
            require(x["id"] == y["id"] and x["search"][0] == y["search"][0]
                    and len(x["search"]) == len(y["search"]), "changed initial retrieval or retry count")
            require(x["proposed"] == y["proposed"] and x["selected"] == y["selected"], "evidence or edit drift")
            if x["verdict"] != y["verdict"]:
                changes.append(dict(batch=batch, case=x["case"], expected=x["expected"],
                                    before=x["verdict"], after=y["verdict"], attempts=y["search"]))
    return dict(totals=totals, changes=changes, posthoc=True, formal_answers=0, published=0)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(collect(json.load(sys.stdin))))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--out", type=Path, help="collect in disposable PostgreSQL and write to a new file")
        args = parser.parse_args()
        if args.out:
            record = run()
            save(args.out, record)
            print(digest(record))
        else:
            print(json.dumps(verify(), ensure_ascii=False, indent=2))

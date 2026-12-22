"""Measure the excerpt probes without sending author labels or rationales to either worker."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from scripts import isolated_check
from scripts.twin_run import digest, require, save


def _seed(db, merchant, group):
    from app.models import CrawlJob, CrawledPage, KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage
    mid = str(uuid4())
    url = "https://sample.example/"
    db.add(Merchant(id=mid, name=merchant, site=url, industry=group[0]["industry"]))
    db.flush()
    library = KnowledgeLibrary(merchant_id=mid)
    db.add(library)
    db.flush()
    job = CrawlJob(library_id=library.id, merchant_id=mid, requested_url=url,
                   status="completed", pages_found=len(group), pages_done=len(group))
    db.add(job)
    db.flush()
    db.add(KnowledgeItem(library_id=library.id, kind=group[0]["kind"], content=group[0]["knowledge"],
                         review_status="confirmed", trust_status="manual", source_class="manual",
                         freshness_status="fresh", credibility_score=80, evidence="虚构资料，假定已确认。"))
    for i, row in enumerate(group):
        source_url = url + str(i)
        page = CrawledPage(job_id=job.id, url=source_url, final_url=source_url, status="ok")
        db.add(page)
        db.flush()
        db.add(PagePassage(merchant_id=mid, library_id=library.id, page_id=page.id, source_url=source_url,
                           content=row["page"], evidence=row["page"], source_class="official_site",
                           content_hash=sha256(row["page"].encode()).hexdigest(), freshness_status="fresh",
                           credibility_score=80))
    db.commit()
    return mid


def _group(api, db, merchant, rows):
    from app.models import KnowledgeItem
    prefix = "/api/degeo/preview/"
    mid = _seed(db, merchant, rows)

    def select(layer, content):
        reply = api.post(prefix + "sources", json=dict(merchant_id=mid, layer=layer))
        require(reply.status_code == 200 and reply.headers["cache-control"] == "no-store", "source lookup")
        selected, = [item for item in reply.json()["items"] if item["content"] == content]
        return {key: selected[key] for key in ("id", "revision")}

    def check(payload):
        response = api.post(prefix + "linked", json=payload)
        return dict(status=response.status_code, body=response.json(), payload_hash=digest(payload))

    results = []
    kb = select("knowledge", rows[0]["knowledge"])
    for row in rows:
        site = select("site", row["page"])
        payload = dict(merchant_id=mid, knowledge=kb, passage=site, question=row["question"], page=row["page"])
        # Apply the identical sequence to every condition, including the fully answered control.
        original = check(payload)
        draft = check(dict(payload, page=row["page"] + row["knowledge"]))
        restored = check(payload)
        results.append(dict(id=row["id"], merchant_id=mid, knowledge=kb, passage=site,
                            original=original, draft=draft, restored=restored))
    db.get(KnowledgeItem, kb["id"]).review_status = "needs_review"
    db.commit()
    for row, result in zip(rows, results, strict=True):
        result["revoked"] = check(dict(merchant_id=mid, knowledge=kb, passage=result["passage"],
                                       question=row["question"], page=row["page"]))
    return results


def _on_database():
    import os
    require(os.environ.get("GEO_ISOLATED") == "1", "isolated test cluster required")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.db import SessionLocal, engine
    from app.main import app
    from app.models import Merchant
    from scripts.benchmark_diagnosis import sources

    items = json.load(sys.stdin)
    groups = {}
    for row in items:
        require(set(row) == {"id", "industry", "kind", "question", "merchant", "page", "knowledge"}, "input fields")
        groups.setdefault(row["merchant"], []).append(row)
    observations = []
    with SessionLocal() as db:
        # The first migration creates six fictional merchants even on a new cluster.
        require(engine.url.username == "geo_isolated" and engine.url.host == "127.0.0.1"
                and engine.url.render_as_string(hide_password=False) == os.environ["DATABASE_URL"],
                "database is not the disposable cluster")
        require(set(db.scalars(select(Merchant.id))) ==
                {f"00000000-0000-4000-8000-{i:012}" for i in range(1, 7)}, "unexpected database rows")
        client = TestClient(app)
        try:
            for merchant, records in groups.items():
                observations.extend(_group(client, db, merchant, records))
        finally:
            client.close()
    data = dict(inputs=digest(items), sources=sources(), rows=observations)
    print("RESULT=" + json.dumps(data, allow_nan=False))


def _worker(code, args, items, **options):
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, *args],
                          input=json.dumps(items).encode(), check=True, stdout=subprocess.PIPE, **options)
    result, = [json.loads(line[7:]) for line in proc.stdout.splitlines() if line.startswith(b"RESULT=")]
    return result


def collect(previous_api, dest, old, fresh):
    dest.mkdir(parents=True, exist_ok=False)
    worker = """
import sys,json
sys.path.insert(0,sys.argv[1])
from scripts.preview_transfer import measure
obs, views = measure(json.load(sys.stdin),True)
print("RESULT="+json.dumps(dict(obs=obs,views=views),allow_nan=False))
"""
    fields = ("id", "merchant", "question", "page", "knowledge")
    trial = [{k: row[k] for k in fields} for row in fresh]
    versions = [("old", previous_api)] if previous_api else []
    for label, code in [*versions, ("trial", API)]:
        snapshot = _worker(worker, [str(code.resolve(strict=True))], old + trial)
        save(dest / (label + ".json"), snapshot)
        print(label, digest(snapshot), flush=True)
    collect_linked(dest, fresh)


def collect_linked(dest, fresh):
    with isolated_check.cluster() as env:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
        code = "import sys;sys.path.insert(0,sys.argv[1]);from scripts.linked_observe import _on_database;_on_database()"
        records = _worker(code, [str(API)], fresh, cwd=API, env=env)
    save(dest / "linked.json", records)
    print("linked", digest(records), flush=True)

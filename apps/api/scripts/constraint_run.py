"""One fixed, local, synthetic two-industry decision experiment; never accept live data."""
from datetime import UTC, datetime
from pathlib import Path
from importlib.metadata import version
import argparse
import http.client
import json
import math
import os
import re
import subprocess
import sys
import time

API = Path(__file__).resolve().parents[1]
ROOT = API.parents[1]
BASE = ROOT / "research/fixtures/constraint_dev"
sys.path.insert(0, str(API))
from scripts import benchmark_local_llm as llm, benchmark_retrieval as search
from app.research.evaluation_io import _parse, read_json


digest = llm.digest
VERSION = "merchant-claim-dev-1"
PUBLIC = {"dining": "13e13ffdf9e11067a65d6c8c16453066d4d4872ba92d0131a2380377d94222bd", "mouse": "cf9127774812b2b51a85f11aa3b0f6a34932a68fd106f8085902263aa9fd4ebb"}
GOLD = {"dining": "ee6c5400686aab67629831cc494cd533d3ffebe57c252aa494b3d9fbd2843bd3", "mouse": "b3ddb60616f32c4a2100650253ab4967b26831004355036dc16af935b5032df4"}
SEARCH_REV = "f7ff4b32c0f90718702586bb35f6549887976993"
RETRIEVAL_SOURCES = "68c2181b5750ede8b32f1ef1f9bb4c4722a65452a58ce031b8daa1fa1d606a46"
METHODS = ("direct", "vector", "keyword", "hybrid", "adaptive_no_graph", "adaptive")
DECISIONS = ("支持", "反驳", "未知", "冲突")
TOP = 3
SYSTEM = (
    "请判断商家陈述是否成立。资料逐条编号。有资料时只根据本次给出的资料判断，不能从别的型号、日期或服务推断。"
    "同条件来源互相矛盾选冲突，否则原文能推出陈述选支持，明确排除陈述选反驳，证据不足选未知。没有资料时可依靠可靠的已知信息判断，无法确定选未知，不得编造引用。"
    "缺少信息不等于反驳。只返回 JSON。decision 填支持、反驳、未知或冲突。citations 是引用数组，"
    "每项 source 为实际引用的整数编号，quote 从对应原文连续复制至少四个字符，保留决定结论的条件和数值。"
    "同编号只引用一次。冲突须引双方，未知请返回空数组。"
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["decision", "citations"],
    "properties": {
        "decision": {"type": "string", "enum": list(DECISIONS)},
        "citations": {"type": "array", "maxItems": TOP, "items": {
            "type": "object", "additionalProperties": False, "required": ["source", "quote"],
            "properties": {"source": {"type": "integer"}, "quote": {"type": "string"}}}},
    },
}
OPTIONS = {**llm.GENERATION, "max_tokens": 200, "response_format": {"type": "json_object", "schema": SCHEMA}}
FINGERPRINT = "b13368-7b923e60a"


def require(ok, error):
    if not ok:
        raise ValueError(error)


def public_data():
    """The retrieval and generation steps have no reason to open the label files."""
    data = dict(merchants={}, queries=[], evidence=[])
    for tag, expected in PUBLIC.items():
        part = read_json(BASE / (tag + ".json"))
        require(digest(part) == expected and part["origin"] == "synthetic" and part["split"] == "development"
                and set(part) == {"merchants", "queries", "evidence", "origin", "industry", "split"}, "inventory drift")
        scope = set(part["merchants"])
        require(len(scope) == 3 and scope.isdisjoint(data["merchants"]), "merchant scopes")
        data["merchants"].update(part["merchants"])
        for name, keys, count in (("evidence", {"id", "kind", "text"}, 15), ("queries", {"id", "scope", "text"}, 12)):
            rows = part[name]
            require(len(rows) == count and all(set(r) == keys and r["text"].strip() for r in rows), "inventory fields")
            require(all((r["id"][0] if name == "evidence" else r["scope"]) in scope for r in rows), "foreign scope")
            data[name].extend([{**r, "sector": tag} for r in rows])
    for name in ("evidence", "queries"):
        require(len({r["id"] for r in data[name]}) == len(data[name]), "duplicate item")
    return data


def spec():
    return dict(study=VERSION, origin="synthetic", split="development", data=PUBLIC, labels=GOLD,
                rank_limit=search.LIMIT, top=TOP, search_revision=SEARCH_REV, search_sources=RETRIEVAL_SOURCES,
                methods=list(METHODS), generation=OPTIONS, instruction=SYSTEM,
                schedule="left rotation by zero-based question index", model=llm.WEIGHT,
                model_sha256=llm.MODEL_HASH, runtime_sha256=llm.ARCHIVE_HASH,
                runtime_fingerprint=FINGERPRINT, flags=llm.FLAGS, paid_calls=0, formal_answers=0)


def _seed(db, data, vectors):
    """Reuse the public retrieval entry points. No conflict labels are preloaded."""
    from app.knowledge.service import refresh_conflicts
    from app.models import KnowledgeItem, KnowledgeLibrary, Merchant, PagePassage

    uid = lambda name: search.stable_id(VERSION + "/" + name)
    scopes, libraries, ids = {}, {}, {}
    for key, name in data["merchants"].items():
        sector = next(row["sector"] for row in data["evidence"] if row["id"][0] == key)
        scopes[key], libraries[key] = uid("merchant-" + key), uid("library-" + key)
        db.add(Merchant(id=scopes[key], name=name, industry={"dining": "餐饮", "mouse": "零售"}[sector],
                        site=f"https://{key}.test"))
        db.add(KnowledgeLibrary(id=libraries[key], merchant_id=scopes[key]))
    db.flush()
    for row, vector in zip(data["evidence"], vectors, strict=True):
        eid = row["id"]
        key = eid[0]
        item, passage = uid("item-" + eid), uid("page-" + eid)
        ids[item] = ids[passage] = eid
        shared = dict(library_id=libraries[key], content=row["text"], evidence=row["text"],
                      source_url=f"https://{key}.test/{eid}", credibility_score=80,
                      source_class="official_site", freshness_status="fresh")
        db.add(KnowledgeItem(**shared, id=item, kind=row["kind"], trust_status="extracted", review_status="confirmed"))
        db.add(PagePassage(**shared, id=passage, merchant_id=scopes[key], embedding=vector, content_hash=digest(row["text"])))
    db.flush()
    for library in libraries.values():
        refresh_conflicts(db, library)
    flagged = [row["id"] for row in data["evidence"]
               if db.get(KnowledgeItem, uid("item-" + row["id"])).conflict_group_id]
    return scopes, ids, flagged


def source_version():
    return digest({p: digest((API / p).read_text(encoding="utf-8")) for p in search.source_hashes()})


def measure():
    require(os.getenv("GEO_ISOLATED") == "1" and os.getenv("HF_HUB_OFFLINE") == "1" and
            re.fullmatch(r"postgresql\+psycopg://geo_isolated:[0-9a-f]{48}@127\.0\.0\.1:\d+/postgres",
                         os.getenv("DATABASE_URL", "")), "requires isolated launcher")
    require(source_version() == RETRIEVAL_SOURCES, "unexpected retrieval code")
    from app.db import SessionLocal
    from app.retrieval import embedder
    from app.retrieval.hybrid import VECTOR_FLOOR

    data = public_data()
    vectors = embedder.embed_passages([r["text"] for r in data["evidence"]])
    require(all(v and len(v) == 512 for v in vectors) and embedder.embed_query("预热向量模型"), "offline model missing")
    traces = []
    with SessionLocal() as db:
        scopes, ids, flagged = _seed(db, data, vectors)
        for method in METHODS[1:]:
            search.retrieve(db, method, "预热查询", scopes["a"])
        for q, method in order(data):
            if method == "direct":
                continue
            db.expunge_all()
            embedder._query_cache = None
            start = time.perf_counter_ns()
            result = search.retrieve(db, method, q["text"], scopes[q["scope"]])
            elapsed = round((time.perf_counter_ns()-start)/1e6, 4)
            diag = result.diagnostics or {}
            route = diag.get("route", {})
            require(diag.get("embed_status") != "fail", "embedding failed")
            ranking = list(dict.fromkeys(ids[hit.item_id] for hit in result.hits))
            traces.append(dict(qid=q["id"], method=method, ms=elapsed, ids=ranking,
                               channel=route.get("channel", method), attempts=route.get("attempts", [method]),
                               reason=route.get("reason", "固定检索方式")))
    require(source_version() == RETRIEVAL_SOURCES, "retrieval code changed")
    return dict(protocol=digest(spec()), vector_hash=digest(vectors), vector_model=embedder.MODEL_NAME,
                vector_floor=VECTOR_FLOOR, fastembed=version("fastembed"), onnxruntime=version("onnxruntime"),
                conflict_flags=flagged, traces=traces)


def order(data):
    for n, q in enumerate(data["queries"]):
        i = n % len(METHODS)
        for method in METHODS[i:] + METHODS[:i]:
            yield q, method


def _time(v):
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def make_plan(retrieval):
    data = public_data()
    require(retrieval["protocol"] == digest(spec()) and retrieval["vector_model"] == "BAAI/bge-small-zh-v1.5"
            and retrieval["vector_floor"] == 0.6, "wrong protocol")
    docs = {row["id"]: row["text"] for row in data["evidence"]}
    rows = retrieval["traces"]
    require(len(rows) == 120, "retrieval count")
    index = 0
    plan = []
    for q, method in order(data):
        ids = []
        if method != "direct":
            trace = rows[index]
            index += 1
            ranked = trace["ids"]
            require(trace["method"] == method and trace["qid"] == q["id"] and _time(trace["ms"])
                    and len(ranked) <= search.LIMIT and len(set(ranked)) == len(ranked)
                    and all(eid in docs and eid[0] == q["scope"] for eid in ranked)
                    and trace["attempts"] and (trace["channel"] == trace["attempts"][-1] or trace["channel"] == "combined" and trace["attempts"] == ["graph", "keyword"]), "retrieval binding")
            ids = ranked[:TOP]
        name = data["merchants"][q["scope"]]
        refs = "\n".join(f"{n}. {docs[eid]}" for n, eid in enumerate(ids, 1)) or "无"
        messages = [dict(role="system", content=SYSTEM),
                    dict(role="user", content=f"当前商家：{name}\n资料：\n{refs}\n陈述：{q['text']}")]
        plan.append(dict(qid=q["id"], method=method, ids=ids, prompt=digest(messages), messages=messages))
    return plan



FROZEN_PLAN = "d15a3d5a41c333c39332bdcdb7abf6944a769e416e9e4baaff26329c34342913"


def manifest(retrieval):
    tasks = make_plan(retrieval)
    return dict(spec=spec(), retrieval_sha256=digest(retrieval),
                trials=[{k: v for k, v in task.items() if k != "messages"} for task in tasks])


def pinned():
    retrieval = read_json(BASE / "retrieval.json")
    plan = read_json(BASE / "plan.json")
    require(digest(plan) == FROZEN_PLAN == digest(manifest(retrieval)), "plan or inputs have changed")
    return retrieval, make_plan(retrieval)


def _save(name, data):
    with (BASE / name).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, allow_nan=False, ensure_ascii=False, indent=2)
        stream.write("\n")


def prepare():
    from scripts.isolated_check import cluster
    require(not any((BASE / name).exists() for name in ("retrieval.json", "plan.json", "answers.jsonl")),
            "new workspace with unused fixture paths required")
    with cluster() as env:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
        env.pop("GEO_SKIP_EMBED", None)
        env["HF_HUB_OFFLINE"] = "1"
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--worker"],
                       cwd=API, env=env, check=True)


def _call(port, messages):
    conn = http.client.HTTPConnection(llm.HOST, port, timeout=60)
    try:
        body = json.dumps({**OPTIONS, "messages": messages}, allow_nan=False).encode()
        conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"local server status {response.status}")
        return _parse(response.read())
    finally:
        conn.close()


def run():
    _, tasks = pinned()
    path = BASE / "answers.jsonl"
    require(not path.exists(), "refusing to replace a trial")
    prev = FROZEN_PLAN
    with llm.local_server() as port, path.open("x", encoding="utf-8", newline="\n") as stream:
        for n, task in enumerate(tasks, 1):
            record = {k: v for k, v in task.items() if k != "messages"}
            record.update(index=n, started_at=datetime.now(UTC).isoformat(), prev=prev, response=None, error=None)
            start = time.perf_counter_ns()
            try:
                record["response"] = _call(port, task["messages"])
            except (OSError, http.client.HTTPException, ValueError) as exc:
                record["error"] = type(exc).__name__
            record["elapsed_ms"] = round((time.perf_counter_ns() - start) / 1e6, 4)
            prev = digest(record)
            record["sha256"] = prev
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            if n % 12 == 0:
                print(f"{n}/{len(tasks)}", flush=True)
    print("Terminal record", prev)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", action="store_true", help="collect retrieval traces before sealing a new plan")
    group.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--run", action="store_true", help="one local pass over the pinned plan")
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.worker:
        results = measure()
        plan = manifest(results)
        _save("retrieval.json", results)
        _save("plan.json", plan)
        print("Plan", digest(plan))
    else:
        run()


if __name__ == "__main__":
    main()

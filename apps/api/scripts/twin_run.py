"""Controlled diagnostic interventions on eight synthetic cases. No live database or remote models."""
import argparse
from datetime import UTC, datetime
import http.client
import json
import os
from pathlib import Path
import sys
import time

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from app.research.evaluation_io import _parse, read_json
from scripts import benchmark_local_llm as llm

BASE = API.parents[1] / "research/fixtures/diagnosis_twins"
digest = llm.digest
DATA = dict(dining="a2f80e0b0f642f187f148c2a53e842e4a38f06896c4d3a2f8decfc1ba663cd08",
            mouse="bcad005eec15eff136ded1e440e55387fc4a7139a18da58bae4d1e48d93653f7")
VERSION = "paired-supply-dev-1"
RULES = ("full", "no_route", "no_graph", "no_fact_check")
SEARCH = ("vector", "keyword", "hybrid", "adaptive")
METHODS = ("direct", *SEARCH, "inventory")
# Each intervention changes availability, never the merchant, question, or content of any retained fact.
# Truth describes the injected condition BEFORE an algorithm introduces further mistakes.
SCENES = {
    "covered":      (True,  True,  True,  True),
    "extract_gap":  (True,  True,  False, False),
    "retrieve_gap": (True,  True,  True,  False),
    "missing_site": (True,  False, True,  True),
    "crawl_gap":    (False, False, True,  True),
    "insufficient": (True,  False, False, False),
}
LABELS = dict(zip(("已覆盖", "漏抽取", "漏检索", "缺网页", "未采集", "证据不足"), SCENES, strict=True))
SYSTEM = (
    "为商家诊断一个问题。只判断同一对象、型号、分店、用途和时段的事实，不能借用相似对象。"
    "网页未采集选未采集。知识已确认但未进索引选漏检索。网页和已索引知识都能回答选已覆盖。"
    "只有网页能回答选漏抽取。只有已索引知识能回答且已采集的网页确实缺少这一事实选缺网页。"
    "都无法回答或现有证据不足以判断时选证据不足。检索没返回某条不等于它不存在。"
    "只输出JSON。decision填诊断，site与kb分别填直接回答问题的网页和知识编号，没有填0。"
    "fact从所引资料逐字复制一整条能回答的原文，不带编号。无依据填空字符串。"
)
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["decision", "site", "kb", "fact"],
          "properties": {"decision": {"type": "string", "enum": list(LABELS)},
                         "site": {"type": "integer", "enum": list(range(7))},
                         "kb": {"type": "integer", "enum": list(range(7))}, "fact": {"type": "string"}}}
OPTIONS = {**llm.GENERATION, "max_tokens": 144, "response_format": {"type": "json_object", "schema": SCHEMA}}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cases():
    result = []
    for sector, expected in DATA.items():
        obj = read_json(BASE / (sector + ".json"))
        require(digest(obj) == expected and obj["origin"] == "synthetic" and obj["split"] == "development"
                and len(obj["cases"]) == 4, "changed synthetic input")
        for case in obj["cases"]:
            require(set(case) == {"id", "merchant", "question", "kind", "site", "kb", "check", "foil_site",
                                  "foil_kb", "unrelated_site", "unrelated_kb", "unrelated_kind"}, "case fields")
            result.append(dict(case, industry=obj["industry"], sector=sector))
    require(len(set(c["id"] for c in result)) == 8, "case identities")
    return result


def build():
    """Materialize the two tables, a lagged retrieval index and a separate intervention key."""
    trials = [(c, scene) for c in cases() for scene in SCENES]
    trials.sort(key=lambda t: digest([VERSION, "order", t[0]["id"], t[1]]))
    public = dict(merchants={}, industries={}, site=[], kb=[], index_snapshot=[], questions=[])
    key = {}
    for owner, (case, scene) in zip("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKL", trials, strict=True):
        public["merchants"][owner] = case["merchant"]
        public["industries"][owner] = case["industry"]
        qid = digest([VERSION, "query", owner])[:12]
        public["questions"].append(dict(merchant=owner, text=case["question"], id=qid))
        crawled, on_site, in_kb, indexed = SCENES[scene]
        support = {}
        for layer, present in (("site", on_site), ("kb", in_kb)):
            if layer == "site" and not crawled:
                continue
            roles = sorted(("", "foil_", "unrelated_"), key=lambda r: digest([VERSION, case["id"], layer, r]))
            for rank, role in enumerate(roles, 1):
                if not role and not present:
                    continue
                did = owner + ("0" if layer == "site" else "1") + str(rank)
                doc = dict(id=did, text=case[role + layer])
                if not role:
                    support[layer] = did
                if layer == "kb":
                    doc["kind"] = case["unrelated_kind" if role == "unrelated_" else "kind"]
                    if role or indexed:
                        public["index_snapshot"].append(did)
                public[layer].append(doc)
        key[qid] = dict(case=case["id"], sector=case["sector"], expected=scene, support=support)
    require(len(key) == 48, "duplicate query")
    return public, key


def documents(data):
    return {row["id"]: dict(row, layer=layer) for layer in ("site", "kb") for row in data[layer]}


def prompt(data, docs, query, ids, method):
    owner = query["merchant"]
    lines = ["商家：" + data["merchants"][owner], "问题：" + query["text"]]
    if method == "direct":
        lines.append("未提供资料，采集状态未知。")
    else:
        crawled = any(r["id"][0] == owner for r in data["site"])
        lines.append("网页采集：" + ("已完成" if crawled else "未采集"))
        lines.append("以下为该商家全部网页与知识：" if method == "inventory" else "以下为检索返回的部分资料：")
        for i, did in enumerate(ids, 1):
            row = docs[did]
            tag = "网页" if row["layer"] == "site" else (
                "已确认知识，已索引" if did in data["index_snapshot"] else "已确认知识，未索引")
            lines.append(f"{i}（{tag}）{row['text']}")
    return [dict(role="system", content=SYSTEM), dict(role="user", content="\n".join(lines))]


def plan(data, traces):
    docs = documents(data)
    require(set(traces["rules"]) == set(RULES) and set(traces["search"]) == set(SEARCH), "method inventory")
    questions = data["questions"]
    for rows in (*traces["rules"].values(), *traces["search"].values()):
        require([r["id"] for r in rows] == [q["id"] for q in questions], "missing or reordered observation")
    tasks = []
    for i, q in enumerate(questions):
        owner = q["merchant"]
        available = {d for d in docs if d[0] == owner}
        visible = {d for d in available if docs[d]["layer"] == "site" or d in data["index_snapshot"]}
        for method in METHODS[i % 6:] + METHODS[:i % 6]:
            if method == "inventory":
                ids = sorted(available, key=lambda d: digest([VERSION, "inventory", data["merchants"][owner], d[1:]]))
            elif method == "direct":
                ids = []
            else:
                ids = traces["search"][method][i]["hits"]
                require(len(ids) == len(set(ids)) <= 3 and set(ids) <= visible, "invalid item or exposure")
            messages = prompt(data, docs, q, ids, method)
            tasks.append(dict(qid=q["id"], method=method, ids=ids, prompt_hash=digest(messages), messages=messages))
    return tasks


def seal(data, traces):
    tasks = plan(data, traces)
    spec = dict(protocol=VERSION, synthetic=True, formal_answers=0, published=0, source_hashes=DATA,
                data_hash=digest(data), trace_hash=digest(traces), weight=llm.WEIGHT, model_hash=llm.MODEL_HASH,
                runtime_hash=llm.ARCHIVE_HASH, flags=llm.FLAGS, options=OPTIONS, system=SYSTEM,
                trials=[{k: v for k, v in task.items() if k != "messages"} for task in tasks])
    return spec, tasks


def save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def collect(folder):
    from scripts import twin_observe
    data, _ = build()
    folder.mkdir(exist_ok=False, parents=True)
    traces = twin_observe.run(data)
    spec, _ = seal(data, traces)
    save(folder / "traces.json", traces)
    save(folder / "plan.json", spec)
    print("plan", digest(spec))


def locked(folder, expected):
    data, key = build()
    traces = read_json(folder / "traces.json")
    spec, tasks = seal(data, traces)
    require(digest(spec) == expected == digest(read_json(folder / "plan.json")), "plan mismatch")
    return data, key, traces, tasks


def call(port, messages):
    request = json.dumps({**OPTIONS, "messages": messages}, allow_nan=False).encode()
    conn = http.client.HTTPConnection(llm.HOST, port, timeout=60)
    try:
        conn.request("POST", "/v1/chat/completions", request, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"local HTTP {response.status}")
        return _parse(response.read())
    finally:
        conn.close()


def generate(folder, expected):
    *_, tasks = locked(folder, expected)
    path = folder / "answers.jsonl"
    require(not path.exists(), "existing observations")
    prev = expected
    with llm.local_server() as port, path.open("x", encoding="utf8", newline="\n") as out:
        for n, task in enumerate(tasks, 1):
            row = {k: v for k, v in task.items() if k != "messages"}
            row.update(index=n, prev=prev, started_at=datetime.now(UTC).isoformat(), error=None, response=None)
            start = time.perf_counter_ns()
            try:
                row["response"] = call(port, task["messages"])
            except (OSError, http.client.HTTPException, ValueError) as exc:
                row["error"] = type(exc).__name__
            row["elapsed_ms"] = round((time.perf_counter_ns() - start) / 1e6, 4)
            row["sha256"] = prev = digest(row)
            out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
            if n % 12 == 0:
                print(f"{n}/{len(tasks)}", flush=True)
    print("terminal", prev)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["collect", "generate"])
    p.add_argument("folder", type=Path)
    p.add_argument("--plan", help="independently recorded digest of the locked plan")
    args = p.parse_args()
    if args.action == "collect":
        collect(args.folder)
    elif args.plan:
        generate(args.folder, args.plan)
    else:
        p.error("record the plan digest before running")

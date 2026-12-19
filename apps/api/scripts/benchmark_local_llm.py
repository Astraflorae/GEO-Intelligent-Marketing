"""Offline Qwen3 development comparison on the frozen synthetic dining retrieval traces.

No user-provided inference endpoints, questions, models or plugins. The scorer runs
separately and needs only Python's standard library and the repository fixtures.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "research/fixtures"
DATA = FIXTURES / "retrieval"
OUTPUT = FIXTURES / "local_llm_dev"
SANDBOX = ROOT / ".local/goal/llm"
WEIGHT = "Qwen3-0.6B-Q8_0.gguf"
MODEL_HASH = "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031"
ARCHIVE_HASH = "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f"
RETRIEVAL_HASH = "df7af554749a6a267314f5a95af560cf227a10c8abadfdf2d30caa7c07dbf600"
METHODS = ("direct", "vector", "hybrid", "adaptive")
HOST = "127.0.0.1"
FLAGS = [
    "--offline", "--no-agent", "--no-ui", "--no-slots", "--no-cache-prompt",
    "--alias", "qwen3", "--reasoning", "off", "--ctx-size", "2048", "--parallel", "1",
    "--threads", "6", "--threads-http", "2", "--n-gpu-layers", "0",
]
INSTRUCTION = (
    "请回答餐饮问题。若有资料，只根据相关原文作答，并列出所用序号。若无资料，可以依靠已知信息作答，来源留空。"
    "原文对同一条件说法不同，标为冲突并列出双方说法。资料不足或不确定时用未知，切勿猜测。"
    "请返回 JSON 对象，status 为可答、冲突或未知，answer 为简明中文回答，sources 为所用资料的整数序号数组。"
)
SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["可答", "冲突", "未知"]},
        "answer": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "integer"}, "maxItems": 3},
    },
    "required": ["status", "answer", "sources"],
    "additionalProperties": False,
}
GENERATION = {
    "model": "qwen3",
    "temperature": 0,
    "seed": 42,
    "max_tokens": 160,
    "cache_prompt": False,
    "response_format": {"type": "json_object", "schema": SCHEMA},
}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs():
    data = read_json(DATA / "dining.json")
    trace = read_json(DATA / "result_v6.json")
    identity = {k: v for k, v in trace.items() if k not in {"identity_hash", "traces", "summary"}}
    if (digest(identity) != RETRIEVAL_HASH or trace["identity_hash"] != RETRIEVAL_HASH
            or digest(trace["traces"]) != trace["trace_hash"] or digest(data) != trace["inputs"]["fixture"]
            or data["origin"] != "synthetic" or data["split"] != "development"):
        raise ValueError("expected the frozen synthetic dining development data and retrieval v6")
    return data, trace


def plan():
    data, trace = inputs()
    header = {
        "study": data["id"], "origin": "synthetic", "split": "development",
        "retrieval_sha256": RETRIEVAL_HASH, "fixture_sha256": digest(data), "k": 3,
        "weight": WEIGHT, "weight_sha256": MODEL_HASH, "runtime": "llama.cpp-b13368-win-cpu-x64",
        "runtime_zip_sha256": ARCHIVE_HASH, "flags": FLAGS, "generation": GENERATION,
        "methods": list(METHODS), "order": "rotate-left-by-question-index", "instruction": INSTRUCTION,
    }
    docs = {e["id"]: e["text"] for e in data["evidence"]}
    ranks = {m: {r["qid"]: r["evidence"][:3] for r in trace["traces"][m]} for m in METHODS[1:]}
    tasks = []
    for i, q in enumerate(data["queries"]):
        shift = i % len(METHODS)
        scope = f"当前商家：{data['merchants'][q['scope']]}\n" if "scope" in q else ""
        for method in METHODS[shift:] + METHODS[:shift]:
            ids = [] if method == "direct" else ranks[method][q["id"]]
            refs = "\n".join(f"{j}. {docs[rid]}" for j, rid in enumerate(ids, 1)) or "无"
            user = f"{scope}资料：\n{refs}\n问题：{q['text']}"
            tasks.append({"qid": q["id"], "method": method, "ids": ids, "messages": [
                {"role": "system", "content": INSTRUCTION}, {"role": "user", "content": user},
            ]})
    return header, tasks


def request(port, messages=None):
    # A direct HTTPConnection never consults proxy environment settings or follows redirects.
    client = http.client.HTTPConnection(HOST, port, timeout=2 if messages is None else 60)
    try:
        if messages is None:
            client.request("GET", "/health")
        else:
            body = json.dumps({**GENERATION, "messages": messages}).encode()
            client.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise OSError(f"local server status {response.status}")
        return json.loads(response.read())
    finally:
        client.close()


@contextmanager
def local_server():
    model, archive = SANDBOX / WEIGHT, SANDBOX / "runtime.zip"
    if sys.platform != "win32" or file_hash(model) != MODEL_HASH or file_hash(archive) != ARCHIVE_HASH:
        raise ValueError("expected the pinned Windows CPU archive and Qwen weights in .local/goal/llm")
    with tempfile.TemporaryDirectory(dir=SANDBOX) as folder:
        runtime = Path(folder)
        with zipfile.ZipFile(archive) as pack:
            for name in pack.namelist():
                if (name in {"llama-server.exe", "llama-server-impl.dll", "llama-common.dll", "ggml.dll",
                             "ggml-base.dll", "libomp.dll", "llama.dll", "mtmd.dll"}
                        or (name.startswith("ggml-cpu-") and name.endswith(".dll") and Path(name).name == name)):
                    pack.extract(name, runtime)
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        system = os.environ["SYSTEMROOT"]
        env = {k: folder for k in ("TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA")}
        env.update(SystemRoot=system, PATH=folder + ";" + system + "\\System32", HF_HUB_OFFLINE="1")
        proc = subprocess.Popen(
            [runtime / "llama-server.exe", "--host", HOST, "--port", str(port), "--model", model, *FLAGS],
            cwd=runtime, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"local server exited with code {proc.returncode}")
                try:
                    if request(port).get("status") == "ok":
                        break
                except (OSError, http.client.HTTPException):
                    pass
                time.sleep(0.2)
            else:
                raise TimeoutError("local model did not become ready")
            yield port
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def run(path):
    header, tasks = plan()
    if path.exists():
        raise FileExistsError("choose a new output file to preserve earlier trials")
    with local_server() as port, path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(header, ensure_ascii=False) + "\n")
        for i, task in enumerate(tasks, 1):
            row = {**task, "started_at": datetime.now(UTC).isoformat(), "response": None, "error": None}
            start = time.perf_counter()
            try:
                row["response"] = request(port, task["messages"])
            except (OSError, http.client.HTTPException, ValueError) as exc:
                row["error"] = type(exc).__name__
            row["elapsed_ms"] = round(1000 * (time.perf_counter() - start), 3)
            row["sha256"] = digest(row)
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            if i % 16 == 0:
                print(f"{i}/{len(tasks)}", flush=True)


def parse_reply(response):
    """Return no diagnosis or citation credit for truncated or malformed answers."""
    if response is None:
        return None
    choice = response["choices"][0]
    if choice["finish_reason"] != "stop":
        return None
    try:
        reply = json.loads(choice["message"]["content"])
    except (json.JSONDecodeError, TypeError):
        return None
    if (not isinstance(reply, dict) or set(reply) != {"status", "answer", "sources"}
            or reply["status"] not in SCHEMA["properties"]["status"]["enum"]
            or not isinstance(reply["answer"], str) or not reply["answer"].strip()
            or not isinstance(reply["sources"], list) or len(reply["sources"]) > 3
            or any(type(j) is not int for j in reply["sources"])):
        return None
    return reply


def validated_rows(path):
    header, tasks = plan()
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) != len(tasks) + 1 or json.loads(lines[0]) != header:
        raise ValueError("incomplete trial or incompatible settings")
    rows = []
    seen = set()
    for task, line in zip(tasks, lines[1:], strict=True):
        row = json.loads(line)
        if row["sha256"] != digest({k: v for k, v in row.items() if k != "sha256"}):
            raise ValueError("raw response or request hash mismatch")
        if any(row[key] != value for key, value in task.items()):
            raise ValueError("different task order, context or messages")
        elapsed, raw = row["elapsed_ms"], row["response"]
        if not math.isfinite(elapsed) or elapsed < 0 or not datetime.fromisoformat(row["started_at"]).tzinfo:
            raise ValueError("invalid timing")
        if raw is None:
            if not row["error"]:
                raise ValueError("missing failure reason")
        else:
            if (row["error"] is not None or raw["id"] in seen or raw["model"] != GENERATION["model"]
                    or raw["system_fingerprint"] != "b13368-7b923e60a" or len(raw["choices"]) != 1):
                raise ValueError("duplicate response or wrong model/runtime")
            seen.add(raw["id"])
            usage = raw["usage"]
            p, c = usage["prompt_tokens"], usage["completion_tokens"]
            if (type(p) is not int or type(c) is not int or not 0 < p <= 2048
                    or not 0 <= c <= GENERATION["max_tokens"] or usage["total_tokens"] != p + c
                    or usage["prompt_tokens_details"]["cached_tokens"] != 0):
                raise ValueError("invalid or cached token counts")
        rows.append(row)
    return rows


def score(path, review_path=None):
    rows = validated_rows(path)
    data, trace = inputs()
    labels = read_json(DATA / "relevance.json")
    if digest(labels) != trace["inputs"]["relevance"]:
        raise ValueError("unexpected relevance labels")
    gold = {q: set(ids) for group in labels["relevant"].values() for q, ids in group.items()}
    conflicts = {r["id"]: r.get("conflict") for r in data["evidence"]}
    truth = {}
    for qid, ids in gold.items():
        groups = Counter(conflicts[i] for i in ids if conflicts[i])
        truth[qid] = "冲突" if any(n > 1 for n in groups.values()) else "可答"
    review = None
    record_hash = digest([r["sha256"] for r in rows])
    if review_path:
        review = read_json(review_path)
        if (review["record_hash"] != record_hash or review["methods"] != list(METHODS)
                or set(review["judgements"]) != set(gold)
                or any(not isinstance(v, str) or len(v) != len(METHODS) or set(v) - set("AEUN")
                       for v in review["judgements"].values())):
            raise ValueError("review does not match this complete run")
    summary = {}
    for index, method in enumerate(METHODS):
        subset = [r for r in rows if r["method"] == method]
        counts = Counter({k: 0 for k in (
            "failures", "diagnosis_correct", "conflict_tp", "conflict_fp", "unknown",
            "context_hits", "cited_hits", "cited_total", "invalid_citation_rows",
            "prompt_tokens", "completion_tokens", "usage_missing",
        )})
        times = []
        for row in subset:
            qid, ids = row["qid"], row["ids"]
            raw = row["response"]
            times.append(row["elapsed_ms"])
            counts["context_hits"] += len(set(ids) & gold[qid])
            if raw is None:
                counts["usage_missing"] += 1
            else:
                for key in ("prompt_tokens", "completion_tokens"):
                    counts[key] += raw["usage"][key]
            reply = parse_reply(raw)
            if reply is None:
                counts["failures"] += 1
                continue
            status, refs = reply["status"], reply["sources"]
            counts["diagnosis_correct"] += status == truth[qid]
            counts["unknown"] += status == "未知"
            counts["conflict_tp"] += status == truth[qid] == "冲突"
            counts["conflict_fp"] += status == "冲突" and truth[qid] != "冲突"
            counts["cited_total"] += len(refs)
            if len(set(refs)) != len(refs) or any(not 1 <= j <= len(ids) for j in refs):
                counts["invalid_citation_rows"] += 1
            else:
                counts["cited_hits"] += len({ids[j - 1] for j in refs} & gold[qid])
        times.sort()
        summary[method] = {
            "n": len(subset), "conflicts": list(truth.values()).count("冲突"),
            "evidence_n": sum(map(len, gold.values())), **counts,
            "total_tokens": counts["prompt_tokens"] + counts["completion_tokens"],
            "p50_ms": times[math.ceil(len(times) * .5) - 1], "p95_ms": times[math.ceil(len(times) * .95) - 1],
        }
        if review:
            verdicts = Counter(v[index] for v in review["judgements"].values())
            summary[method]["assistant_review"] = {v: verdicts[v] for v in "AEUN"}
    return {"record_hash": record_hash, "summary": summary}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", type=Path, metavar="NEW_JSONL", help="launch pinned local CPU inference")
    action.add_argument("--verify", type=Path, metavar="JSONL", help="verify saved requests and rescore offline")
    cli.add_argument("--review", type=Path, help="optional post hoc review, valid only for its original records")
    args = cli.parse_args()
    if args.run:
        if args.review:
            cli.error("--review is only applicable to an existing run")
        run(args.run)
    print(json.dumps(score(args.run or args.verify, args.review), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

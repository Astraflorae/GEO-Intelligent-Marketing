"""Post-hoc local model exploration on 24 synthetic excerpt pairs. No application changes."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import http.client
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import median
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import benchmark_local_llm as llm

ROOT = llm.FIXTURES / "preview_transfer"
INPUTS = {
    "dining": "63ca7866259cfde3fd0103f9ad543e9a5451035fe12f79d91ed8001174343e2e",
    "mouse": "cfbd1becdf392c9825452ddca6a5182d6439de1e0160f8ef72811d1367d9910e",
}
RUNNER = "251a4d355fb244166e4c1fd101624e8848895254e166dbf3fcc89f23bce535e6"
OBSERVED = "f9eadbe7a4b16da5942097d79727f06d9e8393b6413e5fefcb103b7d4d83a3d8"
PROMPT = (
    "核对顾客问题与两份资料。只依据原文，不按常识猜测。先核对对象、条件和具体数值。"
    "若网页与知识分别都能完整回答且一致，选 covered。"
    "若知识能完整回答，网页明确缺少必要信息且无矛盾，选 missing_site。"
    "若有矛盾、条件不明、知识不足或无法判断，选 defer。"
    "只输出 JSON。decision 填上述选项。page 和 knowledge 分别从对应原文复制一段能支持判断的完整原句，"
    "可包含相邻多句。保留空格和原标点，不能改写或拼接。没有可引原句时填空字符串。"
)
LABELS = ("covered", "missing_site", "defer")
SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": list(LABELS)},
        "page": {"type": "string"}, "knowledge": {"type": "string"},
    },
    "required": ["decision", "page", "knowledge"], "additionalProperties": False,
}
GENERATION = dict(llm.GENERATION, max_tokens=320, response_format={"type": "json_object", "schema": SCHEMA})
RULES = {
    "decision": "Only a complete, valid JSON response can receive credit. Failures stay in denominators.",
    "quotes": "Unaltered, unique contiguous whole sentence(s) from the specified source; offsets end-exclusive.",
    "located": "Correct label and both quotes for covered, knowledge for missing_site, no quote required to defer.",
    "wrong_edit": "Every missing_site recommendation for a covered or defer case, even without a quote.",
    "unlocated_edit": "Every missing_site recommendation with no exact complete knowledge quote.",
    "limit": "Exact copying is not evidence of semantic support. No editing, publishing or formal samples.",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def source_hash():
    # Freeze the runner and scoring code before generation. Only the final trace lock is filled later.
    text = Path(__file__).read_text(encoding="utf-8-sig")
    line = next(line for line in text.splitlines() if line.startswith("OBSERVED = "))
    return sha256(text.replace(line, "OBSERVED = <sealed>").encode()).hexdigest()


def messages(case):
    payload = {key: case[key] for key in ("merchant", "question", "page", "knowledge")}
    return [{"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def plan():
    runner = Path(llm.__file__).read_text(encoding="utf-8-sig")
    require(sha256(runner.encode()).hexdigest() == RUNNER, "changed local runtime wrapper")
    cases = []
    for sector, expected in INPUTS.items():
        packet = llm.read_json(ROOT / (sector + ".json"))
        require(llm.digest(packet) == expected and packet["origin"] == "synthetic"
                and packet["split"] == "development" and len(packet["cases"]) == 12, "changed synthetic case set")
        cases.extend((sector, item) for item in packet["cases"])
    header = dict(study="preview-local-post-hoc-v1", origin="synthetic", split="development",
                  inputs=INPUTS, order=[c["id"] for _, c in cases], runner=RUNNER, source=source_hash(),
                  prompt=PROMPT, rules=RULES, generation=GENERATION, flags=llm.FLAGS, model=llm.WEIGHT,
                  weight_hash=llm.MODEL_HASH, runtime_hash=llm.ARCHIVE_HASH)
    return header, cases


def measure(path):
    header, cases = plan()
    tasks = [(case["id"], messages(case)) for _, case in cases]
    del cases
    if path.exists():
        raise FileExistsError(path)
    rows = []
    with llm.local_server() as port, patch.object(llm, "GENERATION", GENERATION):
        for qid, payload in tasks:
            row = dict(id=qid, request_hash=llm.digest(payload), started_at=datetime.now(UTC).isoformat(),
                       response=None, error=None)
            begin = time.perf_counter()
            try:
                response = llm.request(port, payload)
                row["response"] = {"choices": response.get("choices"), "usage": response.get("usage")}
            except (OSError, http.client.HTTPException, ValueError, AttributeError) as exc:
                row["error"] = type(exc).__name__
            row["elapsed_ms"] = round((time.perf_counter() - begin) * 1000, 3)
            rows.append(row)
            print("Completed", len(rows), "/", len(tasks), flush=True)
    data = dict(header=header, rows=rows)
    save(path, data)
    print("trace", llm.digest(data))


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate JSON keys")
    return dict(pairs)


def parse(row):
    if row["error"]:
        return None, row["error"]
    try:
        choice, = row["response"]["choices"]
        if choice["finish_reason"] != "stop":
            return None, "unfinished"
        item = json.loads(choice["message"]["content"], object_pairs_hook=unique)
        require(isinstance(item, dict) and set(item) == set(SCHEMA["required"])
                and all(type(v) is str for v in item.values()) and item["decision"] in LABELS, "invalid format")
        return item, None
    except (KeyError, TypeError, ValueError):
        return None, "malformed"


def locate(source, quote):
    """Reject fragments, changed punctuation, normalized whitespace, repeated or stitched quotes."""
    start = source.find(quote)
    end = start + len(quote)
    separators = "。！？!?\n"
    if (not quote.strip() or start < 0 or source.find(quote, start + 1) >= 0
            or (start and source[start-1] not in separators)
            or (end != len(source) and quote[-1] not in separators)
            or not any(ch.isalnum() for ch in quote)):
        return None
    return [start, end]


def score(case, row):
    require(row["id"] == case["id"] and row["request_hash"] == llm.digest(messages(case)), "request mismatch")
    elapsed = row["elapsed_ms"]
    require(type(elapsed) in (int, float) and isfinite(elapsed) and elapsed >= 0, "invalid duration")
    item, error = parse(row)
    pred = item["decision"] if item else None
    offsets = {k: locate(case[k], item[k]) if item else None for k in ("page", "knowledge")}
    usage = (row["response"] or {}).get("usage")
    tokens = None
    if usage is not None:
        fields = ("prompt_tokens", "completion_tokens")
        require(all(type(usage[k]) is int and usage[k] >= 0 for k in fields)
                and sum(usage[k] for k in fields) == usage["total_tokens"], "invalid token usage")
        tokens = {k: usage[k] for k in fields}
    expected = case["expected"]
    needed = {"covered": ("page", "knowledge"), "missing_site": ("knowledge",), "defer": ()}[expected]
    correct = pred == expected
    return dict(id=case["id"], expected=expected, predicted=pred, error=error, correct=correct,
                located=correct and all(offsets[k] for k in needed), offsets=offsets,
                proposed=pred == "missing_site", wrong_edit=pred == "missing_site" and not correct,
                unlocated_edit=pred == "missing_site" and not offsets["knowledge"],
                false_covered=pred == "covered" and not correct, elapsed_ms=elapsed, tokens=tokens)


def summarize(rows):
    latencies = sorted(row["elapsed_ms"] for row in rows)
    tokens = [row["tokens"] for row in rows if row["tokens"] is not None]
    totals = {k: sum(r[k] for r in tokens) for k in ("prompt_tokens", "completion_tokens")}
    counts = {k: sum(r[k] for r in rows) for k in ("correct", "located", "proposed", "wrong_edit",
                                                "unlocated_edit", "false_covered")}
    per_label = {}
    for label in LABELS:
        part = [row for row in rows if row["expected"] == label]
        per_label[label] = dict(n=len(part), correct=sum(row["correct"] for row in part),
                                located=sum(row["located"] for row in part))
    return dict(calls=len(rows), failures=dict(Counter(r["error"] for r in rows if r["error"])),
                missing_usage=len(rows)-len(tokens), **totals, total_tokens=sum(totals.values()),
                elapsed_ms=round(sum(latencies), 3), median_ms=round(median(latencies), 3),
                p95_ms=latencies[ceil(.95*len(rows))-1], **counts, labels=per_label)


def replay():
    header, cases = plan()
    packet = llm.read_json(ROOT / "local.json")
    require(llm.digest(packet) == OBSERVED, "record changed")
    require(header == packet["header"], "settings, input or scorer changed")
    grouped = {k: [] for k in INPUTS}
    for (sector, case), raw in zip(cases, packet["rows"], strict=True):
        grouped[sector].append(score(case, raw))
    return dict(study=header["study"], origin="synthetic", split="development", formal_answers=0, published=0,
                summary={k: summarize(v) for k, v in grouped.items()}, rows=grouped)


def save(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--measure", type=Path, help="Use the installed pinned Windows CPU model on the 24 inputs")
    group.add_argument("--out", type=Path, help="Save replay scores to a new JSON file")
    args = cli.parse_args()
    if args.measure:
        measure(args.measure)
    else:
        report = replay()
        if args.out:
            save(args.out, report)
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))

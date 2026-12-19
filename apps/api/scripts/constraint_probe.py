"""Post-hoc sensitivity check on three changes to the frozen adaptive requests."""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
import argparse
import base64
import http.client
import json
import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import constraint_run as original, constraint_score as score
from scripts.constraint_run import digest, llm, require
from app.research.evaluation_io import _parse, read_json, read_jsonl

HERE = original.BASE.parent / "constraint_probe"
PLAN, RESPONSES, SUMMARY = [HERE / p for p in ("plan.json", "responses.jsonl", "summary.json")]
VARIANTS = ("reverse_enum", "remove_format", "reverse_prompt")
BEFORE = "decision 填支持、反驳、未知或冲突"
AFTER = "decision 填冲突、未知、反驳或支持"
FROZEN = "928a5bc6fff1a752a59c7f44cfab6f2dfce506bae21ac32b4ce888f345329df5"
# First and only 72 attempts under the plan committed in 7604561.
TERMINAL = "ddcc1a3512e4e4e8dfdacd4844018f4dc8fc05863bc53b8137eb2469d20ef370"


def request_body(task, variant):
    """One edit only, preserving the exact original HTTP serialization otherwise."""
    body = deepcopy({**original.OPTIONS, "messages": task["messages"]})
    if variant == "reverse_enum":
        body["response_format"]["schema"]["properties"]["decision"]["enum"].reverse()
    elif variant == "remove_format":
        del body["response_format"]
    elif variant == "reverse_prompt":
        system = body["messages"][0]
        require(system["role"] == "system" and system["content"].count(BEFORE) == 1, "instruction drift")
        system["content"] = system["content"].replace(BEFORE, AFTER)
    else:
        raise ValueError("unplanned variant")
    return body


def build():
    _, tasks = original.pinned()
    records = read_jsonl(original.BASE / "answers.jsonl")
    score.verify(records, tasks)
    baseline, trials, payloads = {}, [], []
    for task, record in zip(tasks, records, strict=True):
        if task["method"] != "adaptive":
            continue
        offset = len(baseline) % len(VARIANTS)
        baseline[task["qid"]] = record
        for variant in VARIANTS[offset:] + VARIANTS[:offset]:
            body = request_body(task, variant)
            payload = json.dumps(body, allow_nan=False).encode()
            payloads.append(payload)
            trials.append(dict(index=len(trials) + 1, qid=task["qid"], variant=variant,
                               original_index=record["index"], ids=task["ids"],
                               original_prompt=task["prompt"], prompt=digest(body["messages"]),
                               request_sha256=sha256(payload).hexdigest()))
    require(len(trials) == 72 and len(baseline) == 24, "incomplete adaptive inventory")
    protocol = (HERE / "protocol.md").read_text(encoding="utf-8").encode()
    plan = dict(study="constraint-probe-1", origin="synthetic", split="development",
                exploratory_after_observing_original=True, blind=False,
                protocol_sha256=sha256(protocol).hexdigest(), original_plan=original.FROZEN_PLAN,
                original_terminal=score.TERMINAL, original_method="adaptive",
                changes=dict(reverse_enum=list(reversed(original.DECISIONS)), remove_format="delete response_format",
                             reverse_prompt={"from": BEFORE, "to": AFTER}),
                schedule="left rotation by zero-based adaptive question index",
                model=llm.WEIGHT, model_sha256=llm.MODEL_HASH, runtime_sha256=llm.ARCHIVE_HASH,
                runtime_fingerprint=original.FINGERPRINT, flags=llm.FLAGS, original_generation=original.OPTIONS,
                paid_calls=0, formal_answers=0, trials=trials)
    return plan, payloads, baseline


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def pinned(prepare=False):
    plan, payloads, baseline = build()
    require(digest(plan) == FROZEN, "probe inputs or protocol changed")
    if prepare:
        require(not RESPONSES.exists() and not SUMMARY.exists(), "observations already exist")
        save(PLAN, plan)
    require(digest(read_json(PLAN)) == FROZEN, "unexpected probe plan")
    return plan["trials"], payloads, baseline


def post(port, payload):
    """Direct loopback only. No external host, proxy, redirect or retry."""
    require(llm.HOST == "127.0.0.1" and type(port) is int and 0 < port < 65536, "loopback required")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    result = dict(http_status=None, response=None, raw_base64=None, error=None)
    try:
        conn.request("POST", "/v1/chat/completions", payload, {"Content-Type": "application/json"})
        res = conn.getresponse()
        result["http_status"] = res.status
        raw = res.read()
        try:
            result["response"] = _parse(raw)
        except (ValueError, RecursionError):
            result.update(raw_base64=base64.b64encode(raw).decode(), error="invalid_response_json")
        if res.status != 200:
            result["error"] = f"HTTP_{res.status}"
    except (OSError, http.client.HTTPException) as exc:
        result["error"] = type(exc).__name__
        if isinstance(exc, http.client.IncompleteRead):
            result["raw_base64"] = base64.b64encode(exc.partial).decode()
    finally:
        conn.close()
    return result


def run():
    require(not RESPONSES.exists() and not SUMMARY.exists(), "refusing to repeat the probe")
    trials, payloads, _ = pinned()
    prev = FROZEN
    with llm.local_server() as port, RESPONSES.open("x", encoding="utf-8", newline="\n") as f:
        for trial, payload in zip(trials, payloads, strict=True):
            row = dict(**trial, prev=prev, started_at=datetime.now(UTC).isoformat())
            start = time.perf_counter_ns()
            row.update(post(port, payload))
            row["elapsed_ms"] = round((time.perf_counter_ns() - start) / 1e6, 4)
            row["sha256"] = prev = digest(row)
            f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
            if row["index"] % 12 == 0:
                print(row["index"], "/", len(trials), flush=True)
    print("Terminal", prev)


def verify_rows(rows, trials):
    require(len(rows) == len(trials) == 72, "expected all 72 attempts")
    prev, seen = FROZEN, set()
    fields = {"prev", "started_at", "elapsed_ms", "http_status", "response", "raw_base64", "error", "sha256"}
    for r, trial in zip(rows, trials, strict=True):
        require(set(r) == set(trial) | fields and all(r[k] == v for k, v in trial.items())
                and r["prev"] == prev and original._time(r["elapsed_ms"])
                and datetime.fromisoformat(r["started_at"]).utcoffset() == timedelta(0), "attempt binding")
        prev = digest({k: v for k, v in r.items() if k != "sha256"})
        require(prev == r["sha256"], "record checksum")
        if r["error"] is not None:
            require(isinstance(r["error"], str) and r["error"], "missing error")
            continue
        require(r["http_status"] == 200 and r["raw_base64"] is None, "unexplained HTTP result")
        res = r["response"]
        if not isinstance(res, dict) or res.get("object") != "chat.completion":
            continue  # An invalid envelope is a format failure, not a missing observation.
        require(res.get("model") == original.OPTIONS["model"]
                and res.get("system_fingerprint") == original.FINGERPRINT
                and res.get("id") and res["id"] not in seen, "wrong runtime or duplicate response")
        seen.add(res["id"])
    return prev


def interpret(record):
    res = record["response"]
    if record["error"]:
        return None, record["error"]
    if not isinstance(res, dict) or res.get("object") != "chat.completion":
        return None, "结构错误"
    return score.decode(res)


def count(records, refs, baseline=None):
    labels = dict.fromkeys(original.DECISIONS, 0)
    failures = Counter()
    correct = missing = inputs = outputs = comparable = 0
    changed, changed_reply, gains, losses = [], [], [], []
    for r in records:
        qid = r["qid"]
        answer, error = interpret(r)
        if error:
            failures[error] += 1
        else:
            labels[answer["decision"]] += 1
        right = answer is not None and answer["decision"] == refs[qid]["decision"]
        correct += right
        res = r["response"]
        usage = res.get("usage") if isinstance(res, dict) else None
        if usage is None:
            missing += 1
        else:
            require(all(type(usage[k]) is int and usage[k] >= 0
                        for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
                    and usage["prompt_tokens"] + usage["completion_tokens"] == usage["total_tokens"]
                    and usage["completion_tokens"] <= original.OPTIONS["max_tokens"]
                    and usage["prompt_tokens_details"]["cached_tokens"] == 0, "usage or cache drift")
            inputs += usage["prompt_tokens"]
            outputs += usage["completion_tokens"]
        if baseline is not None:
            old, _ = interpret(baseline[qid])
            was_right = old is not None and old["decision"] == refs[qid]["decision"]
            if was_right != right:
                (gains if right else losses).append(qid)
            if old is not None and answer is not None:
                comparable += 1
                if old["decision"] != answer["decision"]:
                    changed.append(qid)
                if old != answer:
                    changed_reply.append(qid)
    result = dict(n=len(records), decisions=labels, failed=sum(failures.values()), failures=dict(failures),
                  correct=correct, accuracy=round(correct / len(records), 6),
                  prompt_tokens=inputs, completion_tokens=outputs, tokens_missing=missing)
    if baseline is not None:
        result["vs_original"] = dict(valid_pairs=comparable, decision_changes=len(changed), changed=changed,
                                     parsed_reply_changes=len(changed_reply), changed_reply=changed_reply,
                                     gained=gains, lost=losses, delta_correct=len(gains) - len(losses))
    return result


def summarize():
    trials, _, baseline = pinned()
    rows = read_jsonl(RESPONSES)
    terminal = verify_rows(rows, trials)
    require(terminal == TERMINAL, "observations differ from the frozen probe")
    refs = score.labels(original.public_data())
    groups = {v: count([r for r in rows if r["variant"] == v], refs, baseline) for v in VARIANTS}
    return dict(study="constraint-probe-1", origin="synthetic", split="development", exploratory=True,
                blind=False, plan=FROZEN, terminal=terminal, original_terminal=score.TERMINAL,
                original_adaptive=count(list(baseline.values()), refs), variants=groups,
                probe_only_totals={k: sum(g[k] for g in groups.values())
                                   for k in ("n", "failed", "prompt_tokens", "completion_tokens", "tokens_missing")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for action in ("prepare", "check-plan", "run", "summarize", "verify"):
        actions.add_argument("--" + action, action="store_true")
    args = parser.parse_args()
    if args.prepare or args.check_plan:
        trials, _, _ = pinned(prepare=args.prepare)
        print("Planned requests", len(trials), "SHA-256", FROZEN)
    elif args.run:
        run()
    else:
        result = summarize()
        if args.summarize:
            save(SUMMARY, result)
        require(digest(result) == digest(read_json(SUMMARY)), "summary discrepancy")
        print(json.dumps(result, ensure_ascii=False, indent=2), "\nSHA-256", digest(result))


if __name__ == "__main__":
    main()

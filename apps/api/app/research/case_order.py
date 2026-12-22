"""Cross source position with citation label and wording in one frozen development pool."""
from itertools import product
import json
import math

from . import case_questions as qa
from .evaluation_io import read_json, read_jsonl
from .manifest import canonical_hash as digest

VERSION = "open-case-order-1"
ORIGINAL = "c489800fecb24acbfd9c6891facc8c2c5084d85e520801de2e844c6c6984e7a6"
PLAN = "b068bba2d59dcb7c1e5821b2c68f1c118f937bdccade446638c5ae04f0495e48"


def messages(job):
    payload = dict(question=job["question"], sources=[
        {"citation_id": s["citation_id"], "text": s["text"]} for s in job["sources"]])
    return [dict(role="system", content=qa.SYSTEM),
            dict(role="user", content=json.dumps(payload, ensure_ascii=False, separators=(",", ":")))]


def plan():
    original = qa.plan()
    qa.require(digest(original) == ORIGINAL, "original development inputs changed")
    cases = {r["id"]: r for r in qa.corpus()}
    jobs = []
    for base in original["jobs"]:
        if base["arm"] != "before":
            continue
        target = base["case_id"]
        row = cases[target]
        others = [s for s in base["inputs"] if s["id"] != target]
        size = len(base["inputs"])
        qa.require(size == len(others) + 1 and size in (2, 3), "missing source")
        versions = ("original", "candidate") if row["original"] != row["candidate"] else ("original",)
        for text, pos, number in product(versions, range(size), range(1, size + 1)):
            # Insert the target independently in display order and in the label list.
            sources = [dict(s) for s in others]
            sources.insert(pos, dict(id=target, text=row[text]))
            labels = [n for n in range(1, size + 1) if n != number]
            labels.insert(pos, number)
            for item, label in zip(sources, labels, strict=True):
                item["citation_id"] = f"S{label}"
            job = dict(case_id=target, kind=base["kind"], question=base["question"], text=text,
                       position=pos+1, number=number, sources=sources)
            jobs.append(dict(**job, prompt_hash=digest(messages(job))))
    jobs.sort(key=lambda job: digest([VERSION, job["prompt_hash"]]))
    qa.require(len(jobs) == len({j["prompt_hash"] for j in jobs}) == 114, "incomplete or duplicated grid")
    return dict(version=VERSION, original=ORIGINAL, options=qa.OPTIONS, system=qa.SYSTEM, jobs=jobs)


def check_model(model):
    qa.require(model["adapter_sha256"] in qa.ADAPTER_HASHES and
               digest({k: v for k, v in model.items() if k != "adapter_sha256"}) == qa.ENGINE_HASH,
               "changed model, runtime or decoding")


def inputs():
    protocol = plan()
    qa.require(digest(protocol) == PLAN, "changed study plan")
    return protocol


def verify(packet):
    protocol = inputs()
    check_model(packet["model"])
    results = packet["responses"]
    qa.require(set(packet) == {"model", "plan_hash", "responses", "run_hash"} and packet["plan_hash"] == PLAN
               and packet["run_hash"] == digest([PLAN, packet["model"], results]), "run mismatch")
    for n, (job, res) in enumerate(zip(protocol["jobs"], results, strict=True), 1):
        qa.require(set(res) == {"ordinal", "prompt_hash", "status", "reason", "answer", "usage"}
                   and type(res["ordinal"]) is int and n == res["ordinal"] and job["prompt_hash"] == res["prompt_hash"],
                   "wrong cell or order")
        usage = res["usage"]
        success = res["status"] == "succeeded"
        qa.require(res["status"] in ("succeeded", "invalid", "failed") and type(res["answer"]) is str
                   and type(res["reason"]) is str and (bool(res["answer"].strip()) and not res["reason"] if success
                   else not res["answer"] and bool(res["reason"].strip())), "invalid result")
        qa.require(set(usage) == {"input_tokens", "output_tokens", "cost_cny", "latency_ms"} and
                   type(usage["cost_cny"]) in (float, int) and usage["cost_cny"] == 0 and
                   type(usage["latency_ms"]) in (float, int) and 0 <= usage["latency_ms"] < math.inf,
                   "invalid cost or duration")
        for k, cap in (("input_tokens", "max_input_tokens"), ("output_tokens", "max_new_tokens")):
            val = usage[k]
            qa.require((not success and val is None) or
                       (type(val) is int and int(success) <= val <= qa.OPTIONS[cap]), "invalid token count")
    return protocol


def from_log(folder):
    header = read_json(folder / "input.json")
    protocol = inputs()
    qa.require(digest(header["plan"]) == PLAN, "wrong input log")
    check_model(header["model"])
    events = read_jsonl(folder / "attempts.jsonl")
    qa.require(len(events) == 2 * len(protocol["jobs"]), "incomplete attempts")
    responses = []
    for n, job in enumerate(protocol["jobs"], 1):
        start, finish = events[2*n-2:2*n]
        key = dict(ordinal=n, prompt_hash=job["prompt_hash"])
        qa.require(digest(start) == digest(dict(event="request", **key)) and finish.pop("event") == "result",
                   "attempt sequence")
        responses.append(finish)
    model = header["model"]
    packet = dict(plan_hash=PLAN, model=model, responses=responses, run_hash=digest([PLAN, model, responses]))
    verify(packet)
    return packet

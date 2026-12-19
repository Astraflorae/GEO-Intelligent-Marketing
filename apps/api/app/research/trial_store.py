"""Append-only, single-writer local trial journal. No database or provider calls."""

import json
import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns

from . import attribution, trial
from .evaluation import _require, canonical_hash
from .evaluation_io import read_jsonl


@contextmanager
def _writer(folder, resume):
    """OS releases the advisory lock on process exit; a stale file is harmless."""
    path = folder / "writer.lock"
    if path.is_symlink():
        raise ValueError("invalid lock file")
    with path.open("r+b" if resume else "x+b") as stream:
        if not resume:
            stream.write(b"1")
            stream.flush()
            stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _line(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


def _sync(stream):
    stream.flush()
    os.fsync(stream.fileno())


def _fixed(path, data, *, require_existing=False):
    payload = ("".join(map(_line, data)) if path.suffix == ".jsonl" else _line(data)).encode("utf-8")
    _require(not path.is_symlink(), "unexpected linked file")
    if path.exists() or require_existing:
        _require(path.read_bytes() == payload, f"trial file changed: {path.name}")
    else:
        with path.open("xb") as stream:
            stream.write(payload)
            _sync(stream)


def _append(path, previous, kind, data):
    event = {"previous": previous, "kind": kind, "recorded_at": datetime.now(timezone.utc).isoformat(),
             "data": data}
    event["digest"] = canonical_hash(event)
    with path.open("a" if previous else "x", encoding="utf-8", newline="\n") as stream:
        stream.write(_line(event))
        _sync(stream)
    return event["digest"]


def _recover(path, spec):
    """Only a contiguous prefix of attempts may exist, possibly one open claim."""
    _require(not path.is_symlink(), "unexpected linked journal")
    records = read_jsonl(path)
    _require(records and path.read_bytes().endswith(b"\n"), "incomplete journal: inspect original records")
    previous, pending, rows = None, None, []
    for index, event in enumerate(records):
        digest = event.pop("digest")
        _require(event["previous"] == previous and digest == canonical_hash(event), "journal integrity failure")
        data = event["data"]
        if index == 0:
            _require(event["kind"] == "created" and data == spec.run_hash, "wrong trial journal")
        elif pending is None:
            _require(event["kind"] == "claim" and len(rows) < len(spec.schedule)
                     and data == spec.request(spec.schedule[len(rows)]), "unexpected claim")
            pending = data
        else:
            _require(event["kind"] == "result", "claim without result")
            row = data["response"]
            _require(row["run_hash"] == spec.run_hash and
                     all(row[k] == pending[k] for k in ("probe_id", "ordinal", "attempt_id", "prompt_hash")),
                     "result identity mismatch")
            rows.append(row)
            pending = None
        previous = digest
    return rows, pending, previous


def execute(spec, folder, *, resume=False, limit=None):
    """Persist intents first. Resume skips all terminal outcomes, including failures."""
    spec.verify()
    _require(limit is None or (type(limit) is int and limit > 0), "positive execution limit required")
    folder = Path(folder)
    if not resume:
        folder.mkdir(parents=True, exist_ok=False)
    with _writer(folder, resume):
        for name, data in (
            ("trial.json", {**spec.metadata(), "run_hash": spec.run_hash}), ("plan.json", spec.plan),
            ("audit.jsonl", spec.audit), ("contexts.jsonl", spec.contexts), ("schedule.jsonl", spec.schedule),
        ):
            _fixed(folder / name, data, require_existing=resume)
        path = folder / "journal.jsonl"
        if not resume:
            _append(path, None, "created", spec.run_hash)
        rows, pending, tail = _recover(path, spec)
        total = len(spec.schedule)
        finalized = (folder / "summary.json").exists()
        if len(rows) < total:
            _require(not any((folder / f).exists() for f in ("answers.jsonl", "review_tasks.jsonl", "summary.json")),
                     "final files exist but journal is incomplete")
        new_count = 0
        for cell in spec.schedule[len(rows):]:
            if limit is not None and new_count >= limit:
                break
            interrupted = pending is not None
            request = pending or spec.request(cell)
            if not interrupted:
                tail = _append(path, tail, "claim", request)
                new_count += 1
            start = perf_counter_ns()
            response = trial.answer(spec, request, interrupted=interrupted)
            elapsed = None if interrupted else perf_counter_ns() - start
            tail = _append(path, tail, "result", {"response": response, "local_elapsed_ns": elapsed})
            rows.append(response)
            pending = None

        summary = {
            "mode": "synthetic", "run_hash": spec.run_hash, "planned": total, "recorded": len(rows),
            "statuses": dict(Counter(row["status"] for row in rows)),
            "failure_reasons": dict(Counter(row["reason"] for row in rows if row["status"] != "succeeded")),
            "actual_answer_count": 0, "model_calls": 0, "cost_cny": 0,
            "answer_ledger_hash": canonical_hash(rows), "journal_tail": tail,
            "state": "partial" if len(rows) < total else "awaiting_review",
        }
        if len(rows) == total:
            tasks = attribution.build_review_tasks(spec.plan, spec.audit, spec.contexts, rows)
            summary.update(review_tasks=len(tasks), review_tasks_hash=canonical_hash(tasks))
            _fixed(folder / "answers.jsonl", rows, require_existing=finalized)
            _fixed(folder / "review_tasks.jsonl", tasks, require_existing=finalized)
            _fixed(folder / "summary.json", summary)
        return summary

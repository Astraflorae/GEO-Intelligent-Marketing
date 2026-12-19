"""Private append-only local inference. A failed or uncertain attempt consumes its slot."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, UTC
from pathlib import Path
import re
from time import perf_counter_ns

from . import attribution, evaluation as ev, trial, trial_store as store
from .manifest import canonical_hash as digest


def check(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass(frozen=True, repr=False)
class Batch:
    plan: dict
    audit: list
    contexts: list
    schedule: list
    prompts: dict
    settings: dict
    repairs: list
    run_hash: str

    def metadata(self):
        return dict(protocol="offline-answer-v1", settings=self.settings, scope_hash=digest(self.plan),
                    trace_hash=digest(self.audit), context_hash=digest(self.contexts),
                    schedule_hash=digest(self.schedule), prompts_hash=digest(self.prompts),
                    repairs_hash=digest(self.repairs))

    @property
    def controlled(self):
        return self.plan["mode"] == "controlled"

    def request(self, cell):
        prompt = self.prompts[cell["probe_id"]]
        return dict(ordinal=cell["ordinal"], probe_id=cell["probe_id"], messages=prompt,
                    attempt_id=digest([self.run_hash, cell["ordinal"]]), prompt_hash=digest(prompt))

    def verify(self):
        check(self.run_hash == digest(self.metadata()), "local_spec_changed")
        check(self.settings["network_allowed"] is False and self.settings["api_budget_cny"] == 0,
              "offline_only")


def assemble(plan, probe, repairs, settings):
    controlled = plan["mode"] == "controlled"
    n = len(plan["questions"])
    check(probe.summary["scope"] == ("sealed_holdout_probe" if controlled else "synthetic_engineering")
          and probe.summary["aa_matches"] == n and probe.summary["actual_answer_count"] == 0,
          "unverified_probe")
    check(not controlled or n == 30, "wrong_size")
    schedule = list(trial.interleave(probe.audit, settings["order_seed"]))
    contexts = ev._index(probe.contexts, "probe_id")
    scope = digest(plan)
    prompts, preflight = {}, []
    for pid, ctx in contexts.items():
        sources = trial.pack_sources(ctx["sources"], settings["source_chars"])
        prompts[pid] = trial._prompt(ctx["question"], sources)
        preflight.append(dict(probe_id=pid, scope_hash=scope, synthetic=not controlled,
                              split="holdout" if controlled else "dev", actual_sources=sources,
                              status="unconfigured", reason="preflight", usage=trial._zero_usage()))
    # Exercise all T07/T08 mappings before the first model call. Do not save placeholders.
    tasks, ledger = attribution._prepare(plan, probe.audit, probe.contexts, preflight)
    check(not tasks and len(ledger) == 3 * n, "preflight_missing")
    if controlled:
        ev.evaluate(plan, list(ledger.values()), repairs)
    args = plan, probe.audit, probe.contexts, schedule, prompts, settings, repairs
    spec = Batch(*args, digest(Batch(*args, "").metadata()))
    spec.verify()
    return spec


def _sources(request):
    from .evaluation_io import _parse
    return _parse(request["messages"][1]["content"])["sources"]


def _validate(spec, request, row):
    state = row["status"]
    check(state in {"succeeded", "failed", "invalid", "incomplete"}, "invalid_response_status")
    usage = ev._usage(row)
    check(usage["cost_cny"] == 0 and type(usage["cost_cny"]) in (int, float), "nonzero_or_unknown_charge")
    for k, limit in [("input_tokens", "max_input_tokens"), ("output_tokens", "max_new_tokens")]:
        check(usage[k] is None or usage[k] <= spec.settings["model_options"][limit], "token_limit_breached")
    check(row.get("scope_hash") == digest(spec.plan) and row.get("synthetic") is (not spec.controlled)
          and row.get("split") == ("holdout" if spec.controlled else "dev")
          and row["actual_sources"] == (_sources(request) if usage["input_tokens"] else []),
          "answer_scope_mismatch")
    if state == "succeeded":
        check(usage["input_tokens"] and usage["output_tokens"] and usage["latency_ms"] is not None
              and not row.get("reason") and isinstance(row["answer"], str) and row["answer"].strip(),
              "incomplete_success")
    else:
        check(not row.get("answer") and re.fullmatch("[a-z][a-z0-9_]{0,63}", row["reason"]),
              "invalid_failure")


def _outcome(spec, request, engine):
    failed = dict(answer="", usage=dict(input_tokens=None, output_tokens=None, cost_cny=0, latency_ms=None))
    if engine is None:
        result = dict(failed, status="incomplete", reason="interrupted_after_claim")
    else:
        try:
            result = engine.answer(request["messages"])
        except Exception:
            # Do not leak exception text, paths or source excerpts into public logs.
            result = dict(failed, status="failed", reason="engine_exception")
    row = {k: request[k] for k in ("ordinal", "probe_id", "attempt_id", "prompt_hash")}
    row.update({k: result[k] for k in ("status", "usage", "answer", "reason")})
    row.update(run_hash=spec.run_hash, scope_hash=digest(spec.plan), synthetic=not spec.controlled,
               split="holdout" if spec.controlled else "dev",
               actual_sources=_sources(request) if result["usage"]["input_tokens"] else [])
    return row


def _report(spec, rows, tail):
    total = len(spec.schedule)
    successful = sum(r["status"] == "succeeded" for r in rows)
    return dict(mode="controlled" if spec.controlled else "local_development", run_hash=spec.run_hash,
                planned=total, recorded=len(rows), successful_answers=successful,
                formal_answer_count=successful if spec.controlled else 0,
                statuses=dict(Counter(r["status"] for r in rows)),
                failure_reasons=dict(Counter(r["reason"] for r in rows if r["status"] != "succeeded")),
                resources=ev._resources([r["usage"] for r in rows]),
                answer_ledger_hash=digest(rows), journal_tail=tail,
                state="partial" if len(rows) < total else "awaiting_review")


def _refuse_links(folder):
    for p in folder.iterdir():
        check(not p.is_symlink() and p.is_file() and p.stat().st_nlink == 1, "linked_or_nested_run_input")


def _stored(spec, folder):
    for name, data in (("trial.json", {**spec.metadata(), "run_hash": spec.run_hash}),
                       ("plan.json", spec.plan), ("audit.jsonl", spec.audit), ("contexts.jsonl", spec.contexts),
                       ("schedule.jsonl", spec.schedule), ("repairs.jsonl", spec.repairs)):
        yield folder / name, data


def _claim(journal, previous, request, check_time):
    # Check the exact instant that will appear in the durable event, then
    # confirm dispatch is still allowed after the write completes.
    timestamp = datetime.now(UTC)
    check_time(timestamp)
    event = dict(previous=previous, kind="claim", recorded_at=timestamp.isoformat(), data=request)
    event["digest"] = digest(event)
    with journal.open("a", encoding="utf8", newline="\n") as stream:
        stream.write(store._line(event))
        store._sync(stream)
    return event["digest"]


def _run(spec, folder, *, verify_access, engine_factory, action, limit=None, check_time=None):
    """Internal worker. Controlled callers must re-open authority before every claim."""
    spec.verify()
    check(action in {"run", "resume", "verify"} and (limit is None or type(limit) is int and limit > 0),
          "invalid_run_action")
    verify_only = action == "verify"
    previous = action != "run"
    check(not spec.controlled or check_time is not None, "missing_approval_window")
    check_time = check_time or (lambda _: None)
    verify_access(not previous)
    folder = Path(folder)
    if not previous:
        folder.mkdir(mode=0o700, exist_ok=False)
    check(folder.resolve() == folder and folder.is_dir(), "invalid_run_folder")
    _refuse_links(folder)
    with store._writer(folder, previous):
        for path, data in _stored(spec, folder):
            store._fixed(path, data, require_existing=previous)
        journal = folder / "journal.jsonl"
        if not previous:
            store._append(journal, None, "created", spec.run_hash)
        rows, pending, tail = store._recover(journal, spec)
        for cell, row in zip(spec.schedule, rows):
            _validate(spec, spec.request(cell), row)
        total = len(spec.schedule)
        files = ("answers.jsonl", "review_tasks.jsonl", "summary.json")
        finalized = (folder / files[-1]).exists()
        if len(rows) < total:
            check(not any((folder / f).exists() for f in files), "premature_final_files")
        if verify_only:
            check(len(rows) == total and finalized and not pending, "incomplete_private_run")

        def record(request, engine):
            nonlocal tail
            start = perf_counter_ns()
            row = _outcome(spec, request, engine)
            elapsed = perf_counter_ns() - start if engine is not None else None
            tail = store._append(journal, tail, "result", dict(response=row, local_elapsed_ns=elapsed))
            _validate(spec, request, row)
            rows.append(row)

        if pending:
            record(pending, None)
        todo = spec.schedule[len(rows):][:limit]
        if todo:
            verify_access(True)
            with engine_factory() as engine:
                check(digest(engine.identity) == digest(spec.settings["model_identity"]), "engine_changed")
                for cell in todo:
                    verify_access(True)
                    spec.verify()
                    request = spec.request(cell)
                    tail = _claim(journal, tail, request, check_time)
                    check_time(datetime.now(UTC))
                    record(request, engine)
        summary = _report(spec, rows, tail)
        if len(rows) == total:
            verify_access(False)
            tasks = attribution.build_review_tasks(spec.plan, spec.audit, spec.contexts, rows)
            summary.update(review_tasks=len(tasks), review_tasks_hash=digest(tasks))
            for name, data in zip(files, (rows, tasks, summary), strict=True):
                store._fixed(folder / name, data, require_existing=finalized or verify_only)
        return summary

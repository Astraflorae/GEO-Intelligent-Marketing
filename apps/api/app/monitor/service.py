"""Batch execution with adaptive concurrency. Never writes mock answers as succeeded."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import SessionLocal
from app.models import Merchant, MonitorBatch, MonitorQuestion, MonitorRun, MonitoringTask
from app.monitor import paired_mentions as cues
from app.monitor.adapters import AdapterResult, availability_of, build_adapter, platform_by_id
from app.monitor.dashscope import CITE_RE, cited_from_answer
from app.monitor.evals import EVAL_KINDS, eval_kind_of
from app.monitor.fake_adapter import FakeSearchAdapter
from app.monitor.cost import actual_cost
from app.monitor.errors import CODE_COPY, is_account_permission
from app.monitor.extract import SCORING_VERSION, evidence_dict, extract_answer
from app.monitor.limits import (
    DEFAULT_TARGET,
    MAX_ATTEMPTS,
    AdaptiveGate,
    BudgetGuard,
    clamp_target,
    is_pause,
    is_rate_limited,
    is_retryable,
    is_timeout,
)
from app.monitor.scheduler import fair_pick, leave, note_call, try_enter

_cancel = set()
_lock = threading.Lock()
_pause: dict[str, set[str]] = defaultdict(set)
_runtime: dict[str, dict] = {}


def request_cancel(batch_id: str) -> None:
    with _lock:
        _cancel.add(batch_id)


def _cancelled(batch_id: str) -> bool:
    with _lock:
        return batch_id in _cancel


def _clear_cancel(batch_id: str) -> None:
    with _lock:
        _cancel.discard(batch_id)
        _pause.pop(batch_id, None)
        _runtime.pop(batch_id, None)


def catalog_for_merchant(db: Session, merchant: Merchant) -> tuple[list[str], list[str]]:
    aliases = [merchant.name] + [row.alias for row in merchant.aliases]
    competitors = [row.name for row in merchant.competitors]
    seen: list[str] = []
    for name in aliases:
        text = name.strip()
        if text and text not in seen:
            seen.append(text)
    return seen, competitors


def _classify_prompt(evidence: dict, prompt: str, aliases: list[str], competitors: list[str]) -> None:
    """Protect the organic slice. Never edit the frozen question or infer missing metadata."""
    snap = evidence.get("question_snapshot")
    if (not isinstance(snap, dict) or not prompt.strip() or prompt != snap.get("text")
            or not snap.get("question_type") or type(snap.get("include_brand_name")) is not bool
            or snap.get("eval_kind") not in EVAL_KINDS or evidence.get("eval_kind") not in EVAL_KINDS
            or evidence.get("family") != "organic"):
        return
    original = evidence["eval_kind"]
    kind = eval_kind_of({**evidence, "prompt_text": prompt})
    reason = "question_metadata"
    if kind == "organic":
        # Single-character fragments are too ambiguous for a change of question category.
        targets = {name for name in cues._names(aliases) if len(name) >= 2}
        rivals = {name for name in cues._names(competitors) if len(name) >= 2}
        matches = {hit[0] for hit in cues._pattern(targets | rivals).finditer(cues._fold(prompt))}
        if not matches:
            return
        if matches & (targets - rivals):
            kind, reason = "brand_fact", "target_named"
        elif matches & (rivals - targets):
            kind, reason = "compare", "competitor_named"
        else:
            kind, reason = "unknown", "shared_name"
    family = {"brand_fact": "brand_direct", "reputation": "brand_direct", "compare": "compare",
              "unknown": "unknown"}[kind]
    evidence["prompt_classification"] = {
        "original_family": evidence["family"], "original_eval_kind": original,
        "family": family, "eval_kind": kind, "reason": reason,
    }
    evidence.update(family=family, eval_kind=kind)


def apply_extraction(
    run: MonitorRun,
    result: AdapterResult,
    brand_aliases: list[str],
    competitors: list[str],
    merchant_site: str = "",
    *,
    family: str = "",
    timing: dict | None = None,
) -> None:
    run.status = result.status
    run.answer = result.answer
    run.model = result.model
    run.model_version = result.model_version or result.model
    run.kind = result.kind
    run.web_search = result.web_search
    run.citations = result.citations
    run.search_sources = result.search_sources
    run.cited_urls = result.cited_urls
    run.search_requested = result.search_requested
    run.search_executed = result.search_executed
    run.search_call_count = int(result.search_call_count or 0)
    run.request_params = result.request_params
    run.latency_ms = result.latency_ms
    run.prompt_tokens = result.prompt_tokens
    run.completion_tokens = result.completion_tokens
    run.cost_cny = result.cost_cny
    run.http_status = result.http_status
    run.error_code = result.error_code
    run.request_id = result.request_id
    run.error_message = result.error
    run.finished_at = datetime.now(timezone.utc)
    extracted = extract_answer(
        result.answer,
        brand_aliases=brand_aliases,
        competitor_names=competitors,
        citation_payload=result.citations,
        cited_urls=result.cited_urls,
        search_sources=result.search_sources,
        merchant_site=merchant_site,
    )
    previous = run.evidence if isinstance(run.evidence, dict) else {}
    evidence = evidence_dict(extracted)
    evidence["adapter"] = {
        "status": result.status,
        "raw": result.raw,
        "kind": result.kind,
        "web_search": result.web_search,
        "search_requested": result.search_requested,
        "search_executed": result.search_executed,
        "search_call_count": result.search_call_count,
        "protocol": result.protocol,
    }
    evidence["search_sources"] = result.search_sources
    evidence["cited_urls"] = result.cited_urls
    evidence["scoring_version"] = SCORING_VERSION
    if family:
        evidence["family"] = family
    elif previous.get("family"):
        evidence["family"] = previous["family"]
    if previous.get("eval_kind"):
        evidence["eval_kind"] = previous["eval_kind"]
    if previous.get("question_snapshot"):
        evidence["question_snapshot"] = previous["question_snapshot"]
    if timing:
        evidence["timing"] = timing
    _classify_prompt(evidence, getattr(run, "prompt_text", "") or "", brand_aliases, competitors)
    run.evidence = evidence


def _saved_citations(run: MonitorRun, previous: dict) -> tuple[list, bool, str]:
    """Replay the adapter mapping, never promote an old last-match-wins URL to current evidence."""
    raw = run.cited_urls if isinstance(run.cited_urls, list) else []
    original = (previous.get("audit") or {}).get("original") or {}
    saved = raw or (original.get("flags") or {}).get("cited_urls") or previous.get("cited_urls") or []
    old = bool(saved or previous.get("official_cite") or previous.get("citation_verifiable") is False)
    platform = getattr(run, "platform", "")
    adapter = previous.get("adapter")
    protocol = adapter.get("protocol") if isinstance(adapter, dict) else None
    if platform == "qwen-web-search" or protocol == "dashscope-native":
        # Qwen also saved the search result indexes in citations. Conflicting copies
        # must remain ambiguous even if the first copy alone would yield a hit.
        sources = [s for entries in (run.search_sources, previous.get("search_sources"), run.citations)
                   if isinstance(entries, list) for s in entries if isinstance(s, dict)]
        markers = {int(m[1]) for m in CITE_RE.finditer(run.answer) if len(m[1]) <= 10}
        matched = {s["url"] for s in sources if (idx := str(s.get("index"))).isascii()
                   and idx.isdecimal() and len(idx) <= 10 and int(idx) in markers
                   and isinstance(s.get("url"), str) and s["url"]}
        if (old and (not matched or any(not isinstance(url, str) or url not in matched for url in saved))
                or (markers and not sources and previous.get("citation_verifiable") is not True)):
            return [], False, "missing_indexed_sources"
        return cited_from_answer(run.answer, sources), True, "qwen_indexed_sources"
    if platform == "doubao-web-search" or protocol == "ark-responses":
        # Ark stores its explicit url_citation annotations separately from the result pool.
        urls = [s["url"] for s in (run.citations or [])
                if isinstance(s, dict) and isinstance(s.get("url"), str) and s["url"].strip()]
        if old and (not urls or any(url not in urls for url in saved)):
            return [], False, "missing_url_annotations"
        return urls, True, "ark_url_annotations"
    if old:
        return [], False, "unknown_mapping_protocol"
    return [], True, "no_citation"


def recompute_run_from_saved(
    run: MonitorRun,
    brand_aliases: list[str],
    competitors: list[str],
    merchant_site: str = "",
) -> bool:
    """Re-score from stored answer. Never calls a paid API. Keeps raw answer."""
    if run.status != "succeeded" or not (run.answer or "").strip():
        return False
    previous = dict(run.evidence or {})
    mapped, verifiable, mapping = _saved_citations(run, previous)
    extracted = extract_answer(
        run.answer,
        brand_aliases=brand_aliases,
        competitor_names=competitors,
        citation_payload=run.citations,
        cited_urls=mapped,
        search_sources=run.search_sources,
        merchant_site=merchant_site,
    )
    evidence = evidence_dict(extracted)
    evidence["citation_verifiable"] = verifiable
    evidence["cited_urls"] = extracted.citation_urls
    evidence["citation_evidence"]["mapping"] = mapping
    if not verifiable:
        evidence.update(cited=None, official_cite=None)
        evidence["citation_evidence"].update(mapped=None, official_domain=None)
    for key in ("adapter", "timing", "family", "eval_kind", "question_snapshot", "prompt_classification",
                "search_sources"):
        if key in previous:
            evidence[key] = previous[key]
    _classify_prompt(evidence, getattr(run, "prompt_text", "") or "", brand_aliases, competitors)
    evidence["scoring_version"] = SCORING_VERSION
    evidence["audit"] = {
        "raw_answer_kept": True,
        "previous_scoring_version": previous.get("scoring_version"),
        "previous_flags": {key: previous.get(key) for key in (
            "mention", "positive", "positive_sentiment", "negative", "first_place", "first_recommend",
            "rank", "mention_rank", "recommend_rank", "competitor_mention", "competitor_recommend",
            "cited", "official_cite", "citation_urls", "cited_urls", "citation_verifiable",
            "scoring_catalog", "family", "eval_kind",
        )},
        "stored_cited_urls": run.cited_urls,
    }
    # Preserve the original pre-migration evidence across repeated manual recomputations.
    audit = previous.get("audit") or {}
    evidence["audit"]["original"] = audit.get("original") or {
        "scoring_version": previous.get("scoring_version"),
        "flags": evidence["audit"]["previous_flags"],
    }
    run.evidence = evidence
    return True


def recompute_merchant_runs(db: Session, merchant: Merchant) -> dict:
    aliases, competitors = catalog_for_merchant(db, merchant)
    runs = list(db.scalars(select(MonitorRun).where(MonitorRun.merchant_id == merchant.id)))
    updated = 0
    skipped = 0
    for run in runs:
        if recompute_run_from_saved(run, aliases, competitors, merchant.site or ""):
            updated += 1
        else:
            skipped += 1
    db.commit()
    return {
        "merchant_id": merchant.id,
        "updated": updated,
        "skipped": skipped,
        "scoring_version": SCORING_VERSION,
        "called_api": False,
    }


def _adapter_for(platform_id: str):
    if settings.monitor_fake_adapters:
        return FakeSearchAdapter(platform_id)
    return build_adapter(platform_id)


def spawn_batch(batch_id: str) -> None:
    thread = threading.Thread(target=execute_batch, args=(batch_id,), daemon=True)
    thread.start()


def _counts(runs: list[MonitorRun]) -> dict[str, int]:
    waiting = sum(1 for item in runs if item.status == "queued")
    running = sum(1 for item in runs if item.status == "running")
    success = sum(1 for item in runs if item.status == "succeeded")
    fail = sum(1 for item in runs if item.status in {"failed", "unconfigured"})
    cancelled = sum(1 for item in runs if item.status == "cancelled")
    done = sum(1 for item in runs if item.status not in {"queued", "running"})
    return {
        "waiting": waiting,
        "running": running,
        "success": success,
        "fail": fail,
        "cancelled": cancelled,
        "done": done,
        "total": len(runs),
    }


def _refresh_runtime(batch: MonitorBatch, runs: list[MonitorRun], gate: AdaptiveGate, extra: dict | None = None) -> None:
    counts = _counts(runs)
    started = batch.started_at or datetime.now(timezone.utc)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = max(0.0, (datetime.now(timezone.utc) - started).total_seconds())
    finished_lat = [item.latency_ms for item in runs if item.latency_ms and item.status not in {"queued", "running"}]
    avg_ms = sum(finished_lat) / len(finished_lat) if finished_lat else 0
    inflight = max(1, gate.inflight or 1)
    remaining = counts["waiting"]
    eta = int((remaining * (avg_ms / 1000) / inflight)) if avg_ms and remaining else None
    snapshot = {
        **counts,
        "actual_concurrency": gate.inflight,
        "limit": gate.limit(),
        "mode": gate.mode,
        "target": gate.target,
        "elapsed_s": round(elapsed, 2),
        "eta_s": eta,
        "cancel_billing_warning": "已发出的请求可能仍计费。" if _cancelled(batch.id) else "",
    }
    if extra:
        snapshot.update(extra)
    cost = dict(batch.cost or {})
    cost["runtime"] = snapshot
    batch.cost = cost
    batch.done = counts["done"]
    batch.current_step = f"运行中 · 并发 {gate.inflight}/{gate.limit()} · 成功 {counts['success']} · 失败 {counts['fail']}"
    with _lock:
        _runtime[batch.id] = snapshot


def _claim(db: Session, run_id: str) -> MonitorRun | None:
    run = db.get(MonitorRun, run_id)
    if run is None:
        return None
    if run.status == "succeeded":
        return None
    if run.status not in {"queued", "failed", "unconfigured", "cancelled", "running"}:
        return None
    run.status = "running"
    db.commit()
    return run


def _per_run_reserve(batch: MonitorBatch, remaining: int) -> float:
    estimated = float((batch.cost or {}).get("estimated_cny") or 0)
    total = max(1, batch.total or remaining or 1)
    return max(0.0001, estimated / total) if estimated else 0.0001


def execute_batch(batch_id: str) -> None:
    db = SessionLocal()
    try:
        batch = db.get(MonitorBatch, batch_id)
        if batch is None:
            return
        merchant = db.scalar(
            select(Merchant).options(selectinload(Merchant.aliases), selectinload(Merchant.competitors)).where(Merchant.id == batch.merchant_id)
        )
        if merchant is None:
            batch.status = "failed"
            batch.error_message = "商家不存在。"
            db.commit()
            return
        brand_aliases, competitors = catalog_for_merchant(db, merchant)
        mode = batch.concurrency_mode or "adaptive"
        target = clamp_target(batch.concurrency_target or settings.monitor_concurrency_default or DEFAULT_TARGET)
        gate = AdaptiveGate(mode, target)
        budget = BudgetGuard(settings.monitor_budget_cny)
        batch.status = "running"
        batch.started_at = datetime.now(timezone.utc)
        batch.current_step = "运行中"
        db.commit()
        runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id).order_by(MonitorRun.created_at, MonitorRun.id)))
        pending_ids = [run.id for run in runs if run.status != "succeeded"]
        pending_lock = threading.Lock()
        attempts: dict[str, int] = {run_id: 0 for run_id in pending_ids}
        paused: set[str] = set()
        with _lock:
            _pause[batch_id] = paused
        workers = min(16, max(1, target if mode == "fixed" else 16))
        executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mon")
        futures = set()
        stats = {"timeouts": 0, "rate_limits": 0, "retries": 0, "api_calls": 0}
        per_run_cost = _per_run_reserve(batch, max(1, len(pending_ids)))
        merchant_site = merchant.site

        def worker(run_id: str) -> None:
            local = SessionLocal()
            reserved = 0.0
            platform = ""
            try:
                run = _claim(local, run_id)
                if run is None:
                    return
                platform = run.platform
                family = str((run.evidence or {}).get("family") or "")
                if _cancelled(batch_id):
                    if run.status != "succeeded":
                        run.status = "cancelled"
                        run.error_message = "用户取消。已发出的请求可能仍计费。"
                        run.finished_at = datetime.now(timezone.utc)
                        local.commit()
                    return
                if platform in paused:
                    run.status = "failed"
                    run.answer = ""
                    run.error_code = "PAUSED_ACCOUNT_PERMISSION"
                    run.error_message = CODE_COPY["PAUSED_ACCOUNT_PERMISSION"]
                    run.finished_at = datetime.now(timezone.utc)
                    local.commit()
                    return
                spec = platform_by_id(run.platform)
                if spec is None or availability_of(spec) != "connected":
                    run.status = "failed"
                    run.error_message = "该平台尚未就绪，不能进入监测队列。"
                    run.finished_at = datetime.now(timezone.utc)
                    local.commit()
                    return
                reserved = per_run_cost
                if not budget.try_reserve(reserved):
                    run.status = "failed"
                    run.error_code = "BUDGET"
                    run.error_message = "并发预留超出批次预算，未发起调用。"
                    run.finished_at = datetime.now(timezone.utc)
                    local.commit()
                    reserved = 0.0
                    return
                adapter = _adapter_for(run.platform)
                retrying = attempts[run_id] > 0
                note_call(run_id, retry=retrying)
                stats["api_calls"] += 1
                t0 = time.perf_counter()
                result = adapter.search(run.prompt_text)
                api_ms = int((time.perf_counter() - t0) * 1000)
                if result.raw.get("stub"):
                    run.status = "failed"
                    run.answer = ""
                    run.error_message = "该平台尚未就绪，未写入监测结果。"
                    run.finished_at = datetime.now(timezone.utc)
                    budget.settle(reserved, 0)
                    reserved = 0
                    local.commit()
                    return
                pause_hit = is_account_permission(result.error_code, result.http_status, result.error) or is_pause(
                    result.http_status, result.error_code, result.error
                )
                if pause_hit:
                    paused.add(platform)
                retryable = is_retryable(result.http_status, result.error_code, result.error) and not pause_hit
                attempts[run_id] = attempts.get(run_id, 0) + 1
                if retryable and attempts[run_id] < MAX_ATTEMPTS and not _cancelled(batch_id):
                    stats["retries"] += 1
                    if is_rate_limited(result.http_status, result.error_code, result.error):
                        stats["rate_limits"] += 1
                        gate.on_rate_limit()
                    elif is_timeout(result.http_status, result.error_code, result.error):
                        stats["timeouts"] += 1
                        gate.on_timeout()
                    else:
                        gate.on_platform_error()
                    run.status = "queued"
                    run.http_status = result.http_status
                    run.error_code = result.error_code
                    run.request_id = result.request_id
                    run.error_message = result.error
                    local.commit()
                    budget.settle(reserved, 0)
                    reserved = 0
                    with pending_lock:
                        pending_ids.append(run_id)
                    return
                t1 = time.perf_counter()
                apply_extraction(
                    run,
                    result,
                    brand_aliases,
                    competitors,
                    merchant_site,
                    family=family,
                    timing={"api_ms": api_ms, "extract_ms": int((time.perf_counter() - t1) * 1000)},
                )
                if result.status == "succeeded":
                    gate.on_success()
                elif is_rate_limited(result.http_status, result.error_code, result.error):
                    stats["rate_limits"] += 1
                    gate.on_rate_limit()
                elif is_timeout(result.http_status, result.error_code, result.error):
                    stats["timeouts"] += 1
                    gate.on_timeout()
                elif result.status == "failed":
                    gate.on_platform_error()
                actual = float(result.cost_cny or 0)
                budget.settle(reserved, actual)
                reserved = 0
                local.commit()
            except Exception:
                local.rollback()
                stuck = local.get(MonitorRun, run_id)
                if stuck is not None and stuck.status != "succeeded":
                    stuck.status = "failed"
                    stuck.error_message = "监测中断，未写入假结果。"
                    stuck.finished_at = datetime.now(timezone.utc)
                    local.commit()
            finally:
                if reserved:
                    budget.settle(reserved, 0)
                if platform:
                    leave(run_id, platform)
                    gate.release_slot()
                local.close()

        while True:
            db.expire_all()
            if _cancelled(batch_id):
                fresh = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
                for run in fresh:
                    if run.status in {"queued", "running"}:
                        run.status = "cancelled"
                        run.error_message = "用户取消。已发出的请求可能仍计费。"
                        run.finished_at = datetime.now(timezone.utc)
                db.commit()
                break
            fresh = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id).order_by(MonitorRun.created_at, MonitorRun.id)))
            _refresh_runtime(batch, fresh, gate, stats)
            db.commit()
            groups: dict[str, deque[str]] = defaultdict(deque)
            seen_pending = set()
            for run in fresh:
                if run.status != "queued" or run.id in seen_pending:
                    continue
                if run.platform in paused:
                    run.status = "failed"
                    run.error_code = "PAUSED_ACCOUNT_PERMISSION"
                    run.error_message = CODE_COPY["PAUSED_ACCOUNT_PERMISSION"]
                    run.finished_at = datetime.now(timezone.utc)
                    continue
                groups[run.platform].append(run.id)
                seen_pending.add(run.id)
            db.commit()
            dispatched = 0
            while gate.can_dispatch():
                picked = fair_pick(groups)
                if picked is None:
                    break
                platform, run_id = picked
                if not gate.acquire_slot():
                    groups[platform].appendleft(run_id)
                    break
                if not try_enter(run_id, platform):
                    gate.release_slot()
                    groups[platform].appendleft(run_id)
                    break
                with pending_lock:
                    if run_id in pending_ids:
                        pending_ids.remove(run_id)
                futures.add(executor.submit(worker, run_id))
                dispatched += 1
            db.expire_all()
            leftover = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
            remaining_queued = any(run.status in {"queued", "running"} for run in leftover)
            if not remaining_queued and not groups:
                break
            if dispatched == 0:
                time.sleep(0.05)
                done, _ = wait(set(futures), timeout=0.05)
                futures.difference_update(done)
            else:
                done, _ = wait(set(futures), timeout=0.2)
                futures.difference_update(done)

        wait(futures, timeout=120)
        executor.shutdown(wait=True, cancel_futures=True)
        runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == batch_id)))
        batch.done = sum(1 for item in runs if item.status not in {"queued", "running"})
        batch.finished_at = datetime.now(timezone.utc)
        cost_rows = [
            {
                "platform": item.platform,
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "cost_cny": item.cost_cny,
                "search_executed": item.search_executed,
            }
            for item in runs
        ]
        runtime = (batch.cost or {}).get("runtime") or {}
        runtime.update(stats)
        runtime.update(budget.snapshot())
        batch.cost = {**(batch.cost or {}), **actual_cost(cost_rows), "saved": True, "runtime": runtime}
        if _cancelled(batch_id):
            batch.status = "cancelled"
            batch.current_step = "已取消"
        else:
            batch.status = "completed"
            batch.current_step = "已完成"
        db.commit()
    except Exception as exc:  # noqa: BLE001 — persist failure, do not invent runs
        db.rollback()
        batch = db.get(MonitorBatch, batch_id)
        if batch is not None:
            batch.status = "failed"
            batch.error_message = "监测中断，未写入假结果。"
            batch.current_step = "失败"
            batch.finished_at = datetime.now(timezone.utc)
            db.commit()
        raise exc
    finally:
        _clear_cancel(batch_id)
        db.close()


def create_runs(
    db: Session,
    *,
    merchant_id: str,
    task: MonitoringTask | None,
    questions: list[MonitorQuestion],
    platforms: list[str],
    experiment_id: str | None,
    concurrency_mode: str = "adaptive",
    concurrency_target: int = DEFAULT_TARGET,
    repeats: int = 1,
    confirmation_scope: dict | None = None,
) -> MonitorBatch:
    mode = "fixed" if concurrency_mode == "fixed" else "adaptive"
    target = clamp_target(concurrency_target)
    batch = MonitorBatch(
        merchant_id=merchant_id,
        task_id=task.id if task else None,
        experiment_id=experiment_id,
        status="queued",
        current_step="排队中",
        total=len(questions) * len(platforms) * max(1, repeats),
        concurrency_mode=mode,
        concurrency_target=target,
    )
    db.add(batch)
    db.flush()
    from app.monitor.bank import batch_manifest, infer_eval_kind, question_snapshot

    version_id = (confirmation_scope or {}).get("bank_version_id") or (confirmation_scope or {}).get("version_id")
    version_id = version_id or (getattr(questions[0], "bank_version_id", None) if questions else None)
    if hasattr(batch, "bank_version_id"):
        batch.bank_version_id = version_id or None
    if hasattr(batch, "question_snapshot"):
        batch.question_snapshot = batch_manifest(
            merchant_id=merchant_id,
            version_id=version_id or "",
            questions=questions,
            platforms=platforms,
            web_search=any(bool(platform_by_id(item) and platform_by_id(item).web_search) for item in platforms),
        )
        # Preserve named-question warnings even if an alias is later removed.
        # Only IDs and a vocabulary digest are needed, not another copy of the names.
        from app.monitor.paired_mentions import contains_name
        from app.monitor.paired_stats import digest
        aliases, peers = catalog_for_merchant(db, db.get(Merchant, merchant_id))
        named = {}
        for row in questions:
            if contains_name(row.text, aliases):
                named[row.id] = "brand_fact"
            elif contains_name(row.text, peers):
                named[row.id] = "compare"
        batch.question_snapshot.update(named_prompts=named, vocabulary_hash=digest([sorted(aliases), sorted(peers)]))
    rep_n = max(1, repeats)
    for question in questions:
        family = "brand_direct" if question.include_brand_name else "organic"
        snap = question_snapshot(question)
        eval_kind = snap.get("eval_kind") or infer_eval_kind(question.question_type, bool(question.include_brand_name), question.text)
        for platform in platforms:
            spec = platform_by_id(platform)
            web = bool(spec.web_search) if spec else False
            for _ in range(rep_n):
                db.add(
                    MonitorRun(
                        batch_id=batch.id,
                        merchant_id=merchant_id,
                        question_id=question.id,
                        prompt_text=question.text,
                        platform=platform,
                        kind=spec.kind if spec else "plain_llm",
                        web_search=web,
                        search_requested=web,
                        status="queued",
                        evidence={"family": family, "eval_kind": eval_kind, "question_snapshot": snap},
                    )
                )
    if confirmation_scope:
        batch.cost = {"confirmation_scope": confirmation_scope}
    db.commit()
    return batch

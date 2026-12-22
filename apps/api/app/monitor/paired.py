"""Read-only, same-merchant comparison of completed web monitoring batches."""

from collections import Counter, defaultdict
from datetime import timezone
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only, selectinload

from app.db import get_db
from app.models import ClaimReview, Merchant, MonitorBankVersion, MonitorBatch, MonitorQuestion, MonitorRun
from app.monitor import claims, paired_stats as stats
from app.monitor.bank import BANK_SNAPSHOT_SCHEMA, BATCH_MANIFEST_SCHEMA
from app.monitor.catalog import platform_by_id
from app.monitor.evals import eval_kind_of
from app.monitor.limits import is_rate_limited, is_timeout
from app.monitor.paired_mentions import SCORING_VERSION, contains_name, score_mentions
from app.monitor.history_links import effective_question_ids
from app.monitor.service import catalog_for_merchant

router = APIRouter(prefix="/monitoring/paired", tags=["monitoring"])
TERMINAL = {"completed", "failed", "cancelled"}
# Returned by providers as observations. All remaining recorded settings are matched.
MEASURED = {"search_intent_count", "web_search_calls", "tool_usage_web_search"}
PROTOCOLS = {"qwen-web-search": "dashscope-native", "doubao-web-search": "ark-responses"}


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_id: UUID
    before: list[UUID] = Field(min_length=1, max_length=20)
    after: list[UUID] = Field(min_length=1, max_length=20)
    reference: list[UUID] = Field(default_factory=list, max_length=500)


def _check(ok, reason):
    if not ok:
        raise HTTPException(409, reason)


def _merchant(db, mid):
    merchant = db.get(Merchant, mid)
    if not merchant:
        raise HTTPException(404, "未找到商家。")
    return merchant


def _origin(run):
    evidence = run.evidence if isinstance(run.evidence, dict) else {}
    adapter = evidence.get("adapter")
    raw = adapter.get("raw") if isinstance(adapter, dict) else None
    if run.request_id == "fake" or (isinstance(raw, dict) and raw.get("fake_provider")):
        return "fake"
    if run.platform.startswith("fixture") or str(evidence.get("scoring_version", "")).startswith("synthetic"):
        return "practice"
    return "monitor"


def _batch(row):
    metadata = row.question_snapshot if isinstance(row.question_snapshot, dict) else {}
    # A retry may replace started_at while retaining earlier successes. Use
    # the original enqueue time as the conservative lower edge of the window.
    start = row.created_at
    end = row.finished_at
    reason = ""
    if row.status not in TERMINAL or not end:
        reason = "批次未结束或缺少结束时间"
    elif metadata.get("schema") != BATCH_MANIFEST_SCHEMA:
        reason = "缺少原始题库快照"
    elif metadata.get("web_search") is not True:
        reason = "没有联网任务"
    elif not isinstance(metadata.get("platforms"), list) or not all(isinstance(p, str) for p in metadata["platforms"]):
        reason = "平台清单不完整"
    else:
        unknown = [p for p in metadata["platforms"] if p not in PROTOCOLS and not p.startswith("fixture-")
                   and (not platform_by_id(p) or platform_by_id(p).web_search)]
        if unknown:
            reason = "暂不能核实这些平台的联网参数和执行情况，请选只含通义或豆包联网任务的批次（可含离线对照）：" + "、".join(unknown)
    return dict(id=row.id, status=row.status, total=row.total, start=start, end=end, reason=reason,
                platforms=metadata.get("platforms") or [], questions=len(metadata.get("question_ids") or []))


@router.get("")
def batches(merchant_id: UUID, db: Session = Depends(get_db)):
    mid = str(merchant_id)
    _merchant(db, mid)
    query = (select(MonitorBatch).where(MonitorBatch.merchant_id == mid)
             .options(load_only(MonitorBatch.id, MonitorBatch.started_at, MonitorBatch.created_at,
                                MonitorBatch.finished_at, MonitorBatch.status, MonitorBatch.total, MonitorBatch.question_snapshot))
             .order_by(MonitorBatch.created_at.desc(), MonitorBatch.id))
    return [_batch(row) for row in db.scalars(query)]


def _scope(batch, official, owned):
    """Check the plan against *all* attempts, including failures and offline controls."""
    meta = _batch(batch)
    _check(not meta["reason"], meta["reason"])
    manifest = batch.question_snapshot
    _check(manifest.get("merchant_id") == batch.merchant_id and
           (manifest.get("bank_version_id") or None) == batch.bank_version_id,
           "商家或题库版本与快照不符。")
    questions = manifest.get("questions")
    platforms = meta["platforms"]
    _check(isinstance(questions, list) and questions and all(isinstance(q, dict) and q.get("id")
           and q.get("text") and q.get("question_type") and q.get("eval_kind") and
           type(q.get("include_brand_name")) is bool for q in questions), "题目快照不完整。")
    keyed = {q["id"]: q for q in questions}
    _check(len(keyed) == len(questions) and set(keyed) <= owned
           and Counter(manifest.get("question_ids", [])) == Counter(keyed.keys())
           and len({q["text"].strip().casefold() for q in questions}) == len(keyed),
           "题目缺失、重复、已移除或归属不符。")
    _check(platforms and isinstance(platforms, list) and len(platforms) == len(set(platforms))
           and len(batch.runs) == batch.total and batch.total > 0, "平台清单或回答数量与计划不符。")
    repeats, remainder = divmod(batch.total, len(platforms) * len(keyed))
    _check(not remainder and repeats > 0, "每题计划次数不一致。")
    grid = Counter()
    modes = {}
    for run in batch.runs:
        qid = official.get(run.id)
        q = keyed.get(qid)
        _check(run.merchant_id == batch.merchant_id and q and (run.question_id is None or qid == run.question_id)
               and run.prompt_text == q["text"], "回答与原商家、原题编号或题干不符，无法配对。")
        snap = (run.evidence or {}).get("question_snapshot")
        _check(snap == q or (not snap and run.question_id), "回答中的问题版本与批次不符。")
        _check(run.status in {"succeeded", "failed", "cancelled", "unconfigured"}, "仍有未结束的回答。")
        _check(meta["start"] <= run.created_at <= meta["end"]
               and (run.finished_at is not None or run.status != "succeeded")
               and (run.finished_at is None or run.created_at <= run.finished_at <= meta["end"]),
               "回答缺少完成时间，或时间超出批次范围。")
        _check(run.platform in platforms and modes.setdefault(run.platform, run.web_search) == run.web_search,
               "联网模式与平台不一致。")
        spec = platform_by_id(run.platform)
        _check(spec is None or spec.web_search == run.web_search, "平台与联网模式不符。")
        grid[qid, run.platform] += 1
    _check(all(grid[qid, p] == repeats for qid in keyed for p in platforms),
           "逐题调用次数不同，无法对应同一计划。")
    web = sorted(p for p, enabled in modes.items() if enabled)
    _check(web, "没有联网任务。")
    return keyed, web, repeats


def _verify_bank(db, first, questions, owned):
    """A version on the batch alone need not apply to every selected question."""
    bank = first.bank_version_id
    _check(all(owned[qid] == bank for qid in questions), "同批存在不属于所选版本的题目。")
    if not bank:
        return
    version = db.get(MonitorBankVersion, bank)
    _check(version and version.merchant_id == first.merchant_id and version.status in {"confirmed", "archived"}
           and version.confirmed_at and version.confirmed_at <= first.created_at, "首次入队前未确认该题库版本。")
    snapshot = version.snapshot or {}
    frozen = snapshot.get("questions") or []
    _check(snapshot.get("schema") == BANK_SNAPSHOT_SCHEMA and snapshot.get("merchant_id") == first.merchant_id
           and snapshot.get("version_id") == bank and snapshot.get("status") == "confirmed"
           and isinstance(frozen, list) and all(isinstance(q, dict) and q.get("id") for q in frozen),
           "题库冻结记录不完整。")
    keyed = {q["id"]: q for q in frozen}
    _check(len(keyed) == len(frozen) and all(keyed.get(k) == v for k, v in questions.items()),
           "批次题目与冻结题库不一致。")


def _request_config(run):
    params = run.request_params if isinstance(run.request_params, dict) else {}
    if not (run.model.strip() and run.kind.strip() and params.get("protocol") == PROTOCOLS.get(run.platform, "fixture")
            and params.get("model") == run.model and params.get("enable_search") is True):
        return None
    return stats.digest([run.platform, run.kind, run.model,
                         {k: v for k, v in params.items() if k not in MEASURED}])


def _status(run):
    if run.status == "failed":
        if is_rate_limited(run.http_status, run.error_code, run.error_message):
            return "rate_limit"
        if run.http_status == 504 or is_timeout(run.http_status, run.error_code, run.error_message):
            return "timeout"
    if run.status != "succeeded":
        return run.status
    if not run.search_requested or not run.search_executed:
        return "no_search"
    return "ok" if run.answer.strip() else "empty"


def _score(run, aliases, competitors, events, refs):
    # Apply the same current dictionary to both periods, without modifying saved evidence.
    values = dict(**score_mentions(run.answer, aliases, competitors), citation=bool(claims._urls(run)))
    counts = Counter()
    states = claims._state(events, claims._snapshot(run), refs)
    counts["stale"] = sum(state == "stale" for state in states.values())
    active = [event.decision for event in events if states[event.id] == "active"]
    for item in active:
        counts[{"correct": "correct", "incorrect": "incorrect", "unknown": "undecided"}[item["fact"]]] += 1
        counts["unlinked"] += int(not item["citations"])
        for c in item["citations"]:
            counts[{"supported": "supported", "unknown": "unclear",
                    "partial": "unsupported", "irrelevant": "unsupported", "contradicted": "unsupported"}[c["verdict"]]] += 1
    return {**values, **{k: counts[k] for k in stats.MANUAL_V1}, **claims._evidence_counts(active)}


def _classify(question, aliases, competitors, previous):
    kind = eval_kind_of({"question_snapshot": question, "prompt_text": question["text"]})
    _check(kind in {"organic", "brand_fact", "compare", "reputation"}, "缺少可核实的题型。")
    if kind == "organic":
        if "brand_fact" in previous or contains_name(question["text"], aliases):
            return "brand_fact"
        if "compare" in previous or contains_name(question["text"], competitors):
            return "compare"
    return kind


@router.post("")
def compare(body: PairRequest, db: Session = Depends(get_db)):
    mid = str(body.merchant_id)
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    merchant = _merchant(db, mid)
    aliases, competitors = catalog_for_merchant(db, merchant)
    keys = [str(k) for k in body.before + body.after]
    periods = {str(k): period for period in stats.PERIODS for k in getattr(body, period)}
    _check(len(keys) == len(periods), "同一批次不能重复选择或同时放在两期。")
    query = (select(MonitorBatch).where(MonitorBatch.merchant_id == mid, MonitorBatch.id.in_(keys))
             .options(selectinload(MonitorBatch.runs)).order_by(MonitorBatch.created_at, MonitorBatch.id))
    selected = list(db.scalars(query))
    if len(selected) != len(keys):
        raise HTTPException(404, "所选批次不存在或不属于当前商家。")
    runs = [r for b in selected for r in b.runs]
    official = effective_question_ids(db, runs)
    owned = dict(db.execute(select(MonitorQuestion.id, MonitorQuestion.bank_version_id)
                            .where(MonitorQuestion.merchant_id == mid)).all())
    history = defaultdict(list)
    for event in db.scalars(select(ClaimReview).join(MonitorRun).where(
            MonitorRun.merchant_id == mid, MonitorRun.batch_id.in_(keys)).order_by(ClaimReview.revision)):
        history[event.run_id].append(event)
    refs = claims._references(db, mid) if history else {}
    origins = {_origin(run) for run in runs if run.web_search}
    _check(len(origins) == 1 and "fake" not in origins, "不能混合练习和监测，也不能使用假适配器记录。")
    source = origins.pop()
    indexed = {}
    bank = selected[0].bank_version_id
    questions, platforms, repeats = _scope(selected[0], official, owned.keys())
    _verify_bank(db, selected[0], questions, owned)
    for i, batch in enumerate(selected):
        if i:
            q, p, r = _scope(batch, official, owned.keys())
            _check(questions == q and bank == batch.bank_version_id, "原题库版本、问题或适用条件不相同。")
            _check(platforms == p and r == repeats, "联网平台或每批的计划重复次数不同。")
        indexed[batch.id] = "B" + str(i + 1)
    subset = {str(v) for v in body.reference}
    _check(len(subset) == len(body.reference) and subset <= set(questions), "参照题重复或不在当前题库。")
    labels, question_data, lookup = {}, {}, {}
    for i, qid in enumerate(sorted(questions), 1):
        snap = questions[qid]
        previous = [(b.question_snapshot.get("named_prompts") or {}).get(qid) for b in selected]
        kind = _classify(snap, aliases, competitors, previous)
        if qid in subset:
            _check(kind == "organic", "只允许从自然提问中选择参照题。")
            kind = "reference"
        key = lookup[qid] = "Q" + str(i)
        question_data[key] = dict(hash=stats.digest(snap), group=kind)
        labels[key] = dict(id=qid, text=snap["text"], group=kind)
    _check(not subset or any(q["group"] == "organic" for q in question_data.values()), "需保留至少一道自然提问用于观察。")
    windows = {}
    for b in selected:
        windows[indexed[b.id]] = dict(period=periods[b.id], start=b.created_at.astimezone(timezone.utc).isoformat(),
                                      end=b.finished_at.astimezone(timezone.utc).isoformat(),
                                      offline=sum(not r.web_search for r in b.runs),
                                      vocabulary=b.question_snapshot.get("vocabulary_hash"))
    models, model_labels, model_keys = {}, {}, {p: f"P{i}" for i, p in enumerate(platforms, 1)}
    details, units, requests, versions = {}, [], {}, {}
    for run in sorted((r for r in runs if r.web_search), key=lambda r: (r.created_at, r.id)):
        model = model_keys[run.platform]
        config = _request_config(run)
        status = _status(run)
        _check(source == "practice" or not str((run.request_params or {}).get("protocol", "")).startswith("fixture"),
               "练习配置只能用于虚构演示。")
        if run.request_params:
            _check(config, "记录的请求参数与平台或模型不符。")
        if config:
            _check(requests.setdefault(model, config) == config, "同一平台的请求参数不同，无法比较。")
        if run.status == "succeeded":
            _check(config and run.model_version.strip(), "成功回答缺少模型、版本或联网请求参数，无法核对。")
            _check(versions.setdefault(model, run.model_version) == run.model_version, "同一平台的成功回答模型版本不同。")
            model_labels[model] = dict(platform=run.platform, model=run.model, version=run.model_version)
        outcomes = _score(run, aliases, competitors, history[run.id], refs) if status == "ok" else None
        rid = stats.digest([run.id, claims._snapshot(run)])
        details[rid] = dict(run_id=run.id, at=run.finished_at or run.created_at)
        units.append(dict(id=rid, batch=indexed[run.batch_id], q=lookup[official[run.id]], model=model,
                          status=status, config=config, outcomes=outcomes))
    for platform, key in model_keys.items():
        models[key] = stats.digest([requests[key], versions.get(key)]) if key in requests else None
        model_labels.setdefault(key, dict(platform=platform, model="", version=""))
    # A failed attempt only attests to its request. Never infer a served version from that failure.
    for unit in units:
        unit["request"] = unit["config"]
        unit["config"] = models[unit["model"]] if unit["status"] in {"ok", "empty", "no_search"} else None
    data = dict(version=stats.VERSION, origin=source, merchant=stats.digest(mid), scoring_version=SCORING_VERSION,
                has_competitors=bool(competitors),
                vocabulary=stats.digest([sorted(aliases), sorted(competitors)]), bank=stats.digest(bank) if bank else None,
                repeats=repeats, batches=windows, questions=question_data, models=models, units=units)
    try:
        evidence = stats.packet(data)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    # Preserve the original Python float representation in the downloadable file.
    return dict(file=json.dumps(evidence, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                labels=labels, models=model_labels, details=details, aliases=aliases, competitors=competitors)

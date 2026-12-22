"""Human review of explicitly selected claims. Never changes answers or automatic metrics."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.db import get_db
from app.knowledge.freshness import freshness_of
from app.knowledge.limits import KINDS
from app.models import ClaimReview, KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBatch, MonitorRun
from app.monitor.dashscope import CITE_RE

router = APIRouter(prefix="/monitoring/claims", tags=["monitoring"])


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Citation(Entry):
    url: str = Field(min_length=1, max_length=4096)
    verdict: Literal["supported", "partial", "contradicted", "irrelevant", "unknown"]
    locator: str = Field(min_length=2, max_length=300)


class Assessment(Entry):
    merchant_id: UUID
    run_id: UUID
    run_hash: str = Field(pattern="^[0-9a-f]{64}$")
    revision: int = Field(ge=0, strict=True)
    quote: str = Field(min_length=2, max_length=600)
    quote_start: int | None = Field(default=None, ge=0, strict=True)
    fact: Literal["correct", "incorrect", "unknown", "withdrawn"]
    period_checked: StrictBool = False
    reference: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    citations: list[Citation] = Field(max_length=100)
    reviewer: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=4, max_length=500)


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _display_url(value: str) -> str:
    """For local review only. Never persist a URL's query or fragment in a decision."""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            return ""
        if "?" in value or "#" in value:
            return parsed._replace(query="", fragment="").geturl()[:4000] + "（参数已隐藏·" + _digest(value)[:16] + "）"
        return value
    except ValueError:
        return ""


def _references(db: Session, mid: str, *, lock=False):
    items = (select(KnowledgeItem).join(KnowledgeLibrary)
             .where(KnowledgeLibrary.merchant_id == mid, KnowledgeItem.review_status == "confirmed",
                    KnowledgeItem.trust_status != "conflict", KnowledgeItem.freshness_status != "stale")
             .order_by(KnowledgeItem.updated_at.desc(), KnowledgeItem.id))
    conflicts = select(KnowledgeConflict).join(KnowledgeLibrary).where(
        KnowledgeLibrary.merchant_id == mid, KnowledgeConflict.resolved_at.is_(None))
    if lock:
        items = items.with_for_update(read=True, of=KnowledgeItem)
    open_groups = {c.id: c.item_ids for c in db.scalars(conflicts)}
    disputed = {i for group in open_groups.values() for i in group}
    result = {}
    now = datetime.now(timezone.utc)
    for item in db.scalars(items):
        freshness, _ = freshness_of(kind=item.kind, basis=item.extracted_at, now=now)
        if (item.conflict_group_id in open_groups or item.id in disputed or not item.content.strip()
                or freshness in {"unknown", "stale"}):
            continue
        ref = dict(id=item.id, kind=dict(KINDS)[item.kind], content=item.content, url=item.source_url,
                   evidence=item.evidence, version=item.version, updated_at=item.updated_at, extracted_at=item.extracted_at)
        key = _digest([mid, item.kind, item.trust_status, item.page_id, item.job_id, ref])
        result[key] = dict(ref, url=_display_url(item.source_url), key=key, aging=freshness == "aging")
    return result


def _urls(run):
    urls = {}
    for value in run.cited_urls if isinstance(run.cited_urls, list) else []:
        if (not isinstance(value, str) or not value or len(value) > 4096
                or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value)):
            continue
        if label := _display_url(value):
            urls[label] = None
    return list(urls)


def _adjacent(answer, left, right, marker_end):
    """Suggest a literal span only. A printed marker never assigns a verdict or a link."""
    separators = "。！？!?；;，,\n\r"
    before = answer[left:right].rstrip(" \t" + separators.rstrip("\n\r"))
    start = max(before.rfind(s) for s in separators) + 1
    quote = before[start:].lstrip(" \t•·　")
    if quote.startswith(("- ", "* ")):
        quote = quote[2:].lstrip()
    offset = left + len(before) - len(quote)
    if not quote:
        # A leading reference may precede its clause. Never cross a line or marker.
        offset = marker_end
        while offset < len(answer) and answer[offset] in " \t　":
            offset += 1
        after = answer[offset:offset + 601]
        stop = next((i for i, ch in enumerate(after) if ch in separators or ch == "["), len(after))
        quote = after[:stop].rstrip() if stop <= 600 else ""
    return (quote, offset) if 2 <= len(quote) <= 600 else ("", right)


def _marker_details(run):
    """Retain original printed reference IDs only for unambiguous, already cited URLs."""
    indexes = defaultdict(set)
    for item in run.search_sources if isinstance(run.search_sources, list) else []:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            indexes[str(item.get("index"))].add(item["url"])
    result = {url: [] for url in _urls(run)}
    occurrences = []
    left = 0
    previous = None
    for match in CITE_RE.finditer(run.answer):
        start, end = match.span()
        if previous and not run.answer[left:start].strip(" \t、,，"):
            quote, offset = previous
        else:
            quote, offset = _adjacent(run.answer, left, start, end)
        previous = (quote, offset) if quote else None
        left = end
        urls = indexes[match[1]]
        if len(urls) == 1:
            url = _display_url(next(iter(urls)))
            if url in result:
                if match[0] not in result[url]:
                    result[url].append(match[0])
                occurrences.append(dict(start=start, end=end, marker=match[0], url=url,
                                        quote=quote, quote_start=offset))
    return dict(markers=result, occurrences=occurrences)


def _snapshot(run):
    return _digest([run.merchant_id, run.id, run.batch_id, run.platform, run.model, run.model_version, run.kind,
                    run.prompt_text, run.answer, run.cited_urls, run.citations, run.created_at, run.finished_at,
                    run.web_search, run.search_executed, run.status, run.search_sources])


def _eligible(mid):
    # A requested web mode is insufficient if the provider never actually searched.
    return (select(MonitorRun).join(MonitorBatch)
            .where(MonitorBatch.merchant_id == mid, MonitorRun.merchant_id == mid,
                   MonitorRun.status == "succeeded", MonitorRun.web_search, MonitorRun.search_executed,
                   MonitorRun.answer.op("~")(r"\S"), MonitorRun.request_id != "fake",
                   MonitorRun.evidence["adapter"]["raw"]["fake_provider"].astext.is_distinct_from("true")))


def _evidence_counts(active_decisions):
    """Count selected links within ONE answer. Never pool a URL across answers."""
    groups = defaultdict(set)
    partial = 0
    for decision in active_decisions:
        for link in decision["citations"]:
            groups[link["url"]].add(link["verdict"])
            partial += int(link["verdict"] == "partial")
    return dict(partial=partial, linked_sources=len(groups),
                any_supported=sum("supported" in v for v in groups.values()),
                fully_supported=sum(v == {"supported"} for v in groups.values()),
                mixed_sources=sum("supported" in v and bool(v & {"partial", "contradicted", "irrelevant"})
                                  for v in groups.values()),
                uncertain_sources=sum("unknown" in v for v in groups.values()))


def _key(event):
    return event.quote, event.decision.get("quote_start")


def _state(history, snapshot, references):
    latest = {_key(event): event for event in history}
    states = {}
    for event in history:
        ref = event.decision["reference"]
        if latest[_key(event)].id != event.id:
            state = "superseded"
        elif event.decision["fact"] == "withdrawn":
            state = "withdrawn"
        elif event.run_hash != snapshot or (ref and ref not in references):
            state = "stale"
        else:
            state = "active"
        states[event.id] = state
    return states


def _fraction(n, d):
    return dict(n=n, d=d, rate=n / d if d else None)


@router.get("")
def workspace(merchant_id: UUID, run_id: UUID | None = None, db: Session = Depends(get_db)):
    mid = str(merchant_id)
    if not db.get(Merchant, mid):
        raise HTTPException(404, "未找到商家。")
    eligible = _eligible(mid)
    events = defaultdict(list)
    for event in db.scalars(select(ClaimReview).join(eligible.with_only_columns(MonitorRun.id).subquery())
                            .order_by(ClaimReview.revision)):
        events[event.run_id].append(event)
    # Only fetch answer bodies for the open record and records with decisions to validate.
    queue = db.scalars(eligible.options(load_only(
        MonitorRun.id, MonitorRun.platform, MonitorRun.model, MonitorRun.created_at, MonitorRun.prompt_text))
        .order_by(MonitorRun.created_at.desc(), MonitorRun.id)).all()
    selected = str(run_id) if run_id else (queue[0].id if queue else None)
    refs = _references(db, mid) if queue else {}
    details = {}
    if selected:
        details = {r.id: r for r in db.scalars(eligible.where(MonitorRun.id.in_([selected, *events])))}
        if selected not in details:
            raise HTTPException(404, "此回答不属于当前商家或不再符合核查条件。")
    facts, citations = Counter(), Counter()
    evidence = Counter(_evidence_counts([]))
    rows, active_answers, stale, no_citation = [], 0, 0, 0
    current = None
    for run in queue:
        active = []
        if run.id in details:
            snapshot = _snapshot(run)
            history = events[run.id]
            states = _state(history, snapshot, refs)
            for event in history:
                state = states[event.id]
                stale += int(state == "stale")
                if state != "active":
                    continue
                active.append(event.decision)
                facts[event.decision["fact"]] += 1
                no_citation += int(not event.decision["citations"])
                citations.update(c["verdict"] for c in event.decision["citations"])
            evidence.update(_evidence_counts(active))
            if run.id == selected:
                current = dict(id=run.id, run_hash=snapshot, answer=run.answer, urls=_urls(run), **_marker_details(run),
                               batch_id=run.batch_id, model_version=run.model_version,
                               revision=history[-1].revision if history else 0,
                               history=[dict({"quote_start": None, **e.decision}, quote=e.quote, revision=e.revision,
                                             created_at=e.created_at, state=states[e.id]) for e in reversed(history)])
        active_answers += int(bool(active))
        rows.append(dict(id=run.id, platform=run.platform, model=run.model, prompt=run.prompt_text,
                         created_at=run.created_at, active=len(active)))
    summary = dict(coverage=_fraction(active_answers, len(rows)), claims=facts.total(),
                   accuracy=_fraction(facts["correct"], facts["correct"] + facts["incorrect"]),
                   support=_fraction(citations["supported"], citations.total() - citations["unknown"]),
                   facts=facts, citations=citations, evidence=evidence, no_citation=no_citation, stale=stale)
    return dict(merchant_id=mid, queue=rows, current=current, summary=summary, references=list(refs.values()))


@router.post("", status_code=201)
def submit(data: Assessment, db: Session = Depends(get_db)):
    mid = str(data.merchant_id)
    run = db.scalar(_eligible(mid).where(MonitorRun.id == str(data.run_id)).with_for_update(of=MonitorRun))
    if run is None:
        raise HTTPException(404, "请选用该商家已执行联网搜索的成功回答。")
    history = db.scalars(select(ClaimReview).where(ClaimReview.run_id == run.id)
                         .order_by(ClaimReview.revision)).all()
    snapshot = _snapshot(run)
    revision = history[-1].revision if history else 0
    if data.run_hash != snapshot or data.revision != revision:
        raise HTTPException(409, "回答或核查记录已变化，请刷新后重新核对。")
    refs = _references(db, mid, lock=True)
    if data.reference and data.reference not in refs:
        raise HTTPException(409, "所选资料已变更、失效或不属于该商家，请刷新后重选。")
    if data.fact in {"correct", "incorrect"} and not data.reference:
        raise HTTPException(422, "判断对错必须选择本商家已确认且有效的资料。")
    if data.fact in {"correct", "incorrect"} and not data.period_checked:
        raise HTTPException(422, "请核实资料是否适用于回答当日，无法确认时选择暂无法判断。")
    states = _state(history, snapshot, refs)
    anchor = data.quote_start
    if data.fact == "withdrawn":
        if (data.reference or data.citations or not any(
                _key(e) == (data.quote, anchor) and states[e.id] in {"active", "stale"} for e in history)):
            raise HTTPException(422, "只能撤回现有判断，不能同时附加新证据。")
    else:
        first = run.answer.find(data.quote)
        if first < 0 or (anchor is not None and not run.answer.startswith(data.quote, anchor)):
            raise HTTPException(422, "请核对所选位置与连续原文片段。")
        if first == run.answer.rfind(data.quote):
            anchor = None  # Keep the same identity as pre-position reviews.
        elif anchor is None:
            raise HTTPException(422, "原文片段重复出现，请选择具体位置。")
        start = first if anchor is None else anchor
        for event in history:
            # A temporarily disputed reference can become valid again. Reserve
            # the span until explicit withdrawal or replacement, even while stale.
            if states[event.id] not in {"active", "stale"} or _key(event) == (data.quote, anchor):
                continue
            # If the answer changed, old coordinates cannot locate the former
            # passage reliably. Reserve every matching passage until reviewed.
            fixed = event.decision.get("quote_start") if event.run_hash == snapshot else None
            pos = run.answer.find(event.quote) if fixed is None else fixed
            while pos >= 0 and pos < start + len(data.quote):
                if start < pos + len(event.quote):
                    raise HTTPException(422, "片段与已有核查重叠。请复核原记录或先撤回。")
                if fixed is not None:
                    break
                pos = run.answer.find(event.quote, pos + 1)
        urls = [c.url for c in data.citations]
        if len(urls) != len(set(urls)) or not set(urls).issubset(_urls(run)):
            raise HTTPException(422, "只能评判该回答实际引用的网址，每条引用最多记录一次。")
    decision = data.model_dump(mode="json", include={"fact", "reference", "citations", "reviewer", "reason"})
    if anchor is not None:
        decision["quote_start"] = anchor
    decision["period_checked"] = data.period_checked and data.fact in {"correct", "incorrect"}
    if "\\u0000" in json.dumps(decision):
        raise HTTPException(422, "记录含无效字符。")
    event = ClaimReview(run_id=run.id, run_hash=snapshot, revision=revision + 1, quote=data.quote, decision=decision)
    db.add(event)
    db.commit()
    return dict(revision=event.revision, run_id=run.id)

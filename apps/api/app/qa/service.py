"""问答编排。按题检索，在生成前保留冲突证据并拦截未经核实的裁决。"""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime

from app.config import settings

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.knowledge.credibility import make_snippet
from app.knowledge.limits import (
    CONTEXT_SNIPPET_CHARS,
    OPERATING_KINDS,
    QA_CONTINUE_LIMIT,
    QA_HISTORY_TURNS,
    QA_MIN_CREDIBILITY,
    RETRIEVAL_SNIPPET_CHARS,
)
from app.llm import provider_name
from app.models import ChatMessage, Conversation, MessageSource
from app.qa.adapter import LanguageModel, ModelCallError
from app.qa.grounding import (
    LOW_CRED_HINT,
    LABELS,
    NO_KNOWLEDGE,
    UNCONFIGURED,
    conflict_kinds,
    continue_messages,
    context_messages,
    finalize,
    prepare_evidence,
    visible_answer,
)
from app.retrieval.adapt import classify_intent, llm_hits
from app.retrieval.evidence_builder import EvidenceHit
from app.retrieval.hybrid import search_for_answer


def select_qa_hits(hits: list[EvidenceHit], min_credibility: int | None = None) -> tuple[list[EvidenceHit], bool]:
    floor = QA_MIN_CREDIBILITY if min_credibility is None else min_credibility
    kept = [hit for hit in hits if hit.credibility_score >= floor]
    if kept:
        return kept, False
    ranked = sorted(hits, key=lambda hit: hit.credibility_score, reverse=True)[:3]
    return ranked, bool(ranked)


def answer_events(
    db: Session,
    conversation_id: str,
    question: str,
    kind: str,
    confirmed_only: bool,
    model: LanguageModel | None,
    min_credibility: int | None = None,
) -> Iterator[tuple[str, dict[str, object]]]:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        yield "error", {"message": "没有找到这段对话。"}
        return
    if not conversation.title:
        conversation.title = question[:120]
    conversation.updated_at = datetime.now(UTC)
    user = ChatMessage(conversation_id=conversation.id, role="user", content=question, status="completed", trust="not_applicable")
    db.add(user)
    db.commit()
    merchant_id = conversation.merchant_id or ""
    timings: dict[str, int] = {}
    yield "status", {"status": "retrieving", "model_name": "", "stage": "intent"}
    search_at = time.perf_counter()
    outcome = search_for_answer(db, question, merchant_id, kind, confirmed_only)
    timings.update((outcome.diagnostics or {}).get("stages") or {})
    timings["search_ms"] = int((time.perf_counter() - search_at) * 1000)
    yield "status", {"status": "retrieving", "model_name": "", "stage": "adaptive", "timings": timings}
    hits, low_cred = select_qa_hits(outcome.hits, min_credibility)
    # A lower-ranked lead may be the only sign that the ingredient evidence is incomplete.
    dietary = [hit for hit in outcome.hits if hit.match_method == "dietary_lead"]
    hits.extend(lead for lead in dietary if lead not in hits)
    yield "sources", {"sources": [_source_payload(hit, False) for hit in hits]}
    provider = getattr(model, "provider", "") or provider_name()
    if not hits:
        message = _save_assistant(db, conversation, NO_KNOWLEDGE, "no_knowledge", "not_applicable", "", "", [], [], "no_knowledge", provider, timings)
        yield "done", message
        return
    disputed = conflict_kinds(hits)
    if disputed:
        # Do not stream a model's choice and only append a warning afterwards.
        # A truncated result may contain only one side of an open conflict.
        names = "、".join(LABELS.get(k, k) for k in disputed)
        content = f"{names}资料存在冲突，暂时无法确认。请对照来源的门店、适用日期与原文，在知识库复核后再问。"
        ids = [hit.item_id for hit in hits if hit.kind in disputed]
        message = _save_assistant(db, conversation, content, "completed", "unverified", "", "",
                                  hits, ids, "conflicting_evidence", "", timings)
        yield "done", message
        return
    if dietary:
        content = "现有资料不足以确认全部动物性成分都已排除。请展开来源核对餐品名称和配料说明。"
        message = _save_assistant(db, conversation, content, "completed", "unverified", "", "",
                                  hits, [], "partial_dietary_evidence", "", timings)
        yield "done", message
        return
    if model is None:
        message = _save_assistant(db, conversation, UNCONFIGURED, "unconfigured", "not_applicable", "", "", hits, [], "unconfigured", provider, timings)
        yield "done", message
        return
    intent, requested = classify_intent(question)
    packed = llm_hits(hits, intent, requested)
    scope = prepare_evidence(packed, candidates=hits)
    timings["llm_prompt_hits"] = len(scope.hits)
    if not scope.hits:
        content = "检索到了候选资料，但本轮没有可放入模型并核对引用的正文片段。请展开资料查看。"
        message = _save_assistant(db, conversation, content, "completed", "unverified", "", "",
                                  hits, [], "bad_citation", "", timings)
        yield "done", message
        return
    yield "status", {"status": "generating", "model_name": model.name, "stage": "llm", "timings": timings}
    history = _recent_history(db, conversation.id, user.id)
    messages = context_messages(question, scope, disputed, low_cred, history)
    buf = _StreamBuf()
    gen_at = time.perf_counter()
    deadline = gen_at + max(8.0, float(settings.llm_timeout_seconds))
    try:
        yield from _stream_visible(model, messages, buf, gen_at, deadline, timings)
        continues = 0
        while getattr(model, "last_finish_reason", "") == "length" and continues < QA_CONTINUE_LIMIT:
            continues += 1
            timings["llm_continues"] = continues
            partial = visible_answer(buf.raw) or buf.raw
            if not partial.strip():
                shorter = list(scope.hits[: max(3, len(scope.hits) // 2)])
                scope = prepare_evidence(shorter, candidates=hits)
                timings["llm_prompt_hits"] = len(scope.hits)
                messages = context_messages(question, scope, disputed, low_cred, history)
                buf = _StreamBuf()
                yield from _stream_visible(model, messages, buf, gen_at, deadline, timings)
                continue
            yield from _stream_visible(model, continue_messages(messages, partial), buf, gen_at, deadline, timings)
    except ModelCallError as exc:
        timings["llm_gen_ms"] = int((time.perf_counter() - gen_at) * 1000)
        message = _save_assistant(db, conversation, "", "failed", "not_applicable", model.name, exc.message, hits, [], "", provider, timings)
        yield "error", {"message": exc.message}
        yield "done", message
        return
    timings["llm_gen_ms"] = int((time.perf_counter() - gen_at) * 1000)
    timings["llm_reasoning_chars"] = int(getattr(model, "last_reasoning_chars", 0) or 0)
    parse_at = time.perf_counter()
    answer, trust, cited, _note, refuse_reason = finalize(buf.raw, scope)
    timings["parse_ms"] = int((time.perf_counter() - parse_at) * 1000)
    timings["citation_ms"] = timings["parse_ms"]
    if getattr(model, "last_finish_reason", "") == "length" and answer:
        notice = "（回答因长度限制被截断，以上为已生成部分。）"
        if notice not in answer:
            answer = f"{answer}\n{notice}"
    if low_cred and LOW_CRED_HINT[:4] not in answer and "可信度不足" not in answer and "不能当作已核实事实" not in answer:
        answer = f"{answer}\n{LOW_CRED_HINT}".strip()
    operating = [hit for hit in scope.hits if hit.kind in OPERATING_KINDS]
    if not refuse_reason and operating and all(hit.freshness_status == "stale" for hit in operating):
        refuse_reason = "stale_only"
    yield "status", {"status": "checking", "model_name": model.name, "stage": "citation", "timings": timings}
    message = _save_assistant(db, conversation, answer, "completed", trust, model.name, "", hits, cited, refuse_reason, provider, timings)
    yield "done", message


class _StreamBuf:
    def __init__(self) -> None:
        self.raw = ""
        self.shown = ""


def _stream_visible(
    model: LanguageModel,
    messages: list[dict[str, str]],
    buf: _StreamBuf,
    gen_at: float,
    deadline: float,
    timings: dict[str, int],
) -> Iterator[tuple[str, dict[str, object]]]:
    for delta in model.stream(messages):
        if time.perf_counter() > deadline:
            raise ModelCallError("模型请求超时。没有生成已证实回答。")
        buf.raw += delta
        current = visible_answer(buf.raw)
        if not current or current.lstrip().startswith("{") or current.lstrip().startswith('"answer"'):
            continue
        if not buf.shown:
            timings["llm_ttfb_ms"] = int((time.perf_counter() - gen_at) * 1000)
        if len(current) > len(buf.shown) and current.startswith(buf.shown):
            fresh = current[len(buf.shown) :]
            buf.shown = current
            if fresh and "{" not in fresh[:8] and '"answer"' not in fresh:
                yield "token", {"text": fresh}


def _recent_history(db: Session, conversation_id: str, exclude_id: str) -> list[tuple[str, str]]:
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation_id, ChatMessage.id != exclude_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(QA_HISTORY_TURNS * 2)
    ).all()
    history: list[tuple[str, str]] = []
    for row in reversed(rows):
        if row.role in {"user", "assistant"} and (row.content or "").strip():
            history.append((row.role, row.content))
    return history


def _save_assistant(
    db: Session,
    conversation: Conversation,
    content: str,
    status: str,
    trust: str,
    model_name: str,
    error_message: str,
    hits: list[EvidenceHit],
    cited: list[str],
    refuse_reason: str = "",
    provider: str = "",
    timings: dict[str, int] | None = None,
) -> dict[str, object]:
    message = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=content,
        status=status,
        trust=trust,
        model_name=model_name,
        error_message=error_message,
        refuse_reason=refuse_reason,
        provider=provider or "",
    )
    db.add(message)
    db.flush()
    cited_set = set(cited)
    for hit in hits:
        passage = hit.source_kind == "passage"
        db.add(
            MessageSource(
                message_id=message.id,
                item_id=None if passage else hit.item_id,
                passage_id=hit.item_id if passage else None,
                merchant_name=hit.merchant_name,
                kind=hit.kind,
                kind_label=hit.kind_label,
                review_status=hit.review_status,
                content=hit.content,
                evidence=hit.evidence,
                source_url=hit.source_url,
                score=hit.score,
                cited=hit.item_id in cited_set,
                credibility_score=hit.credibility_score,
                freshness_status=hit.freshness_status,
                source_class=hit.source_class,
                updated_at=hit.updated_at,
            )
        )
    conversation.updated_at = datetime.now(UTC)
    db.commit()
    stored = db.scalars(select(ChatMessage).options(selectinload(ChatMessage.sources)).where(ChatMessage.id == message.id)).one()
    payload = message_payload(stored)
    payload["timings"] = timings or {}
    payload["trust"] = stored.trust
    return payload


def message_payload(message: ChatMessage) -> dict[str, object]:
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "trust": message.trust,
        "model_name": message.model_name,
        "error_message": message.error_message,
        "refuse_reason": message.refuse_reason,
        "provider": message.provider,
        "created_at": message.created_at.isoformat(),
        "sources": [
            {
                "item_id": source.passage_id or source.item_id,
                "source_kind": "passage" if source.passage_id else "item",
                "merchant_name": source.merchant_name,
                "kind": source.kind,
                "kind_label": source.kind_label,
                "review_status": source.review_status,
                "content": source.content,
                "snippet": make_snippet(source.content, RETRIEVAL_SNIPPET_CHARS),
                "evidence": source.evidence,
                "source_url": source.source_url,
                "score": source.score,
                "cited": source.cited,
                "credibility_score": source.credibility_score,
                "freshness_status": source.freshness_status,
                "source_class": source.source_class,
                "updated_at": source.updated_at.isoformat() if source.updated_at else None,
            }
            for source in message.sources
        ],
    }


def load_conversation(db: Session, conversation_id: str) -> Conversation | None:
    statement = select(Conversation).options(selectinload(Conversation.messages).selectinload(ChatMessage.sources)).where(Conversation.id == conversation_id)
    return db.scalars(statement).first()


def _source_payload(hit: EvidenceHit, cited: bool) -> dict[str, object]:
    return {
        "item_id": hit.item_id,
        "source_kind": hit.source_kind,
        "merchant_name": hit.merchant_name,
        "kind": hit.kind,
        "kind_label": hit.kind_label,
        "review_status": hit.review_status,
        "content": hit.snippet or make_snippet(hit.content, CONTEXT_SNIPPET_CHARS),
        "snippet": hit.snippet or make_snippet(hit.content, RETRIEVAL_SNIPPET_CHARS),
        "evidence": hit.evidence,
        "source_url": hit.source_url,
        "score": hit.score,
        "cited": cited,
        "credibility_score": hit.credibility_score,
        "freshness_status": hit.freshness_status,
        "source_class": hit.source_class,
        "updated_at": hit.updated_at.isoformat() if hit.updated_at else None,
    }

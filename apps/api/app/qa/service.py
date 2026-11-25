"""问答编排。回答使用结构化知识和网页正文的混合检索，没有模型配置时不编写回答。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.knowledge.credibility import make_snippet
from app.knowledge.limits import CONTEXT_SNIPPET_CHARS, OPERATING_KINDS, QA_MIN_CREDIBILITY, RETRIEVAL_SNIPPET_CHARS
from app.llm import provider_name
from app.models import ChatMessage, Conversation, MessageSource
from app.qa.adapter import LanguageModel, ModelCallError
from app.qa.grounding import (
    LOW_CRED_HINT,
    NO_KNOWLEDGE,
    UNCONFIGURED,
    conflict_kinds,
    context_messages,
    finalize,
    visible_answer,
)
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
    outcome = search_for_answer(db, question, merchant_id, kind, confirmed_only)
    hits, low_cred = select_qa_hits(outcome.hits, min_credibility)
    yield "sources", {"sources": [_source_payload(hit, False) for hit in hits]}
    provider = getattr(model, "provider", "") or provider_name()
    if not hits:
        message = _save_assistant(db, conversation, NO_KNOWLEDGE, "no_knowledge", "not_applicable", "", "", [], [], "no_knowledge", provider)
        yield "done", message
        return
    if model is None:
        message = _save_assistant(db, conversation, UNCONFIGURED, "unconfigured", "not_applicable", "", "", hits, [], "unconfigured", provider)
        yield "done", message
        return
    yield "status", {"status": "generating", "model_name": model.name}
    messages = context_messages(question, hits, conflict_kinds(hits), low_cred)
    raw = ""
    shown = ""
    try:
        for delta in model.stream(messages):
            raw += delta
            current = visible_answer(raw)
            if current.startswith("{") or '"answer"' in current[:24]:
                continue
            if len(current) > len(shown) and current.startswith(shown):
                fresh = current[len(shown) :]
                shown = current
                if fresh and not fresh.startswith("{"):
                    yield "token", {"text": fresh}
    except ModelCallError as exc:
        message = _save_assistant(db, conversation, "", "failed", "not_applicable", model.name, exc.message, hits, [], "", provider)
        yield "error", {"message": exc.message}
        yield "done", message
        return
    if not visible_answer(raw) and getattr(model, "last_finish_reason", "") == "length":
        raw = model.complete(messages)
    answer, trust, cited, _note, refuse_reason = finalize(raw, hits)
    if getattr(model, "last_finish_reason", "") == "length" and answer and not answer.endswith("。"):
        notice = "（回答因长度限制被截断，以上为已生成部分。）"
        if notice not in answer:
            answer = f"{answer}\n{notice}"
    if low_cred and LOW_CRED_HINT[:4] not in answer and "可信度不足" not in answer and "不能当作已核实事实" not in answer:
        answer = f"{answer}\n{LOW_CRED_HINT}".strip()
    operating = any(hit.kind in OPERATING_KINDS for hit in hits)
    only_stale = operating and hits and all(hit.freshness_status == "stale" or hit.kind not in OPERATING_KINDS for hit in hits) and any(
        hit.kind in OPERATING_KINDS and hit.freshness_status == "stale" for hit in hits
    )
    if only_stale and not any(hit.kind in OPERATING_KINDS and hit.freshness_status != "stale" for hit in hits):
        if refuse_reason == "":
            refuse_reason = "stale_only"
    message = _save_assistant(db, conversation, answer, "completed", trust, model.name, "", hits, cited, refuse_reason, provider)
    yield "done", message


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
    return message_payload(stored)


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

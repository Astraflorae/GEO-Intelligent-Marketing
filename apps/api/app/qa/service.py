"""问答编排。回答使用结构化知识和网页正文的混合检索，没有模型配置时不编写回答。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import ChatMessage, Conversation, MessageSource
from app.qa.adapter import LanguageModel, ModelCallError
from app.qa.grounding import NO_KNOWLEDGE, UNCONFIGURED, conflict_kinds, context_messages, finalize, visible_answer
from app.retrieval.evidence_builder import EvidenceHit
from app.retrieval.hybrid import search_for_answer


def answer_events(
    db: Session,
    conversation_id: str,
    question: str,
    kind: str,
    confirmed_only: bool,
    model: LanguageModel | None,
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
    outcome = search_for_answer(db, question, merchant_id, kind, confirmed_only, limit=6)
    hits = outcome.hits
    yield "sources", {"sources": [_source_payload(hit, False) for hit in hits]}
    if not hits:
        message = _save_assistant(db, conversation, NO_KNOWLEDGE, "no_knowledge", "not_applicable", "", "", [], [])
        yield "done", message
        return
    if model is None:
        message = _save_assistant(db, conversation, UNCONFIGURED, "unconfigured", "not_applicable", "", "", hits, [])
        yield "done", message
        return
    yield "status", {"status": "generating", "model_name": model.name}
    messages = context_messages(question, hits, conflict_kinds(hits))
    raw = ""
    shown = ""
    try:
        for delta in model.stream(messages):
            raw += delta
            current = visible_answer(raw)
            if len(current) > len(shown) and current.startswith(shown):
                fresh = current[len(shown) :]
                shown = current
                yield "token", {"text": fresh}
    except ModelCallError as exc:
        message = _save_assistant(db, conversation, "", "failed", "not_applicable", model.name, exc.message, hits, [])
        yield "error", {"message": exc.message}
        yield "done", message
        return
    answer, trust, cited, _note = finalize(raw, hits)
    message = _save_assistant(db, conversation, answer, "completed", trust, model.name, "", hits, cited)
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
) -> dict[str, object]:
    message = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=content,
        status=status,
        trust=trust,
        model_name=model_name,
        error_message=error_message,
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
                "evidence": source.evidence,
                "source_url": source.source_url,
                "score": source.score,
                "cited": source.cited,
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
        "content": hit.content,
        "evidence": hit.evidence,
        "source_url": hit.source_url,
        "score": hit.score,
        "cited": cited,
    }

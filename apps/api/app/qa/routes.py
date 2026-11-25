"""问答接口。流式返回真实模型片段；没有密钥时不生成回答。"""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.knowledge.limits import KIND_KEYS
from app.llm import current_model, provider_name
from app.models import ChatMessage, Conversation, Merchant
from app.qa.service import answer_events, load_conversation, message_payload

router = APIRouter(prefix="/qa", tags=["qa"])

CONFIRM_CLEAR = "确认清空"


class ConversationIn(BaseModel):
    merchant_id: UUID | None = None


class ConversationOut(BaseModel):
    id: str
    merchant_id: str | None
    title: str
    created_at: str
    updated_at: str


class AskIn(BaseModel):
    question: str = Field(max_length=500)
    kind: str = ""
    confirmed_only: bool = False
    min_credibility: int | None = None


class ProviderOut(BaseModel):
    configured: bool
    model_name: str
    timeout_seconds: float
    max_output_tokens: int
    provider: str


class BatchConversationsIn(BaseModel):
    conversation_ids: list[UUID] = Field(min_length=1, max_length=200)


class ClearConversationsIn(BaseModel):
    merchant_id: UUID | None = None
    confirm: str = ""


def _conversation_out(row: Conversation) -> ConversationOut:
    return ConversationOut(
        id=row.id,
        merchant_id=row.merchant_id,
        title=row.title,
        created_at=row.created_at.isoformat(),
        updated_at=row.updated_at.isoformat(),
    )


@router.get("/provider", response_model=ProviderOut)
def provider() -> ProviderOut:
    name = provider_name()
    return ProviderOut(
        configured=settings.llm_configured or name == "mock",
        model_name=settings.llm_model_name.strip() if settings.llm_configured else "",
        timeout_seconds=settings.llm_timeout_seconds,
        max_output_tokens=settings.llm_max_output_tokens,
        provider=name or "none",
    )


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(payload: ConversationIn, db: Session = Depends(get_db)) -> ConversationOut:
    merchant_id = None
    if payload.merchant_id is not None:
        merchant_id = str(payload.merchant_id)
        if db.get(Merchant, merchant_id) is None:
            raise HTTPException(status_code=404, detail="没有找到这个商家。")
    row = Conversation(merchant_id=merchant_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _conversation_out(row)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(limit: int = 20, merchant_id: UUID | None = None, db: Session = Depends(get_db)) -> list[ConversationOut]:
    if limit < 1 or limit > 50:
        raise HTTPException(status_code=422, detail="一次最多查看 50 段对话。")
    statement = select(Conversation).order_by(Conversation.updated_at.desc())
    if merchant_id is not None:
        statement = statement.where(Conversation.merchant_id == str(merchant_id))
    rows = db.scalars(statement.limit(limit)).all()
    return [_conversation_out(row) for row in rows]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: UUID, db: Session = Depends(get_db)) -> dict[str, object]:
    row = load_conversation(db, str(conversation_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有找到这段对话。")
    return {
        "id": row.id,
        "merchant_id": row.merchant_id,
        "title": row.title,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "messages": [message_payload(message) for message in row.messages],
    }


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, db: Session = Depends(get_db)) -> None:
    row = db.get(Conversation, str(conversation_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有找到这段对话。")
    db.delete(row)
    db.commit()


@router.post("/conversations/batch-delete")
def batch_delete_conversations(payload: BatchConversationsIn, db: Session = Depends(get_db)) -> dict[str, int]:
    ids = [str(item) for item in payload.conversation_ids]
    rows = list(db.scalars(select(Conversation).where(Conversation.id.in_(ids))).all())
    if not rows:
        raise HTTPException(status_code=404, detail="没有找到要删除的对话。")
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted": len(rows)}


@router.post("/conversations/clear")
def clear_conversations(payload: ClearConversationsIn | None = None, db: Session = Depends(get_db)) -> dict[str, int]:
    body = payload or ClearConversationsIn()
    if body.confirm != CONFIRM_CLEAR:
        raise HTTPException(status_code=422, detail="请输入「确认清空」以确认。")
    statement = select(Conversation)
    if body.merchant_id is not None:
        statement = statement.where(Conversation.merchant_id == str(body.merchant_id))
    rows = list(db.scalars(statement).all())
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted": len(rows)}


@router.delete("/messages/{message_id}", status_code=204)
def delete_message(message_id: UUID, db: Session = Depends(get_db)) -> None:
    row = db.get(ChatMessage, str(message_id))
    if row is None:
        raise HTTPException(status_code=404, detail="没有找到这条消息。")
    db.delete(row)
    db.commit()


@router.post("/conversations/{conversation_id}/messages")
def ask(conversation_id: UUID, payload: AskIn) -> StreamingResponse:
    question = " ".join(payload.question.split())
    if not question:
        raise HTTPException(status_code=422, detail="请输入问题。")
    if payload.kind and payload.kind not in KIND_KEYS:
        raise HTTPException(status_code=422, detail="知识类型不在当前范围内。")
    model = current_model()

    def encode() -> object:
        db = SessionLocal()
        try:
            for name, data in answer_events(
                db, str(conversation_id), question, payload.kind, payload.confirmed_only, model, payload.min_credibility
            ):
                yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        finally:
            db.close()

    return StreamingResponse(
        encode(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )

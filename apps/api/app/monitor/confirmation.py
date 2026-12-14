"""Single-use previews shared by operations which can incur vendor charges."""

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import Column, DateTime, ForeignKey, String, Table, Uuid, delete, func, insert
from sqlalchemy.orm import Session

from app.models import Base

confirmations = Table(
    "monitor_confirmations", Base.metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("merchant_id", Uuid(as_uuid=False), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=True),
    Column("scope_hash", String(64), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
)


def digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def issue(db: Session, scope: dict) -> dict:
    """Scope is server-computed from current data, never a client-supplied quote."""
    token = secrets.token_urlsafe(32)
    db.execute(delete(confirmations).where(confirmations.c.expires_at <= func.now()))
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    db.execute(
        insert(confirmations).values(
            token_hash=digest(token),
            merchant_id=(scope.get("merchant_id") or None) if scope.get("merchant_id") else None,
            scope_hash=digest(scope),
            expires_at=expires_at,
        )
    )
    db.commit()
    return {**scope, "confirmation_token": token, "expires_at": expires_at.isoformat()}


def consume(db: Session, scope: dict, *, confirmed: bool, token: str | None) -> None:
    """Commit with the queued work, or before any synchronous vendor call."""
    if confirmed is not True or not token:
        raise HTTPException(409, "请先预览本次请求范围，并明确确认可能产生的费用。")
    claimed = db.scalar(
        delete(confirmations).where(
            confirmations.c.token_hash == digest(token),
            confirmations.c.merchant_id == (scope.get("merchant_id") or None),
            confirmations.c.scope_hash == digest(scope),
            confirmations.c.expires_at > func.clock_timestamp(),
        ).returning(confirmations.c.token_hash)
    )
    if not claimed:
        raise HTTPException(409, "确认已失效、已使用或范围发生变化。请重新预览并确认。")

"""qa conversations, messages, and cited knowledge snapshots

Revision ID: 202611240007
Revises: 202611240006
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240007"
down_revision: str | None = "202611240006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_conversations_merchant_id", "conversations", ["merchant_id"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(as_uuid=False), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="completed", nullable=False),
        sa.Column("trust", sa.String(length=20), server_default="not_applicable", nullable=False),
        sa.Column("model_name", sa.String(length=80), server_default="", nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role in ('user', 'assistant')", name="ck_chat_messages_role"),
        sa.CheckConstraint("status in ('completed', 'failed', 'unconfigured', 'no_knowledge')", name="ck_chat_messages_status"),
        sa.CheckConstraint("trust in ('grounded', 'unverified', 'not_applicable')", name="ck_chat_messages_trust"),
    )
    op.create_index("ix_chat_messages_conversation_id", "chat_messages", ["conversation_id"])
    op.create_table(
        "message_sources",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("message_id", sa.Uuid(as_uuid=False), sa.ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=False), sa.ForeignKey("knowledge_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("merchant_name", sa.String(length=80), server_default="", nullable=False),
        sa.Column("kind", sa.String(length=32), server_default="", nullable=False),
        sa.Column("kind_label", sa.String(length=32), server_default="", nullable=False),
        sa.Column("review_status", sa.String(length=20), server_default="", nullable=False),
        sa.Column("content", sa.Text(), server_default="", nullable=False),
        sa.Column("evidence", sa.Text(), server_default="", nullable=False),
        sa.Column("source_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("score", sa.Float(), server_default="0", nullable=False),
        sa.Column("cited", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_index("ix_message_sources_message_id", "message_sources", ["message_id"])
    op.create_index("ix_message_sources_item_id", "message_sources", ["item_id"])


def downgrade() -> None:
    op.drop_index("ix_message_sources_item_id", table_name="message_sources")
    op.drop_index("ix_message_sources_message_id", table_name="message_sources")
    op.drop_table("message_sources")
    op.drop_index("ix_chat_messages_conversation_id", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_conversations_merchant_id", table_name="conversations")
    op.drop_table("conversations")

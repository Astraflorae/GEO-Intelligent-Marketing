"""knowledge intelligence columns and conflicts

Revision ID: 202611250010
Revises: 202611240009
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

revision: str = "202611250010"
down_revision: str | None = "202611240009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_conflicts",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("library_id", sa.Uuid(as_uuid=False), sa.ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("item_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("normalized_values", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_knowledge_conflicts_library", "knowledge_conflicts", ["library_id"])
    op.execute(
        "CREATE UNIQUE INDEX uq_knowledge_conflicts_open_kind ON knowledge_conflicts (library_id, kind) WHERE resolved_at IS NULL"
    )

    op.add_column("knowledge_items", sa.Column("source_class", sa.String(length=32), server_default="unknown", nullable=False))
    op.add_column("knowledge_items", sa.Column("credibility_score", sa.SmallInteger(), server_default="0", nullable=False))
    op.add_column(
        "knowledge_items",
        sa.Column("credibility_reasons", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    op.add_column("knowledge_items", sa.Column("freshness_status", sa.String(length=16), server_default="unknown", nullable=False))
    op.add_column("knowledge_items", sa.Column("freshness_days", sa.Integer(), server_default="0", nullable=False))
    op.add_column("knowledge_items", sa.Column("conflict_group_id", sa.Uuid(as_uuid=False), nullable=True))
    op.add_column("knowledge_items", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_knowledge_items_conflict_group_id",
        "knowledge_items",
        "knowledge_conflicts",
        ["conflict_group_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_knowledge_items_conflict_group_id", "knowledge_items", ["conflict_group_id"])
    op.create_check_constraint(
        "ck_knowledge_items_source_class",
        "knowledge_items",
        "source_class in ('official_site', 'same_brand_host', 'manual', 'off_site', 'unknown')",
    )
    op.create_check_constraint(
        "ck_knowledge_items_freshness",
        "knowledge_items",
        "freshness_status in ('fresh', 'aging', 'stale', 'unknown')",
    )
    op.create_check_constraint("ck_knowledge_items_credibility", "knowledge_items", "credibility_score BETWEEN 0 AND 100")
    op.create_index("ix_knowledge_items_library_cred", "knowledge_items", ["library_id", "credibility_score"])
    op.create_index("ix_knowledge_items_library_fresh", "knowledge_items", ["library_id", "freshness_status"])

    op.add_column("page_passages", sa.Column("source_class", sa.String(length=32), server_default="unknown", nullable=False))
    op.add_column("page_passages", sa.Column("credibility_score", sa.SmallInteger(), server_default="0", nullable=False))
    op.add_column(
        "page_passages",
        sa.Column("credibility_reasons", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    op.add_column("page_passages", sa.Column("freshness_status", sa.String(length=16), server_default="unknown", nullable=False))
    op.add_column("page_passages", sa.Column("snippet", sa.Text(), server_default="", nullable=False))

    op.add_column("retrieval_queries", sa.Column("mode", sa.String(length=16), server_default="keyword", nullable=False))
    op.add_column(
        "retrieval_queries",
        sa.Column("channel_stats", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )

    op.add_column("chat_messages", sa.Column("refuse_reason", sa.String(length=32), server_default="", nullable=False))
    op.add_column("chat_messages", sa.Column("provider", sa.String(length=32), server_default="", nullable=False))

    op.add_column("message_sources", sa.Column("credibility_score", sa.SmallInteger(), server_default="0", nullable=False))
    op.add_column("message_sources", sa.Column("freshness_status", sa.String(length=16), server_default="", nullable=False))
    op.add_column("message_sources", sa.Column("source_class", sa.String(length=32), server_default="", nullable=False))
    op.add_column("message_sources", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    bind = op.get_bind()
    session = Session(bind=bind)
    from app.knowledge.credibility import backfill_intelligence

    backfill_intelligence(session)
    session.flush()


def downgrade() -> None:
    op.drop_column("message_sources", "updated_at")
    op.drop_column("message_sources", "source_class")
    op.drop_column("message_sources", "freshness_status")
    op.drop_column("message_sources", "credibility_score")
    op.drop_column("chat_messages", "provider")
    op.drop_column("chat_messages", "refuse_reason")
    op.drop_column("retrieval_queries", "channel_stats")
    op.drop_column("retrieval_queries", "mode")
    op.drop_column("page_passages", "snippet")
    op.drop_column("page_passages", "freshness_status")
    op.drop_column("page_passages", "credibility_reasons")
    op.drop_column("page_passages", "credibility_score")
    op.drop_column("page_passages", "source_class")
    op.drop_index("ix_knowledge_items_library_fresh", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_library_cred", table_name="knowledge_items")
    op.drop_constraint("ck_knowledge_items_credibility", "knowledge_items", type_="check")
    op.drop_constraint("ck_knowledge_items_freshness", "knowledge_items", type_="check")
    op.drop_constraint("ck_knowledge_items_source_class", "knowledge_items", type_="check")
    op.drop_index("ix_knowledge_items_conflict_group_id", table_name="knowledge_items")
    op.drop_constraint("fk_knowledge_items_conflict_group_id", "knowledge_items", type_="foreignkey")
    op.drop_column("knowledge_items", "published_at")
    op.drop_column("knowledge_items", "conflict_group_id")
    op.drop_column("knowledge_items", "freshness_days")
    op.drop_column("knowledge_items", "freshness_status")
    op.drop_column("knowledge_items", "credibility_reasons")
    op.drop_column("knowledge_items", "credibility_score")
    op.drop_column("knowledge_items", "source_class")
    op.execute("DROP INDEX IF EXISTS uq_knowledge_conflicts_open_kind")
    op.drop_index("ix_knowledge_conflicts_library", table_name="knowledge_conflicts")
    op.drop_table("knowledge_conflicts")

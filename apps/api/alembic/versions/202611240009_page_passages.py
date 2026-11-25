"""webpage passages for hybrid retrieval

Revision ID: 202611240009
Revises: 202611240008
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611240009"
down_revision: str | None = "202611240008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "page_passages",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("library_id", sa.Uuid(as_uuid=False), sa.ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("page_id", sa.Uuid(as_uuid=False), sa.ForeignKey("crawled_pages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", postgresql.JSONB(), nullable=True),
        sa.Column("crawled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("library_id", "content_hash", name="uq_page_passages_library_hash"),
    )
    op.create_index("ix_page_passages_library_id", "page_passages", ["library_id"])
    op.create_index("ix_page_passages_merchant_id", "page_passages", ["merchant_id"])
    op.create_index("ix_page_passages_page_id", "page_passages", ["page_id"])
    op.execute("CREATE INDEX ix_page_passages_content_trgm ON page_passages USING gin (content gin_trgm_ops)")
    op.add_column("message_sources", sa.Column("passage_id", sa.Uuid(as_uuid=False), nullable=True))
    op.create_foreign_key("fk_message_sources_passage_id", "message_sources", "page_passages", ["passage_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_message_sources_passage_id", "message_sources", ["passage_id"])


def downgrade() -> None:
    op.drop_index("ix_message_sources_passage_id", table_name="message_sources")
    op.drop_constraint("fk_message_sources_passage_id", "message_sources", type_="foreignkey")
    op.drop_column("message_sources", "passage_id")
    op.execute("DROP INDEX IF EXISTS ix_page_passages_content_trgm")
    op.drop_index("ix_page_passages_page_id", table_name="page_passages")
    op.drop_index("ix_page_passages_merchant_id", table_name="page_passages")
    op.drop_index("ix_page_passages_library_id", table_name="page_passages")
    op.drop_table("page_passages")

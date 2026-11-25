"""knowledge retrieval history and trigram indexes

Revision ID: 202611240006
Revises: 202611240005
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240006"
down_revision: str | None = "202611240005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX IF NOT EXISTS ix_knowledge_items_content_trgm ON knowledge_items USING gin (content gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_knowledge_items_evidence_trgm ON knowledge_items USING gin (evidence gin_trgm_ops)")
    op.create_table(
        "retrieval_queries",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("question", sa.String(length=500), nullable=False),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(length=32), server_default="", nullable=False),
        sa.Column("confirmed_only", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_retrieval_queries_merchant_id", "retrieval_queries", ["merchant_id"])


def downgrade() -> None:
    op.drop_index("ix_retrieval_queries_merchant_id", table_name="retrieval_queries")
    op.drop_table("retrieval_queries")
    op.execute("DROP INDEX IF EXISTS ix_knowledge_items_evidence_trgm")
    op.execute("DROP INDEX IF EXISTS ix_knowledge_items_content_trgm")

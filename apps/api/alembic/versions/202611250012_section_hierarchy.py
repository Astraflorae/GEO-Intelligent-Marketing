"""graph-ready section fields on items and passages

Revision ID: 202611250012
Revises: 202611250011
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611250012"
down_revision: str | None = "202611250011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("knowledge_items", sa.Column("section_title", sa.String(length=120), server_default="", nullable=False))
    op.add_column("knowledge_items", sa.Column("section_path", sa.String(length=240), server_default="", nullable=False))
    op.add_column("knowledge_items", sa.Column("entity_key", sa.String(length=120), server_default="", nullable=False))
    op.add_column("page_passages", sa.Column("section_title", sa.String(length=120), server_default="", nullable=False))
    op.create_index("ix_knowledge_items_library_section", "knowledge_items", ["library_id", "section_title"])
    op.create_index("ix_knowledge_items_library_entity", "knowledge_items", ["library_id", "entity_key"])


def downgrade() -> None:
    op.drop_index("ix_knowledge_items_library_entity", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_library_section", table_name="knowledge_items")
    op.drop_column("page_passages", "section_title")
    op.drop_column("knowledge_items", "entity_key")
    op.drop_column("knowledge_items", "section_path")
    op.drop_column("knowledge_items", "section_title")

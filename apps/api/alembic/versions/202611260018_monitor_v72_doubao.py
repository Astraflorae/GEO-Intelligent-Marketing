"""V7.2 Doubao Ark search_call_count

Revision ID: 202611260018
Revises: 202611250017
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611260018"
down_revision: str | None = "202611250017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_runs", sa.Column("search_call_count", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("monitor_runs", "search_call_count")

"""Persist batch concurrency mode and target.

Revision ID: 202611250017
Revises: 202611250016
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611250017"
down_revision: str | None = "202611250016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_batches", sa.Column("concurrency_mode", sa.String(length=20), nullable=False, server_default="adaptive"))
    op.add_column("monitor_batches", sa.Column("concurrency_target", sa.Integer(), nullable=False, server_default="8"))


def downgrade() -> None:
    op.drop_column("monitor_batches", "concurrency_target")
    op.drop_column("monitor_batches", "concurrency_mode")

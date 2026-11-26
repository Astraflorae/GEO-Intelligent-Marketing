"""Persist HTTP status, vendor error code, request_id on monitor runs.

Revision ID: 202611250016
Revises: 202611250015
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611250016"
down_revision: str | None = "202611250015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_runs", sa.Column("http_status", sa.Integer(), nullable=True))
    op.add_column("monitor_runs", sa.Column("error_code", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("monitor_runs", sa.Column("request_id", sa.String(length=120), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("monitor_runs", "request_id")
    op.drop_column("monitor_runs", "error_code")
    op.drop_column("monitor_runs", "http_status")

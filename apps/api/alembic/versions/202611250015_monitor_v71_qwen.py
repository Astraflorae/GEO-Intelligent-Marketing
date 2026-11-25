"""V7.1 DashScope search persistence

Revision ID: 202611250015
Revises: 202611250014
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611250015"
down_revision: str | None = "202611250014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_runs", sa.Column("search_sources", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("monitor_runs", sa.Column("cited_urls", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("monitor_runs", sa.Column("search_requested", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("monitor_runs", sa.Column("search_executed", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("monitor_runs", sa.Column("request_params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("monitor_runs", sa.Column("model_version", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("monitor_runs", sa.Column("cost_cny", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("monitor_runs", "cost_cny")
    op.drop_column("monitor_runs", "model_version")
    op.drop_column("monitor_runs", "request_params")
    op.drop_column("monitor_runs", "search_executed")
    op.drop_column("monitor_runs", "search_requested")
    op.drop_column("monitor_runs", "cited_urls")
    op.drop_column("monitor_runs", "search_sources")

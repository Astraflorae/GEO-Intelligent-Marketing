"""V7.2 crawl progress, fingerprints, and cancel status.

Revision ID: 202611260019
Revises: 202611260018
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611260019"
down_revision: str | None = "202611260018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("crawl_jobs", sa.Column("pages_wait", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("pages_running", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("pages_ok", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("pages_fail", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("pages_skipped", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("current_url", sa.String(length=500), nullable=False, server_default=""))
    op.add_column("crawl_jobs", sa.Column("current_stage", sa.String(length=40), nullable=False, server_default=""))
    op.add_column("crawl_jobs", sa.Column("concurrency_mode", sa.String(length=20), nullable=False, server_default="adaptive"))
    op.add_column("crawl_jobs", sa.Column("concurrency_limit", sa.Integer(), nullable=False, server_default="4"))
    op.add_column("crawl_jobs", sa.Column("elapsed_ms", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("eta_ms", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("items_written", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("crawl_jobs", sa.Column("timings", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("crawled_pages", sa.Column("content_hash", sa.String(length=64), nullable=False, server_default=""))
    op.add_column("crawled_pages", sa.Column("stage", sa.String(length=40), nullable=False, server_default=""))
    op.execute("ALTER TABLE crawl_jobs DROP CONSTRAINT IF EXISTS ck_crawl_jobs_status")
    op.create_check_constraint(
        "ck_crawl_jobs_status",
        "crawl_jobs",
        "status in ('running', 'completed', 'failed', 'cancelled')",
    )


def downgrade() -> None:
    op.execute("ALTER TABLE crawl_jobs DROP CONSTRAINT IF EXISTS ck_crawl_jobs_status")
    op.create_check_constraint(
        "ck_crawl_jobs_status",
        "crawl_jobs",
        "status in ('running', 'completed', 'failed')",
    )
    op.drop_column("crawled_pages", "stage")
    op.drop_column("crawled_pages", "content_hash")
    op.drop_column("crawl_jobs", "timings")
    op.drop_column("crawl_jobs", "items_written")
    op.drop_column("crawl_jobs", "eta_ms")
    op.drop_column("crawl_jobs", "elapsed_ms")
    op.drop_column("crawl_jobs", "concurrency_limit")
    op.drop_column("crawl_jobs", "concurrency_mode")
    op.drop_column("crawl_jobs", "current_stage")
    op.drop_column("crawl_jobs", "current_url")
    op.drop_column("crawl_jobs", "pages_skipped")
    op.drop_column("crawl_jobs", "pages_fail")
    op.drop_column("crawl_jobs", "pages_ok")
    op.drop_column("crawl_jobs", "pages_running")
    op.drop_column("crawl_jobs", "pages_wait")

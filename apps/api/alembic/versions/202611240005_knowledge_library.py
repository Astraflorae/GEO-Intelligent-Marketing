"""merchant knowledge library, crawl jobs, pages, and sourced items

Revision ID: 202611240005
Revises: 202611240004
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240005"
down_revision: str | None = "202611240004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_libraries",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("merchant_id", name="uq_knowledge_libraries_merchant"),
    )
    op.create_table(
        "crawl_jobs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("library_id", sa.Uuid(as_uuid=False), sa.ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requested_url", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="running", nullable=False),
        sa.Column("current_step", sa.String(length=80), server_default="", nullable=False),
        sa.Column("pages_found", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pages_done", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('running', 'completed', 'failed')", name="ck_crawl_jobs_status"),
    )
    op.create_index("ix_crawl_jobs_library_id", "crawl_jobs", ["library_id"])
    op.create_index("ix_crawl_jobs_merchant_id", "crawl_jobs", ["merchant_id"])
    op.create_index("ix_crawl_jobs_status", "crawl_jobs", ["status"])
    op.create_table(
        "crawled_pages",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("job_id", sa.Uuid(as_uuid=False), sa.ForeignKey("crawl_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("final_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("title", sa.String(length=200), server_default="", nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("extract_mode", sa.String(length=20), server_default="", nullable=False),
        sa.Column("depth", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status in ('ok', 'failed')", name="ck_crawled_pages_status"),
        sa.UniqueConstraint("job_id", "url", name="uq_crawled_pages_job_url"),
    )
    op.create_index("ix_crawled_pages_job_id", "crawled_pages", ["job_id"])
    op.create_table(
        "knowledge_items",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("library_id", sa.Uuid(as_uuid=False), sa.ForeignKey("knowledge_libraries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=False), sa.ForeignKey("crawl_jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("page_id", sa.Uuid(as_uuid=False), sa.ForeignKey("crawled_pages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("evidence", sa.Text(), server_default="", nullable=False),
        sa.Column("review_status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("trust_status", sa.String(length=20), server_default="extracted", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind in ('brand_name', 'introduction', 'industry', 'history', 'products', 'stores', 'hours', 'contact', 'address', 'faq')",
            name="ck_knowledge_items_kind",
        ),
        sa.CheckConstraint("review_status in ('pending', 'confirmed', 'rejected', 'needs_review')", name="ck_knowledge_items_review"),
        sa.CheckConstraint("trust_status in ('extracted', 'conflict', 'manual')", name="ck_knowledge_items_trust"),
    )
    op.create_index("ix_knowledge_items_library_id", "knowledge_items", ["library_id"])
    op.create_index("ix_knowledge_items_job_id", "knowledge_items", ["job_id"])
    op.create_index("ix_knowledge_items_kind", "knowledge_items", ["kind"])
    op.create_index("ix_knowledge_items_review_status", "knowledge_items", ["review_status"])


def downgrade() -> None:
    op.drop_index("ix_knowledge_items_review_status", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_kind", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_job_id", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_library_id", table_name="knowledge_items")
    op.drop_table("knowledge_items")
    op.drop_index("ix_crawled_pages_job_id", table_name="crawled_pages")
    op.drop_table("crawled_pages")
    op.drop_index("ix_crawl_jobs_status", table_name="crawl_jobs")
    op.drop_index("ix_crawl_jobs_merchant_id", table_name="crawl_jobs")
    op.drop_index("ix_crawl_jobs_library_id", table_name="crawl_jobs")
    op.drop_table("crawl_jobs")
    op.drop_table("knowledge_libraries")

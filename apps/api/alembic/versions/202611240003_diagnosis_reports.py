"""create diagnosis reports and checks

Revision ID: 202611240003
Revises: 202611240002
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611240003"
down_revision: str | None = "202611240002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "diagnosis_reports",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("requested_url", sa.String(length=500), nullable=False),
        sa.Column("final_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="running", nullable=False),
        sa.Column("current_step", sa.String(length=80), server_default="", nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("band", sa.String(length=20), server_default="", nullable=False),
        sa.Column("band_label", sa.String(length=20), server_default="", nullable=False),
        sa.Column("rule_version", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('running', 'completed', 'failed')", name="ck_diagnosis_reports_status"),
    )
    op.create_index("ix_diagnosis_reports_merchant_id", "diagnosis_reports", ["merchant_id"])
    op.create_index("ix_diagnosis_reports_status", "diagnosis_reports", ["status"])
    op.create_table(
        "diagnosis_checks",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("report_id", sa.Uuid(as_uuid=False), sa.ForeignKey("diagnosis_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("check_key", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("max_score", sa.Integer(), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("suggestion", sa.Text(), server_default="", nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("status in ('pass', 'warn', 'fail', 'unable')", name="ck_diagnosis_checks_status"),
        sa.UniqueConstraint("report_id", "check_key", name="uq_diagnosis_checks_key"),
        sa.UniqueConstraint("report_id", "sort_order", name="uq_diagnosis_checks_order"),
    )
    op.create_index("ix_diagnosis_checks_report_id", "diagnosis_checks", ["report_id"])


def downgrade() -> None:
    op.drop_index("ix_diagnosis_checks_report_id", table_name="diagnosis_checks")
    op.drop_table("diagnosis_checks")
    op.drop_index("ix_diagnosis_reports_status", table_name="diagnosis_reports")
    op.drop_index("ix_diagnosis_reports_merchant_id", table_name="diagnosis_reports")
    op.drop_table("diagnosis_reports")

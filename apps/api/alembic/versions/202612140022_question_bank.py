"""Knowledge-driven question bank versions and eval kinds.

Revision ID: 202612140022
Revises: 202612010021
Create Date: 2026-12-14

Additive. Old monitor_questions rows stay readable as bank_status=legacy.
History 202612140023 must revise this head. Cost confirm 202612140024 revises 023.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612140022"
down_revision: str | None = "202612010021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitor_bank_versions",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="knowledge"),
        sa.Column("refuse_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("merchant_id", "version_number", name="uq_monitor_bank_versions_merchant_n"),
        sa.CheckConstraint("status in ('draft', 'confirmed', 'archived')", name="ck_monitor_bank_versions_status"),
        sa.CheckConstraint("source in ('knowledge', 'human', 'llm_extension', 'export_unreviewed')", name="ck_monitor_bank_versions_source"),
    )
    op.create_index("ix_monitor_bank_versions_merchant_id", "monitor_bank_versions", ["merchant_id"])
    op.create_index("ix_monitor_bank_versions_status", "monitor_bank_versions", ["status"])

    op.add_column("monitor_questions", sa.Column("eval_kind", sa.String(length=32), nullable=False, server_default="organic"))
    op.add_column("monitor_questions", sa.Column("bank_status", sa.String(length=20), nullable=False, server_default="legacy"))
    op.add_column(
        "monitor_questions",
        sa.Column("bank_version_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_bank_versions.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("monitor_questions", sa.Column("rationale", sa.Text(), nullable=False, server_default=""))
    op.add_column("monitor_questions", sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("monitor_questions", sa.Column("similar_warning", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("monitor_questions", sa.Column("industry_fit", sa.String(length=40), nullable=False, server_default=""))
    op.add_column("monitor_questions", sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_monitor_questions_eval_kind", "monitor_questions", ["eval_kind"])
    op.create_index("ix_monitor_questions_bank_status", "monitor_questions", ["bank_status"])
    op.create_index("ix_monitor_questions_bank_version_id", "monitor_questions", ["bank_version_id"])
    op.create_check_constraint(
        "ck_monitor_questions_eval_kind",
        "monitor_questions",
        "eval_kind in ('organic', 'compare', 'brand_fact', 'reputation')",
    )
    op.create_check_constraint(
        "ck_monitor_questions_bank_status",
        "monitor_questions",
        "bank_status in ('draft', 'confirmed', 'archived', 'legacy')",
    )

    op.add_column(
        "monitor_batches",
        sa.Column("bank_version_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_bank_versions.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "monitor_batches",
        sa.Column("question_snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_monitor_batches_bank_version_id", "monitor_batches", ["bank_version_id"])


def downgrade() -> None:
    op.drop_index("ix_monitor_batches_bank_version_id", table_name="monitor_batches")
    op.drop_column("monitor_batches", "question_snapshot")
    op.drop_column("monitor_batches", "bank_version_id")
    op.drop_constraint("ck_monitor_questions_bank_status", "monitor_questions", type_="check")
    op.drop_constraint("ck_monitor_questions_eval_kind", "monitor_questions", type_="check")
    op.drop_index("ix_monitor_questions_bank_version_id", table_name="monitor_questions")
    op.drop_index("ix_monitor_questions_bank_status", table_name="monitor_questions")
    op.drop_index("ix_monitor_questions_eval_kind", table_name="monitor_questions")
    op.drop_column("monitor_questions", "confirmed_at")
    op.drop_column("monitor_questions", "industry_fit")
    op.drop_column("monitor_questions", "similar_warning")
    op.drop_column("monitor_questions", "evidence")
    op.drop_column("monitor_questions", "rationale")
    op.drop_column("monitor_questions", "bank_version_id")
    op.drop_column("monitor_questions", "bank_status")
    op.drop_column("monitor_questions", "eval_kind")
    op.drop_index("ix_monitor_bank_versions_status", table_name="monitor_bank_versions")
    op.drop_index("ix_monitor_bank_versions_merchant_id", table_name="monitor_bank_versions")
    op.drop_table("monitor_bank_versions")

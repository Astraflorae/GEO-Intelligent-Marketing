"""History association links. Preview by default; confirmed rows are official.

Revision ID: 202612140023
Revises: 202612140022
Create Date: 2026-12-14

Same-text exploration is not an official MonitorQuestion.id.
Cost confirm 202612140024 must revise this head.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612140023"
down_revision: str | None = "202612140022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitor_history_links",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reliability", sa.String(length=20), nullable=False, server_default="unmatched"),
        sa.Column("match_kind", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("prompt_text", sa.String(length=400), nullable=False, server_default=""),
        sa.Column("platform", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("model", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("reasons", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("candidate_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("audit", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_id", name="uq_monitor_history_links_run"),
        sa.CheckConstraint(
            "reliability in ('preview', 'same_text', 'unmatched', 'conflict', 'confirmed', 'rolled_back')",
            name="ck_monitor_history_links_reliability",
        ),
    )
    op.create_index("ix_monitor_history_links_merchant_id", "monitor_history_links", ["merchant_id"])
    op.create_index("ix_monitor_history_links_batch_id", "monitor_history_links", ["batch_id"])
    op.create_index("ix_monitor_history_links_question_id", "monitor_history_links", ["question_id"])
    op.create_index("ix_monitor_history_links_reliability", "monitor_history_links", ["reliability"])


def downgrade() -> None:
    op.drop_index("ix_monitor_history_links_reliability", table_name="monitor_history_links")
    op.drop_index("ix_monitor_history_links_question_id", table_name="monitor_history_links")
    op.drop_index("ix_monitor_history_links_batch_id", table_name="monitor_history_links")
    op.drop_index("ix_monitor_history_links_merchant_id", table_name="monitor_history_links")
    op.drop_table("monitor_history_links")

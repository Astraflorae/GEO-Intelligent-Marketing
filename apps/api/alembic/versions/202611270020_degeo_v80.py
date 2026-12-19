"""V8.0 DE-GEO runs and IntentGEO P/Q analysis columns.

Revision ID: 202611270020
Revises: 202611260019
Create Date: 2026-11-27

Additive only. Does not change diagnosis weights or semantic_edges.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611270020"
down_revision: str | None = "202611260019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitor_questions", sa.Column("intent_p", sa.String(length=8), nullable=False, server_default=""))
    op.add_column("monitor_questions", sa.Column("intent_q", sa.String(length=8), nullable=False, server_default=""))
    op.create_table(
        "degeo_runs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("question_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("question_text", sa.String(length=400), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("method", sa.String(length=32), nullable=False, server_default="degeo"),
        sa.Column("engine_version", sa.String(length=40), nullable=False, server_default="jianyin-degeo-v8.0"),
        sa.Column("judge", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("diagnosis", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("actions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("traces", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("gaps", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("features", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("retrieve_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status in ('completed', 'insufficient', 'failed')", name="ck_degeo_runs_status"),
        sa.CheckConstraint(
            "method in ('degeo', 'dk_gap', 'keyword', 'bge', 'single_layer', 'agentgeo_baseline')",
            name="ck_degeo_runs_method",
        ),
    )
    op.create_index("ix_degeo_runs_status", "degeo_runs", ["status"])
    op.create_index("ix_degeo_runs_method", "degeo_runs", ["method"])


def downgrade() -> None:
    op.drop_index("ix_degeo_runs_method", table_name="degeo_runs")
    op.drop_index("ix_degeo_runs_status", table_name="degeo_runs")
    op.drop_table("degeo_runs")
    op.drop_column("monitor_questions", "intent_q")
    op.drop_column("monitor_questions", "intent_p")

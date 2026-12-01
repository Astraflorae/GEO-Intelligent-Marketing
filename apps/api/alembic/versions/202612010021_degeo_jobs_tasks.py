"""V8.0 additive: merchant GEO jobs and persistable A/B/C tasks.

Revision ID: 202612010021
Revises: 202611270020
Create Date: 2026-12-01

Does not change diagnosis weights or semantic_edges. Same product version 8.0.0.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612010021"
down_revision: str | None = "202611270020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "degeo_jobs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("batch_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_batches.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("current_step", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("pipeline", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("done", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("report", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("engine_version", sa.String(length=40), nullable=False, server_default="jianyin-degeo-v8.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status in ('queued', 'running', 'cancelling', 'cancelled', 'completed', 'failed')",
            name="ck_degeo_jobs_status",
        ),
    )
    op.create_index("ix_degeo_jobs_status", "degeo_jobs", ["status"])
    op.add_column("degeo_runs", sa.Column("job_id", sa.Uuid(as_uuid=False), sa.ForeignKey("degeo_jobs.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_degeo_runs_job_id", "degeo_runs", ["job_id"])
    op.add_column("degeo_runs", sa.Column("scene", sa.String(length=40), nullable=False, server_default=""))
    op.add_column("degeo_runs", sa.Column("verdict", sa.String(length=32), nullable=False, server_default=""))
    op.add_column("degeo_runs", sa.Column("dual", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("degeo_runs", sa.Column("intent", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.create_table(
        "degeo_tasks",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("job_id", sa.Uuid(as_uuid=False), sa.ForeignKey("degeo_jobs.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("run_id", sa.Uuid(as_uuid=False), sa.ForeignKey("degeo_runs.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("abc", sa.String(length=1), nullable=False, server_default="C"),
        sa.Column("action_type", sa.String(length=40), nullable=False, server_default="do_not_act"),
        sa.Column("scene", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("fingerprint", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("title", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("consumer_need", sa.String(length=400), nullable=False, server_default=""),
        sa.Column("monitor_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("suggested_fix", sa.Text(), nullable=False, server_default=""),
        sa.Column("target", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("verify_later", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("extra", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("abc in ('A', 'B', 'C')", name="ck_degeo_tasks_abc"),
        sa.CheckConstraint("status in ('pending', 'in_progress', 'done', 'skipped')", name="ck_degeo_tasks_status"),
        sa.UniqueConstraint("merchant_id", "fingerprint", name="uq_degeo_tasks_merchant_fingerprint"),
    )
    op.create_index("ix_degeo_tasks_status", "degeo_tasks", ["status"])


def downgrade() -> None:
    op.drop_index("ix_degeo_tasks_status", table_name="degeo_tasks")
    op.drop_table("degeo_tasks")
    op.drop_index("ix_degeo_runs_job_id", table_name="degeo_runs")
    op.drop_column("degeo_runs", "intent")
    op.drop_column("degeo_runs", "dual")
    op.drop_column("degeo_runs", "verdict")
    op.drop_column("degeo_runs", "scene")
    op.drop_column("degeo_runs", "job_id")
    op.drop_index("ix_degeo_jobs_status", table_name="degeo_jobs")
    op.drop_table("degeo_jobs")

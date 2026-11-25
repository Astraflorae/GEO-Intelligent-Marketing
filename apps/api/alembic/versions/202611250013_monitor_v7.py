"""V7 monitor questions, runs, experiments, aliases

Revision ID: 202611250013
Revises: 202611250012
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611250013"
down_revision: str | None = "202611250012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "brand_aliases",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alias", sa.String(80), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("merchant_id", "alias", name="uq_brand_aliases_alias"),
    )
    op.create_index("ix_brand_aliases_merchant_id", "brand_aliases", ["merchant_id"])
    op.create_table(
        "monitor_questions",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=True),
        sa.Column("question_type", sa.String(32), nullable=False),
        sa.Column("text", sa.String(400), nullable=False),
        sa.Column("include_brand_name", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("audience", sa.String(80), nullable=False, server_default=""),
        sa.Column("product", sa.String(80), nullable=False, server_default=""),
        sa.Column("location", sa.String(80), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "question_type in ('brand', 'industry_rec', 'geo_rec', 'product_rec', 'competitor', 'decision')",
            name="ck_monitor_questions_type",
        ),
    )
    op.create_index("ix_monitor_questions_merchant_id", "monitor_questions", ["merchant_id"])
    op.create_index("ix_monitor_questions_task_id", "monitor_questions", ["task_id"])
    op.create_index("ix_monitor_questions_question_type", "monitor_questions", ["question_type"])
    op.create_table(
        "monitor_experiments",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("question_version", sa.String(40), nullable=False, server_default=""),
        sa.Column("model", sa.String(80), nullable=False, server_default=""),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_monitor_experiments_merchant_id", "monitor_experiments", ["merchant_id"])
    op.create_table(
        "monitor_batches",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitoring_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("experiment_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_experiments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("current_step", sa.String(80), nullable=False, server_default=""),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("done", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('queued', 'running', 'completed', 'cancelled', 'failed')", name="ck_monitor_batches_status"),
    )
    op.create_index("ix_monitor_batches_merchant_id", "monitor_batches", ["merchant_id"])
    op.create_index("ix_monitor_batches_task_id", "monitor_batches", ["task_id"])
    op.create_index("ix_monitor_batches_experiment_id", "monitor_batches", ["experiment_id"])
    op.create_index("ix_monitor_batches_status", "monitor_batches", ["status"])
    op.create_table(
        "monitor_runs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("batch_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_questions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("prompt_text", sa.String(400), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("model", sa.String(80), nullable=False, server_default=""),
        sa.Column("kind", sa.String(40), nullable=False, server_default="plain_llm"),
        sa.Column("web_search", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("citations", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status in ('queued', 'running', 'succeeded', 'failed', 'unconfigured', 'cancelled')",
            name="ck_monitor_runs_status",
        ),
    )
    op.create_index("ix_monitor_runs_batch_id", "monitor_runs", ["batch_id"])
    op.create_index("ix_monitor_runs_merchant_id", "monitor_runs", ["merchant_id"])
    op.create_index("ix_monitor_runs_question_id", "monitor_runs", ["question_id"])
    op.create_index("ix_monitor_runs_platform", "monitor_runs", ["platform"])
    op.create_index("ix_monitor_runs_status", "monitor_runs", ["status"])


def downgrade() -> None:
    op.drop_table("monitor_runs")
    op.drop_table("monitor_batches")
    op.drop_table("monitor_experiments")
    op.drop_table("monitor_questions")
    op.drop_table("brand_aliases")

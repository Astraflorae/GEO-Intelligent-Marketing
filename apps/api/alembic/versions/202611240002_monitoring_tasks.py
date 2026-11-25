"""create monitoring tasks, prompts, and platforms

Revision ID: 202611240002
Revises: 202611240001
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240002"
down_revision: str | None = "202611240001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitoring_tasks",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("task_name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="configured", nullable=False),
        sa.Column("description", sa.String(length=400), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status in ('configured')", name="ck_monitoring_tasks_status"),
    )
    op.create_index("ix_monitoring_tasks_merchant_id", "monitoring_tasks", ["merchant_id"])
    op.create_index("ix_monitoring_tasks_status", "monitoring_tasks", ["status"])
    op.create_table(
        "monitoring_prompts",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("task_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prompt_text", sa.String(length=300), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("task_id", "sort_order", name="uq_monitoring_prompts_order"),
    )
    op.create_index("ix_monitoring_prompts_task_id", "monitoring_prompts", ["task_id"])
    op.create_table(
        "monitoring_platforms",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("task_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitoring_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform_name", sa.String(length=40), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("task_id", "platform_name", name="uq_monitoring_platforms_name"),
        sa.UniqueConstraint("task_id", "sort_order", name="uq_monitoring_platforms_order"),
    )
    op.create_index("ix_monitoring_platforms_task_id", "monitoring_platforms", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_monitoring_platforms_task_id", table_name="monitoring_platforms")
    op.drop_table("monitoring_platforms")
    op.drop_index("ix_monitoring_prompts_task_id", table_name="monitoring_prompts")
    op.drop_table("monitoring_prompts")
    op.drop_index("ix_monitoring_tasks_status", table_name="monitoring_tasks")
    op.drop_index("ix_monitoring_tasks_merchant_id", table_name="monitoring_tasks")
    op.drop_table("monitoring_tasks")

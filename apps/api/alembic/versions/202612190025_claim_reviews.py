"""Append-only local claim assessments for monitoring answers."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "202612190025"
down_revision = "202612140024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "claim_reviews",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("run_id", sa.Uuid(as_uuid=False), sa.ForeignKey("monitor_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("run_hash", sa.String(64), nullable=False),
        sa.Column("quote", sa.Text, nullable=False),
        sa.Column("decision", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("run_id", "revision", name="uq_claim_reviews_run_revision"),
    )


def downgrade() -> None:
    op.drop_table("claim_reviews")

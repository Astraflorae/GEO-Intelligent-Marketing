"""Short-lived single-use approvals; never persist a bearer token or prompt."""

import sqlalchemy as sa
from alembic import op

revision = "202612140024"
down_revision = "202612140023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitor_confirmations",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=True),
        sa.Column("scope_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_monitor_confirmations_expires_at", "monitor_confirmations", ["expires_at"])


def downgrade() -> None:
    op.drop_table("monitor_confirmations")

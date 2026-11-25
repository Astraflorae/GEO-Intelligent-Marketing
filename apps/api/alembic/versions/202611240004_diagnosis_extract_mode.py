"""record whether a diagnosis used static html or browser rendering

Revision ID: 202611240004
Revises: 202611240003
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611240004"
down_revision: str | None = "202611240003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("diagnosis_reports", sa.Column("extract_mode", sa.String(length=20), server_default="", nullable=False))
    op.add_column(
        "diagnosis_reports",
        sa.Column("extract_evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )
    op.create_check_constraint(
        "ck_diagnosis_reports_extract_mode",
        "diagnosis_reports",
        "extract_mode in ('', 'static', 'rendered', 'render_failed')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_diagnosis_reports_extract_mode", "diagnosis_reports", type_="check")
    op.drop_column("diagnosis_reports", "extract_evidence")
    op.drop_column("diagnosis_reports", "extract_mode")

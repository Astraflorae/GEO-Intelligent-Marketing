"""store OCR image provenance on passages

Revision ID: 202611250011
Revises: 202611250010
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611250011"
down_revision: str | None = "202611250010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("page_passages", sa.Column("image_url", sa.String(length=500), server_default="", nullable=False))
    op.add_column("page_passages", sa.Column("ocr_confidence", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("page_passages", "ocr_confidence")
    op.drop_column("page_passages", "image_url")

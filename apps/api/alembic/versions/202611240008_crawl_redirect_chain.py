"""record the redirect chain for a crawled page

Revision ID: 202611240008
Revises: 202611240007
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240008"
down_revision: str | None = "202611240007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("crawled_pages", sa.Column("redirect_chain", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("crawled_pages", "redirect_chain")

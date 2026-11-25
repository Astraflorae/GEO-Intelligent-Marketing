"""create merchants and competitors

Revision ID: 202611240001
Revises:
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "202611240001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "merchants",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("site", sa.String(length=300), nullable=False),
        sa.Column("industry", sa.String(length=32), nullable=False),
        sa.Column("city", sa.String(length=40), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("industry in ('餐饮', '医疗', '零售', '本地服务')", name="ck_merchants_industry"),
        sa.CheckConstraint("site ~ '^https?://.+'", name="ck_merchants_site"),
    )
    op.create_index("ix_merchants_industry", "merchants", ["industry"])
    op.create_table(
        "competitors",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("merchant_id", sa.Uuid(as_uuid=False), sa.ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("merchant_id", "name", name="uq_competitors_merchant_name"),
        sa.UniqueConstraint("merchant_id", "sort_order", name="uq_competitors_merchant_order"),
    )
    op.create_index("ix_competitors_merchant_id", "competitors", ["merchant_id"])
    op.execute(
        """
        INSERT INTO merchants (id, name, site, industry, city, created_at) VALUES
        ('00000000-0000-4000-8000-000000000001', '南山茶事', 'https://nanshan.example', '餐饮', '杭州', '2026-11-01T00:00:01Z'),
        ('00000000-0000-4000-8000-000000000002', '江岸烘焙', 'https://jiang-an.example', '餐饮', '杭州', '2026-11-01T00:00:02Z'),
        ('00000000-0000-4000-8000-000000000003', '澄明口腔', 'https://chengming.example', '医疗', '杭州', '2026-11-01T00:00:03Z'),
        ('00000000-0000-4000-8000-000000000004', '北窗家居', 'https://beichuang.example', '零售', '苏州', '2026-11-01T00:00:04Z'),
        ('00000000-0000-4000-8000-000000000005', '禾风旅社', 'https://hefeng.example', '本地服务', '莫干山', '2026-11-01T00:00:05Z'),
        ('00000000-0000-4000-8000-000000000006', '拾光花店', 'https://shiguang.example', '零售', '杭州', '2026-11-01T00:00:06Z')
        """
    )
    op.execute(
        """
        INSERT INTO competitors (id, merchant_id, name, sort_order) VALUES
        ('00000000-0000-4000-8000-000000000101', '00000000-0000-4000-8000-000000000001', '湖心茶寮', 0),
        ('00000000-0000-4000-8000-000000000102', '00000000-0000-4000-8000-000000000001', '松间', 1),
        ('00000000-0000-4000-8000-000000000103', '00000000-0000-4000-8000-000000000002', '麦浪', 0),
        ('00000000-0000-4000-8000-000000000104', '00000000-0000-4000-8000-000000000002', '白日社', 1),
        ('00000000-0000-4000-8000-000000000105', '00000000-0000-4000-8000-000000000003', '青梧口腔', 0),
        ('00000000-0000-4000-8000-000000000106', '00000000-0000-4000-8000-000000000003', '和熙', 1),
        ('00000000-0000-4000-8000-000000000107', '00000000-0000-4000-8000-000000000004', '木序', 0),
        ('00000000-0000-4000-8000-000000000108', '00000000-0000-4000-8000-000000000004', '澄居', 1),
        ('00000000-0000-4000-8000-000000000109', '00000000-0000-4000-8000-000000000005', '山南民宿', 0),
        ('00000000-0000-4000-8000-000000000110', '00000000-0000-4000-8000-000000000006', '花间集', 0)
        """
    )


def downgrade() -> None:
    op.drop_index("ix_competitors_merchant_id", table_name="competitors")
    op.drop_table("competitors")
    op.drop_index("ix_merchants_industry", table_name="merchants")
    op.drop_table("merchants")

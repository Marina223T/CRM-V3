"""Add nullable unit_price and target_monetary_value to targets

Revision ID: o5p6q7r8s9t0
Revises: n4o5p6q7r8s9
Create Date: 2026-12-21 22:10:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "o5p6q7r8s9t0"
down_revision = "n4o5p6q7r8s9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "targets",
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=True),
    )
    op.add_column(
        "targets",
        sa.Column("target_monetary_value", sa.Numeric(18, 2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("targets", "target_monetary_value")
    op.drop_column("targets", "unit_price")

"""add latitude and longitude to hcps

Revision ID: s8b9c0d1e2f3
Revises: r7a8b9c0d1e2
Create Date: 2026-12-15 13:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "s8b9c0d1e2f3"
down_revision = "r7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hcps", sa.Column("latitude", sa.Numeric(10, 7), nullable=True))
    op.add_column("hcps", sa.Column("longitude", sa.Numeric(10, 7), nullable=True))


def downgrade() -> None:
    op.drop_column("hcps", "longitude")
    op.drop_column("hcps", "latitude")

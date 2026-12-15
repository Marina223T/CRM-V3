"""add gps integrity columns to visits and coordinates to hcos

Revision ID: r7a8b9c0d1e2
Revises: q6f7a8b9c0d1
Create Date: 2026-12-15 03:30:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "r7a8b9c0d1e2"
down_revision = "q6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hcos", sa.Column("latitude", sa.Numeric(10, 7), nullable=True))
    op.add_column("hcos", sa.Column("longitude", sa.Numeric(10, 7), nullable=True))

    op.add_column("visits", sa.Column("server_received_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("visits", sa.Column("gps_is_mock", sa.Boolean(), nullable=True))
    op.add_column("visits", sa.Column("gps_distance_m", sa.Numeric(10, 2), nullable=True))
    op.add_column(
        "visits",
        sa.Column("gps_verdict", sa.String(length=20), nullable=False, server_default="unverifiable"),
    )
    op.add_column(
        "visits",
        sa.Column("gps_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("visits", "gps_flags")
    op.drop_column("visits", "gps_verdict")
    op.drop_column("visits", "gps_distance_m")
    op.drop_column("visits", "gps_is_mock")
    op.drop_column("visits", "server_received_at")

    op.drop_column("hcos", "longitude")
    op.drop_column("hcos", "latitude")

"""Add delivery tracking columns to invitations

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-21 16:25:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invitations",
        sa.Column("delivery_status", sa.Text(), nullable=False, server_default="pending"),
    )
    op.add_column(
        "invitations",
        sa.Column("last_delivery_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "invitations",
        sa.Column("delivery_error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("invitations", "delivery_error")
    op.drop_column("invitations", "last_delivery_attempt_at")
    op.drop_column("invitations", "delivery_status")

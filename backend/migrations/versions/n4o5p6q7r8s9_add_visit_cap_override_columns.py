"""Add cap_override metadata columns to visits

Revision ID: n4o5p6q7r8s9
Revises: m3n4o5p6q7r8
Create Date: 2026-12-21 22:00:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "n4o5p6q7r8s9"
down_revision = "m3n4o5p6q7r8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "visits",
        sa.Column("cap_override_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "visits",
        sa.Column("cap_override_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "visits",
        sa.Column("cap_override_reason", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_visits_cap_override_by_id",
        "visits",
        "users",
        ["cap_override_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_visits_cap_override_by_id", "visits", type_="foreignkey")
    op.drop_column("visits", "cap_override_reason")
    op.drop_column("visits", "cap_override_at")
    op.drop_column("visits", "cap_override_by_id")

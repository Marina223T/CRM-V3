"""Add leave approval columns and statuses to employee_leaves

Revision ID: l2m3n4o5p6q7
Revises: k1l2m3n4o5p6
Create Date: 2026-12-21 21:25:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "l2m3n4o5p6q7"
down_revision = "k1l2m3n4o5p6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "employee_leaves",
        sa.Column("decided_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "employee_leaves",
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "employee_leaves",
        sa.Column("decision_comment", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_employee_leaves_decided_by_id",
        "employee_leaves",
        "users",
        ["decided_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("chk_employee_leave_status", "employee_leaves", type_="check")
    op.create_check_constraint(
        "chk_employee_leave_status",
        "employee_leaves",
        "status IN ('active', 'approved', 'pending', 'rejected', 'cancelled')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_employee_leave_status", "employee_leaves", type_="check")
    op.create_check_constraint(
        "chk_employee_leave_status",
        "employee_leaves",
        "status IN ('active', 'cancelled')",
    )
    op.drop_constraint("fk_employee_leaves_decided_by_id", "employee_leaves", type_="foreignkey")
    op.drop_column("employee_leaves", "decision_comment")
    op.drop_column("employee_leaves", "decided_at")
    op.drop_column("employee_leaves", "decided_by_id")

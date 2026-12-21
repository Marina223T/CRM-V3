"""Add employee_leaves, employee_monthly_field_days, visit_rate_configs, doctor_visit_cap_policies.

Revision ID: j0k1l2m3n4o5
Revises: i9j0k1l2m3n4
Create Date: 2026-12-21
"""

from __future__ import annotations

import uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "j0k1l2m3n4o5"
down_revision = "i9j0k1l2m3n4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_leaves",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("cancelled_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("end_date >= start_date", name="chk_employee_leave_dates"),
        sa.CheckConstraint("status IN ('active', 'cancelled')", name="chk_employee_leave_status"),
    )
    op.create_index("ix_employee_leaves_user_id", "employee_leaves", ["user_id"])
    op.create_index("ix_employee_leaves_start_date", "employee_leaves", ["start_date"])
    op.create_index("ix_employee_leaves_end_date", "employee_leaves", ["end_date"])
    op.create_index("ix_employee_leaves_status", "employee_leaves", ["status"])
    op.create_index("ix_employee_leaves_user_dates", "employee_leaves", ["user_id", "start_date", "end_date"])

    op.create_table(
        "employee_monthly_field_days",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("field_days", sa.Integer(), nullable=False),
        sa.Column("set_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "year", "month", name="uq_emp_monthly_field_days_user_ym"),
        sa.CheckConstraint("month >= 1 AND month <= 12", name="chk_emp_monthly_field_days_month"),
        sa.CheckConstraint("field_days >= 0", name="chk_emp_monthly_field_days_non_neg"),
    )
    op.create_index("ix_employee_monthly_field_days_user_id", "employee_monthly_field_days", ["user_id"])

    op.create_table(
        "employee_monthly_field_days_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("record_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("employee_monthly_field_days.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("previous_field_days", sa.Integer(), nullable=True),
        sa.Column("new_field_days", sa.Integer(), nullable=False),
        sa.Column("changed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_employee_monthly_field_days_logs_record_id", "employee_monthly_field_days_logs", ["record_id"])
    op.create_index("ix_employee_monthly_field_days_logs_user_id", "employee_monthly_field_days_logs", ["user_id"])

    op.create_table(
        "visit_rate_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True, unique=True),
        sa.Column("daily_rate", sa.Integer(), nullable=False),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("daily_rate >= 0", name="chk_visit_rate_non_neg"),
    )

    op.create_table(
        "doctor_visit_cap_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("customer_class", sa.String(32), nullable=False, unique=True),
        sa.Column("target_visits", sa.Integer(), nullable=False),
        sa.Column("period_months", sa.Integer(), nullable=False),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("target_visits > 0", name="chk_doc_visit_cap_target_pos"),
        sa.CheckConstraint("period_months > 0", name="chk_doc_visit_cap_period_pos"),
    )


def downgrade() -> None:
    op.drop_table("doctor_visit_cap_policies")
    op.drop_table("visit_rate_configs")
    op.drop_index("ix_employee_monthly_field_days_logs_user_id", table_name="employee_monthly_field_days_logs")
    op.drop_index("ix_employee_monthly_field_days_logs_record_id", table_name="employee_monthly_field_days_logs")
    op.drop_table("employee_monthly_field_days_logs")
    op.drop_index("ix_employee_monthly_field_days_user_id", table_name="employee_monthly_field_days")
    op.drop_table("employee_monthly_field_days")
    op.drop_index("ix_employee_leaves_user_dates", table_name="employee_leaves")
    op.drop_index("ix_employee_leaves_status", table_name="employee_leaves")
    op.drop_index("ix_employee_leaves_end_date", table_name="employee_leaves")
    op.drop_index("ix_employee_leaves_start_date", table_name="employee_leaves")
    op.drop_index("ix_employee_leaves_user_id", table_name="employee_leaves")
    op.drop_table("employee_leaves")

"""Org permissions, specialty normalization, daily report, business plan, budget notes

Revision ID: a1b2c3d4e5f6
Revises: z5c6d7e8f9a0
Create Date: 2026-12-21 00:20:00.000000
"""

from typing import Sequence, Union
import uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "z5c6d7e8f9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. user_permissions.can_transfer_doctor
    op.add_column(
        "user_permissions",
        sa.Column("can_transfer_doctor", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # 2. role_permission_configs
    op.create_table(
        "role_permission_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("role_key", sa.Text(), nullable=False),
        sa.Column("pages", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("can_edit_prices", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("can_approve_invoices", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("can_export", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("can_delete_data", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("can_transfer_doctor", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("role_key", name="uq_role_permission_configs_role_key"),
    )

    # 3. hcps.created_by_id
    op.add_column(
        "hcps",
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )

    # 4. specialties.normalized_name
    op.add_column("specialties", sa.Column("normalized_name", sa.Text(), nullable=True))
    op.execute("UPDATE specialties SET normalized_name = lower(trim(regexp_replace(name, '\\s+', ' ', 'g'))) WHERE normalized_name IS NULL")
    op.create_index("ix_specialties_normalized_name", "specialties", ["normalized_name"], unique=True)

    # 5. visits.visit_date + partial unique index for duplicate same-day doctor visit prevention
    op.add_column("visits", sa.Column("visit_date", sa.Date(), nullable=True))
    op.execute(
        "WITH ranked AS ("
        "  SELECT id, (planned_date AT TIME ZONE 'Africa/Cairo')::date AS vdate, "
        "  ROW_NUMBER() OVER (PARTITION BY rep_id, hcp_id, (planned_date AT TIME ZONE 'Africa/Cairo')::date ORDER BY created_at ASC, id ASC) AS rn "
        "  FROM visits WHERE status <> 'cancelled' AND visit_date IS NULL"
        ") "
        "UPDATE visits SET visit_date = ranked.vdate FROM ranked WHERE visits.id = ranked.id AND ranked.rn = 1"
    )
    op.create_index("ix_visits_visit_date", "visits", ["visit_date"])
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_visits_rep_hcp_date_active "
        "ON visits (rep_id, hcp_id, visit_date) "
        "WHERE status <> 'cancelled' AND visit_date IS NOT NULL"
    )

    # 6. business_plan_configs & business_plan_holidays
    op.create_table(
        "business_plan_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("working_days", postgresql.ARRAY(sa.Integer()), nullable=False, server_default="{6,0,1,2,3}"),
        sa.Column("daily_report_deadline_time", sa.String(length=5), nullable=False, server_default="18:00"),
        sa.Column("timezone_name", sa.String(length=64), nullable=False, server_default="Africa/Cairo"),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "business_plan_holidays",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_ar", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("holiday_date", name="uq_business_plan_holidays_date"),
    )
    op.create_index("ix_business_plan_holidays_holiday_date", "business_plan_holidays", ["holiday_date"])

    # 7. daily_reports
    op.create_table(
        "daily_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="submitted"),
        sa.Column("is_late", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resubmitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_notes", sa.Text(), nullable=True),
        sa.Column("planned_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unplanned_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("admin_corrected_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("admin_corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("admin_correction_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("rep_id", "report_date", name="uq_daily_report_rep_date"),
        sa.CheckConstraint("status IN ('submitted', 'approved', 'rejected')", name="chk_daily_report_status"),
    )
    op.create_index("ix_daily_reports_rep_id", "daily_reports", ["rep_id"])
    op.create_index("ix_daily_reports_report_date", "daily_reports", ["report_date"])
    op.create_index("ix_daily_reports_status", "daily_reports", ["status"])

    # 8. budgets.notes & budgets.parent_budget_id
    op.add_column("budgets", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column(
        "budgets",
        sa.Column("parent_budget_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("budgets.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_budgets_parent_budget_id", "budgets", ["parent_budget_id"])


def downgrade() -> None:
    op.drop_index("ix_budgets_parent_budget_id", table_name="budgets")
    op.drop_column("budgets", "parent_budget_id")
    op.drop_column("budgets", "notes")

    op.drop_index("ix_daily_reports_status", table_name="daily_reports")
    op.drop_index("ix_daily_reports_report_date", table_name="daily_reports")
    op.drop_index("ix_daily_reports_rep_id", table_name="daily_reports")
    op.drop_table("daily_reports")

    op.drop_index("ix_business_plan_holidays_holiday_date", table_name="business_plan_holidays")
    op.drop_table("business_plan_holidays")
    op.drop_table("business_plan_configs")

    op.execute("DROP INDEX IF EXISTS uq_visits_rep_hcp_date_active")
    op.drop_index("ix_visits_visit_date", table_name="visits")
    op.drop_column("visits", "visit_date")

    op.drop_index("ix_specialties_normalized_name", table_name="specialties")
    op.drop_column("specialties", "normalized_name")

    op.drop_column("hcps", "created_by_id")
    op.drop_table("role_permission_configs")
    op.drop_column("user_permissions", "can_transfer_doctor")

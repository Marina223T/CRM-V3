"""add visit_plans, visit_plan_items, budgets, budget_expenses, and visit plan link columns

Revision ID: t9c0d1e2f3a4
Revises: s8b9c0d1e2f3
Create Date: 2026-12-15 16:45:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "t9c0d1e2f3a4"
down_revision = "s8b9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "visit_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('draft', 'pending', 'approved', 'rejected', 'cancelled')", name="chk_visit_plan_status"),
        sa.CheckConstraint("period_end >= period_start", name="chk_visit_plan_period"),
    )
    op.create_index("ix_visit_plans_rep_id", "visit_plans", ["rep_id"])
    op.create_index("ix_visit_plans_status", "visit_plans", ["status"])
    op.create_index("ix_visit_plans_rep_period", "visit_plans", ["rep_id", "period_start", "period_end"])

    op.create_table(
        "visit_plan_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("visit_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hcp_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("hcps.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("hco_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("hcos.id", ondelete="SET NULL"), nullable=True),
        sa.Column("planned_date", sa.Date(), nullable=False),
        sa.Column("planned_time", sa.Time(), nullable=True),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="planned"),
        sa.Column("visit_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("visits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('planned', 'completed', 'cancelled')", name="chk_visit_plan_item_status"),
        sa.UniqueConstraint("plan_id", "hcp_id", "planned_date", name="uq_visit_plan_item_hcp_date"),
    )
    op.create_index("ix_visit_plan_items_plan_id", "visit_plan_items", ["plan_id"])
    op.create_index("ix_visit_plan_items_hcp_id", "visit_plan_items", ["hcp_id"])
    op.create_index("ix_visit_plan_items_planned_date", "visit_plan_items", ["planned_date"])

    op.add_column("visits", sa.Column("plan_item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("visit_plan_items.id", ondelete="SET NULL"), nullable=True))
    op.add_column("visits", sa.Column("is_unplanned", sa.Boolean(), nullable=False, server_default="true"))
    op.create_index("ix_visits_plan_item_id", "visits", ["plan_item_id"])

    op.create_table(
        "budgets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("scope_type", sa.Text(), nullable=False),
        sa.Column("scope_id", sa.Text(), nullable=True),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("amount_allocated", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False, server_default="EGP"),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("scope_type IN ('company', 'business_unit', 'territory', 'rep')", name="chk_budget_scope_type"),
        sa.CheckConstraint("status IN ('draft', 'active', 'closed')", name="chk_budget_status"),
        sa.CheckConstraint("amount_allocated > 0", name="chk_budget_amount_positive"),
        sa.CheckConstraint("period_end >= period_start", name="chk_budget_period"),
    )
    op.create_index("ix_budgets_status", "budgets", ["status"])
    op.create_index("ix_budgets_scope_cat_status", "budgets", ["scope_type", "scope_id", "category", "status"])

    op.create_table(
        "budget_expenses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("budget_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reference_type", sa.Text(), nullable=True),
        sa.Column("reference_id", sa.Text(), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="posted"),
        sa.Column("void_reason", sa.Text(), nullable=True),
        sa.Column("voided_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("amount > 0", name="chk_budget_expense_amount_positive"),
        sa.CheckConstraint("status IN ('posted', 'voided')", name="chk_budget_expense_status"),
    )
    op.create_index("ix_budget_expenses_budget_id", "budget_expenses", ["budget_id"])
    op.create_index("ix_budget_expenses_expense_date", "budget_expenses", ["expense_date"])
    op.create_index("ix_budget_expenses_status", "budget_expenses", ["status"])


def downgrade() -> None:
    op.drop_table("budget_expenses")
    op.drop_table("budgets")
    op.drop_index("ix_visits_plan_item_id", table_name="visits")
    op.drop_column("visits", "is_unplanned")
    op.drop_column("visits", "plan_item_id")
    op.drop_table("visit_plan_items")
    op.drop_table("visit_plans")

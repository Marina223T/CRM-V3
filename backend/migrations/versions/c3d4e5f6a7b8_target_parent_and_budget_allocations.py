"""Add parent_target_id to targets and budget_allocations table

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-21 17:20:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "targets",
        sa.Column(
            "parent_target_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("targets.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_targets_parent_target_id", "targets", ["parent_target_id"])

    # Allow amount_allocated >= 0 on budgets when remaining unspent balance is fully reallocated
    op.drop_constraint("chk_budget_amount_positive", "budgets", type_="check")
    op.create_check_constraint("chk_budget_amount_positive", "budgets", "amount_allocated >= 0")

    op.create_table(
        "budget_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("action_type", sa.Text(), nullable=False),
        sa.Column(
            "source_budget_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("budgets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_budget_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("budgets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "recipient_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action_type IN ('allocate', 'reallocate')", name="chk_budget_alloc_action_type"),
        sa.CheckConstraint("amount > 0", name="chk_budget_alloc_amount_positive"),
    )
    op.create_index("ix_budget_allocations_created_at", "budget_allocations", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_budget_allocations_created_at", table_name="budget_allocations")
    op.drop_table("budget_allocations")
    op.drop_constraint("chk_budget_amount_positive", "budgets", type_="check")
    op.create_check_constraint("chk_budget_amount_positive", "budgets", "amount_allocated > 0")
    op.drop_index("ix_targets_parent_target_id", table_name="targets")
    op.drop_column("targets", "parent_target_id")

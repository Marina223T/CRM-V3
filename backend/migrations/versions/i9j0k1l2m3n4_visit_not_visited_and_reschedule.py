"""Add not_visited and reschedule tracking to visits and visit_plan_items.

Revision ID: i9j0k1l2m3n4
Revises: h8i9j0k1l2m3
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "i9j0k1l2m3n4"
down_revision = "h8i9j0k1l2m3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("chk_visits_status_valid", "visits", type_="check")
    op.create_check_constraint(
        "chk_visits_status_valid",
        "visits",
        "status IN ('scheduled', 'completed', 'cancelled', 'not_visited', 'rescheduled')",
    )

    op.add_column("visits", sa.Column("not_visited_reason", sa.Text(), nullable=True))
    op.add_column("visits", sa.Column("not_visited_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "visits",
        sa.Column(
            "not_visited_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("visits", sa.Column("original_planned_date", sa.DateTime(timezone=True), nullable=True))
    op.add_column("visits", sa.Column("rescheduled_to_date", sa.DateTime(timezone=True), nullable=True))
    op.add_column("visits", sa.Column("rescheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "visits",
        sa.Column(
            "rescheduled_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("visits", sa.Column("reschedule_reason", sa.Text(), nullable=True))
    op.add_column(
        "visits",
        sa.Column("reschedule_history", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
    )

    op.drop_constraint("chk_visit_plan_item_status", "visit_plan_items", type_="check")
    op.create_check_constraint(
        "chk_visit_plan_item_status",
        "visit_plan_items",
        "status IN ('planned', 'completed', 'cancelled', 'not_visited', 'rescheduled')",
    )

    # Non-destructive backfill: ensure existing Visit -> VisitPlanItem links and cancellations are synchronized
    op.execute(
        """
        UPDATE visit_plan_items AS vpi
        SET visit_id = v.id
        FROM visits AS v
        WHERE v.plan_item_id = vpi.id
          AND vpi.visit_id IS NULL
        """
    )
    op.execute(
        """
        UPDATE visit_plan_items AS vpi
        SET status = 'cancelled'
        FROM visits AS v
        WHERE v.plan_item_id = vpi.id
          AND v.status = 'cancelled'
          AND vpi.status <> 'cancelled'
        """
    )


def downgrade() -> None:
    op.drop_constraint("chk_visit_plan_item_status", "visit_plan_items", type_="check")
    op.create_check_constraint(
        "chk_visit_plan_item_status",
        "visit_plan_items",
        "status IN ('planned', 'completed', 'cancelled')",
    )

    op.drop_column("visits", "reschedule_history")
    op.drop_column("visits", "reschedule_reason")
    op.drop_column("visits", "rescheduled_by_id")
    op.drop_column("visits", "rescheduled_at")
    op.drop_column("visits", "rescheduled_to_date")
    op.drop_column("visits", "original_planned_date")
    op.drop_column("visits", "not_visited_by_id")
    op.drop_column("visits", "not_visited_at")
    op.drop_column("visits", "not_visited_reason")

    op.drop_constraint("chk_visits_status_valid", "visits", type_="check")
    op.create_check_constraint(
        "chk_visits_status_valid",
        "visits",
        "status IN ('scheduled', 'completed', 'cancelled')",
    )

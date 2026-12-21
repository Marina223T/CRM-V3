"""Add draft status, version column, and daily_report_history table.

Revision ID: h8i9j0k1l2m3
Revises: g7h8i9j0k1l2
Create Date: 2026-12-21
"""

from __future__ import annotations

import uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "h8i9j0k1l2m3"
down_revision = "g7h8i9j0k1l2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("chk_daily_report_status", "daily_reports", type_="check")
    op.create_check_constraint(
        "chk_daily_report_status",
        "daily_reports",
        "status IN ('draft', 'submitted', 'approved', 'rejected')",
    )
    op.add_column(
        "daily_reports",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "daily_report_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("daily_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("status_at_event", sa.String(32), nullable=False),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("summary_notes", sa.Text(), nullable=True),
        sa.Column("planned_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unplanned_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_visits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("previous_status", sa.String(32), nullable=True),
        sa.Column(
            "previous_reviewed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("previous_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_daily_report_history_report_id", "daily_report_history", ["report_id"])
    op.create_index("ix_daily_report_history_created_at", "daily_report_history", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_daily_report_history_created_at", table_name="daily_report_history")
    op.drop_index("ix_daily_report_history_report_id", table_name="daily_report_history")
    op.drop_table("daily_report_history")
    op.drop_column("daily_reports", "version")
    op.drop_constraint("chk_daily_report_status", "daily_reports", type_="check")
    op.create_check_constraint(
        "chk_daily_report_status",
        "daily_reports",
        "status IN ('submitted', 'approved', 'rejected')",
    )

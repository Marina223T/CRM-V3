"""Add target_manual_achievements table for manual target achievement approval workflow

Revision ID: g7h8i9j0k1l2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "g7h8i9j0k1l2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "target_manual_achievements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "target_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "submitted_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("achievement_date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("invoice_reference", sa.String(100), nullable=True),
        sa.Column("evidence_filename", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column(
            "approved_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.CheckConstraint("amount > 0", name="chk_tma_amount_positive"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'reversed')",
            name="chk_tma_status_valid",
        ),
    )
    op.create_index("ix_tma_target_id", "target_manual_achievements", ["target_id"])
    op.create_index("ix_tma_submitted_by_id", "target_manual_achievements", ["submitted_by_id"])
    op.create_index("ix_tma_status", "target_manual_achievements", ["status"])
    op.create_index("ix_tma_achievement_date", "target_manual_achievements", ["achievement_date"])


def downgrade() -> None:
    op.drop_index("ix_tma_achievement_date", table_name="target_manual_achievements")
    op.drop_index("ix_tma_status", table_name="target_manual_achievements")
    op.drop_index("ix_tma_submitted_by_id", table_name="target_manual_achievements")
    op.drop_index("ix_tma_target_id", table_name="target_manual_achievements")
    op.drop_table("target_manual_achievements")

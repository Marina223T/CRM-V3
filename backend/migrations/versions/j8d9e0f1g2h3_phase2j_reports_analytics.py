"""phase2j_reports_analytics

Revision ID: j8d9e0f1g2h3
Revises: i7c8d9e0f1g2
Create Date: 2026-11-29 23:15:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "j8d9e0f1g2h3"
down_revision = "i7c8d9e0f1g2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_export_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("report_type", sa.String(100), nullable=False),
        sa.Column("export_format", sa.String(20), nullable=False),
        sa.Column("filters_applied", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "exported_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_report_export_logs_report_type", "report_export_logs", ["report_type"])
    op.create_index("ix_report_export_logs_exported_by", "report_export_logs", ["exported_by_id"])
    op.create_index("ix_report_export_logs_created_at", "report_export_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("report_export_logs")

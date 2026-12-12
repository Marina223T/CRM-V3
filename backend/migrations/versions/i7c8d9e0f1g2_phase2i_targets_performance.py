"""phase2i_targets_performance

Revision ID: i7c8d9e0f1g2
Revises: h6b7c8d9e0f1
Create Date: 2026-11-29 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "i7c8d9e0f1g2"
down_revision = "h6b7c8d9e0f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "targets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_ar", sa.Text(), nullable=True),
        sa.Column("target_type", sa.String(50), nullable=False),
        sa.Column("scope_type", sa.String(50), nullable=False),
        sa.Column("scope_id", sa.Text(), nullable=True),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("period_type", sa.String(20), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("target_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by_id",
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
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("target_value > 0", name="chk_target_value_positive"),
        sa.CheckConstraint("period_end > period_start", name="chk_target_period_valid"),
        sa.CheckConstraint(
            "target_type IN ('sales_value','sales_quantity','sellout_quantity','visit_count','sample_quantity','collection_value')",
            name="chk_target_type_valid",
        ),
        sa.CheckConstraint(
            "scope_type IN ('company','business_unit','territory','flm_team','rep','distributor')",
            name="chk_target_scope_type_valid",
        ),
        sa.CheckConstraint(
            "period_type IN ('monthly','quarterly','yearly','custom')",
            name="chk_target_period_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('active','inactive','archived')",
            name="chk_target_status_valid",
        ),
    )
    op.create_index("ix_targets_target_type", "targets", ["target_type"])
    op.create_index("ix_targets_scope_type", "targets", ["scope_type"])
    op.create_index("ix_targets_scope_id", "targets", ["scope_id"])
    op.create_index("ix_targets_period_start", "targets", ["period_start"])
    op.create_index("ix_targets_period_end", "targets", ["period_end"])
    op.create_index("ix_targets_status", "targets", ["status"])
    op.create_index("ix_targets_product_id", "targets", ["product_id"])
    op.create_index("ix_targets_created_by_id", "targets", ["created_by_id"])

    op.create_table(
        "target_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "target_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_target_audit_logs_target_id", "target_audit_logs", ["target_id"])
    op.create_index("ix_target_audit_logs_actor_id", "target_audit_logs", ["actor_id"])
    op.create_index("ix_target_audit_logs_created_at", "target_audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("target_audit_logs")
    op.drop_table("targets")

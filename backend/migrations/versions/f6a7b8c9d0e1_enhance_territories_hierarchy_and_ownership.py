"""Enhance territories with geographic hierarchy and primary manager ownership

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "territories",
        sa.Column("level", sa.Text(), nullable=False, server_default="city"),
    )
    op.add_column(
        "territories",
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("territories.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "territories",
        sa.Column(
            "primary_manager_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.create_check_constraint(
        "chk_territory_level",
        "territories",
        "level IN ('country', 'governorate', 'city', 'district', 'area')",
    )
    op.create_index("idx_territories_parent_id", "territories", ["parent_id"])
    op.create_index("idx_territories_primary_manager_id", "territories", ["primary_manager_id"])

    # Replace global UNIQUE(name) with parent-scoped case-insensitive uniqueness
    op.drop_constraint("territories_name_key", "territories", type_="unique")
    op.execute(
        "CREATE UNIQUE INDEX uq_territories_parent_lower_name "
        "ON territories (COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), LOWER(name))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_territories_parent_lower_name")
    op.create_unique_constraint("territories_name_key", "territories", ["name"])
    op.drop_index("idx_territories_primary_manager_id", table_name="territories")
    op.drop_index("idx_territories_parent_id", table_name="territories")
    op.drop_constraint("chk_territory_level", "territories", type_="check")
    op.drop_column("territories", "primary_manager_id")
    op.drop_column("territories", "parent_id")
    op.drop_column("territories", "level")

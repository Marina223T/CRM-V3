"""Allow 'bum' in chk_target_scope_type_valid

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-21 17:35:00.000000
"""
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("chk_target_scope_type_valid", "targets", type_="check")
    op.create_check_constraint(
        "chk_target_scope_type_valid",
        "targets",
        "scope_type IN ('company','business_unit','bum','territory','flm_team','rep','distributor')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_target_scope_type_valid", "targets", type_="check")
    op.create_check_constraint(
        "chk_target_scope_type_valid",
        "targets",
        "scope_type IN ('company','business_unit','territory','flm_team','rep','distributor')",
    )

"""Remove Business Unit organizational concept and migrate legacy BU scopes to BUM

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def _migrate_bu_rows(conn, table_name: str) -> None:
    rows = conn.execute(
        text(f"SELECT id, scope_id FROM {table_name} WHERE scope_type = 'business_unit'")
    ).fetchall()
    for row_id, bu_name in rows:
        if not bu_name:
            continue
        bums = conn.execute(
            text(
                "SELECT id FROM users "
                "WHERE role = 'business_unit_manager' AND business_unit = :bu"
            ),
            {"bu": bu_name},
        ).fetchall()
        if len(bums) == 1:
            conn.execute(
                text(
                    f"UPDATE {table_name} "
                    "SET scope_type = 'bum', scope_id = :bum_id "
                    "WHERE id = :row_id"
                ),
                {"bum_id": str(bums[0][0]), "row_id": row_id},
            )


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Unambiguously migrate legacy 'business_unit' targets & budgets to direct 'bum' ownership
    _migrate_bu_rows(conn, "targets")
    _migrate_bu_rows(conn, "budgets")

    # 2. Update scope_type check constraints on targets and budgets
    op.drop_constraint("chk_target_scope_type_valid", "targets", type_="check")
    op.create_check_constraint(
        "chk_target_scope_type_valid",
        "targets",
        "scope_type IN ('company', 'bum', 'territory', 'flm_team', 'rep', 'distributor')",
    )

    op.drop_constraint("chk_budget_scope_type", "budgets", type_="check")
    op.create_check_constraint(
        "chk_budget_scope_type",
        "budgets",
        "scope_type IN ('company', 'bum', 'territory', 'rep')",
    )

    # 3. Drop obsolete business_unit columns from users and invitations
    op.drop_column("invitations", "business_unit")
    op.drop_column("users", "business_unit")


def downgrade() -> None:
    op.add_column("users", sa.Column("business_unit", sa.Text(), nullable=True))
    op.add_column("invitations", sa.Column("business_unit", sa.Text(), nullable=True))

    op.drop_constraint("chk_budget_scope_type", "budgets", type_="check")
    op.create_check_constraint(
        "chk_budget_scope_type",
        "budgets",
        "scope_type IN ('company', 'business_unit', 'territory', 'rep')",
    )

    op.drop_constraint("chk_target_scope_type_valid", "targets", type_="check")
    op.create_check_constraint(
        "chk_target_scope_type_valid",
        "targets",
        "scope_type IN ('company', 'business_unit', 'bum', 'territory', 'flm_team', 'rep', 'distributor')",
    )

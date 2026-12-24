"""Remove first_line_manager from user_role enum and update hierarchy to Admin -> BUM -> Rep

Revision ID: z6a7b8c9d0e1
Revises: y5z6a7b8c9d0
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "z6a7b8c9d0e1"
down_revision: Union[str, None] = "y5z6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Reassign any reps reporting to an FLM up to that FLM's BUM/Admin manager (if unambiguous)
    op.execute(
        """
        UPDATE users AS r
        SET manager_id = m.manager_id
        FROM users AS m
        WHERE r.manager_id = m.id
          AND m.role::text = 'first_line_manager'
          AND m.manager_id IS NOT NULL
        """
    )

    # 2. Revoke sessions, user_permissions, warehouse_user_assignments, and invitations for FLM accounts,
    #    then deactivate the FLM user rows (preserving users + audit_logs.actor_id FK history)
    op.execute(
        """
        DELETE FROM sessions
        WHERE user_id IN (SELECT id FROM users WHERE role::text = 'first_line_manager')
        """
    )
    op.execute(
        """
        DELETE FROM user_permissions
        WHERE user_id IN (SELECT id FROM users WHERE role::text = 'first_line_manager')
        """
    )
    op.execute(
        """
        DELETE FROM warehouse_user_assignments
        WHERE user_id IN (SELECT id FROM users WHERE role::text = 'first_line_manager')
        """
    )
    op.execute("DELETE FROM invitations WHERE role::text = 'first_line_manager'")
    op.execute(
        """
        UPDATE users
        SET is_active = false,
            deactivated_at = COALESCE(deactivated_at, NOW()),
            role = 'rep'
        WHERE role::text = 'first_line_manager'
        """
    )

    # 3. Clean obsolete role_permission_configs
    op.execute("DELETE FROM role_permission_configs WHERE role_key = 'first_line_manager'")
    op.execute(
        """
        UPDATE role_permission_configs
        SET role_key = 'business_unit_manager'
        WHERE role_key = 'manager_shared'
          AND NOT EXISTS (
              SELECT 1 FROM role_permission_configs WHERE role_key = 'business_unit_manager'
          )
        """
    )
    op.execute("DELETE FROM role_permission_configs WHERE role_key = 'manager_shared'")

    # 4. Update targets scope_type constraint (only if no flm_team rows exist)
    flm_targets = conn.execute(
        sa.text("SELECT count(*) FROM targets WHERE scope_type = 'flm_team'")
    ).scalar()
    if not flm_targets:
        insp = sa.inspect(conn)
        target_checks = {c["name"] for c in insp.get_check_constraints("targets")}
        if "chk_target_scope_type" in target_checks:
            op.drop_constraint("chk_target_scope_type", "targets", type_="check")
        op.create_check_constraint(
            "chk_target_scope_type",
            "targets",
            "scope_type IN ('company','bum','territory','rep','distributor')",
        )

    # 5. Recreate user_role enum without first_line_manager
    op.execute("CREATE TYPE user_role_new AS ENUM ('admin', 'business_unit_manager', 'rep')")
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("ALTER TABLE invitations ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_new RENAME TO user_role")


def downgrade() -> None:
    op.execute(
        "CREATE TYPE user_role_new AS ENUM ('admin', 'business_unit_manager', 'first_line_manager', 'rep')"
    )
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("ALTER TABLE invitations ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_new RENAME TO user_role")

    conn = op.get_bind()
    insp = sa.inspect(conn)
    target_checks = {c["name"] for c in insp.get_check_constraints("targets")}
    if "chk_target_scope_type" in target_checks:
        op.drop_constraint("chk_target_scope_type", "targets", type_="check")
    op.create_check_constraint(
        "chk_target_scope_type",
        "targets",
        "scope_type IN ('company','bum','territory','flm_team','rep','distributor')",
    )

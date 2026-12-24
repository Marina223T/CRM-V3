"""Remove marketing_manager from user_role enum and clean obsolete role configs

Revision ID: y5z6a7b8c9d0
Revises: x4y5z6a7b8c9
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "y5z6a7b8c9d0"
down_revision: Union[str, None] = "x4y5z6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Remove any obsolete role_permission_configs for marketing_manager
    op.execute("DELETE FROM role_permission_configs WHERE role_key = 'marketing_manager'")

    # 2. If any user or invitation rows still have marketing_manager (none expected),
    #    safety-check before altering enum.
    conn = op.get_bind()
    mm_users = conn.execute(
        sa.text("SELECT count(*) FROM users WHERE role::text = 'marketing_manager'")
    ).scalar()
    if mm_users and mm_users > 0:
        raise RuntimeError(
            f"Cannot drop 'marketing_manager' from user_role enum while {mm_users} user(s) still reference it."
        )
    conn.execute(sa.text("DELETE FROM invitations WHERE role::text = 'marketing_manager'"))

    # 3. Recreate user_role enum without marketing_manager
    op.execute("CREATE TYPE user_role_new AS ENUM ('admin', 'business_unit_manager', 'first_line_manager', 'rep')")
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("ALTER TABLE invitations ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_new RENAME TO user_role")


def downgrade() -> None:
    op.execute(
        "CREATE TYPE user_role_new AS ENUM ('admin', 'business_unit_manager', 'first_line_manager', 'marketing_manager', 'rep')"
    )
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("ALTER TABLE invitations ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new")
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_new RENAME TO user_role")

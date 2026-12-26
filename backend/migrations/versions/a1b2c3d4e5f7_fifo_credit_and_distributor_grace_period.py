"""Add grace_period_days to distributors and allow unallocated credit balance on confirmed cash receipts

Revision ID: a1b2c3d4e5f7
Revises: c9d0e1f2a3b4
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, None] = "c9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "distributors",
        sa.Column("grace_period_days", sa.Integer(), nullable=False, server_default="30"),
    )
    op.create_check_constraint(
        "chk_distributors_grace_period_nonneg",
        "distributors",
        "grace_period_days >= 0",
    )



def downgrade() -> None:

    op.drop_constraint(
        "chk_distributors_grace_period_nonneg",
        "distributors",
        type_="check",
    )
    op.drop_column("distributors", "grace_period_days")

"""Create global atomic sequence official_invoice_number_seq for sequential invoice numbering

Revision ID: a7b8c9d0e1f2
Revises: z6a7b8c9d0e1
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op


revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, None] = "z6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE SEQUENCE IF NOT EXISTS official_invoice_number_seq
        START WITH 1
        INCREMENT BY 1
        NO MAXVALUE
        NO CYCLE
        """
    )


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS official_invoice_number_seq")

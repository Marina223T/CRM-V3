"""Make return_requests.invoice_id nullable and add hco_id for standalone physical returns

Revision ID: z5c6d7e8f9a0
Revises: y4b5c6d7e8f9
Create Date: 2026-12-19 17:26:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "z5c6d7e8f9a0"
down_revision: Union[str, None] = "y4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "return_requests",
        "invoice_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.add_column(
        "return_requests",
        sa.Column("hco_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_return_requests_hco_id",
        "return_requests",
        "hcos",
        ["hco_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_return_requests_hco_id", "return_requests", ["hco_id"])
    op.create_index(
        "ix_return_request_lines_inv_line_req",
        "return_request_lines",
        ["invoice_line_id", "return_request_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_return_request_lines_inv_line_req", table_name="return_request_lines")
    op.drop_index("ix_return_requests_hco_id", table_name="return_requests")
    op.drop_constraint("fk_return_requests_hco_id", "return_requests", type_="foreignkey")
    op.drop_column("return_requests", "hco_id")
    # Preserve rows if multi-invoice standalone returns exist before restoring NOT NULL
    op.execute(
        "DELETE FROM return_requests WHERE invoice_id IS NULL"
    )
    op.alter_column(
        "return_requests",
        "invoice_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )

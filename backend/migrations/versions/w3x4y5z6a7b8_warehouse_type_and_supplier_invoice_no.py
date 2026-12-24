"""Backfill warehouse_type to internal and add supplier_invoice_number on invoices

Revision ID: w3x4y5z6a7b8
Revises: v2w3x4y5z6a7
Create Date: 2026-12-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "w3x4y5z6a7b8"
down_revision: Union[str, None] = "v2w3x4y5z6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE warehouses
        SET warehouse_type = 'internal'
        WHERE warehouse_type IS NULL
           OR warehouse_type NOT IN ('internal', 'external_distributor_hub')
        """
    )
    op.alter_column(
        "warehouses",
        "warehouse_type",
        existing_type=sa.String(length=50),
        server_default="internal",
        nullable=False,
    )

    conn = op.get_bind()
    insp = sa.inspect(conn)
    inv_cols = {c["name"] for c in insp.get_columns("invoices")}
    if "supplier_invoice_number" not in inv_cols:
        op.add_column(
            "invoices",
            sa.Column("supplier_invoice_number", sa.String(length=100), nullable=True),
        )
        op.create_index(
            "ix_invoices_supplier_invoice_number",
            "invoices",
            ["supplier_invoice_number"],
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    inv_cols = {c["name"] for c in insp.get_columns("invoices")}
    if "supplier_invoice_number" in inv_cols:
        op.drop_index("ix_invoices_supplier_invoice_number", table_name="invoices")
        op.drop_column("invoices", "supplier_invoice_number")

    op.alter_column(
        "warehouses",
        "warehouse_type",
        existing_type=sa.String(length=50),
        server_default="main",
        nullable=False,
    )

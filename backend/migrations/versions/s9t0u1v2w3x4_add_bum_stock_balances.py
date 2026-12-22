"""Add bum_stock_balances table for BUM-held stock balances

Revision ID: s9t0u1v2w3x4
Revises: r8s9t0u1v2w3
Create Date: 2026-12-22 20:46:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "s9t0u1v2w3x4"
down_revision: Union[str, Sequence[str], None] = "r8s9t0u1v2w3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bum_stock_balances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("bum_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("reserved_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("base_unit", sa.String(length=50), nullable=False, server_default="unit"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity >= 0", name="chk_bum_stock_balances_qty_non_negative"),
        sa.CheckConstraint("reserved_quantity >= 0", name="chk_bum_stock_balances_res_non_negative"),
        sa.CheckConstraint("quantity >= reserved_quantity", name="chk_bum_stock_balances_avail_non_negative"),
        sa.CheckConstraint("quantity = trunc(quantity)", name="chk_bum_stock_balances_qty_integer"),
        sa.CheckConstraint("reserved_quantity = trunc(reserved_quantity)", name="chk_bum_stock_balances_res_integer"),
    )
    op.create_index("ix_bum_stock_balances_bum_id", "bum_stock_balances", ["bum_id"], unique=False)
    op.create_index("ix_bum_stock_balances_product_id", "bum_stock_balances", ["product_id"], unique=False)
    op.create_index("ix_bum_stock_balances_batch_id", "bum_stock_balances", ["batch_id"], unique=False)
    op.create_index(
        "uq_bum_stock_balance_bum_prod_batch",
        "bum_stock_balances",
        ["bum_id", "product_id", "batch_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_bum_stock_balance_bum_prod_batch", table_name="bum_stock_balances")
    op.drop_index("ix_bum_stock_balances_batch_id", table_name="bum_stock_balances")
    op.drop_index("ix_bum_stock_balances_product_id", table_name="bum_stock_balances")
    op.drop_index("ix_bum_stock_balances_bum_id", table_name="bum_stock_balances")
    op.drop_table("bum_stock_balances")

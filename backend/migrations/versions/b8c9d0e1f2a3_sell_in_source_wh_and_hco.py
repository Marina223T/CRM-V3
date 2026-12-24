"""Allow HCO customers and Navigen source warehouse on sell_in_orders

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b8c9d0e1f2a3"
down_revision: Union[str, None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("sell_in_orders", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.alter_column("sell_in_orders", "distributor_warehouse_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)

    op.add_column("sell_in_orders", sa.Column("hco_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("sell_in_orders", sa.Column("source_warehouse_id", postgresql.UUID(as_uuid=True), nullable=True))

    op.create_foreign_key(
        "fk_sell_in_orders_hco_id",
        "sell_in_orders",
        "hcos",
        ["hco_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sell_in_orders_source_warehouse_id",
        "sell_in_orders",
        "warehouses",
        ["source_warehouse_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_sell_in_orders_hco_id", "sell_in_orders", ["hco_id"])
    op.create_index("ix_sell_in_orders_source_warehouse_id", "sell_in_orders", ["source_warehouse_id"])
    op.create_check_constraint(
        "chk_sell_in_order_customer",
        "sell_in_orders",
        "distributor_id IS NOT NULL OR hco_id IS NOT NULL",
    )

    op.alter_column(
        "sell_in_dispatches",
        "destination_distributor_warehouse_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "sell_in_dispatches",
        "destination_distributor_warehouse_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
    op.drop_constraint("chk_sell_in_order_customer", "sell_in_orders", type_="check")
    op.drop_index("ix_sell_in_orders_source_warehouse_id", table_name="sell_in_orders")
    op.drop_index("ix_sell_in_orders_hco_id", table_name="sell_in_orders")
    op.drop_constraint("fk_sell_in_orders_source_warehouse_id", "sell_in_orders", type_="foreignkey")
    op.drop_constraint("fk_sell_in_orders_hco_id", "sell_in_orders", type_="foreignkey")
    op.drop_column("sell_in_orders", "source_warehouse_id")
    op.drop_column("sell_in_orders", "hco_id")
    op.alter_column("sell_in_orders", "distributor_warehouse_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.alter_column("sell_in_orders", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

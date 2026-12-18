"""Add rep_stock_balances and rep_stock_allocations tables.

Revision ID: x3a4b5c6d7e8
Revises: w2f3a4b5c6d7
Create Date: 2026-12-17
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "x3a4b5c6d7e8"
down_revision = "w2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rep_stock_balances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("reserved_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("base_unit", sa.String(50), nullable=False, server_default="unit"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity >= 0", name="chk_rep_stock_balances_qty_non_negative"),
        sa.CheckConstraint("reserved_quantity >= 0", name="chk_rep_stock_balances_res_non_negative"),
        sa.CheckConstraint("quantity >= reserved_quantity", name="chk_rep_stock_balances_avail_non_negative"),
        sa.CheckConstraint("quantity = trunc(quantity)", name="chk_rep_stock_balances_qty_integer"),
        sa.CheckConstraint("reserved_quantity = trunc(reserved_quantity)", name="chk_rep_stock_balances_res_integer"),
    )
    op.create_index("ix_rep_stock_balances_rep_id", "rep_stock_balances", ["rep_id"])
    op.create_index("ix_rep_stock_balances_product_id", "rep_stock_balances", ["product_id"])
    op.create_index("ix_rep_stock_balances_batch_id", "rep_stock_balances", ["batch_id"])
    op.create_index(
        "uq_rep_stock_balance_rep_prod_batch",
        "rep_stock_balances",
        ["rep_id", "product_id", "batch_id"],
        unique=True,
    )

    op.create_table(
        "rep_stock_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("allocation_number", sa.String(50), nullable=False),
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("allocated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("stock_movement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("base_unit", sa.String(50), nullable=False, server_default="unit"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="chk_rep_stock_alloc_qty_positive"),
        sa.CheckConstraint("quantity = trunc(quantity)", name="chk_rep_stock_alloc_qty_integer"),
    )
    op.create_index("ix_rep_stock_allocations_rep_id", "rep_stock_allocations", ["rep_id"])
    op.create_index("ix_rep_stock_allocations_allocated_by_id", "rep_stock_allocations", ["allocated_by_id"])
    op.create_index("ix_rep_stock_allocations_source_warehouse_id", "rep_stock_allocations", ["source_warehouse_id"])
    op.create_index("ix_rep_stock_allocations_product_id", "rep_stock_allocations", ["product_id"])
    op.create_index("ix_rep_stock_allocations_batch_id", "rep_stock_allocations", ["batch_id"])
    op.create_index("ix_rep_stock_allocations_stock_movement_id", "rep_stock_allocations", ["stock_movement_id"])
    op.create_index("uq_rep_stock_alloc_number", "rep_stock_allocations", ["allocation_number"], unique=True)
    op.create_index(
        "uq_rep_stock_alloc_idempotency",
        "rep_stock_allocations",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index("ix_rep_stock_alloc_created_at", "rep_stock_allocations", ["created_at"])


def downgrade() -> None:
    # WARNING (data-loss implication): Drops rep_stock_allocations and rep_stock_balances permanently.
    # Historical rep_allocation rows in stock_movements are preserved and not deleted.
    op.drop_table("rep_stock_allocations")
    op.drop_table("rep_stock_balances")

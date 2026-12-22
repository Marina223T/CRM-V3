"""Add stock_releases ledger table for warehouse->BUM and BUM->rep releases

Revision ID: t0u1v2w3x4y5
Revises: s9t0u1v2w3x4
Create Date: 2026-12-22 21:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "t0u1v2w3x4y5"
down_revision: Union[str, Sequence[str], None] = "s9t0u1v2w3x4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "stock_releases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("release_number", sa.String(length=50), nullable=False),
        sa.Column("direction", sa.String(length=30), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("from_party_type", sa.String(length=20), nullable=False),
        sa.Column("from_warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("from_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("to_party_type", sa.String(length=20), nullable=False),
        sa.Column("to_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("packaging_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("product_packagings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("entered_quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("entered_unit", sa.String(length=50), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("base_unit", sa.String(length=50), nullable=False, server_default="unit"),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("reference", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("stock_movement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("idempotency_key", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("entered_quantity > 0", name="chk_stock_releases_entered_qty_positive"),
        sa.CheckConstraint("quantity > 0", name="chk_stock_releases_qty_positive"),
        sa.CheckConstraint("quantity = trunc(quantity)", name="chk_stock_releases_qty_integer"),
        sa.CheckConstraint("direction IN ('warehouse_to_bum', 'bum_to_rep')", name="chk_stock_releases_direction"),
    )
    op.create_index("ix_stock_releases_actor_id", "stock_releases", ["actor_id"], unique=False)
    op.create_index("ix_stock_releases_from_warehouse_id", "stock_releases", ["from_warehouse_id"], unique=False)
    op.create_index("ix_stock_releases_from_user_id", "stock_releases", ["from_user_id"], unique=False)
    op.create_index("ix_stock_releases_to_user_id", "stock_releases", ["to_user_id"], unique=False)
    op.create_index("ix_stock_releases_product_id", "stock_releases", ["product_id"], unique=False)
    op.create_index("ix_stock_releases_batch_id", "stock_releases", ["batch_id"], unique=False)
    op.create_index("ix_stock_releases_month", "stock_releases", ["month"], unique=False)
    op.create_index("ix_stock_releases_stock_movement_id", "stock_releases", ["stock_movement_id"], unique=False)
    op.create_index("ix_stock_releases_created_at", "stock_releases", ["created_at"], unique=False)
    op.create_index("uq_stock_releases_number", "stock_releases", ["release_number"], unique=True)
    op.create_index(
        "uq_stock_releases_idempotency",
        "stock_releases",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_stock_releases_idempotency", table_name="stock_releases")
    op.drop_index("uq_stock_releases_number", table_name="stock_releases")
    op.drop_index("ix_stock_releases_created_at", table_name="stock_releases")
    op.drop_index("ix_stock_releases_stock_movement_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_month", table_name="stock_releases")
    op.drop_index("ix_stock_releases_batch_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_product_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_to_user_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_from_user_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_from_warehouse_id", table_name="stock_releases")
    op.drop_index("ix_stock_releases_actor_id", table_name="stock_releases")
    op.drop_table("stock_releases")

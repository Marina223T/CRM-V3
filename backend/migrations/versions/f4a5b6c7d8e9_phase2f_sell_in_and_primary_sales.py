"""phase2f_sell_in_and_primary_sales

Revision ID: f4a5b6c7d8e9
Revises: e3f4a5b6c7d8
Create Date: 2026-11-29 16:55:00.000000

Phase 2F: Sell-In Management & Primary Sales Operations
- Creates sell_in_orders, sell_in_order_lines, sell_in_dispatches, sell_in_dispatch_lines
- Adds foreign keys, indexes, check constraints for primary sales and physical stock dispatches
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'f4a5b6c7d8e9'
down_revision: Union[str, None] = 'e3f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── 1. sell_in_orders ─────────────────────────────────────────────────────
    op.create_table(
        'sell_in_orders',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('order_code', sa.String(50), nullable=False, unique=True),
        sa.Column('distributor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('distributors.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('distributor_warehouse_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('distributor_warehouses.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('rep_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('territory_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('territories.id', ondelete='SET NULL'), nullable=True),
        sa.Column('order_date', sa.Date(), nullable=False),
        sa.Column('requested_delivery_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(30), nullable=False, server_default='pending'),
        sa.Column('currency', sa.String(10), nullable=False, server_default='EGP'),
        sa.Column('subtotal', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('discount_type', sa.String(20), nullable=False, server_default='none'),
        sa.Column('discount_value', sa.Numeric(10, 2), nullable=True),
        sa.Column('discount_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('total_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('cancellation_reason', sa.Text(), nullable=True),
        sa.Column('approved_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('idempotency_key', sa.String(128), nullable=True, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('draft', 'pending', 'approved', 'rejected', 'partially_dispatched', 'dispatched', 'partially_delivered', 'fulfilled', 'cancelled')",
            name='chk_sell_in_order_status'
        ),
        sa.CheckConstraint("subtotal >= 0", name='chk_sell_in_order_subtotal_nonneg'),
        sa.CheckConstraint("discount_amount >= 0", name='chk_sell_in_order_discount_nonneg'),
        sa.CheckConstraint("total_amount >= 0", name='chk_sell_in_order_total_nonneg'),
    )
    op.create_index('ix_sell_in_orders_code', 'sell_in_orders', ['order_code'])
    op.create_index('ix_sell_in_orders_dist_status', 'sell_in_orders', ['distributor_id', 'status'])
    op.create_index('ix_sell_in_orders_date', 'sell_in_orders', ['order_date'])
    op.create_index('ix_sell_in_orders_rep', 'sell_in_orders', ['rep_id'])
    op.create_index('ix_sell_in_orders_status', 'sell_in_orders', ['status'])

    # ── 2. sell_in_order_lines ────────────────────────────────────────────────
    op.create_table(
        'sell_in_order_lines',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_orders.id', ondelete='CASCADE'), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('packaging_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('product_packagings.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('ordered_package_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('ordered_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('unit_price', sa.Numeric(12, 4), nullable=False),
        sa.Column('line_total', sa.Numeric(14, 2), nullable=False),
        sa.Column('dispatched_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('delivered_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('cancelled_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('ordered_package_quantity > 0', name='chk_sell_in_line_pkg_qty_pos'),
        sa.CheckConstraint('ordered_quantity > 0', name='chk_sell_in_line_qty_pos'),
        sa.CheckConstraint('unit_price >= 0', name='chk_sell_in_line_unit_price_nonneg'),
        sa.CheckConstraint('line_total >= 0', name='chk_sell_in_line_total_nonneg'),
        sa.CheckConstraint('dispatched_quantity >= 0', name='chk_sell_in_line_dispatched_nonneg'),
        sa.CheckConstraint('delivered_quantity >= 0', name='chk_sell_in_line_delivered_nonneg'),
        sa.CheckConstraint('dispatched_quantity <= ordered_quantity', name='chk_sell_in_line_dispatch_lte_ordered'),
        sa.CheckConstraint('delivered_quantity <= dispatched_quantity', name='chk_sell_in_line_delivered_lte_dispatched'),
    )
    op.create_index('ix_sell_in_lines_order', 'sell_in_order_lines', ['order_id'])
    op.create_index('ix_sell_in_lines_prod', 'sell_in_order_lines', ['product_id'])

    # ── 3. sell_in_dispatches ─────────────────────────────────────────────────
    op.create_table(
        'sell_in_dispatches',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('dispatch_code', sa.String(50), nullable=False, unique=True),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_orders.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('source_warehouse_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('warehouses.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('destination_distributor_warehouse_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('distributor_warehouses.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('dispatched_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('dispatch_date', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('status', sa.String(30), nullable=False, server_default='dispatched'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('confirmed_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delivery_notes', sa.Text(), nullable=True),
        sa.Column('idempotency_key', sa.String(128), nullable=True, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('dispatched', 'partially_delivered', 'delivered', 'cancelled')",
            name='chk_sell_in_dispatch_status'
        ),
    )
    op.create_index('ix_sell_in_dispatches_code', 'sell_in_dispatches', ['dispatch_code'])
    op.create_index('ix_sell_in_dispatches_order', 'sell_in_dispatches', ['order_id'])
    op.create_index('ix_sell_in_dispatches_wh', 'sell_in_dispatches', ['source_warehouse_id', 'status'])

    # ── 4. sell_in_dispatch_lines ─────────────────────────────────────────────
    op.create_table(
        'sell_in_dispatch_lines',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('dispatch_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_dispatches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('order_line_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_order_lines.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('batch_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('batches.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('packaging_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('product_packagings.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('package_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('delivered_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('shortage_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('damaged_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('stock_movement_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('stock_movements.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('package_quantity > 0', name='chk_sell_in_disp_line_pkg_qty_pos'),
        sa.CheckConstraint('quantity > 0', name='chk_sell_in_disp_line_qty_pos'),
        sa.CheckConstraint('delivered_quantity >= 0', name='chk_sell_in_disp_line_deliv_nonneg'),
        sa.CheckConstraint('shortage_quantity >= 0', name='chk_sell_in_disp_line_short_nonneg'),
        sa.CheckConstraint('damaged_quantity >= 0', name='chk_sell_in_disp_line_dam_nonneg'),
        sa.CheckConstraint('delivered_quantity + shortage_quantity + damaged_quantity <= quantity', name='chk_sell_in_disp_line_deliv_lte_qty'),
    )
    op.create_index('ix_sell_in_disp_lines_disp', 'sell_in_dispatch_lines', ['dispatch_id'])
    op.create_index('ix_sell_in_disp_lines_order_line', 'sell_in_dispatch_lines', ['order_line_id'])
    op.create_index('ix_sell_in_disp_lines_prod_batch', 'sell_in_dispatch_lines', ['product_id', 'batch_id'])


def downgrade() -> None:
    op.drop_table('sell_in_dispatch_lines')
    op.drop_table('sell_in_dispatches')
    op.drop_table('sell_in_order_lines')
    op.drop_table('sell_in_orders')

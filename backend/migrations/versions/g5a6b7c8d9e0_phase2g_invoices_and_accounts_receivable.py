"""phase2g_invoices_and_accounts_receivable

Revision ID: g5a6b7c8d9e0
Revises: f4a5b6c7d8e9
Create Date: 2026-11-29 17:50:00.000000

Phase 2G: Invoice Management & Accounts Receivable Foundation
- Creates invoices, invoice_lines, invoice_delivery_allocations, credit_notes, credit_note_lines
- Adds foreign keys, indexes, check constraints for commercial sales invoices, delivery allocation, and credit notes
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'g5a6b7c8d9e0'
down_revision: Union[str, None] = 'f4a5b6c7d8e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── 1. invoices ───────────────────────────────────────────────────────────
    op.create_table(
        'invoices',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('invoice_number', sa.String(50), nullable=False, unique=True),
        sa.Column('distributor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('distributors.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_orders.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('issue_date', sa.Date(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('currency', sa.String(10), nullable=False, server_default='EGP'),
        sa.Column('status', sa.String(30), nullable=False, server_default='draft'),
        sa.Column('subtotal', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('discount_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('taxable_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('total_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('credited_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('remaining_receivable', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('issued_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('voided_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('void_reason', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('idempotency_key', sa.String(128), nullable=True, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('draft', 'issued', 'partially_credited', 'fully_credited', 'voided')",
            name='chk_invoice_status'
        ),
        sa.CheckConstraint("subtotal >= 0", name='chk_invoice_subtotal_nonneg'),
        sa.CheckConstraint("discount_amount >= 0", name='chk_invoice_discount_nonneg'),
        sa.CheckConstraint("taxable_amount >= 0", name='chk_invoice_taxable_nonneg'),
        sa.CheckConstraint("tax_amount >= 0", name='chk_invoice_tax_nonneg'),
        sa.CheckConstraint("total_amount >= 0", name='chk_invoice_total_nonneg'),
        sa.CheckConstraint("credited_amount >= 0", name='chk_invoice_credited_nonneg'),
        sa.CheckConstraint("credited_amount <= total_amount", name='chk_invoice_credited_lte_total'),
        sa.CheckConstraint("remaining_receivable >= 0", name='chk_invoice_receivable_nonneg'),
    )
    op.create_index('ix_invoices_number', 'invoices', ['invoice_number'])
    op.create_index('ix_invoices_dist_status', 'invoices', ['distributor_id', 'status'])
    op.create_index('ix_invoices_order', 'invoices', ['order_id'])
    op.create_index('ix_invoices_issue_date', 'invoices', ['issue_date'])
    op.create_index('ix_invoices_due_date', 'invoices', ['due_date'])

    # ── 2. invoice_lines ──────────────────────────────────────────────────────
    op.create_table(
        'invoice_lines',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('invoice_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('invoices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('order_line_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_order_lines.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('packaging_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('product_packagings.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('invoiced_package_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('invoiced_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('unit_price', sa.Numeric(12, 4), nullable=False),
        sa.Column('line_subtotal', sa.Numeric(14, 2), nullable=False),
        sa.Column('line_discount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('line_total', sa.Numeric(14, 2), nullable=False),
        sa.Column('credited_quantity', sa.Numeric(12, 4), nullable=False, server_default='0.0000'),
        sa.Column('credited_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('invoiced_package_quantity > 0', name='chk_inv_line_pkg_qty_pos'),
        sa.CheckConstraint('invoiced_quantity > 0', name='chk_inv_line_qty_pos'),
        sa.CheckConstraint('unit_price >= 0', name='chk_inv_line_unit_price_nonneg'),
        sa.CheckConstraint('line_subtotal >= 0', name='chk_inv_line_subtotal_nonneg'),
        sa.CheckConstraint('line_discount >= 0', name='chk_inv_line_discount_nonneg'),
        sa.CheckConstraint('tax_amount >= 0', name='chk_inv_line_tax_nonneg'),
        sa.CheckConstraint('line_total >= 0', name='chk_inv_line_total_nonneg'),
        sa.CheckConstraint('credited_quantity >= 0', name='chk_inv_line_credited_qty_nonneg'),
        sa.CheckConstraint('credited_quantity <= invoiced_quantity', name='chk_inv_line_credited_lte_invoiced'),
        sa.CheckConstraint('credited_amount >= 0', name='chk_inv_line_credited_amt_nonneg'),
        sa.CheckConstraint('credited_amount <= line_total', name='chk_inv_line_credited_amt_lte_total'),
    )
    op.create_index('ix_invoice_lines_inv', 'invoice_lines', ['invoice_id'])
    op.create_index('ix_invoice_lines_order_line', 'invoice_lines', ['order_line_id'])
    op.create_index('ix_invoice_lines_prod', 'invoice_lines', ['product_id'])

    # ── 3. invoice_delivery_allocations ───────────────────────────────────────
    op.create_table(
        'invoice_delivery_allocations',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('invoice_line_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('invoice_lines.id', ondelete='CASCADE'), nullable=False),
        sa.Column('dispatch_line_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('sell_in_dispatch_lines.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('allocated_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('allocated_quantity > 0', name='chk_inv_alloc_qty_pos'),
    )
    op.create_index('ix_inv_alloc_inv_line', 'invoice_delivery_allocations', ['invoice_line_id'])
    op.create_index('ix_inv_alloc_disp_line', 'invoice_delivery_allocations', ['dispatch_line_id'])

    # ── 4. credit_notes ───────────────────────────────────────────────────────
    op.create_table(
        'credit_notes',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('credit_note_number', sa.String(50), nullable=False, unique=True),
        sa.Column('invoice_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('invoices.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('distributor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('distributors.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('issue_date', sa.Date(), nullable=False),
        sa.Column('currency', sa.String(10), nullable=False, server_default='EGP'),
        sa.Column('status', sa.String(30), nullable=False, server_default='approved'),
        sa.Column('subtotal', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('total_amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('approved_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('idempotency_key', sa.String(128), nullable=True, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('approved', 'voided')", name='chk_credit_note_status'),
        sa.CheckConstraint("subtotal >= 0", name='chk_credit_note_subtotal_nonneg'),
        sa.CheckConstraint("tax_amount >= 0", name='chk_credit_note_tax_nonneg'),
        sa.CheckConstraint("total_amount > 0", name='chk_credit_note_total_pos'),
    )
    op.create_index('ix_credit_notes_num', 'credit_notes', ['credit_note_number'])
    op.create_index('ix_credit_notes_inv', 'credit_notes', ['invoice_id'])
    op.create_index('ix_credit_notes_dist', 'credit_notes', ['distributor_id'])

    # ── 5. credit_note_lines ──────────────────────────────────────────────────
    op.create_table(
        'credit_note_lines',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('credit_note_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('credit_notes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('invoice_line_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('invoice_lines.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('credited_package_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('credited_quantity', sa.Numeric(12, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('unit_price', sa.Numeric(12, 4), nullable=False),
        sa.Column('line_subtotal', sa.Numeric(14, 2), nullable=False),
        sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0.00'),
        sa.Column('line_total', sa.Numeric(14, 2), nullable=False),
        sa.Column('reason', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('credited_package_quantity > 0', name='chk_cn_line_pkg_qty_pos'),
        sa.CheckConstraint('credited_quantity > 0', name='chk_cn_line_qty_pos'),
        sa.CheckConstraint('unit_price >= 0', name='chk_cn_line_unit_price_nonneg'),
        sa.CheckConstraint('line_subtotal >= 0', name='chk_cn_line_subtotal_nonneg'),
        sa.CheckConstraint('tax_amount >= 0', name='chk_cn_line_tax_nonneg'),
        sa.CheckConstraint('line_total > 0', name='chk_cn_line_total_pos'),
    )
    op.create_index('ix_cn_lines_cn', 'credit_note_lines', ['credit_note_id'])
    op.create_index('ix_cn_lines_inv_line', 'credit_note_lines', ['invoice_line_id'])


def downgrade() -> None:
    op.drop_table('credit_note_lines')
    op.drop_table('credit_notes')
    op.drop_table('invoice_delivery_allocations')
    op.drop_table('invoice_lines')
    op.drop_table('invoices')

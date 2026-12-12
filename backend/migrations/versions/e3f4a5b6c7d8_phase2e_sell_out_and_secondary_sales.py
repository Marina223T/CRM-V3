"""Phase 2E: sell_out_transactions, sell_out_lines, distributors, distributor_warehouses

Revision ID: e3f4a5b6c7d8
Revises: d1e4f5a6b7c8
Create Date: 2026-11-29 16:30:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = 'e3f4a5b6c7d8'
down_revision = 'd1e4f5a6b7c8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. distributors ───────────────────────────────────────────────────────
    op.create_table(
        'distributors',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('code', sa.String(50), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('name_ar', sa.String(255), nullable=True),
        sa.Column('contact_name', sa.String(255), nullable=True),
        sa.Column('phone', sa.String(50), nullable=True),
        sa.Column('email', sa.String(255), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('address_ar', sa.Text(), nullable=True),
        sa.Column('governorate', sa.String(100), nullable=True),
        sa.Column('governorate_ar', sa.String(100), nullable=True),
        sa.Column(
            'territory_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('territories.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('uq_distributors_code', 'distributors', ['code'], unique=True)
    op.create_index('ix_distributors_is_active', 'distributors', ['is_active'])
    op.create_index('ix_distributors_governorate', 'distributors', ['governorate'])
    op.create_index('ix_distributors_territory_id', 'distributors', ['territory_id'])

    # ── 2. distributor_warehouses ─────────────────────────────────────────────
    op.create_table(
        'distributor_warehouses',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'distributor_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('distributors.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('code', sa.String(50), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('name_ar', sa.String(255), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('address_ar', sa.Text(), nullable=True),
        sa.Column('governorate', sa.String(100), nullable=True),
        sa.Column('governorate_ar', sa.String(100), nullable=True),
        sa.Column(
            'territory_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('territories.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index(
        'uq_distributor_warehouses_dist_code',
        'distributor_warehouses',
        ['distributor_id', 'code'],
        unique=True,
    )
    op.create_index('ix_distributor_warehouses_is_active', 'distributor_warehouses', ['is_active'])
    op.create_index('ix_distributor_warehouses_territory_id', 'distributor_warehouses', ['territory_id'])

    # ── 3. sell_out_transactions ──────────────────────────────────────────────
    op.create_table(
        'sell_out_transactions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('transaction_code', sa.String(50), nullable=False),
        sa.Column(
            'distributor_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('distributors.id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column(
            'distributor_warehouse_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('distributor_warehouses.id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column(
            'rep_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column(
            'territory_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('territories.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column(
            'hco_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('hcos.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('outlet_name', sa.String(255), nullable=True),
        sa.Column('sale_date', sa.Date(), nullable=False),
        sa.Column('reporting_date', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('reporting_month', sa.String(7), nullable=False),
        sa.Column('transaction_type', sa.String(20), nullable=False, server_default='sale'),
        sa.Column('reference_number', sa.String(100), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('source_type', sa.String(50), nullable=False, server_default='manual'),
        sa.Column('idempotency_key', sa.String(100), nullable=True),
        sa.Column(
            'created_by_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column(
            'updated_by_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.CheckConstraint(
            "transaction_type IN ('sale', 'return')",
            name='chk_sell_out_txn_type_valid',
        ),
    )
    op.create_index('uq_sell_out_transactions_code', 'sell_out_transactions', ['transaction_code'], unique=True)
    op.create_index('ix_sell_out_transactions_distributor_id', 'sell_out_transactions', ['distributor_id'])
    op.create_index('ix_sell_out_transactions_warehouse_id', 'sell_out_transactions', ['distributor_warehouse_id'])
    op.create_index('ix_sell_out_transactions_rep_id', 'sell_out_transactions', ['rep_id'])
    op.create_index('ix_sell_out_transactions_sale_date', 'sell_out_transactions', ['sale_date'])
    op.create_index('ix_sell_out_transactions_reporting_month', 'sell_out_transactions', ['reporting_month'])
    op.create_index('ix_sell_out_transactions_type', 'sell_out_transactions', ['transaction_type'])
    op.create_index(
        'uq_sell_out_transactions_idempotency',
        'sell_out_transactions',
        ['idempotency_key'],
        unique=True,
        postgresql_where=sa.text('idempotency_key IS NOT NULL'),
    )

    # ── 4. sell_out_lines ─────────────────────────────────────────────────────
    op.create_table(
        'sell_out_lines',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'transaction_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('sell_out_transactions.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column(
            'product_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('products.id', ondelete='RESTRICT'),
            nullable=False,
        ),
        sa.Column(
            'packaging_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('product_packagings.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('package_quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('unit_price', sa.Numeric(14, 4), nullable=True),
        sa.Column('total_value_egp', sa.Numeric(14, 4), nullable=True),
        sa.Column(
            'original_line_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('sell_out_lines.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('returned_quantity', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.CheckConstraint('package_quantity > 0', name='chk_sell_out_lines_pkg_qty_positive'),
        sa.CheckConstraint('quantity > 0', name='chk_sell_out_lines_qty_positive'),
        sa.CheckConstraint(
            'total_value_egp IS NULL OR total_value_egp >= 0',
            name='chk_sell_out_lines_val_non_negative',
        ),
        sa.CheckConstraint('returned_quantity >= 0', name='chk_sell_out_lines_returned_qty_non_negative'),
    )
    op.create_index('ix_sell_out_lines_transaction_id', 'sell_out_lines', ['transaction_id'])
    op.create_index('ix_sell_out_lines_product_id', 'sell_out_lines', ['product_id'])
    op.create_index('ix_sell_out_lines_original_line_id', 'sell_out_lines', ['original_line_id'])


def downgrade() -> None:
    op.drop_table('sell_out_lines')
    op.drop_table('sell_out_transactions')
    op.drop_table('distributor_warehouses')
    op.drop_table('distributors')

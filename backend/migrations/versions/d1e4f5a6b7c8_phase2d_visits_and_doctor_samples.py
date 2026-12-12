"""Phase 2D: visits, visit_products, sample_transactions, quota tables

Revision ID: d1e4f5a6b7c8
Revises: c0a511633220
Create Date: 2026-11-29 14:30:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = 'd1e4f5a6b7c8'
down_revision = 'c0a511633220'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── visits ────────────────────────────────────────────────────────────────
    op.create_table(
        'visits',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('visit_code', sa.String(50), nullable=False),
        sa.Column('hcp_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('hco_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('rep_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('planned_date', sa.DateTime(timezone=True), nullable=False),
        sa.Column('actual_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_visit_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(50), nullable=False, server_default='scheduled'),
        sa.Column('purpose', sa.Text, nullable=True),
        sa.Column('reaction', sa.String(50), nullable=True),
        sa.Column('reaction_notes', sa.Text, nullable=True),
        sa.Column('notes', sa.Text, nullable=True),
        sa.Column('outcome', sa.Text, nullable=True),
        sa.Column('gps_verified', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('captured_latitude', sa.Numeric(10, 7), nullable=True),
        sa.Column('captured_longitude', sa.Numeric(10, 7), nullable=True),
        sa.Column('captured_accuracy', sa.Numeric(8, 2), nullable=True),
        sa.Column('gps_captured_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('location_status', sa.String(100), nullable=True),
        sa.Column('is_double_visit', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('joint_rep_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('joint_visit_status', sa.String(50), nullable=True),
        sa.Column('presentation_image_key', sa.String(255), nullable=True),
        sa.Column('samples_quantity', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('cancellation_reason', sa.Text, nullable=True),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancelled_by_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['hcp_id'], ['hcps.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['hco_id'], ['hcos.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['rep_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['joint_rep_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['cancelled_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled')",
            name='chk_visits_status_valid',
        ),
        sa.CheckConstraint('samples_quantity >= 0', name='chk_visits_samples_non_negative'),
    )
    op.create_index('uq_visits_visit_code', 'visits', ['visit_code'], unique=True)
    op.create_index('ix_visits_hcp_id', 'visits', ['hcp_id'])
    op.create_index('ix_visits_rep_id', 'visits', ['rep_id'])
    op.create_index('ix_visits_planned_date', 'visits', ['planned_date'])
    op.create_index('ix_visits_status', 'visits', ['status'])
    op.create_index('ix_visits_created_at', 'visits', ['created_at'])

    # ── visit_products ────────────────────────────────────────────────────────
    op.create_table(
        'visit_products',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('visit_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('reaction', sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['visit_id'], ['visits.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
    )
    op.create_index(
        'uq_visit_products_visit_product', 'visit_products',
        ['visit_id', 'product_id'], unique=True,
    )
    op.create_index('ix_visit_products_visit_id', 'visit_products', ['visit_id'])
    op.create_index('ix_visit_products_product_id', 'visit_products', ['product_id'])

    # ── sample_quota_policies ─────────────────────────────────────────────────
    op.create_table(
        'sample_quota_policies',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('hcp_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('allowed_quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('period_type', sa.String(50), nullable=False, server_default='monthly'),
        sa.Column('period_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('period_end', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(50), nullable=False, server_default='active'),
        sa.Column('version', sa.Numeric(6, 0), nullable=False, server_default='1'),
        sa.Column('notes', sa.Text, nullable=True),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['hcp_id'], ['hcps.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
        sa.CheckConstraint('allowed_quantity > 0', name='chk_quota_policy_qty_positive'),
        sa.CheckConstraint(
            "status IN ('active', 'inactive', 'draft')",
            name='chk_quota_policy_status_valid',
        ),
        sa.CheckConstraint(
            "period_type IN ('monthly', 'quarterly', 'semiannual', 'annual', 'custom')",
            name='chk_quota_policy_period_type_valid',
        ),
    )
    op.create_index('ix_quota_policies_hcp_product', 'sample_quota_policies', ['hcp_id', 'product_id'])
    op.create_index('ix_quota_policies_status', 'sample_quota_policies', ['status'])
    op.create_index('ix_quota_policies_period_start', 'sample_quota_policies', ['period_start'])

    # ── sample_transactions ───────────────────────────────────────────────────
    op.create_table(
        'sample_transactions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('transaction_code', sa.String(50), nullable=False),
        sa.Column('hcp_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('product_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('batch_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('warehouse_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('issued_by_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('visit_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('packaging_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('package_quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('base_unit', sa.String(50), nullable=False, server_default='unit'),
        sa.Column('stock_movement_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('is_reversed', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('reversal_transaction_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('reversed_transaction_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('quota_policy_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('notes', sa.Text, nullable=True),
        sa.Column('idempotency_key', sa.String(100), nullable=True),
        sa.Column('transaction_date', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['hcp_id'], ['hcps.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['batch_id'], ['batches.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['issued_by_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['visit_id'], ['visits.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['packaging_id'], ['product_packagings.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['stock_movement_id'], ['stock_movements.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['reversal_transaction_id'], ['sample_transactions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['reversed_transaction_id'], ['sample_transactions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['quota_policy_id'], ['sample_quota_policies.id'], ondelete='SET NULL'),
        sa.CheckConstraint('package_quantity > 0', name='chk_sample_txn_pkg_qty_positive'),
        sa.CheckConstraint('quantity > 0', name='chk_sample_txn_qty_positive'),
    )
    op.create_index('uq_sample_transactions_code', 'sample_transactions', ['transaction_code'], unique=True)
    op.create_index(
        'uq_sample_transactions_idempotency', 'sample_transactions', ['idempotency_key'],
        unique=True,
        postgresql_where=sa.text('idempotency_key IS NOT NULL'),
    )
    op.create_index('ix_sample_transactions_hcp_id', 'sample_transactions', ['hcp_id'])
    op.create_index('ix_sample_transactions_product_id', 'sample_transactions', ['product_id'])
    op.create_index('ix_sample_transactions_date', 'sample_transactions', ['transaction_date'])
    op.create_index('ix_sample_transactions_is_reversed', 'sample_transactions', ['is_reversed'])
    op.create_index('ix_sample_transactions_warehouse_id', 'sample_transactions', ['warehouse_id'])
    op.create_index('ix_sample_transactions_issued_by', 'sample_transactions', ['issued_by_id'])

    # ── sample_quota_overrides ────────────────────────────────────────────────
    op.create_table(
        'sample_quota_overrides',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('quota_policy_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sample_transaction_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('approved_excess_quantity', sa.Numeric(14, 4), nullable=False),
        sa.Column('status', sa.String(50), nullable=False, server_default='pending'),
        sa.Column('reason', sa.Text, nullable=False),
        sa.Column('admin_notes', sa.Text, nullable=True),
        sa.Column('requested_by_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('reviewed_by_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['quota_policy_id'], ['sample_quota_policies.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['sample_transaction_id'], ['sample_transactions.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.CheckConstraint('approved_excess_quantity > 0', name='chk_quota_override_qty_positive'),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'consumed', 'expired', 'cancelled')",
            name='chk_quota_override_status_valid',
        ),
    )
    op.create_index('ix_quota_overrides_status', 'sample_quota_overrides', ['status'])
    op.create_index('ix_quota_overrides_created_at', 'sample_quota_overrides', ['created_at'])
    op.create_index('ix_quota_overrides_policy_id', 'sample_quota_overrides', ['quota_policy_id'])


def downgrade() -> None:
    op.drop_table('sample_quota_overrides')
    op.drop_table('sample_transactions')
    op.drop_table('sample_quota_policies')
    op.drop_table('visit_products')
    op.drop_table('visits')

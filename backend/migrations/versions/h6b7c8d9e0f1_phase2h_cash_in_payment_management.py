"""Phase 2H: Cash In & Payment Management

Revision ID: h6b7c8d9e0f1
Revises: g5a6b7c8d9e0
Create Date: 2026-11-29

Creates:
  - cash_receipts
  - cash_receipt_allocations
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "h6b7c8d9e0f1"
down_revision = "g5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Extend invoice status check to include payment statuses ───────────────
    op.execute("ALTER TABLE invoices DROP CONSTRAINT IF EXISTS chk_invoice_status")
    op.execute(
        "ALTER TABLE invoices ADD CONSTRAINT chk_invoice_status "
        "CHECK (status IN ('draft', 'issued', 'partially_credited', 'fully_credited', "
        "'voided', 'partially_paid', 'fully_paid'))"
    )

    # ── cash_receipts ─────────────────────────────────────────────────────────
    op.create_table(
        "cash_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("receipt_number", sa.String(50), unique=True, nullable=False),
        sa.Column(
            "distributor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("distributors.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("receipt_date", sa.Date, nullable=False),
        sa.Column("currency", sa.String(10), nullable=False, server_default="EGP"),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "unallocated_amount",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "voided_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.Text, nullable=True),
        sa.Column("idempotency_key", sa.String(128), unique=True, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('confirmed', 'voided')", name="chk_receipt_status"
        ),
        sa.CheckConstraint("amount > 0", name="chk_receipt_amount_pos"),
        sa.CheckConstraint(
            "unallocated_amount >= 0", name="chk_receipt_unalloc_nonneg"
        ),
        sa.CheckConstraint(
            "unallocated_amount <= amount", name="chk_receipt_unalloc_lte_amount"
        ),
    )
    op.create_index("ix_cash_receipts_receipt_number", "cash_receipts", ["receipt_number"])
    op.create_index("ix_cash_receipts_dist_status", "cash_receipts", ["distributor_id", "status"])
    op.create_index("ix_cash_receipts_date", "cash_receipts", ["receipt_date"])
    op.create_index("ix_cash_receipts_idempotency", "cash_receipts", ["idempotency_key"])

    # ── cash_receipt_allocations ──────────────────────────────────────────────
    op.create_table(
        "cash_receipt_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "receipt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cash_receipts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("allocated_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "allocated_amount > 0", name="chk_alloc_amount_pos"
        ),
    )
    op.create_index("ix_cash_alloc_receipt", "cash_receipt_allocations", ["receipt_id"])
    op.create_index("ix_cash_alloc_invoice", "cash_receipt_allocations", ["invoice_id"])


def downgrade() -> None:
    op.drop_table("cash_receipt_allocations")
    op.drop_table("cash_receipts")

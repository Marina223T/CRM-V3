"""
Phase 2H — Cash In & Payment Management Models

CashReceipt: A single cash collection event from a distributor.
CashReceiptAllocation: Maps a portion of a receipt to a specific invoice.

Design constraints:
- Cash only. No cheque, bank transfer, or card.
- Full and partial payments supported.
- Multi-invoice allocation per receipt supported within the same distributor.
- Concurrency-safe via SELECT … FOR UPDATE on invoice rows.
- Voiding a receipt reverses all allocations and restores invoice remaining_receivable.
- These tables NEVER alter StockBalance or StockMovement.
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


# ─── Cash Receipt ─────────────────────────────────────────────────────────────

class CashReceipt(Base):
    """
    A single confirmed cash collection event.

    Status lifecycle: confirmed → voided
    (No draft state; cash receipts are confirmed at creation.)
    """
    __tablename__ = "cash_receipts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    receipt_number = Column(String(50), unique=True, nullable=False, index=True)

    distributor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributors.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    receipt_date = Column(Date, nullable=False)
    currency = Column(String(10), nullable=False, default="EGP", server_default="EGP")

    # Total cash amount received
    amount = Column(Numeric(14, 2), nullable=False)

    # Amount left after all invoice allocations (must be 0 when confirmed)
    unallocated_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")

    # Status: confirmed, voided
    status = Column(String(20), nullable=False, default="confirmed", server_default="confirmed", index=True)

    notes = Column(Text, nullable=True)

    # Audit actors
    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    voided_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    voided_at = Column(DateTime(timezone=True), nullable=True)
    void_reason = Column(Text, nullable=True)

    # Idempotency for concurrent or duplicate submissions
    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships (selectin to avoid outer-join FOR UPDATE conflicts)
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    creator = relationship("User", foreign_keys=[created_by_id], lazy="selectin")
    voider = relationship("User", foreign_keys=[voided_by_id], lazy="selectin")
    allocations = relationship(
        "CashReceiptAllocation",
        back_populates="receipt",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint("status IN ('confirmed', 'voided')", name="chk_receipt_status"),
        CheckConstraint("amount > 0", name="chk_receipt_amount_pos"),
        CheckConstraint("unallocated_amount >= 0", name="chk_receipt_unalloc_nonneg"),
        CheckConstraint("unallocated_amount <= amount", name="chk_receipt_unalloc_lte_amount"),
        CheckConstraint("status != 'confirmed' OR unallocated_amount = 0", name="chk_receipt_confirmed_zero_unalloc"),
        CheckConstraint(
            "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
            name="chk_cash_receipts_exactly_one_counterparty",
        ),
        Index("ix_cash_receipts_dist_status", "distributor_id", "status"),
        Index("ix_cash_receipts_date", "receipt_date"),
    )


# ─── Cash Receipt Allocation ──────────────────────────────────────────────────

class CashReceiptAllocation(Base):
    """
    Maps a portion of a confirmed cash receipt to a specific invoice.

    Guarantees:
    - allocated_amount cannot exceed the invoice's remaining_receivable at time of allocation.
    - Sum of active (non-voided) allocations per invoice cannot exceed invoice.total_amount
      minus invoice.credited_amount.
    - Cross-distributor allocation is blocked at the service layer.
    """
    __tablename__ = "cash_receipt_allocations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    receipt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("cash_receipts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    allocated_amount = Column(Numeric(14, 2), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    receipt = relationship("CashReceipt", back_populates="allocations")
    invoice = relationship("Invoice", foreign_keys=[invoice_id], lazy="selectin")

    __table_args__ = (
        CheckConstraint("allocated_amount > 0", name="chk_alloc_amount_pos"),
        Index("ix_cash_alloc_receipt", "receipt_id"),
        Index("ix_cash_alloc_invoice", "invoice_id"),
    )

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class InvoiceNumberSequence(Base):
    __tablename__ = "invoice_number_sequences"

    year = Column(Integer, primary_key=True)
    last_value = Column(Integer, nullable=False, default=0, server_default="0")


# ─── Commercial Invoice ───────────────────────────────────────────────────────

class Invoice(Base):
    """
    Commercial Invoice representing a financial claim against an external distributor
    for actual confirmed delivered goods from a Sell-in order.
    Status lifecycle: draft -> issued -> partially_credited -> fully_credited -> voided.
    """
    __tablename__ = "invoices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_number = Column(String(50), unique=True, nullable=False, index=True)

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
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_orders.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    # Canonical Header Fields
    order_number = Column(String(100), nullable=True, index=True)
    supplier_invoice_number = Column(String(100), nullable=True, index=True)
    supplier_id = Column(String(64), nullable=False, default="NAVIGEN_PHARM", server_default="NAVIGEN_PHARM")
    supplier_name = Column(String(255), nullable=False, default="Navigen Pharm", server_default="Navigen Pharm")
    supply_date = Column(Date, nullable=True, index=True)
    employee_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    employee_name = Column(String(255), nullable=True)
    whatsapp = Column(String(50), nullable=True)
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    distributor_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributor_warehouses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    customer_name = Column(String(255), nullable=True)
    previous_account_balance = Column(Numeric(14, 2), nullable=True)
    current_account_balance = Column(Numeric(14, 2), nullable=True)
    source_ocr_document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    issue_date = Column(Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    due_date = Column(Date, nullable=True)

    currency = Column(String(10), nullable=False, default="EGP", server_default="EGP")
    # Status: draft, issued, partially_credited, fully_credited, voided
    status = Column(String(30), nullable=False, default="draft", server_default="draft", index=True)

    subtotal = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    discount_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    taxable_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    tax_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    credited_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    remaining_receivable = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    issued_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    issued_at = Column(DateTime(timezone=True), nullable=True)

    voided_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    voided_at = Column(DateTime(timezone=True), nullable=True)
    void_reason = Column(Text, nullable=True)

    notes = Column(Text, nullable=True)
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

    # Relationships (selectin for safe concurrency without outer join FOR UPDATE conflicts)
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    order = relationship("SellInOrder", foreign_keys=[order_id], lazy="selectin")
    employee = relationship("User", foreign_keys=[employee_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    distributor_warehouse = relationship("DistributorWarehouse", foreign_keys=[distributor_warehouse_id], lazy="selectin")
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], lazy="selectin")
    creator = relationship("User", foreign_keys=[created_by_id], lazy="selectin")
    issuer = relationship("User", foreign_keys=[issued_by_id], lazy="selectin")
    voider = relationship("User", foreign_keys=[voided_by_id], lazy="selectin")
    lines = relationship("InvoiceLine", back_populates="invoice", cascade="all, delete-orphan", lazy="selectin")
    credit_notes = relationship("CreditNote", back_populates="invoice", lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'issued', 'partially_credited', 'fully_credited', 'voided', 'partially_paid', 'fully_paid')",
            name="chk_invoice_status",
        ),
        CheckConstraint("subtotal >= 0", name="chk_invoice_subtotal_nonneg"),
        CheckConstraint("discount_amount >= 0", name="chk_invoice_discount_nonneg"),
        CheckConstraint("taxable_amount >= 0", name="chk_invoice_taxable_nonneg"),
        CheckConstraint("tax_amount >= 0", name="chk_invoice_tax_nonneg"),
        CheckConstraint("total_amount >= 0", name="chk_invoice_total_nonneg"),
        CheckConstraint("credited_amount >= 0", name="chk_invoice_credited_nonneg"),
        CheckConstraint("credited_amount <= total_amount", name="chk_invoice_credited_lte_total"),
        CheckConstraint("remaining_receivable >= 0", name="chk_invoice_receivable_nonneg"),
        CheckConstraint(
            "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
            name="chk_invoices_exactly_one_counterparty",
        ),
        Index("ix_invoices_dist_status", "distributor_id", "status"),
        Index("ix_invoices_issue_date", "issue_date"),
        Index("ix_invoices_due_date", "due_date"),
    )


# ─── Invoice Lines ────────────────────────────────────────────────────────────

class InvoiceLine(Base):
    """
    Itemized lines of a commercial invoice.
    Tracks invoiced package quantity, normalized base unit quantity,
    snapshot of agreed unit selling price, discount, tax, and line total.
    """
    __tablename__ = "invoice_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_order_lines.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    product_name = Column(String(500), nullable=True)
    packaging_id = Column(
        UUID(as_uuid=True),
        ForeignKey("product_packagings.id", ondelete="RESTRICT"),
        nullable=True,
    )

    invoiced_package_quantity = Column(Numeric(12, 4), nullable=False)
    invoiced_quantity = Column(Numeric(12, 4), nullable=False)  # Base unit quantity
    base_unit = Column(String(50), nullable=False, default="unit")

    # Snapshots of pricing at invoice generation time
    unit_price = Column(Numeric(12, 4), nullable=False)
    line_subtotal = Column(Numeric(14, 2), nullable=False)
    line_discount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    discount_value = Column(Numeric(14, 2), nullable=True)
    discount_type = Column(String(20), nullable=True)
    tax_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    line_total = Column(Numeric(14, 2), nullable=False)
    batch_number = Column(String(100), nullable=True)
    expiry_date = Column(Date, nullable=True)
    location = Column(String(100), nullable=True)

    credited_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    credited_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    invoice = relationship("Invoice", back_populates="lines")
    order_line = relationship("SellInOrderLine", foreign_keys=[order_line_id], lazy="selectin")
    product = relationship("Product", foreign_keys=[product_id], lazy="selectin")
    packaging = relationship("ProductPackaging", foreign_keys=[packaging_id], lazy="selectin")
    allocations = relationship("InvoiceDeliveryAllocation", back_populates="invoice_line", cascade="all, delete-orphan", lazy="selectin")
    credit_note_lines = relationship("CreditNoteLine", back_populates="invoice_line", lazy="selectin")

    __table_args__ = (
        CheckConstraint("invoiced_package_quantity > 0", name="chk_inv_line_pkg_qty_pos"),
        CheckConstraint("invoiced_quantity > 0", name="chk_inv_line_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_inv_line_unit_price_nonneg"),
        CheckConstraint("line_subtotal >= 0", name="chk_inv_line_subtotal_nonneg"),
        CheckConstraint("line_discount >= 0", name="chk_inv_line_discount_nonneg"),
        CheckConstraint("tax_amount >= 0", name="chk_inv_line_tax_nonneg"),
        CheckConstraint("line_total >= 0", name="chk_inv_line_total_nonneg"),
        CheckConstraint("credited_quantity >= 0", name="chk_inv_line_credited_qty_nonneg"),
        CheckConstraint("credited_quantity <= invoiced_quantity", name="chk_inv_line_credited_lte_invoiced"),
        CheckConstraint("credited_amount >= 0", name="chk_inv_line_credited_amt_nonneg"),
        CheckConstraint("credited_amount <= line_total", name="chk_inv_line_credited_amt_lte_total"),
        CheckConstraint(
            "discount_type IS NULL OR discount_type IN ('percentage', 'fixed', 'none')",
            name="chk_inv_line_discount_type",
        ),
    )


# ─── Invoice Delivery Allocation ──────────────────────────────────────────────

class InvoiceDeliveryAllocation(Base):
    """
    Connects each invoice line to the exact dispatch delivery line it invoices.
    Guarantees that no delivered quantity can be invoiced twice.
    """
    __tablename__ = "invoice_delivery_allocations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_lines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dispatch_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_dispatch_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    allocated_quantity = Column(Numeric(12, 4), nullable=False)  # Base unit quantity allocated
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    invoice_line = relationship("InvoiceLine", back_populates="allocations")
    dispatch_line = relationship("SellInDispatchLine", foreign_keys=[dispatch_line_id], lazy="selectin")

    __table_args__ = (
        CheckConstraint("allocated_quantity > 0", name="chk_inv_alloc_qty_pos"),
        Index("ix_inv_alloc_disp_line", "dispatch_line_id"),
    )


# ─── Credit Notes ─────────────────────────────────────────────────────────────

class CreditNote(Base):
    """
    Traceable commercial credit note issued against an issued invoice for commercial
    discounts, damage allowances, price corrections, or authorized returns.
    Reduces the invoice's remaining_receivable.
    """
    __tablename__ = "credit_notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    credit_note_number = Column(String(50), unique=True, nullable=False, index=True)

    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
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

    issue_date = Column(Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    currency = Column(String(10), nullable=False, default="EGP", server_default="EGP")
    # Status: pending, approved, rejected, voided
    status = Column(String(30), nullable=False, default="pending", server_default="pending", index=True)
    rejection_reason = Column(Text, nullable=True)

    subtotal = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    tax_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    reason = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)

    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    approved_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)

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

    # Relationships
    invoice = relationship("Invoice", back_populates="credit_notes")
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    creator = relationship("User", foreign_keys=[created_by_id], lazy="selectin")
    approver = relationship("User", foreign_keys=[approved_by_id], lazy="selectin")
    lines = relationship("CreditNoteLine", back_populates="credit_note", cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
            name="chk_credit_note_counterparty",
        ),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'voided')", name="chk_credit_note_status"),
        CheckConstraint("subtotal >= 0", name="chk_credit_note_subtotal_nonneg"),
        CheckConstraint("tax_amount >= 0", name="chk_credit_note_tax_nonneg"),
        CheckConstraint("total_amount > 0", name="chk_credit_note_total_pos"),
        Index("ix_credit_notes_inv", "invoice_id"),
        Index("ix_credit_notes_dist", "distributor_id"),
        Index("ix_credit_notes_hco", "hco_id"),
    )


# ─── Credit Note Lines ────────────────────────────────────────────────────────

class CreditNoteLine(Base):
    """
    Itemized lines of a credit note referencing the specific invoice line being credited.
    """
    __tablename__ = "credit_note_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    credit_note_id = Column(
        UUID(as_uuid=True),
        ForeignKey("credit_notes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    credited_package_quantity = Column(Numeric(12, 4), nullable=False)
    credited_quantity = Column(Numeric(12, 4), nullable=False)  # Base unit quantity
    base_unit = Column(String(50), nullable=False, default="unit")

    unit_price = Column(Numeric(12, 4), nullable=False)
    line_subtotal = Column(Numeric(14, 2), nullable=False)
    tax_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    line_total = Column(Numeric(14, 2), nullable=False)

    reason = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    credit_note = relationship("CreditNote", back_populates="lines")
    invoice_line = relationship("InvoiceLine", back_populates="credit_note_lines")
    product = relationship("Product", foreign_keys=[product_id], lazy="selectin")

    __table_args__ = (
        CheckConstraint("credited_package_quantity > 0", name="chk_cn_line_pkg_qty_pos"),
        CheckConstraint("credited_quantity > 0", name="chk_cn_line_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_cn_line_unit_price_nonneg"),
        CheckConstraint("line_subtotal >= 0", name="chk_cn_line_subtotal_nonneg"),
        CheckConstraint("tax_amount >= 0", name="chk_cn_line_tax_nonneg"),
        CheckConstraint("line_total > 0", name="chk_cn_line_total_pos"),
    )

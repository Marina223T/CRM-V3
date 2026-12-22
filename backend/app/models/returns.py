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


class ReturnRequest(Base):
    """
    Physical + financial return request linked to an issued commercial invoice.
    Lifecycle:
      pending -> partially_received | received -> inspected -> approved | rejected
      pending -> rejected | cancelled
    Physical receiving places goods into quarantine_quantity (NOT saleable quantity).
    Inspection classifies received goods into saleable, quarantine, or damaged.
    Financial CreditNote approval is strictly Admin-only and decoupled from stock disposition.
    """
    __tablename__ = "return_requests"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    return_number = Column(String(50), unique=True, nullable=False, index=True)

    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=True,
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
    receiving_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    credit_note_id = Column(
        UUID(as_uuid=True),
        ForeignKey("credit_notes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status = Column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    request_status = Column(
        String(30),
        nullable=False,
        default="submitted",
        server_default="submitted",
        index=True,
    )
    receiving_status = Column(
        String(30),
        nullable=False,
        default="not_received",
        server_default="not_received",
        index=True,
    )
    inspection_status = Column(
        String(30),
        nullable=False,
        default="not_started",
        server_default="not_started",
        index=True,
    )
    financial_status = Column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    reason = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)

    requested_by_id = Column(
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

    invoice = relationship("Invoice")
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    receiving_warehouse = relationship("Warehouse", foreign_keys=[receiving_warehouse_id], lazy="selectin")
    credit_note = relationship("CreditNote", foreign_keys=[credit_note_id], lazy="selectin")
    requester = relationship("User", foreign_keys=[requested_by_id], lazy="selectin")
    approver = relationship("User", foreign_keys=[approved_by_id], lazy="selectin")
    lines = relationship("ReturnRequestLine", back_populates="return_request", cascade="all, delete-orphan", lazy="selectin")
    receipts = relationship("ReturnReceipt", back_populates="return_request", cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'partially_received', 'received', 'inspected', 'approved', 'rejected', 'cancelled')",
            name="chk_return_request_status",
        ),
        CheckConstraint(
            "request_status IN ('submitted', 'closed', 'cancelled')",
            name="chk_return_request_req_status",
        ),
        CheckConstraint(
            "receiving_status IN ('not_received', 'partially_received', 'received')",
            name="chk_return_request_recv_status",
        ),
        CheckConstraint(
            "inspection_status IN ('not_started', 'pending_inspection', 'in_quarantine', 'completed')",
            name="chk_return_request_insp_status",
        ),
        CheckConstraint(
            "financial_status IN ('pending', 'approved', 'rejected')",
            name="chk_return_request_fin_status",
        ),
    )


class ReturnRequestLine(Base):
    __tablename__ = "return_request_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    return_request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("return_requests.id", ondelete="CASCADE"),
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
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    original_batch_number = Column(String(100), nullable=True)

    requested_package_quantity = Column(Numeric(14, 4), nullable=False)
    requested_quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit")
    unit_price = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"))

    received_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    saleable_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    quarantine_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    damaged_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    credited_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")

    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    return_request = relationship("ReturnRequest", back_populates="lines")
    invoice_line = relationship("InvoiceLine")
    product = relationship("Product", lazy="selectin")
    batch = relationship("Batch", lazy="selectin")
    receipt_lines = relationship("ReturnReceiptLine", back_populates="return_request_line")

    __table_args__ = (
        CheckConstraint("requested_package_quantity > 0", name="chk_return_req_line_pkg_pos"),
        CheckConstraint("requested_quantity > 0", name="chk_return_req_line_qty_pos"),
        CheckConstraint("received_quantity >= 0", name="chk_return_req_line_recv_nonneg"),
        CheckConstraint("received_quantity <= requested_quantity", name="chk_return_req_line_recv_le_req"),
        CheckConstraint("saleable_quantity >= 0", name="chk_return_req_line_sale_nonneg"),
        CheckConstraint("quarantine_quantity >= 0", name="chk_return_req_line_quar_nonneg"),
        CheckConstraint("damaged_quantity >= 0", name="chk_return_req_line_dmg_nonneg"),
    )


class ReturnReceipt(Base):
    __tablename__ = "return_receipts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    receipt_number = Column(String(50), unique=True, nullable=False, index=True)
    return_request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("return_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    received_date = Column(Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    received_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    notes = Column(Text, nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    return_request = relationship("ReturnRequest", back_populates="receipts")
    warehouse = relationship("Warehouse", lazy="selectin")
    receiver = relationship("User", foreign_keys=[received_by_id], lazy="selectin")
    lines = relationship("ReturnReceiptLine", back_populates="receipt", cascade="all, delete-orphan", lazy="selectin")


class ReturnReceiptLine(Base):
    __tablename__ = "return_receipt_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    receipt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("return_receipts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    return_request_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("return_request_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    received_package_quantity = Column(Numeric(14, 4), nullable=False)
    received_quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit")

    # pending_inspection -> inspected (split across saleable/quarantine/damaged)
    inspection_status = Column(
        String(30),
        nullable=False,
        default="quarantine",
        server_default="quarantine",
        index=True,
    )
    saleable_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    quarantine_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    damaged_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")

    inspected_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    inspected_at = Column(DateTime(timezone=True), nullable=True)
    inspection_notes = Column(Text, nullable=True)

    receipt_movement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
    )
    disposition_movement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    receipt = relationship("ReturnReceipt", back_populates="lines")
    return_request_line = relationship("ReturnRequestLine", back_populates="receipt_lines")
    product = relationship("Product", lazy="selectin")
    batch = relationship("Batch", lazy="selectin")
    inspector = relationship("User", foreign_keys=[inspected_by_id], lazy="selectin")
    receipt_movement = relationship("StockMovement", foreign_keys=[receipt_movement_id])
    disposition_movement = relationship("StockMovement", foreign_keys=[disposition_movement_id])

    __table_args__ = (
        CheckConstraint("received_package_quantity > 0", name="chk_ret_rcpt_line_pkg_pos"),
        CheckConstraint("received_quantity > 0", name="chk_ret_rcpt_line_qty_pos"),
        CheckConstraint(
            "inspection_status IN ('pending_inspection', 'quarantine', 'saleable', 'damaged', 'partial')",
            name="chk_ret_rcpt_line_insp_status",
        ),
        CheckConstraint("saleable_quantity >= 0", name="chk_ret_rcpt_line_sale_nonneg"),
        CheckConstraint("quarantine_quantity >= 0", name="chk_ret_rcpt_line_quar_nonneg"),
        CheckConstraint("damaged_quantity >= 0", name="chk_ret_rcpt_line_dmg_nonneg"),
    )

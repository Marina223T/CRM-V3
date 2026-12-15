"""
Phase 2K — OCR Invoice Automation & Telegram Integration Models

Entities:
- InvoiceDocument: Intake document records (website/telegram), storage paths, file hashes, extracted header fields, review state.
- InvoiceDocumentLine: Extracted line items per document, linked product match, and manual corrections.
- OCRProcessingJob: Background OCR execution tracking, engine metadata, duration, error handling.
- InvoiceDocumentReviewLog: Complete audit trail for human review actions and field corrections.
- TelegramAccountLink: Secure single-use expiring token-based account linking for the Telegram bot.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Optional

from sqlalchemy import (
    BigInteger,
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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class InvoiceDocument(Base):
    """
    Uploaded invoice document record from website or Telegram bot.
    Never automatically creates financial transactions or alters inventory.
    """
    __tablename__ = "invoice_documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_number = Column(String(50), unique=True, nullable=False, index=True)

    # Secure storage outside public directory
    file_path = Column(String(500), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)  # SHA-256 for duplicate check
    mime_type = Column(String(100), nullable=False)
    page_count = Column(Integer, nullable=False, default=1)

    # Source: website or telegram
    source = Column(String(20), nullable=False, default="website", index=True)
    telegram_chat_id = Column(BigInteger, nullable=True)
    telegram_message_id = Column(Integer, nullable=True)

    # Processing & review status:
    # uploaded, queued, processing, extracted, needs_review, approved, rejected, failed
    status = Column(String(30), nullable=False, default="uploaded", index=True)
    direction = Column(String(20), nullable=True, index=True)  # 'sale' or 'purchase'

    # Canonical Header Information
    order_number = Column(String(100), nullable=True, index=True)
    supplier_id = Column(String(64), nullable=False, default="NAVIGEN_PHARM")
    supplier_name = Column(String(255), nullable=False, default="Navigen Pharm")
    supply_date = Column(Date, nullable=True, index=True)
    employee_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    employee_name = Column(String(255), nullable=True)
    whatsapp = Column(String(50), nullable=True)
    customer_name = Column(String(255), nullable=True)
    previous_account_balance = Column(Numeric(14, 2), nullable=True)
    current_account_balance = Column(Numeric(14, 2), nullable=True)

    # Legacy Extracted Header Information (retained for backward compatibility)
    extracted_invoice_number = Column(String(100), nullable=True, index=True)
    extracted_invoice_date = Column(Date, nullable=True)
    extracted_due_date = Column(Date, nullable=True)
    seller_name = Column(String(255), nullable=True)
    seller_tax_id = Column(String(50), nullable=True)
    buyer_name = Column(String(255), nullable=True)
    buyer_tax_id = Column(String(50), nullable=True)
    currency = Column(String(10), nullable=False, default="EGP")
    payment_terms = Column(String(100), nullable=True)
    purchase_order_ref = Column(String(100), nullable=True)

    # Extracted Totals
    subtotal = Column(Numeric(14, 2), nullable=True)
    discount_total = Column(Numeric(14, 2), nullable=True)
    taxable_amount = Column(Numeric(14, 2), nullable=True)
    tax_amount = Column(Numeric(14, 2), nullable=True)
    additional_charges = Column(Numeric(14, 2), nullable=True)
    total_amount = Column(Numeric(14, 2), nullable=True)
    amount_paid = Column(Numeric(14, 2), nullable=True)
    remaining_balance = Column(Numeric(14, 2), nullable=True)

    # Match Links & Review
    distributor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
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
    created_draft_invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    overall_confidence = Column(Numeric(5, 2), nullable=True)
    validation_errors = Column(JSONB, nullable=False, default=list)
    validation_warnings = Column(JSONB, nullable=False, default=list)
    field_confidences = Column(JSONB, nullable=False, default=dict)
    extra_fields = Column(JSONB, nullable=False, default=dict)
    raw_text = Column(Text, nullable=True)
    raw_extraction = Column(JSONB, nullable=True)
    rejection_reason = Column(Text, nullable=True)

    submitted_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reviewed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    # Atomic financial/stock posting tracking (Section 4)
    source_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    posting_key = Column(String(128), nullable=True, unique=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    lines = relationship("InvoiceDocumentLine", back_populates="document", cascade="all, delete-orphan", order_by="InvoiceDocumentLine.line_number")
    jobs = relationship("OCRProcessingJob", back_populates="document", cascade="all, delete-orphan", order_by="OCRProcessingJob.created_at.desc()")
    review_logs = relationship("InvoiceDocumentReviewLog", back_populates="document", cascade="all, delete-orphan", order_by="InvoiceDocumentReviewLog.created_at.desc()")
    submitted_by = relationship("User", foreign_keys=[submitted_by_id], lazy="selectin")
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id], lazy="selectin")
    posted_by = relationship("User", foreign_keys=[posted_by_id], lazy="selectin")
    employee = relationship("User", foreign_keys=[employee_id], lazy="selectin")
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    distributor_warehouse = relationship("DistributorWarehouse", foreign_keys=[distributor_warehouse_id], lazy="selectin")
    created_draft_invoice = relationship("Invoice", foreign_keys=[created_draft_invoice_id])

    @property
    def distributor_name(self) -> Optional[str]:
        return self.distributor.name if self.distributor else None

    @property
    def hco_name(self) -> Optional[str]:
        return self.hco.name if self.hco else None

    @property
    def warehouse_name(self) -> Optional[str]:
        return self.distributor_warehouse.name if self.distributor_warehouse else None

    @property
    def submitted_by_name(self) -> Optional[str]:
        return self.submitted_by.full_name if self.submitted_by else None

    @property
    def reviewed_by_name(self) -> Optional[str]:
        return self.reviewed_by.full_name if self.reviewed_by else None

    @property
    def field_sources(self) -> Dict[str, str]:
        ef = self.extra_fields or {}
        sources: Dict[str, str] = {}
        if self.previous_account_balance is not None:
            sources["previous_account_balance"] = (
                "derived" if ef.get("previous_account_balance_derived") else "read"
            )
        if self.supply_date is not None:
            sources["supply_date"] = (
                "inferred"
                if (ef.get("supply_date_year_inferred") or ef.get("invoice_date_year_inferred"))
                else "read"
            )
        if self.extracted_invoice_date is not None:
            sources["extracted_invoice_date"] = (
                "inferred" if ef.get("invoice_date_year_inferred") else "read"
            )
        return sources


class InvoiceDocumentLine(Base):
    """
    Identified line items from OCR extraction.
    """
    __tablename__ = "invoice_document_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number = Column(Integer, nullable=False)

    description = Column(String(500), nullable=True)
    product_name = Column(String(500), nullable=True)
    product_code = Column(String(100), nullable=True)

    # Product matching against existing product catalog
    matched_product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    match_confidence = Column(Numeric(5, 2), nullable=True)

    batch_number = Column(String(100), nullable=True)
    expiry_date = Column(Date, nullable=True)
    location = Column(String(100), nullable=True)

    quantity = Column(Numeric(14, 4), nullable=True)
    unit_of_measure = Column(String(50), nullable=True)
    unit_price = Column(Numeric(14, 4), nullable=True)
    discount = Column(Numeric(14, 2), nullable=True, default=Decimal("0.00"))
    discount_percent = Column(Numeric(5, 2), nullable=True)
    discount_value = Column(Numeric(14, 2), nullable=True)
    discount_type = Column(String(20), nullable=True)
    tax_rate = Column(Numeric(5, 2), nullable=True)
    tax_amount = Column(Numeric(14, 2), nullable=True)
    line_subtotal = Column(Numeric(14, 2), nullable=True)
    line_total = Column(Numeric(14, 2), nullable=True)

    line_confidence = Column(Numeric(5, 2), nullable=True)
    extra_fields = Column(JSONB, nullable=False, default=dict)
    is_manually_corrected = Column(Boolean, nullable=False, default=False)

    # Relationship
    document = relationship("InvoiceDocument", back_populates="lines")
    matched_product = relationship("Product", foreign_keys=[matched_product_id], lazy="selectin")

    @property
    def matched_product_name(self) -> Optional[str]:
        return self.matched_product.name if self.matched_product else None

    @property
    def field_sources(self) -> Dict[str, str]:
        ef = self.extra_fields or {}
        sources: Dict[str, str] = {}
        if self.expiry_date is not None:
            sources["expiry_date"] = "inferred" if ef.get("expiry_date_year_inferred") else "read"
        return sources


class OCRProcessingJob(Base):
    """
    Asynchronous OCR execution job tracking.
    """
    __tablename__ = "ocr_processing_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # job_status: pending, running, completed, failed, interrupted
    job_status = Column(String(30), nullable=False, default="pending", index=True)
    ocr_engine = Column(String(50), nullable=False, default="tesseract+pypdf")
    attempt_number = Column(Integer, nullable=False, default=1)
    error_message = Column(Text, nullable=True)
    execution_time_ms = Column(Integer, nullable=True)

    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    document = relationship("InvoiceDocument", back_populates="jobs")


class InvoiceDocumentReviewLog(Base):
    """
    Immutable audit log of all human review actions and corrections.
    """
    __tablename__ = "invoice_document_review_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoice_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action = Column(String(50), nullable=False)  # uploaded, corrected, approved, rejected, retried, draft_created
    field_name = Column(String(100), nullable=True)
    previous_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    document = relationship("InvoiceDocument", back_populates="review_logs")
    actor = relationship("User", foreign_keys=[actor_id], lazy="selectin")

    @property
    def actor_name(self) -> Optional[str]:
        return self.actor.full_name if self.actor else None


class TelegramAccountLink(Base):
    """
    Secure expiring token verification mechanism for Telegram bot account linking.
    """
    __tablename__ = "telegram_account_links"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    telegram_user_id = Column(BigInteger, unique=True, nullable=True, index=True)
    telegram_username = Column(String(100), nullable=True)

    linking_token = Column(String(64), unique=True, nullable=True, index=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    is_verified = Column(Boolean, nullable=False, default=False)
    linked_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    user = relationship("User")

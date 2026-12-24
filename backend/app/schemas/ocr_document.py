"""
Phase 2K — OCR Invoice Automation Schemas
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class InvoiceDocumentLineResponse(BaseModel):
    id: uuid.UUID
    line_number: int
    description: Optional[str] = None
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    product_id: Optional[uuid.UUID] = None
    matched_product_id: Optional[uuid.UUID] = None
    matched_product_name: Optional[str] = None
    match_confidence: Optional[Decimal] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    location: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_of_measure: Optional[str] = None
    unit_price: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    discount_value: Optional[Decimal] = None
    discount_type: Optional[str] = None
    tax_rate: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    line_subtotal: Optional[Decimal] = None
    line_total: Optional[Decimal] = None
    line_confidence: Optional[Decimal] = None
    discount_percent: Optional[Decimal] = None
    extra_fields: Dict[str, Any] = {}
    field_sources: Dict[str, str] = {}
    is_manually_corrected: bool = False

    class Config:
        from_attributes = True


class InvoiceDocumentLineUpdate(BaseModel):
    id: Optional[uuid.UUID] = None
    description: Optional[str] = None
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    product_id: Optional[uuid.UUID] = None
    matched_product_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    location: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_of_measure: Optional[str] = None
    unit_price: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    discount_value: Optional[Decimal] = None
    discount_type: Optional[str] = None
    tax_amount: Optional[Decimal] = None
    line_total: Optional[Decimal] = None

    @model_validator(mode="before")
    @classmethod
    def _validate_discount_type_consistency(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        dtype = data.get("discount_type")
        if dtype is not None:
            if isinstance(dtype, str):
                dtype_norm = dtype.strip().lower()
                if dtype_norm == "":
                    dtype = None
                elif dtype_norm not in ("percentage", "fixed", "none"):
                    raise ValueError(
                        f"Invalid discount_type '{dtype}'. Must be 'percentage', 'fixed', or 'none'."
                    )
                else:
                    dtype = dtype_norm
                data["discount_type"] = dtype
            else:
                raise ValueError("discount_type must be a string ('percentage', 'fixed', or 'none').")

        for key in ("discount_value", "discount"):
            raw = data.get(key)
            if isinstance(raw, str) and "%" in raw:
                if dtype == "fixed":
                    raise ValueError(
                        "Percentage string cannot be saved as a fixed EGP monetary discount."
                    )
                if dtype is None:
                    data["discount_type"] = "percentage"
                    dtype = "percentage"
        return data

    @field_validator("discount", "discount_value", mode="before")
    @classmethod
    def _sanitize_discount_input(cls, v: Any) -> Optional[Decimal]:
        if v is None or v == "":
            return None
        if isinstance(v, (int, float, Decimal)):
            d = Decimal(str(v))
            if d < Decimal("0"):
                raise ValueError("Discount cannot be negative.")
            return d
        if isinstance(v, str):
            cleaned = re.sub(r"[\-\u2014\u2013?\u061f|\s%]", "", v)
            cleaned = re.sub(r"[^\d.]", "", cleaned)
            if cleaned.count(".") > 1:
                parts = cleaned.split(".")
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
            if not cleaned or cleaned == ".":
                return None
            d = Decimal(cleaned)
            if d < Decimal("0"):
                raise ValueError("Discount cannot be negative.")
            return d
        return v

    @model_validator(mode="after")
    def _validate_discount_range(self) -> "InvoiceDocumentLineUpdate":
        if self.discount_type == "percentage" and self.discount_value is not None:
            if self.discount_value > Decimal("100"):
                raise ValueError("Percentage discount cannot exceed 100%.")
        return self


class InvoiceDocumentReviewLogResponse(BaseModel):
    id: uuid.UUID
    action: str
    field_name: Optional[str] = None
    previous_value: Optional[str] = None
    new_value: Optional[str] = None
    notes: Optional[str] = None
    actor_id: uuid.UUID
    actor_name: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class OCRProcessingJobResponse(BaseModel):
    id: uuid.UUID
    job_status: str
    ocr_engine: str
    attempt_number: int
    error_message: Optional[str] = None
    execution_time_ms: Optional[int] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class InvoiceDocumentResponse(BaseModel):
    id: uuid.UUID
    document_number: str
    original_filename: str
    file_size_bytes: int
    mime_type: str
    page_count: int
    source: str
    status: str
    direction: Optional[str] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    posted_at: Optional[datetime] = None
    posted_by_id: Optional[uuid.UUID] = None
    posting_key: Optional[str] = None
    order_number: Optional[str] = None
    supplier_id: str = "NAVIGEN_PHARM"
    supplier_name: str = "Navigen Pharm"
    supply_date: Optional[date] = None
    employee_id: Optional[uuid.UUID] = None
    employee_name: Optional[str] = None
    whatsapp: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    distributor_warehouse_id: Optional[uuid.UUID] = None
    warehouse_name: Optional[str] = None
    customer_name: Optional[str] = None
    previous_account_balance: Optional[Decimal] = None
    current_account_balance: Optional[Decimal] = None
    extracted_invoice_number: Optional[str] = None
    extracted_invoice_date: Optional[date] = None
    extracted_due_date: Optional[date] = None
    seller_name: Optional[str] = None
    seller_tax_id: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_tax_id: Optional[str] = None
    currency: str = "EGP"
    payment_terms: Optional[str] = None
    purchase_order_ref: Optional[str] = None
    subtotal: Optional[Decimal] = None
    discount_total: Optional[Decimal] = None
    taxable_amount: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    additional_charges: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None
    amount_paid: Optional[Decimal] = None
    remaining_balance: Optional[Decimal] = None
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    created_draft_invoice_id: Optional[uuid.UUID] = None
    created_draft_invoice_status: Optional[str] = None
    overall_confidence: Optional[Decimal] = None
    validation_errors: List[str] = []
    validation_warnings: List[str] = []
    field_confidences: Dict[str, float] = {}
    extra_fields: Dict[str, Any] = {}
    field_sources: Dict[str, str] = {}
    rejection_reason: Optional[str] = None
    submitted_by_id: uuid.UUID
    submitted_by_name: Optional[str] = None
    reviewed_by_id: Optional[uuid.UUID] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class InvoiceDocumentDetailResponse(InvoiceDocumentResponse):
    raw_text: Optional[str] = None
    raw_extraction: Optional[Dict[str, Any]] = None
    lines: List[InvoiceDocumentLineResponse] = []
    jobs: List[OCRProcessingJobResponse] = []
    review_logs: List[InvoiceDocumentReviewLogResponse] = []
    approval_validation: Optional[Dict[str, Any]] = None


class InvoiceDocumentReviewRequest(BaseModel):
    action: str = Field(..., description="approve, reject, correct, retry")
    rejection_reason: Optional[str] = None
    updates: Optional[Dict[str, Any]] = None


class CreateDraftInvoiceRequest(BaseModel):
    distributor_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    distributor_warehouse_id: Optional[uuid.UUID] = None
    order_id: Optional[uuid.UUID] = None


class ConfirmOcrInvoiceRequest(BaseModel):
    updates: Optional[Dict[str, Any]] = None


class ConfirmOcrInvoiceResponse(BaseModel):
    status: str
    already_created: bool = False
    invoice_id: uuid.UUID
    invoice_number: str
    invoice_status: str
    document_id: uuid.UUID
    document_status: str
    message: str

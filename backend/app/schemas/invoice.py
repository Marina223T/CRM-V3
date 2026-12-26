import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


# ─── Uninvoiced Delivery Items ────────────────────────────────────────────────

class UninvoicedDeliveryItem(BaseModel):
    dispatch_line_id: uuid.UUID
    dispatch_code: str
    dispatch_date: datetime
    order_id: uuid.UUID
    order_code: str
    order_line_id: uuid.UUID
    distributor_id: uuid.UUID
    distributor_name: str
    product_id: uuid.UUID
    product_name: str
    product_code: str
    packaging_id: Optional[uuid.UUID] = None
    package_type: Optional[str] = None
    delivered_quantity: Decimal
    already_invoiced_quantity: Decimal
    remaining_invoicable_quantity: Decimal
    base_unit: str
    agreed_unit_price: Decimal


# ─── Invoice Lines ────────────────────────────────────────────────────────────

class InvoiceLineCreate(BaseModel):
    order_line_id: uuid.UUID
    invoiced_package_quantity: Decimal = Field(..., gt=0, description="Package quantity to invoice")
    line_discount: Optional[Decimal] = Field(Decimal("0.00"), ge=0)
    tax_rate: Optional[Decimal] = Field(Decimal("0.00"), ge=0, description="Tax rate percentage (e.g. 14 for 14%), defaults to 0")


class InvoiceLineResponse(BaseModel):
    id: uuid.UUID
    order_line_id: Optional[uuid.UUID] = None
    product_id: Optional[uuid.UUID] = None
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    packaging_id: Optional[uuid.UUID] = None
    package_type: Optional[str] = None
    invoiced_package_quantity: Decimal
    invoiced_quantity: Decimal
    base_unit: str
    unit_price: Decimal
    line_subtotal: Decimal
    line_discount: Decimal
    discount_value: Optional[Decimal] = None
    discount_type: Optional[str] = None
    tax_amount: Decimal
    line_total: Decimal
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    location: Optional[str] = None
    credited_quantity: Decimal
    credited_amount: Decimal
    remaining_creditable_quantity: Decimal
    remaining_creditable_amount: Decimal
    created_at: datetime


# ─── Invoices ─────────────────────────────────────────────────────────────────

class InvoiceDraftCreate(BaseModel):
    order_id: uuid.UUID
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    order_number: Optional[str] = Field(None, max_length=100)
    source_warehouse_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[InvoiceLineCreate] = Field(..., min_length=1)


class InvoiceDraftUpdate(BaseModel):
    invoice_number: Optional[str] = None
    supplier_invoice_number: Optional[str] = None
    issue_date: Optional[date] = None
    supply_date: Optional[date] = None
    order_number: Optional[str] = None
    employee_id: Optional[uuid.UUID] = None
    employee_name: Optional[str] = None
    whatsapp: Optional[str] = None
    customer_name: Optional[str] = None
    previous_account_balance: Optional[Decimal] = None
    current_account_balance: Optional[Decimal] = None
    due_date: Optional[date] = None
    notes: Optional[str] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    lines: Optional[List[InvoiceLineCreate]] = None


class InvoiceIssueRequest(BaseModel):
    source_warehouse_id: Optional[uuid.UUID] = None


class InvoiceVoidRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=1000)


class InvoiceResponse(BaseModel):
    id: uuid.UUID
    invoice_number: str
    supplier_invoice_number: Optional[str] = None
    order_number: Optional[str] = None
    supplier_id: str = "NAVIGEN_PHARM"
    supplier_name: str = "Navigen Pharm"
    supply_date: Optional[date] = None
    employee_id: Optional[uuid.UUID] = None
    employee_name: Optional[str] = None
    whatsapp: Optional[str] = None
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    distributor_name_ar: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    distributor_warehouse_id: Optional[uuid.UUID] = None
    warehouse_name: Optional[str] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    source_warehouse_name: Optional[str] = None
    customer_name: Optional[str] = None
    previous_account_balance: Optional[Decimal] = None
    current_account_balance: Optional[Decimal] = None
    source_ocr_document_id: Optional[uuid.UUID] = None
    order_id: Optional[uuid.UUID] = None
    order_code: Optional[str] = None
    issue_date: date
    due_date: Optional[date] = None
    effective_due_date: Optional[date] = None
    currency: str
    status: str
    subtotal: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    credited_amount: Decimal
    remaining_receivable: Decimal
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    issued_by_id: Optional[uuid.UUID] = None
    issued_by_name: Optional[str] = None
    issued_at: Optional[datetime] = None
    voided_by_id: Optional[uuid.UUID] = None
    voided_by_name: Optional[str] = None
    voided_at: Optional[datetime] = None
    void_reason: Optional[str] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    lines: List[InvoiceLineResponse] = []


class InvoiceListResponse(BaseModel):
    items: List[InvoiceResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Credit Notes ─────────────────────────────────────────────────────────────

class CreditNoteLineCreate(BaseModel):
    invoice_line_id: uuid.UUID
    credited_package_quantity: Decimal = Field(..., gt=0, description="Package quantity to credit")
    reason: Optional[str] = None


class CreditNoteCreate(BaseModel):
    invoice_id: uuid.UUID
    issue_date: Optional[date] = None
    reason: str = Field(..., min_length=2, max_length=1000)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[CreditNoteLineCreate] = Field(..., min_length=1)


class CreditNoteLineResponse(BaseModel):
    id: uuid.UUID
    invoice_line_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    credited_package_quantity: Decimal
    credited_quantity: Decimal
    base_unit: str
    unit_price: Decimal
    line_subtotal: Decimal
    tax_amount: Decimal
    line_total: Decimal
    reason: Optional[str] = None
    created_at: datetime


class CreditNoteRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=2, max_length=1000)


class CreditNoteResponse(BaseModel):
    id: uuid.UUID
    credit_note_number: str
    invoice_id: uuid.UUID
    invoice_number: Optional[str] = None
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    customer_name: Optional[str] = None
    customer_type: Optional[str] = None
    issue_date: date
    currency: str
    status: str
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    reason: str
    notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    approved_by_id: Optional[uuid.UUID] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    idempotency_key: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    lines: List[CreditNoteLineResponse] = []


class CreditNoteListResponse(BaseModel):
    items: List[CreditNoteResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Accounts Receivable & Aging ──────────────────────────────────────────────

class DistributorReceivableSummary(BaseModel):
    distributor_id: uuid.UUID
    distributor_name: str
    distributor_code: str
    counterparty_id: Optional[uuid.UUID] = None
    counterparty_type: str = "distributor"
    total_invoiced_egp: Decimal
    total_credited_egp: Decimal
    net_receivable_egp: Decimal
    total_invoices_count: int
    outstanding_invoices_count: int
    overdue_invoices_count: int
    current_bucket_egp: Decimal  # 0-30 days
    bucket_31_60_egp: Decimal
    bucket_61_90_egp: Decimal
    bucket_over_90_egp: Decimal


class InvoiceAgingSummary(BaseModel):
    total_receivable_egp: Decimal
    total_outstanding_invoices: int
    total_overdue_invoices: int
    aging_current_egp: Decimal  # 0-30 days
    aging_31_60_egp: Decimal
    aging_61_90_egp: Decimal
    aging_over_90_egp: Decimal
    distributors: List[DistributorReceivableSummary] = []


class InvoiceSummaryKPIs(BaseModel):
    total_invoices_count: int
    draft_invoices_count: int
    issued_invoices_count: int
    partially_credited_count: int
    fully_credited_count: int
    voided_invoices_count: int
    total_invoiced_value_egp: Decimal
    total_credited_value_egp: Decimal
    net_receivable_egp: Decimal
    overdue_receivable_egp: Decimal


class CreditNoteSummaryResponse(BaseModel):
    total_count: int = 0
    pending_count: int = 0
    approved_count: int = 0
    rejected_count: int = 0
    voided_count: int = 0
    total_credited_amount: Decimal = Decimal("0.00")

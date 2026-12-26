"""
Phase 2H — Cash In Pydantic Schemas

All financial amounts use Decimal. Backend calculations are authoritative.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ─── Allocation Line (input) ──────────────────────────────────────────────────

class AllocationLineCreate(BaseModel):
    invoice_id: uuid.UUID
    allocated_amount: Decimal = Field(..., gt=Decimal("0"), description="Amount to allocate to this invoice")


# ─── Cash Receipt Create (input) ──────────────────────────────────────────────

class CashReceiptCreate(BaseModel):
    distributor_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    receipt_date: date
    amount: Decimal = Field(..., gt=Decimal("0"), description="Total cash amount collected")
    allocations: Optional[List[AllocationLineCreate]] = Field(
        default=None,
        description="Optional manual allocations; omit for automatic FIFO allocation on account",
    )
    auto_allocate_fifo: bool = Field(
        default=True,
        description="Automatically allocate to oldest open invoices (FIFO) when allocations are omitted",
    )
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None

    @model_validator(mode="after")
    def validate_counterparty(self):
        if bool(self.distributor_id) == bool(self.hco_id):
            raise ValueError("Exactly one of distributor_id or hco_id must be provided.")
        return self

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v: Decimal) -> Decimal:
        if v <= Decimal("0"):
            raise ValueError("Receipt amount must be positive.")
        return v


# ─── Cash Receipt Void Request ────────────────────────────────────────────────

class CashReceiptVoidRequest(BaseModel):
    reason: str = Field(..., min_length=3, description="Mandatory audit reason for voiding the receipt")


# ─── Allocation Response ──────────────────────────────────────────────────────

class AllocationLineResponse(BaseModel):
    id: uuid.UUID
    receipt_id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: Optional[str] = None
    order_number: Optional[str] = None
    distributor_id: Optional[uuid.UUID] = None
    allocated_amount: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


# ─── Cash Receipt Response ────────────────────────────────────────────────────

class CashReceiptResponse(BaseModel):
    id: uuid.UUID
    receipt_number: str
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    receipt_date: date
    currency: str
    amount: Decimal
    unallocated_amount: Decimal
    status: str
    notes: Optional[str] = None
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    voided_by_id: Optional[uuid.UUID] = None
    voided_by_name: Optional[str] = None
    voided_at: Optional[datetime] = None
    void_reason: Optional[str] = None
    idempotency_key: Optional[str] = None
    allocations: List[AllocationLineResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ─── Cash Receipt List Response ───────────────────────────────────────────────

class CashReceiptListResponse(BaseModel):
    items: List[CashReceiptResponse]
    total: int
    page: int
    page_size: int


# ─── Dashboard KPIs ───────────────────────────────────────────────────────────

class CashInKPIResponse(BaseModel):
    """
    Real database-backed KPIs. Never invented or mocked.
    collection_rate = (total_collected / total_invoiced) * 100 if total_invoiced > 0 else 0.
    """
    total_collected: Decimal
    receipt_count: int
    outstanding_receivables: Decimal
    credit_balance: Decimal = Decimal("0.00")
    net_receivables: Decimal = Decimal("0.00")
    overdue_receivables: Decimal
    collection_rate: Decimal  # Percentage: 0.00 – 100.00
    period_start: Optional[date] = None
    period_end: Optional[date] = None


# ─── Collection Trend Point ───────────────────────────────────────────────────

class CollectionTrendPoint(BaseModel):
    period_label: str         # "2026-11" (monthly) or "2026-11-01" (daily)
    total_collected: Decimal
    receipt_count: int


class CollectionTrendResponse(BaseModel):
    granularity: str          # "daily" or "monthly"
    points: List[CollectionTrendPoint]


# ─── Distributor AR Summary ───────────────────────────────────────────────────

class DistributorARSummary(BaseModel):
    distributor_id: uuid.UUID
    distributor_name: str
    counterparty_id: Optional[uuid.UUID] = None
    counterparty_type: str = "distributor"
    eligible_invoices_count: int = 0
    total_invoiced: Decimal
    total_credited: Decimal
    total_paid: Decimal
    outstanding: Decimal
    credit_balance: Decimal = Decimal("0.00")
    net_balance: Decimal = Decimal("0.00")
    overdue: Decimal
    grace_period_days: Optional[int] = None
    receipt_count: int


class DistributorARListResponse(BaseModel):
    items: List[DistributorARSummary]
    total: int

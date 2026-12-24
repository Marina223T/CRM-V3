"""
Phase 2D — Visits & Doctor Samples Pydantic schemas.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ─── Visit Schemas ────────────────────────────────────────────────────────────

class VisitProductItem(BaseModel):
    product_id: uuid.UUID
    reaction: Optional[str] = None  # interested / neutral / not_interested


class VisitCreate(BaseModel):
    hcp_id: uuid.UUID
    hco_id: Optional[uuid.UUID] = None
    rep_id: uuid.UUID
    planned_date: datetime
    purpose: Optional[str] = None
    notes: Optional[str] = None
    products: List[VisitProductItem] = Field(default_factory=list)
    next_visit_date: Optional[datetime] = None
    is_double_visit: bool = False
    joint_rep_id: Optional[uuid.UUID] = None
    plan_item_id: Optional[uuid.UUID] = None
    cap_override_reason: Optional[str] = Field(None, max_length=500)


class VisitUpdate(BaseModel):
    planned_date: Optional[datetime] = None
    purpose: Optional[str] = None
    notes: Optional[str] = None
    next_visit_date: Optional[datetime] = None
    hco_id: Optional[uuid.UUID] = None
    products: Optional[List[VisitProductItem]] = None
    is_double_visit: Optional[bool] = None
    joint_rep_id: Optional[uuid.UUID] = None


class VisitCompleteRequest(BaseModel):
    actual_date: datetime
    reaction: Optional[str] = None           # interested / neutral / not_interested
    reaction_notes: Optional[str] = None
    notes: Optional[str] = None
    outcome: Optional[str] = None
    next_visit_date: Optional[datetime] = None
    gps_verified: bool = False  # Ignored by server; verdict is computed server-side
    captured_latitude: Optional[Decimal] = None
    captured_longitude: Optional[Decimal] = None
    captured_accuracy: Optional[Decimal] = None
    gps_captured_at: Optional[datetime] = None
    is_mock: Optional[bool] = None
    location_status: Optional[str] = None
    presentation_image_key: Optional[str] = None
    joint_visit_status: Optional[str] = None  # Accepted / Rejected
    cap_override_reason: Optional[str] = Field(None, max_length=500)


class VisitCancelRequest(BaseModel):
    cancellation_reason: str = Field(..., min_length=1)


class VisitNotVisitedRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


class VisitRescheduleRequest(BaseModel):
    new_planned_date: datetime
    reason: str = Field(..., min_length=1, max_length=1000)


class JointVisitRespondRequest(BaseModel):
    decision: Literal["Accepted", "Rejected"]
    note: Optional[str] = Field(None, max_length=1000)


class VisitProductResponse(BaseModel):
    product_id: str
    product_name: Optional[str] = None
    product_name_ar: Optional[str] = None
    reaction: Optional[str] = None

    model_config = {"from_attributes": True}


class VisitResponse(BaseModel):
    id: str
    visit_code: str
    hcp_id: str
    hcp_name: Optional[str] = None
    hcp_name_ar: Optional[str] = None
    hco_id: Optional[str] = None
    hco_name: Optional[str] = None
    rep_id: str
    rep_name: Optional[str] = None
    planned_date: datetime
    plan_item_id: Optional[str] = None
    is_unplanned: bool = True
    actual_date: Optional[datetime] = None
    next_visit_date: Optional[datetime] = None
    status: str
    purpose: Optional[str] = None
    reaction: Optional[str] = None
    reaction_notes: Optional[str] = None
    notes: Optional[str] = None
    outcome: Optional[str] = None
    gps_verified: bool
    captured_latitude: Optional[Decimal] = None
    captured_longitude: Optional[Decimal] = None
    captured_accuracy: Optional[Decimal] = None
    gps_captured_at: Optional[datetime] = None
    server_received_at: Optional[datetime] = None
    gps_is_mock: Optional[bool] = None
    gps_distance_m: Optional[Decimal] = None
    gps_verdict: str = "unverifiable"
    gps_flags: List[Dict[str, Any]] = Field(default_factory=list)
    location_status: Optional[str] = None
    is_double_visit: bool
    joint_rep_id: Optional[str] = None
    joint_rep_name: Optional[str] = None
    joint_visit_status: Optional[str] = None
    presentation_image_key: Optional[str] = None
    samples_quantity: Decimal
    cancellation_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    not_visited_reason: Optional[str] = None
    not_visited_at: Optional[datetime] = None
    original_planned_date: Optional[datetime] = None
    rescheduled_to_date: Optional[datetime] = None
    rescheduled_at: Optional[datetime] = None
    reschedule_reason: Optional[str] = None
    reschedule_history: List[Dict[str, Any]] = Field(default_factory=list)
    cap_override_by_id: Optional[str] = None
    cap_override_by_name: Optional[str] = None
    cap_override_at: Optional[datetime] = None
    cap_override_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    products: List[VisitProductResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class VisitListResponse(BaseModel):
    items: List[VisitResponse]
    total: int
    page: int
    page_size: int


class VisitStatsResponse(BaseModel):
    total_visits: int
    completed_count: int
    scheduled_count: int
    cancelled_count: int
    completed_this_month: int
    scheduled_ahead: int
    missing_gps_or_checkin: int
    gps_verified_count: int


# ─── Sample Transaction Schemas ───────────────────────────────────────────────

class SampleDistributeRequest(BaseModel):
    hcp_id: uuid.UUID
    product_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    rep_id: Optional[uuid.UUID] = None
    batch_id: Optional[uuid.UUID] = None
    packaging_id: Optional[uuid.UUID] = None
    package_quantity: Decimal = Field(..., gt=0)
    visit_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None

    @field_validator("package_quantity")
    @classmethod
    def qty_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("package_quantity must be positive")
        return v


class SampleReverseRequest(BaseModel):
    reason: str = Field(..., min_length=1)


class SampleTransactionResponse(BaseModel):
    id: str
    transaction_code: str
    hcp_id: str
    hcp_name: Optional[str] = None
    product_id: str
    product_name: Optional[str] = None
    product_name_ar: Optional[str] = None
    batch_id: Optional[str] = None
    batch_number: Optional[str] = None
    batch_expiry: Optional[str] = None
    warehouse_id: Optional[str] = None
    warehouse_name: Optional[str] = None
    issued_by_id: str
    issued_by_name: Optional[str] = None
    visit_id: Optional[str] = None
    packaging_id: Optional[str] = None
    package_quantity: Decimal
    quantity: Decimal
    base_unit: str
    stock_movement_id: Optional[str] = None
    is_reversed: bool
    reversal_transaction_id: Optional[str] = None
    reversed_transaction_id: Optional[str] = None
    quota_policy_id: Optional[str] = None
    notes: Optional[str] = None
    transaction_date: datetime
    created_at: datetime

    model_config = {"from_attributes": True}


class SampleListResponse(BaseModel):
    items: List[SampleTransactionResponse]
    total: int
    page: int
    page_size: int


# ─── Quota Policy Schemas ─────────────────────────────────────────────────────

class QuotaPolicyCreate(BaseModel):
    hcp_id: uuid.UUID
    product_id: uuid.UUID
    allowed_quantity: Decimal = Field(..., gt=0)
    base_unit: str = "unit"
    period_type: str = "monthly"   # monthly / quarterly / semiannual / annual / custom
    period_start: datetime
    period_end: Optional[datetime] = None
    notes: Optional[str] = None

    @field_validator("period_type")
    @classmethod
    def validate_period_type(cls, v: str) -> str:
        valid = {"monthly", "quarterly", "semiannual", "annual", "custom"}
        if v not in valid:
            raise ValueError(f"period_type must be one of {valid}")
        return v


class QuotaPolicyUpdate(BaseModel):
    allowed_quantity: Optional[Decimal] = None
    period_type: Optional[str] = None
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class QuotaPolicyResponse(BaseModel):
    id: str
    hcp_id: str
    hcp_name: Optional[str] = None
    product_id: str
    product_name: Optional[str] = None
    allowed_quantity: Decimal
    base_unit: str
    period_type: str
    period_start: datetime
    period_end: Optional[datetime] = None
    status: str
    version: int
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    # Computed fields
    consumed_quantity: Decimal = Decimal("0")
    remaining_quantity: Decimal = Decimal("0")
    consumed_pct: int = 0

    model_config = {"from_attributes": True}


class QuotaPolicyListResponse(BaseModel):
    items: List[QuotaPolicyResponse]
    total: int


class QuotaStatusResponse(BaseModel):
    hcp_id: str
    product_id: str
    has_policy: bool
    allowed_quantity: Decimal
    consumed_quantity: Decimal
    remaining_quantity: Decimal
    consumed_pct: int
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    period_type: Optional[str] = None

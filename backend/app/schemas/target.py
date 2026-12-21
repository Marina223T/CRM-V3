"""
Phase 2I — Targets & Performance Management Schemas
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

CAIRO_TZ = ZoneInfo("Africa/Cairo")


def _normalize_cairo_period(v: datetime, *, is_end: bool = False) -> datetime:
    """Normalize target period boundaries to Africa/Cairo (00:00 start / 23:59:59 end)."""
    if v.tzinfo is None:
        return v.replace(tzinfo=CAIRO_TZ)
    offset = v.utcoffset()
    if offset is not None and offset.total_seconds() == 0:
        if not is_end and (v.hour, v.minute, v.second) == (0, 0, 0):
            return v.replace(tzinfo=CAIRO_TZ)
        if is_end and (v.hour, v.minute, v.second) == (23, 59, 59):
            return v.replace(tzinfo=CAIRO_TZ)
    return v.astimezone(CAIRO_TZ)


# ---------------------------------------------------------------------------
# Enums (string literals — avoids PostgreSQL ENUM sync issues)
# ---------------------------------------------------------------------------

TARGET_TYPES = ("sales_value", "sales_quantity", "sellout_quantity", "visit_count", "sample_quantity", "collection_value")
SCOPE_TYPES = ("company", "bum", "territory", "flm_team", "rep", "distributor")
UUID_SCOPE_TYPES = ("bum", "territory", "flm_team", "rep", "distributor")
PERIOD_TYPES = ("monthly", "quarterly", "yearly", "custom")
TARGET_STATUSES = ("active", "inactive", "archived")


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class TargetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    target_type: str
    scope_type: str
    scope_id: Optional[str] = None  # UUID
    product_id: Optional[uuid.UUID] = None
    period_type: str
    period_start: datetime
    period_end: datetime
    target_value: Decimal = Field(..., gt=0)
    unit_price: Optional[Decimal] = Field(None, gt=0)
    target_monetary_value: Optional[Decimal] = Field(None, gt=0)
    notes: Optional[str] = None

    @field_validator("target_type")
    @classmethod
    def validate_target_type(cls, v: str) -> str:
        if v not in TARGET_TYPES:
            raise ValueError(f"target_type must be one of {TARGET_TYPES}")
        return v

    @field_validator("scope_type")
    @classmethod
    def validate_scope_type(cls, v: str) -> str:
        if v not in SCOPE_TYPES:
            raise ValueError(f"scope_type must be one of {SCOPE_TYPES}")
        return v

    @field_validator("period_type")
    @classmethod
    def validate_period_type(cls, v: str) -> str:
        if v not in PERIOD_TYPES:
            raise ValueError(f"period_type must be one of {PERIOD_TYPES}")
        return v

    @field_validator("period_start")
    @classmethod
    def normalize_period_start(cls, v: datetime) -> datetime:
        return _normalize_cairo_period(v, is_end=False)

    @field_validator("period_end")
    @classmethod
    def normalize_period_end(cls, v: datetime) -> datetime:
        return _normalize_cairo_period(v, is_end=True)

    @model_validator(mode="after")
    def validate_scope_and_period(self) -> "TargetCreate":
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start.")
        if self.scope_type == "company":
            self.scope_id = None
        elif self.scope_type in UUID_SCOPE_TYPES:
            raw = (self.scope_id or "").strip()
            if not raw:
                raise ValueError(f"scope_id is required for scope_type '{self.scope_type}'.")
            try:
                self.scope_id = str(uuid.UUID(raw))
            except ValueError as exc:
                raise ValueError(
                    f"scope_id must be a valid UUID for scope_type '{self.scope_type}'."
                ) from exc
        return self


class TargetUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    target_value: Optional[Decimal] = Field(None, gt=0)
    unit_price: Optional[Decimal] = Field(None, gt=0)
    scope_type: Optional[str] = None
    scope_id: Optional[str] = None
    product_id: Optional[uuid.UUID] = None
    period_type: Optional[str] = None
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    status: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("period_start")
    @classmethod
    def normalize_period_start(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _normalize_cairo_period(v, is_end=False) if v is not None else None

    @field_validator("period_end")
    @classmethod
    def normalize_period_end(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _normalize_cairo_period(v, is_end=True) if v is not None else None

    @field_validator("scope_type")
    @classmethod
    def validate_scope_type(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in SCOPE_TYPES:
            raise ValueError(f"scope_type must be one of {SCOPE_TYPES}")
        return v

    @field_validator("period_type")
    @classmethod
    def validate_period_type(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in PERIOD_TYPES:
            raise ValueError(f"period_type must be one of {PERIOD_TYPES}")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in TARGET_STATUSES:
            raise ValueError(f"status must be one of {TARGET_STATUSES}")
        return v


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class ScopeInfo(BaseModel):
    scope_type: str
    scope_id: Optional[str]
    scope_name: Optional[str]  # resolved display name


class TargetResponse(BaseModel):
    id: uuid.UUID
    name: str
    name_ar: Optional[str]
    target_type: str
    scope_type: str
    scope_id: Optional[str]
    scope_name: Optional[str]
    product_id: Optional[uuid.UUID]
    product_name: Optional[str]
    period_type: str
    period_start: datetime
    period_end: datetime
    target_value: Decimal
    unit_price: Optional[Decimal] = None
    target_monetary_value: Optional[Decimal] = None
    achieved_monetary_value: Optional[Decimal] = None
    monetary_achievement_pct: Optional[Decimal] = None
    parent_target_id: Optional[uuid.UUID] = None
    allocated_amount: Decimal = Decimal("0")
    unallocated_amount: Decimal = Decimal("0")
    achieved_value: Optional[Decimal]
    automatic_achieved: Optional[Decimal] = None
    approved_manual_achieved: Optional[Decimal] = None
    pending_manual_achieved: Optional[Decimal] = None
    remaining_to_achieve: Optional[Decimal] = None
    achievement_pct: Optional[Decimal]
    status: str
    notes: Optional[str]
    created_by_id: Optional[uuid.UUID]
    created_by_name: Optional[str]
    updated_by_id: Optional[uuid.UUID]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TargetListResponse(BaseModel):
    items: List[TargetResponse]
    total: int
    page: int
    page_size: int


class InvoiceAchievementSource(BaseModel):
    invoice_id: str
    invoice_number: str
    customer_name: Optional[str] = None
    issue_date: date
    salesperson_name: Optional[str] = None
    eligible_net_amount: Decimal
    status: str


class ManualAchievementCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    achievement_date: date
    description: str = Field(..., min_length=3, max_length=2000)
    invoice_reference: Optional[str] = Field(None, max_length=100)
    evidence_filename: Optional[str] = Field(None, max_length=255)


class ManualAchievementDecide(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    comment: Optional[str] = Field(None, max_length=2000)


class ManualAchievementResponse(BaseModel):
    id: uuid.UUID
    target_id: uuid.UUID
    target_name: Optional[str] = None
    submitted_by_id: uuid.UUID
    submitted_by_name: Optional[str] = None
    submitted_by_role: Optional[str] = None
    amount: Decimal
    achievement_date: date
    description: str
    invoice_reference: Optional[str] = None
    evidence_filename: Optional[str] = None
    status: str
    approved_by_id: Optional[uuid.UUID] = None
    approved_by_name: Optional[str] = None
    decision_comment: Optional[str] = None
    decided_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class TargetAchievementDetail(BaseModel):
    target_id: uuid.UUID
    target_type: str
    target_value: Decimal
    unit_price: Optional[Decimal] = None
    target_monetary_value: Optional[Decimal] = None
    achieved_value: Decimal
    achieved_monetary_value: Optional[Decimal] = None
    monetary_achievement_pct: Optional[Decimal] = None
    automatic_achieved: Decimal = Decimal("0.00")
    approved_manual_achieved: Decimal = Decimal("0.00")
    pending_manual_achieved: Decimal = Decimal("0.00")
    remaining_target: Decimal = Decimal("0.00")
    achievement_pct: Decimal
    formula: str
    source_table: str
    filters_applied: dict
    period_start: datetime
    period_end: datetime
    invoice_sources: List[InvoiceAchievementSource] = Field(default_factory=list)
    manual_entries: List[ManualAchievementResponse] = Field(default_factory=list)


class ProductTargetBreakdownItem(BaseModel):
    target_id: uuid.UUID
    product_id: Optional[uuid.UUID] = None
    product_name: Optional[str] = None
    target_type: str
    units: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    computed_value: Optional[Decimal] = None
    achieved_units: Optional[Decimal] = None
    achieved_value: Optional[Decimal] = None


class ProductTargetGroupSummary(BaseModel):
    scope_type: str
    scope_id: Optional[str] = None
    scope_name: Optional[str] = None
    period_type: str
    period_start: datetime
    period_end: datetime
    total_computed_value: Optional[Decimal] = None
    total_achieved_value: Optional[Decimal] = None
    products: List[ProductTargetBreakdownItem] = Field(default_factory=list)


class TargetSummaryResponse(BaseModel):
    total_targets: int
    active_targets: int
    total_target_value: Decimal
    total_achieved_value: Decimal
    total_automatic_achieved: Decimal = Decimal("0.00")
    total_approved_manual_achieved: Decimal = Decimal("0.00")
    total_pending_manual_achieved: Decimal = Decimal("0.00")
    overall_attainment_pct: Optional[Decimal]
    by_type: dict  # target_type -> {target_count, target_value, achieved_value, attainment_pct, ...}
    product_groups: List[ProductTargetGroupSummary] = Field(default_factory=list)


class RepLeaderboardEntry(BaseModel):
    rep_id: uuid.UUID
    rep_name: str
    target_count: int
    total_target_value: Decimal
    total_achieved_value: Decimal
    attainment_pct: Optional[Decimal]


class RepLeaderboardResponse(BaseModel):
    items: List[RepLeaderboardEntry]
    period_start: Optional[datetime]
    period_end: Optional[datetime]


class TargetAuditLogResponse(BaseModel):
    id: uuid.UUID
    target_id: uuid.UUID
    action: str
    actor_id: Optional[uuid.UUID]
    actor_name: Optional[str]
    old_value: Optional[dict]
    new_value: Optional[dict]
    created_at: datetime

    class Config:
        from_attributes = True


class TargetScopeUserOption(BaseModel):
    id: str
    name: str
    email: Optional[str] = None


class TargetScopeEntityOption(BaseModel):
    id: str
    name: str


class TargetScopeOptionsResponse(BaseModel):
    reps: List[TargetScopeUserOption]
    flms: List[TargetScopeUserOption]
    bums: List[TargetScopeUserOption] = Field(default_factory=list)
    territories: List[TargetScopeEntityOption]
    distributors: List[TargetScopeEntityOption]


class TargetAllocateRequest(BaseModel):
    recipient_scope_type: str = Field(..., pattern="^(flm_team|rep)$")
    recipient_scope_id: str = Field(..., min_length=1)
    amount: Decimal = Field(..., gt=0)
    name: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = None

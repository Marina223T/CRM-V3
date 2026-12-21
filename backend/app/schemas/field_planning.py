from __future__ import annotations

from datetime import date, datetime
from typing import Optional
import uuid

from pydantic import BaseModel, Field


# ─── A. Per-Employee Leave ────────────────────────────────────────────────────

class EmployeeLeaveCreate(BaseModel):
    user_id: Optional[uuid.UUID] = None
    start_date: date
    end_date: date
    reason: Optional[str] = Field(None, max_length=500)


class LeaveDecisionRequest(BaseModel):
    comment: Optional[str] = Field(None, max_length=500)


class EmployeeLeaveResponse(BaseModel):
    id: str
    user_id: str
    user_name: Optional[str] = None
    start_date: date
    end_date: date
    reason: Optional[str] = None
    status: str
    created_by_id: Optional[str] = None
    created_by_name: Optional[str] = None
    created_at: datetime
    decided_by_id: Optional[str] = None
    decided_by_name: Optional[str] = None
    decided_at: Optional[datetime] = None
    decision_comment: Optional[str] = None
    cancelled_by_id: Optional[str] = None
    cancelled_at: Optional[datetime] = None


class EmployeeLeaveListResponse(BaseModel):
    items: list[EmployeeLeaveResponse]
    total: int


# ─── B. Monthly Field Days ────────────────────────────────────────────────────

class FieldDaysSetItem(BaseModel):
    user_id: uuid.UUID
    year: int = Field(..., ge=2020, le=2100)
    month: int = Field(..., ge=1, le=12)
    field_days: int = Field(..., ge=0, le=31)


class FieldDaysBulkSetRequest(BaseModel):
    items: list[FieldDaysSetItem] = Field(..., min_length=1)


class EmployeeFieldDaysSummaryItem(BaseModel):
    user_id: str
    user_name: str
    role: str
    year: int
    month: int
    source: str  # "entered" | "derived"
    entered_field_days: Optional[int] = None
    derived_field_days: int
    base_field_days: int
    leave_days: int
    effective_field_days: int
    set_by_id: Optional[str] = None
    set_by_name: Optional[str] = None
    set_at: Optional[datetime] = None


class FieldDaysListResponse(BaseModel):
    year: int
    month: int
    items: list[EmployeeFieldDaysSummaryItem]


class FieldDaysSkippedItem(BaseModel):
    user_id: str
    user_name: Optional[str] = None
    role: Optional[str] = None
    reason: str


class FieldDaysBulkSetResponse(FieldDaysListResponse):
    saved_user_ids: list[str] = Field(default_factory=list)
    skipped: list[FieldDaysSkippedItem] = Field(default_factory=list)


# ─── C. Daily Visit Rate & Monthly Visit Targets ──────────────────────────────

class CompanyVisitRateUpdate(BaseModel):
    daily_rate: int = Field(..., ge=0, le=100)


class UserVisitRateUpdate(BaseModel):
    user_id: uuid.UUID
    daily_rate: int = Field(..., ge=0, le=100)


class UserVisitRateOverrideItem(BaseModel):
    user_id: str
    user_name: Optional[str] = None
    daily_rate: int
    updated_at: datetime


class VisitRateConfigResponse(BaseModel):
    company_daily_rate: Optional[int] = None
    overrides: list[UserVisitRateOverrideItem] = Field(default_factory=list)


class MonthlyVisitTargetItem(BaseModel):
    user_id: str
    user_name: str
    year: int
    month: int
    field_days_source: str
    base_field_days: int
    leave_days: int
    effective_field_days: int
    effective_daily_rate: Optional[int] = None
    rate_source: str  # "user_override" | "company_default" | "not_configured"
    required_visits: Optional[int] = None
    done_visits: int
    remaining_visits: Optional[int] = None
    gap_visits: Optional[int] = None
    progress_pct: Optional[float] = None
    below_target: bool


class MonthlyVisitTeamTotals(BaseModel):
    configured_reps_count: int
    unconfigured_reps_count: int
    total_required_visits: Optional[int] = None
    total_done_visits: Optional[int] = None
    total_remaining_visits: Optional[int] = None
    team_progress_pct: Optional[float] = None


class MonthlyVisitTargetsResponse(BaseModel):
    year: int
    month: int
    items: list[MonthlyVisitTargetItem]
    team_totals: Optional[MonthlyVisitTeamTotals] = None


# ─── D. Doctor Visit Cap Policies ─────────────────────────────────────────────

class DoctorVisitCapPolicyItem(BaseModel):
    customer_class: str = Field(..., min_length=1, max_length=32)
    target_visits: int = Field(..., gt=0, le=100)
    period_months: int = Field(..., gt=0, le=24)


class DoctorVisitCapPolicyResponse(BaseModel):
    id: str
    customer_class: str
    target_visits: int
    period_months: int
    updated_at: datetime


class DoctorVisitCapPolicyBulkUpdate(BaseModel):
    policies: list[DoctorVisitCapPolicyItem]

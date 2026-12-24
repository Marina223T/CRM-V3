from __future__ import annotations

from datetime import date, datetime
from typing import Optional
import uuid

from pydantic import BaseModel, Field


class BusinessPlanHolidayItem(BaseModel):
    id: str
    holiday_date: date
    name: str
    name_ar: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class BusinessPlanConfigResponse(BaseModel):
    id: str
    working_days: list[int]
    daily_report_deadline_time: str
    timezone_name: str
    holidays: list[BusinessPlanHolidayItem] = Field(default_factory=list)


class BusinessPlanConfigUpdate(BaseModel):
    working_days: list[int] = Field(..., min_length=1, max_length=7)
    daily_report_deadline_time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone_name: str = Field(default="Africa/Cairo", min_length=2, max_length=64)


class BusinessPlanHolidayCreate(BaseModel):
    holiday_date: date
    name: str = Field(..., min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=500)


class DailyReportSubmitRequest(BaseModel):
    report_date: Optional[date] = None
    summary_notes: Optional[str] = Field(None, max_length=2000)
    save_as_draft: bool = False


class DailyReportUpdateRequest(BaseModel):
    summary_notes: Optional[str] = Field(None, max_length=2000)
    save_as_draft: bool = False


class DailyReportRejectRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


class DailyReportAdminCorrectRequest(BaseModel):
    correction_reason: str = Field(..., min_length=1, max_length=1000)
    summary_notes: Optional[str] = Field(None, max_length=2000)
    status: Optional[str] = Field(None, pattern="^(draft|submitted|approved|rejected)$")


class DailyReportResponse(BaseModel):
    id: str
    rep_id: str
    rep_name: Optional[str] = None
    rep_role: Optional[str] = None
    manager_id: Optional[str] = None
    manager_name: Optional[str] = None
    can_approve: bool = False
    report_date: date
    status: str
    version: int = 1
    is_late: bool
    submitted_at: datetime
    resubmitted_at: Optional[datetime] = None
    summary_notes: Optional[str] = None
    planned_visits_count: int
    unplanned_visits_count: int
    total_visits_count: int
    reviewed_by_id: Optional[str] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    admin_corrected_by_id: Optional[str] = None
    admin_corrected_at: Optional[datetime] = None
    admin_correction_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DailyReportListResponse(BaseModel):
    items: list[DailyReportResponse]
    total: int


class MissingReportItem(BaseModel):
    rep_id: str
    rep_name: str
    report_date: date
    status: str = "Missing Report"


class DailyReportHistoryItem(BaseModel):
    id: str
    report_id: str
    version: int
    event_type: str
    status_at_event: str
    actor_id: Optional[str] = None
    actor_name: Optional[str] = None
    summary_notes: Optional[str] = None
    planned_visits_count: int
    unplanned_visits_count: int
    total_visits_count: int
    rejection_reason: Optional[str] = None
    correction_reason: Optional[str] = None
    previous_status: Optional[str] = None
    previous_reviewed_by_id: Optional[str] = None
    previous_reviewed_by_name: Optional[str] = None
    previous_reviewed_at: Optional[datetime] = None
    details: Optional[dict] = None
    created_at: datetime


class DailyReportHistoryResponse(BaseModel):
    items: list[DailyReportHistoryItem]
    total: int


class DailyReportSummaryResponse(BaseModel):
    start_date: date
    end_date: date
    working_days_count: int
    planned_visits: int
    scheduled_planned_visits: int = 0
    not_visited_planned_visits: int = 0
    eligible_planned_visits: int = 0
    unplanned_visits: int
    total_visits: int
    call_rate: Optional[float] = None
    draft_reports: int = 0
    submitted_reports: int
    approved_reports: int
    rejected_reports: int
    late_reports: int
    leave_days_count: int = 0
    missing_reports_count: int
    missing_reports: list[MissingReportItem] = Field(default_factory=list)


class DailyReportActivityItem(BaseModel):
    id: str
    visit_code: str
    hcp_id: str
    hcp_name: Optional[str] = None
    hcp_name_ar: Optional[str] = None
    hco_name: Optional[str] = None
    visit_type: str  # "planned" | "unplanned"
    status: str
    outcome: Optional[str] = None
    reaction: Optional[str] = None
    notes: Optional[str] = None
    next_visit_date: Optional[datetime] = None
    not_visited_reason: Optional[str] = None
    activity_time: Optional[datetime] = None
    samples_quantity: float = 0.0


class DailyReportActivitySummary(BaseModel):
    total_actual_visits: int
    planned_completed: int
    unplanned_completed: int
    not_visited_count: int
    follow_ups_count: int


class DailyReportDetailsResponse(BaseModel):
    report: DailyReportResponse
    activities: list[DailyReportActivityItem] = Field(default_factory=list)
    summary: DailyReportActivitySummary
    history: list[DailyReportHistoryItem] = Field(default_factory=list)

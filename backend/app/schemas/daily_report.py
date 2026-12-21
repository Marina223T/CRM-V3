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


class DailyReportUpdateRequest(BaseModel):
    summary_notes: Optional[str] = Field(None, max_length=2000)


class DailyReportRejectRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


class DailyReportAdminCorrectRequest(BaseModel):
    correction_reason: str = Field(..., min_length=1, max_length=1000)
    summary_notes: Optional[str] = Field(None, max_length=2000)
    status: Optional[str] = Field(None, pattern="^(submitted|approved|rejected)$")


class DailyReportResponse(BaseModel):
    id: str
    rep_id: str
    rep_name: Optional[str] = None
    report_date: date
    status: str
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


class DailyReportSummaryResponse(BaseModel):
    start_date: date
    end_date: date
    working_days_count: int
    planned_visits: int
    unplanned_visits: int
    total_visits: int
    call_rate: float
    submitted_reports: int
    approved_reports: int
    rejected_reports: int
    late_reports: int
    missing_reports_count: int
    missing_reports: list[MissingReportItem] = Field(default_factory=list)

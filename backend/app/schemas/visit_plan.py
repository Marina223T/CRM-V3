from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator


class VisitPlanItemCreate(BaseModel):
    hcp_id: uuid.UUID
    hco_id: Optional[uuid.UUID] = None
    planned_date: date
    planned_time: Optional[time] = None
    objective: Optional[str] = None
    notes: Optional[str] = None


class VisitPlanItemUpdate(BaseModel):
    hcp_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    planned_date: Optional[date] = None
    planned_time: Optional[time] = None
    objective: Optional[str] = None
    notes: Optional[str] = None


class VisitPlanItemResponse(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    hcp_id: uuid.UUID
    hcp_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    planned_date: date
    planned_time: Optional[time] = None
    objective: Optional[str] = None
    notes: Optional[str] = None
    status: str
    visit_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class VisitPlanCreate(BaseModel):
    rep_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(None, max_length=200)
    period_start: date
    period_end: date
    notes: Optional[str] = None
    items: List[VisitPlanItemCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_period(self) -> "VisitPlanCreate":
        if self.period_end < self.period_start:
            raise ValueError("period_end must be on or after period_start.")
        return self


class VisitPlanUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    notes: Optional[str] = None


class VisitPlanRejectRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


class VisitPlanResponse(BaseModel):
    id: uuid.UUID
    rep_id: uuid.UUID
    rep_name: Optional[str] = None
    title: Optional[str] = None
    period_start: date
    period_end: date
    status: str
    notes: Optional[str] = None
    submitted_at: Optional[datetime] = None
    reviewed_by_id: Optional[uuid.UUID] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    items: List[VisitPlanItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class VisitPlanListResponse(BaseModel):
    items: List[VisitPlanResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

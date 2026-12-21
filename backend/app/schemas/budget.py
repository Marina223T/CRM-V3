from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

BUDGET_SCOPES = ("company", "bum", "territory", "rep")
BUDGET_STATUSES = ("draft", "active", "closed")


class BudgetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    period_start: date
    period_end: date
    scope_type: str
    scope_id: Optional[str] = None
    category: str = Field(..., min_length=1, max_length=100)
    amount_allocated: Decimal = Field(..., gt=Decimal("0"))
    currency: str = Field("EGP", min_length=3, max_length=10)
    status: str = "active"
    notes: Optional[str] = Field(None, max_length=2000)
    parent_budget_id: Optional[uuid.UUID] = None

    @field_validator("scope_type")
    @classmethod
    def check_scope(cls, v: str) -> str:
        if v not in BUDGET_SCOPES:
            raise ValueError(f"scope_type must be one of {BUDGET_SCOPES}")
        return v

    @field_validator("status")
    @classmethod
    def check_status(cls, v: str) -> str:
        if v not in BUDGET_STATUSES:
            raise ValueError(f"status must be one of {BUDGET_STATUSES}")
        return v

    @model_validator(mode="after")
    def check_period_and_scope_id(self) -> "BudgetCreate":
        if self.period_end < self.period_start:
            raise ValueError("period_end must be on or after period_start.")
        if self.scope_type == "company":
            self.scope_id = None
        elif not (self.scope_id and self.scope_id.strip()):
            raise ValueError(f"scope_id is required for scope_type '{self.scope_type}'.")
        return self


class BudgetUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    category: Optional[str] = Field(None, min_length=1, max_length=100)
    amount_allocated: Optional[Decimal] = Field(None, gt=Decimal("0"))
    status: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("status")
    @classmethod
    def check_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in BUDGET_STATUSES:
            raise ValueError(f"status must be one of {BUDGET_STATUSES}")
        return v


class BudgetExpenseCreate(BaseModel):
    amount: Decimal = Field(..., gt=Decimal("0"))
    expense_date: date
    category: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1, max_length=1000)
    reference_type: Optional[str] = Field(None, pattern="^(visit|sample|other)$")
    reference_id: Optional[str] = None
    admin_override: bool = False
    override_reason: Optional[str] = None


class BudgetExpenseVoidRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


class BudgetExpenseResponse(BaseModel):
    id: uuid.UUID
    budget_id: uuid.UUID
    budget_name: Optional[str] = None
    amount: Decimal
    expense_date: date
    category: str
    description: str
    reference_type: Optional[str] = None
    reference_id: Optional[str] = None
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    status: str
    void_reason: Optional[str] = None
    voided_by_id: Optional[uuid.UUID] = None
    voided_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class BudgetSummaryResponse(BaseModel):
    budget_id: uuid.UUID
    name: str
    scope_type: str
    scope_id: Optional[str] = None
    category: str
    currency: str
    status: str
    allocated: Decimal
    spent: Decimal
    remaining: Decimal
    pct_used: Decimal


class BudgetResponse(BaseModel):
    id: uuid.UUID
    name: str
    period_start: date
    period_end: date
    scope_type: str
    scope_id: Optional[str] = None
    scope_name: Optional[str] = None
    category: str
    amount_allocated: Decimal
    allocated_to_children: Decimal = Decimal("0.00")
    unallocated_amount: Decimal = Decimal("0.00")
    spent_amount: Decimal = Decimal("0.00")
    remaining_amount: Decimal = Decimal("0.00")
    pct_used: Decimal = Decimal("0.00")
    currency: str
    status: str
    notes: Optional[str] = None
    parent_budget_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class BudgetListResponse(BaseModel):
    items: List[BudgetResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class BudgetReallocateRequest(BaseModel):
    source_budget_id: uuid.UUID
    recipient_user_id: uuid.UUID
    amount: Decimal = Field(..., gt=Decimal("0"))
    notes: Optional[str] = None


class BudgetAllocationLogResponse(BaseModel):
    id: uuid.UUID
    action_type: str
    source_budget_id: Optional[uuid.UUID] = None
    source_budget_name: Optional[str] = None
    target_budget_id: Optional[uuid.UUID] = None
    target_budget_name: Optional[str] = None
    source_user_id: Optional[uuid.UUID] = None
    source_user_name: Optional[str] = None
    recipient_user_id: Optional[uuid.UUID] = None
    recipient_user_name: Optional[str] = None
    amount: Decimal
    notes: Optional[str] = None
    actor_id: Optional[uuid.UUID] = None
    actor_name: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class BudgetOverviewResponse(BaseModel):
    total_allocated: Decimal
    total_assigned: Decimal = Decimal("0.00")
    total_allocated_to_team: Decimal = Decimal("0.00")
    unallocated_amount: Decimal = Decimal("0.00")
    total_spent: Decimal
    total_remaining: Decimal
    pct_used: Decimal
    active_budgets_count: int
    budgets: List[BudgetResponse]
    recent_expenses: List[BudgetExpenseResponse]
    allocations_history: List[BudgetAllocationLogResponse] = Field(default_factory=list)

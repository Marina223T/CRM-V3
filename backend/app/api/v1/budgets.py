from __future__ import annotations

import math
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.budget import (
    BudgetCreate,
    BudgetExpenseCreate,
    BudgetExpenseResponse,
    BudgetExpenseVoidRequest,
    BudgetListResponse,
    BudgetOverviewResponse,
    BudgetReallocateRequest,
    BudgetAllocationLogResponse,
    BudgetResponse,
    BudgetSummaryResponse,
    BudgetUpdate,
)
from app.services.budget_service import BudgetService

router = APIRouter(prefix="/budgets", tags=["Budgets & Expenses"])


@router.post("", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return BudgetService.create_budget(db, payload, current_user, ip=ip)


@router.get("/overview", response_model=BudgetOverviewResponse)
def get_budgets_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return BudgetService.get_overview(db, current_user)


@router.post("/reallocate", response_model=BudgetAllocationLogResponse)
def reallocate_budget(
    payload: BudgetReallocateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return BudgetService.reallocate_budget(db, payload, current_user, ip=ip)


@router.get("", response_model=BudgetListResponse)
def list_budgets(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = BudgetService.list_budgets(db, current_user, status_filter=status_filter, page=page, page_size=page_size)
    return BudgetListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 1,
    )


@router.get("/{budget_id}", response_model=BudgetResponse)
def get_budget(
    budget_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return BudgetService.get_budget(db, budget_id, current_user)


@router.patch("/{budget_id}", response_model=BudgetResponse)
def update_budget(
    budget_id: uuid.UUID,
    payload: BudgetUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return BudgetService.update_budget(db, budget_id, payload, current_user, ip=ip)


@router.get("/{budget_id}/summary", response_model=BudgetSummaryResponse)
def get_budget_summary(
    budget_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return BudgetService.get_summary(db, budget_id, current_user)


@router.post("/{budget_id}/expenses", response_model=BudgetExpenseResponse, status_code=status.HTTP_201_CREATED)
def record_budget_expense(
    budget_id: uuid.UUID,
    payload: BudgetExpenseCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return BudgetService.record_expense(db, budget_id, payload, current_user, ip=ip)


@router.post("/expenses/{expense_id}/void", response_model=BudgetExpenseResponse)
def void_budget_expense(
    expense_id: uuid.UUID,
    payload: BudgetExpenseVoidRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return BudgetService.void_expense(db, expense_id, payload.reason, current_user, ip=ip)

from __future__ import annotations

import math
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.visit_plan import (
    VisitPlanCreate,
    VisitPlanItemCreate,
    VisitPlanItemUpdate,
    VisitPlanListResponse,
    VisitPlanRejectRequest,
    VisitPlanResponse,
    VisitPlanUpdate,
)
from app.services.visit_plan_service import VisitPlanService

router = APIRouter(prefix="/visit-plans", tags=["Visit Plans & Approval Queue"])


@router.post("", response_model=VisitPlanResponse, status_code=status.HTTP_201_CREATED)
def create_visit_plan(
    payload: VisitPlanCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.create_plan(db, payload, current_user, ip=ip)


@router.get("", response_model=VisitPlanListResponse)
def list_visit_plans(
    status_filter: Optional[str] = Query(None, alias="status"),
    rep_id: Optional[uuid.UUID] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = VisitPlanService.list_plans(db, current_user, status_filter=status_filter, rep_id=rep_id, page=page, page_size=page_size)
    return VisitPlanListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 1,
    )


@router.get("/approval-queue", response_model=VisitPlanListResponse)
def get_approval_queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = VisitPlanService.list_approval_queue(db, current_user, page=page, page_size=page_size)
    return VisitPlanListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 1,
    )


@router.get("/{plan_id}", response_model=VisitPlanResponse)
def get_visit_plan(
    plan_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitPlanService.get_plan(db, plan_id, current_user)


@router.patch("/{plan_id}", response_model=VisitPlanResponse)
def update_visit_plan(
    plan_id: uuid.UUID,
    payload: VisitPlanUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.update_plan(db, plan_id, payload, current_user, ip=ip)


@router.post("/{plan_id}/items", response_model=VisitPlanResponse, status_code=status.HTTP_201_CREATED)
def add_visit_plan_item(
    plan_id: uuid.UUID,
    payload: VisitPlanItemCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.add_item(db, plan_id, payload, current_user, ip=ip)


@router.patch("/{plan_id}/items/{item_id}", response_model=VisitPlanResponse)
def update_visit_plan_item(
    plan_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: VisitPlanItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitPlanService.update_item(db, plan_id, item_id, payload, current_user)


@router.delete("/{plan_id}/items/{item_id}", response_model=VisitPlanResponse)
def delete_visit_plan_item(
    plan_id: uuid.UUID,
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitPlanService.remove_item(db, plan_id, item_id, current_user)


@router.post("/{plan_id}/submit", response_model=VisitPlanResponse)
def submit_visit_plan(
    plan_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.submit_plan(db, plan_id, current_user, ip=ip)


@router.post("/{plan_id}/approve", response_model=VisitPlanResponse)
def approve_visit_plan(
    plan_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.approve_plan(db, plan_id, current_user, ip=ip)


@router.post("/{plan_id}/reject", response_model=VisitPlanResponse)
def reject_visit_plan(
    plan_id: uuid.UUID,
    payload: VisitPlanRejectRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.reject_plan(db, plan_id, payload.reason, current_user, ip=ip)


@router.post("/{plan_id}/cancel", response_model=VisitPlanResponse)
def cancel_visit_plan(
    plan_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return VisitPlanService.cancel_plan(db, plan_id, current_user, ip=ip)

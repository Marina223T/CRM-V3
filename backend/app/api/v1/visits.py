"""
Phase 2D — Visits API router.
All endpoints under /api/v1/visits.
"""
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.visit import (
    JointVisitRespondRequest,
    VisitCancelRequest,
    VisitCompleteRequest,
    VisitCreate,
    VisitListResponse,
    VisitNotVisitedRequest,
    VisitRescheduleRequest,
    VisitResponse,
    VisitStatsResponse,
    VisitUpdate,
)
from app.services.visit_service import VisitService

router = APIRouter(prefix="/visits", tags=["Visits"])


@router.get("", response_model=VisitListResponse)
def list_visits(
    hcp_id: Optional[uuid.UUID] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    visit_status: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = VisitService.list_visits(
        db, current_user,
        hcp_id=hcp_id, rep_id=rep_id, visit_status=visit_status,
        search=search, date_from=date_from, date_to=date_to,
        page=page, page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/stats", response_model=VisitStatsResponse)
def get_visit_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitService.get_visit_stats(db, current_user)


@router.get("/pending-joint-invites", response_model=VisitListResponse)
def list_pending_joint_invites(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = VisitService.list_pending_joint_invites(db, current_user)
    return {"items": items, "total": len(items), "page": 1, "page_size": max(len(items), 1)}


@router.get("/eligible-participants")
def list_eligible_participants(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitService.list_eligible_participants(db, current_user)


@router.post("", response_model=VisitResponse, status_code=status.HTTP_201_CREATED)
def create_visit(
    payload: VisitCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.create_visit(db, payload, current_user)
    db.commit()
    return result


@router.get("/{visit_id}", response_model=VisitResponse)
def get_visit(
    visit_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return VisitService.get_visit(db, visit_id, current_user)


@router.patch("/{visit_id}", response_model=VisitResponse)
def update_visit(
    visit_id: uuid.UUID,
    payload: VisitUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.update_visit(db, visit_id, payload, current_user)
    db.commit()
    return result


@router.post("/{visit_id}/complete", response_model=VisitResponse)
def complete_visit(
    visit_id: uuid.UUID,
    payload: VisitCompleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.complete_visit(db, visit_id, payload, current_user)
    db.commit()
    return result


@router.post("/{visit_id}/joint-respond", response_model=VisitResponse)
def respond_joint_visit(
    visit_id: uuid.UUID,
    payload: JointVisitRespondRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.respond_joint_visit(db, visit_id, payload, current_user)
    db.commit()
    return result


@router.post("/{visit_id}/cancel", response_model=VisitResponse)
def cancel_visit(
    visit_id: uuid.UUID,
    payload: VisitCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.cancel_visit(db, visit_id, payload, current_user)
    db.commit()
    return result


@router.post("/{visit_id}/not-visited", response_model=VisitResponse)
def mark_visit_not_visited(
    visit_id: uuid.UUID,
    payload: VisitNotVisitedRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.mark_not_visited(db, visit_id, payload, current_user)
    db.commit()
    return result


@router.post("/{visit_id}/reschedule", response_model=VisitResponse)
def reschedule_visit(
    visit_id: uuid.UUID,
    payload: VisitRescheduleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = VisitService.reschedule_visit(db, visit_id, payload, current_user)
    db.commit()
    return result

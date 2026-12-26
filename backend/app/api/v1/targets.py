"""
Phase 2I — Targets & Performance Management API Router

Endpoints:
  POST   /targets                    Create target (admin only)
  GET    /targets                    List targets (scoped by role)
  GET    /targets/summary            Aggregate KPI summary
  GET    /targets/rep-leaderboard    Rep performance ranking
  GET    /targets/{target_id}        Get single target with achievement
  PATCH  /targets/{target_id}        Update target (admin only)
  DELETE /targets/{target_id}        Archive target (admin only)
  GET    /targets/{target_id}/achievement  Detailed achievement breakdown
"""
import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.target import (
    TargetCreate,
    TargetUpdate,
    TargetResponse,
    TargetListResponse,
    TargetAchievementDetail,
    TargetSummaryResponse,
    TargetScopeOptionsResponse,
    TargetAllocateRequest,
    RepLeaderboardResponse,
    ManualAchievementCreate,
    ManualAchievementDecide,
    ManualAchievementResponse,
)
from app.services import target_service

router = APIRouter(prefix="/targets", tags=["targets"])


@router.post("", response_model=TargetResponse, status_code=status.HTTP_201_CREATED)
def create_target(
    payload: TargetCreate,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.create_target(db, payload, current_user, idempotency_key=x_idempotency_key)


@router.get("/summary", response_model=TargetSummaryResponse)
def get_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.get_summary(db, current_user)


@router.get("/rep-leaderboard", response_model=RepLeaderboardResponse)
def get_rep_leaderboard(
    period_start: Optional[str] = Query(None),
    period_end: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.get_rep_leaderboard(db, current_user, period_start, period_end)


@router.get("/scope-options", response_model=TargetScopeOptionsResponse)
def get_scope_options(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.get_scope_options(db, current_user)


@router.get("", response_model=TargetListResponse)
def list_targets(
    target_type: Optional[str] = Query(None),
    scope_type: Optional[str] = Query(None),
    scope_id: Optional[str] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    period_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.list_targets(
        db,
        current_user,
        target_type=target_type,
        scope_type=scope_type,
        scope_id=scope_id,
        product_id=product_id,
        period_type=period_type,
        status=status,
        page=page,
        page_size=page_size,
    )


@router.get("/bum/product-matrix")
def get_bum_product_matrix(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Scoped Product Commercial Performance Matrix for Regional Managers (BUM) only."""
    from fastapi import HTTPException
    from app.services.admin_dashboard_service import get_bum_product_commercial_matrix

    if current_user.role != "business_unit_manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Regional / Business Unit Managers can access this scoped matrix.",
        )

    today = date.today()
    p_start = start_date or today.replace(day=1)
    p_end = end_date or today
    return get_bum_product_commercial_matrix(db=db, start_date=p_start, end_date=p_end, bum_user=current_user)


@router.post("/{target_id}/allocate", response_model=TargetResponse, status_code=status.HTTP_201_CREATED)
def allocate_target(
    target_id: uuid.UUID,
    payload: TargetAllocateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.allocate_from_parent_target(db, target_id, payload, current_user)


@router.get("/{target_id}", response_model=TargetResponse)
def get_target(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.get_target(db, target_id, current_user)


@router.patch("/{target_id}", response_model=TargetResponse)
def update_target(
    target_id: uuid.UUID,
    payload: TargetUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.update_target(db, target_id, payload, current_user)


@router.delete("/{target_id}", response_model=TargetResponse)
def archive_target(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.archive_target(db, target_id, current_user)


@router.get("/{target_id}/achievement", response_model=TargetAchievementDetail)
def get_achievement(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.get_target_achievement(db, target_id, current_user)


@router.post("/{target_id}/manual-achievements", response_model=ManualAchievementResponse, status_code=status.HTTP_201_CREATED)
def submit_manual_achievement(
    target_id: uuid.UUID,
    payload: ManualAchievementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.submit_manual_achievement(db, target_id, payload, current_user)


@router.get("/manual-achievements/pending", response_model=list[ManualAchievementResponse])
def list_pending_manual_achievements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.list_pending_manual_achievements(db, current_user)


@router.post("/manual-achievements/{entry_id}/decide", response_model=ManualAchievementResponse)
def decide_manual_achievement(
    entry_id: uuid.UUID,
    payload: ManualAchievementDecide,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return target_service.decide_manual_achievement(db, entry_id, payload, current_user)

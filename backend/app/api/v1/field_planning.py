from __future__ import annotations

from datetime import date
from typing import Optional
import uuid

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.models.user import User
from app.schemas.field_planning import (
    CompanyVisitRateUpdate,
    DoctorVisitCapPolicyBulkUpdate,
    DoctorVisitCapPolicyResponse,
    EmployeeFieldDaysSummaryItem,
    EmployeeLeaveCreate,
    EmployeeLeaveListResponse,
    EmployeeLeaveResponse,
    FieldDaysBulkSetRequest,
    FieldDaysBulkSetResponse,
    FieldDaysListResponse,
    FieldDaysSetItem,
    FieldDaysSkippedItem,
    LeaveDecisionRequest,
    MonthlyVisitTargetItem,
    MonthlyVisitTargetsResponse,
    MonthlyVisitTeamTotals,
    UserVisitRateOverrideItem,
    UserVisitRateUpdate,
    VisitRateConfigResponse,
)
from app.services import field_planning_service

router = APIRouter(prefix="/field-planning", tags=["Field Planning, Leaves & Caps"])


def _serialize_leave(lv) -> EmployeeLeaveResponse:
    return EmployeeLeaveResponse(
        id=str(lv.id),
        user_id=str(lv.user_id),
        user_name=lv.user.full_name if lv.user else None,
        start_date=lv.start_date,
        end_date=lv.end_date,
        reason=lv.reason,
        status=lv.status,
        created_by_id=str(lv.created_by_id) if lv.created_by_id else None,
        created_by_name=lv.created_by.full_name if lv.created_by else None,
        created_at=lv.created_at,
        decided_by_id=str(lv.decided_by_id) if lv.decided_by_id else None,
        decided_by_name=lv.decided_by.full_name if lv.decided_by else None,
        decided_at=lv.decided_at,
        decision_comment=lv.decision_comment,
        cancelled_by_id=str(lv.cancelled_by_id) if lv.cancelled_by_id else None,
        cancelled_at=lv.cancelled_at,
    )


# ─── A. Per-Employee Leave ────────────────────────────────────────────────────

@router.get("/leaves", response_model=EmployeeLeaveListResponse)
def list_leaves(
    user_id: Optional[uuid.UUID] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    include_cancelled: bool = Query(False),
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = field_planning_service.list_leaves(
        db,
        current_user,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        include_cancelled=include_cancelled,
        status_filter=status_filter,
    )
    return EmployeeLeaveListResponse(items=[_serialize_leave(lv) for lv in items], total=len(items))


@router.post("/leaves", response_model=EmployeeLeaveResponse, status_code=status.HTTP_201_CREATED)
def create_leave(
    payload: EmployeeLeaveCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lv = field_planning_service.create_leave(db, payload, current_user)
    db.commit()
    db.refresh(lv)
    return _serialize_leave(lv)


@router.post("/leaves/{leave_id}/cancel", response_model=EmployeeLeaveResponse)
def cancel_leave(
    leave_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lv = field_planning_service.cancel_leave(db, leave_id, current_user)
    db.commit()
    db.refresh(lv)
    return _serialize_leave(lv)


@router.post("/leaves/{leave_id}/approve", response_model=EmployeeLeaveResponse)
def approve_leave(
    leave_id: uuid.UUID,
    payload: Optional[LeaveDecisionRequest] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lv = field_planning_service.decide_leave(
        db,
        leave_id,
        current_user,
        decision="approved",
        comment=payload.comment if payload else None,
    )
    db.commit()
    db.refresh(lv)
    return _serialize_leave(lv)


@router.post("/leaves/{leave_id}/reject", response_model=EmployeeLeaveResponse)
def reject_leave(
    leave_id: uuid.UUID,
    payload: Optional[LeaveDecisionRequest] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lv = field_planning_service.decide_leave(
        db,
        leave_id,
        current_user,
        decision="rejected",
        comment=payload.comment if payload else None,
    )
    db.commit()
    db.refresh(lv)
    return _serialize_leave(lv)


# ─── B. Monthly Field Days ────────────────────────────────────────────────────

@router.get("/field-days", response_model=FieldDaysListResponse)
def get_field_days(
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
    user_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = field_planning_service.get_field_days_summary(db, current_user, year, month, user_id=user_id)
    return FieldDaysListResponse(
        year=year,
        month=month,
        items=[EmployeeFieldDaysSummaryItem(**r) for r in rows],
    )


@router.put("/field-days", response_model=FieldDaysListResponse)
def set_single_field_days(
    payload: FieldDaysSetItem,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    field_planning_service.set_field_days(db, payload, current_user)
    db.commit()
    rows = field_planning_service.get_field_days_summary(
        db, current_user, payload.year, payload.month, user_id=payload.user_id
    )
    return FieldDaysListResponse(
        year=payload.year,
        month=payload.month,
        items=[EmployeeFieldDaysSummaryItem(**r) for r in rows],
    )


@router.put("/field-days/bulk", response_model=FieldDaysBulkSetResponse)
def bulk_set_field_days(
    payload: FieldDaysBulkSetRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    saved_user_ids, skipped = field_planning_service.bulk_set_field_days(db, payload.items, current_user)
    db.commit()
    first = payload.items[0]
    rows = field_planning_service.get_field_days_summary(db, current_user, first.year, first.month)
    return FieldDaysBulkSetResponse(
        year=first.year,
        month=first.month,
        items=[EmployeeFieldDaysSummaryItem(**r) for r in rows],
        saved_user_ids=saved_user_ids,
        skipped=[FieldDaysSkippedItem(**s) for s in skipped],
    )


# ─── C. Visit Rate Settings & Monthly Visit Targets ───────────────────────────

@router.get("/visit-rates", response_model=VisitRateConfigResponse)
def get_visit_rates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    data = field_planning_service.get_visit_rates(db)
    return VisitRateConfigResponse(
        company_daily_rate=data["company_daily_rate"],
        overrides=[UserVisitRateOverrideItem(**o) for o in data["overrides"]],
    )


@router.put("/visit-rates/company", response_model=VisitRateConfigResponse)
def update_company_visit_rate(
    payload: CompanyVisitRateUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    data = field_planning_service.set_company_visit_rate(db, payload.daily_rate, admin_user)
    db.commit()
    return VisitRateConfigResponse(
        company_daily_rate=data["company_daily_rate"],
        overrides=[UserVisitRateOverrideItem(**o) for o in data["overrides"]],
    )


@router.put("/visit-rates/user", response_model=VisitRateConfigResponse)
def update_user_visit_rate(
    payload: UserVisitRateUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    data = field_planning_service.set_user_visit_rate(db, payload.user_id, payload.daily_rate, admin_user)
    db.commit()
    return VisitRateConfigResponse(
        company_daily_rate=data["company_daily_rate"],
        overrides=[UserVisitRateOverrideItem(**o) for o in data["overrides"]],
    )


@router.delete("/visit-rates/user/{user_id}", response_model=VisitRateConfigResponse)
def delete_user_visit_rate(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    data = field_planning_service.delete_user_visit_rate(db, user_id, admin_user)
    db.commit()
    return VisitRateConfigResponse(
        company_daily_rate=data["company_daily_rate"],
        overrides=[UserVisitRateOverrideItem(**o) for o in data["overrides"]],
    )


@router.get("/monthly-targets", response_model=MonthlyVisitTargetsResponse)
def get_monthly_targets(
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
    user_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = field_planning_service.get_monthly_visit_targets(db, current_user, year, month, user_id=user_id)
    team_totals = field_planning_service.compute_monthly_target_team_totals(rows)
    return MonthlyVisitTargetsResponse(
        year=year,
        month=month,
        items=[MonthlyVisitTargetItem(**r) for r in rows],
        team_totals=MonthlyVisitTeamTotals(**team_totals),
    )


# ─── D. Doctor Visit Cap Policies ─────────────────────────────────────────────

@router.get("/doctor-caps", response_model=list[DoctorVisitCapPolicyResponse])
def get_doctor_caps(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = field_planning_service.get_doctor_visit_caps(db)
    return [
        DoctorVisitCapPolicyResponse(
            id=str(r.id),
            customer_class=r.customer_class,
            target_visits=r.target_visits,
            period_months=r.period_months,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.put("/doctor-caps", response_model=list[DoctorVisitCapPolicyResponse])
def update_doctor_caps(
    payload: DoctorVisitCapPolicyBulkUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    rows = field_planning_service.update_doctor_visit_caps(db, payload.policies, admin_user)
    db.commit()
    return [
        DoctorVisitCapPolicyResponse(
            id=str(r.id),
            customer_class=r.customer_class,
            target_visits=r.target_visits,
            period_months=r.period_months,
            updated_at=r.updated_at,
        )
        for r in rows
    ]

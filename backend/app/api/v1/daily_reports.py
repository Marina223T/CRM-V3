from __future__ import annotations

from datetime import date
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.models.daily_report import DailyReport
from app.models.user import User
from app.schemas.daily_report import (
    BusinessPlanConfigResponse,
    BusinessPlanConfigUpdate,
    BusinessPlanHolidayCreate,
    BusinessPlanHolidayItem,
    DailyReportActivityItem,
    DailyReportActivitySummary,
    DailyReportAdminCorrectRequest,
    DailyReportDetailsResponse,
    DailyReportHistoryItem,
    DailyReportHistoryResponse,
    DailyReportListResponse,
    DailyReportRejectRequest,
    DailyReportResponse,
    DailyReportSubmitRequest,
    DailyReportSummaryResponse,
    DailyReportUpdateRequest,
    MissingReportItem,
)
from app.services import daily_report_service

router = APIRouter(prefix="/daily-reports", tags=["Daily Reports & Business Plan"])


def _serialize_report(
    r: DailyReport,
    db: Optional[Session] = None,
    current_user: Optional[User] = None,
) -> DailyReportResponse:
    owner = r.rep
    mgr = owner.manager if owner else None
    can_approve = False
    if db is not None and current_user is not None and r.status == "submitted":
        can_approve = daily_report_service.can_user_review_report(db, current_user, r.rep_id)
    return DailyReportResponse(
        id=str(r.id),
        rep_id=str(r.rep_id),
        rep_name=owner.full_name if owner else None,
        rep_role=owner.role if owner else None,
        manager_id=str(owner.manager_id) if owner and owner.manager_id else None,
        manager_name=mgr.full_name if mgr else None,
        can_approve=can_approve,
        report_date=r.report_date,
        status=r.status,
        version=r.version or 1,
        is_late=r.is_late,
        submitted_at=r.submitted_at,
        resubmitted_at=r.resubmitted_at,
        summary_notes=r.summary_notes,
        planned_visits_count=r.planned_visits_count,
        unplanned_visits_count=r.unplanned_visits_count,
        total_visits_count=r.total_visits_count,
        reviewed_by_id=str(r.reviewed_by_id) if r.reviewed_by_id else None,
        reviewed_by_name=r.reviewer.full_name if r.reviewer else None,
        reviewed_at=r.reviewed_at,
        rejection_reason=r.rejection_reason,
        admin_corrected_by_id=str(r.admin_corrected_by_id) if r.admin_corrected_by_id else None,
        admin_corrected_at=r.admin_corrected_at,
        admin_correction_reason=r.admin_correction_reason,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


@router.get("/business-plan", response_model=BusinessPlanConfigResponse)
def get_business_plan(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    data = daily_report_service.get_business_plan(db)
    cfg = data["config"]
    return BusinessPlanConfigResponse(
        id=str(cfg.id),
        working_days=list(cfg.working_days or []),
        daily_report_deadline_time=cfg.daily_report_deadline_time,
        timezone_name=cfg.timezone_name,
        holidays=[
            BusinessPlanHolidayItem(
                id=str(h.id),
                holiday_date=h.holiday_date,
                name=h.name,
                name_ar=h.name_ar,
                notes=h.notes,
                created_at=h.created_at,
            )
            for h in data["holidays"]
        ],
    )


@router.put("/business-plan", response_model=BusinessPlanConfigResponse)
def update_business_plan(
    payload: BusinessPlanConfigUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    data = daily_report_service.update_business_plan_config(db, payload, admin_user)
    db.commit()
    cfg = data["config"]
    return BusinessPlanConfigResponse(
        id=str(cfg.id),
        working_days=list(cfg.working_days or []),
        daily_report_deadline_time=cfg.daily_report_deadline_time,
        timezone_name=cfg.timezone_name,
        holidays=[
            BusinessPlanHolidayItem(
                id=str(h.id),
                holiday_date=h.holiday_date,
                name=h.name,
                name_ar=h.name_ar,
                notes=h.notes,
                created_at=h.created_at,
            )
            for h in data["holidays"]
        ],
    )


@router.post("/business-plan/holidays", response_model=BusinessPlanHolidayItem, status_code=status.HTTP_201_CREATED)
def add_business_plan_holiday(
    payload: BusinessPlanHolidayCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    h = daily_report_service.add_holiday(db, payload, admin_user)
    db.commit()
    return BusinessPlanHolidayItem(
        id=str(h.id),
        holiday_date=h.holiday_date,
        name=h.name,
        name_ar=h.name_ar,
        notes=h.notes,
        created_at=h.created_at,
    )


@router.delete("/business-plan/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_business_plan_holiday(
    holiday_id: uuid.UUID,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    daily_report_service.delete_holiday(db, holiday_id, admin_user)
    db.commit()


@router.get("/summary", response_model=DailyReportSummaryResponse)
def get_summary(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    data = daily_report_service.get_daily_report_summary(
        db, current_user, start_date=start_date, end_date=end_date, rep_id=rep_id
    )
    return DailyReportSummaryResponse(
        **{
            **data,
            "missing_reports": [MissingReportItem(**m) for m in data["missing_reports"]],
        }
    )


@router.get("", response_model=DailyReportListResponse)
def list_reports(
    rep_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = daily_report_service.list_daily_reports(
        db, current_user, rep_id=rep_id, status_filter=status_filter, start_date=start_date, end_date=end_date
    )
    return DailyReportListResponse(items=[_serialize_report(r, db=db, current_user=current_user) for r in items], total=len(items))


@router.get("/{report_id}/details", response_model=DailyReportDetailsResponse)
def get_report_details(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    data = daily_report_service.get_daily_report_details(db, report_id, current_user)
    history_items = [
        DailyReportHistoryItem(
            id=str(e.id),
            report_id=str(e.report_id),
            version=e.version,
            event_type=e.event_type,
            status_at_event=e.status_at_event,
            actor_id=str(e.actor_id) if e.actor_id else None,
            actor_name=e.actor.full_name if e.actor else None,
            summary_notes=e.summary_notes,
            planned_visits_count=e.planned_visits_count,
            unplanned_visits_count=e.unplanned_visits_count,
            total_visits_count=e.total_visits_count,
            rejection_reason=e.rejection_reason,
            correction_reason=e.correction_reason,
            previous_status=e.previous_status,
            previous_reviewed_by_id=str(e.previous_reviewed_by_id) if e.previous_reviewed_by_id else None,
            previous_reviewed_by_name=e.previous_reviewer.full_name if e.previous_reviewer else None,
            previous_reviewed_at=e.previous_reviewed_at,
            details=e.details,
            created_at=e.created_at,
        )
        for e in data["history"]
    ]
    return DailyReportDetailsResponse(
        report=_serialize_report(data["report"], db=db, current_user=current_user),
        activities=[DailyReportActivityItem(**a) for a in data["activities"]],
        summary=DailyReportActivitySummary(**data["summary"]),
        history=history_items,
    )


@router.post("", response_model=DailyReportResponse, status_code=status.HTTP_201_CREATED)
def submit_report(
    payload: DailyReportSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = daily_report_service.submit_daily_report(db, payload, current_user)
    db.commit()
    return _serialize_report(report, db=db, current_user=current_user)


@router.put("/{report_id}", response_model=DailyReportResponse)
def update_and_resubmit_report(
    report_id: uuid.UUID,
    payload: DailyReportUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = daily_report_service.update_and_resubmit_daily_report(db, report_id, payload, current_user)
    db.commit()
    return _serialize_report(report, db=db, current_user=current_user)


@router.get("/{report_id}/history", response_model=DailyReportHistoryResponse)
def get_report_history(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    entries = daily_report_service.get_daily_report_history(db, report_id, current_user)
    items = [
        DailyReportHistoryItem(
            id=str(e.id),
            report_id=str(e.report_id),
            version=e.version,
            event_type=e.event_type,
            status_at_event=e.status_at_event,
            actor_id=str(e.actor_id) if e.actor_id else None,
            actor_name=e.actor.full_name if e.actor else None,
            summary_notes=e.summary_notes,
            planned_visits_count=e.planned_visits_count,
            unplanned_visits_count=e.unplanned_visits_count,
            total_visits_count=e.total_visits_count,
            rejection_reason=e.rejection_reason,
            correction_reason=e.correction_reason,
            previous_status=e.previous_status,
            previous_reviewed_by_id=str(e.previous_reviewed_by_id) if e.previous_reviewed_by_id else None,
            previous_reviewed_by_name=e.previous_reviewer.full_name if e.previous_reviewer else None,
            previous_reviewed_at=e.previous_reviewed_at,
            details=e.details,
            created_at=e.created_at,
        )
        for e in entries
    ]
    return DailyReportHistoryResponse(items=items, total=len(items))


@router.post("/{report_id}/approve", response_model=DailyReportResponse)
def approve_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = daily_report_service.approve_daily_report(db, report_id, current_user)
    db.commit()
    return _serialize_report(report, db=db, current_user=current_user)


@router.post("/{report_id}/reject", response_model=DailyReportResponse)
def reject_report(
    report_id: uuid.UUID,
    payload: DailyReportRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = daily_report_service.reject_daily_report(db, report_id, payload, current_user)
    db.commit()
    return _serialize_report(report, db=db, current_user=current_user)


@router.post("/{report_id}/admin-correct", response_model=DailyReportResponse)
def admin_correct_report(
    report_id: uuid.UUID,
    payload: DailyReportAdminCorrectRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    report = daily_report_service.admin_correct_daily_report(db, report_id, payload, admin_user)
    db.commit()
    return _serialize_report(report, db=db, current_user=admin_user)

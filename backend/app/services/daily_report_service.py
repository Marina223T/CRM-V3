from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.daily_report import (
    BusinessPlanConfig,
    BusinessPlanHoliday,
    DailyReport,
    DailyReportHistory,
)
from app.models.user import User
from app.models.visit import Visit
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.schemas.daily_report import (
    BusinessPlanConfigUpdate,
    BusinessPlanHolidayCreate,
    DailyReportAdminCorrectRequest,
    DailyReportRejectRequest,
    DailyReportSubmitRequest,
    DailyReportUpdateRequest,
)
from app.services.audit_service import log_action
from app.services.notification_service import NotificationService
from app.services.org_scope import get_scoped_rep_ids, get_scoped_user_ids, is_rep_in_scope


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_or_create_business_plan_config(db: Session) -> BusinessPlanConfig:
    cfg = db.execute(select(BusinessPlanConfig).limit(1)).scalar_one_or_none()
    if cfg is None:
        # Default Egypt pharma week: Sun(6), Mon(0), Tue(1), Wed(2), Thu(3)
        cfg = BusinessPlanConfig(
            working_days=[6, 0, 1, 2, 3],
            daily_report_deadline_time="18:00",
            timezone_name="Africa/Cairo",
        )
        db.add(cfg)
        db.flush()
    return cfg


def get_business_plan(db: Session) -> dict:
    cfg = get_or_create_business_plan_config(db)
    holidays = list(
        db.execute(select(BusinessPlanHoliday).order_by(BusinessPlanHoliday.holiday_date.asc())).scalars().all()
    )
    return {"config": cfg, "holidays": holidays}


def update_business_plan_config(db: Session, payload: BusinessPlanConfigUpdate, actor: User) -> dict:
    if actor.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can update Business Plan working days and deadline.",
        )
    # Validate weekday indices 0..6 and deduplicate while preserving order
    clean_days: list[int] = []
    for d in payload.working_days:
        if d < 0 or d > 6:
            raise HTTPException(status_code=400, detail="Working days must be integers between 0 (Mon) and 6 (Sun).")
        if d not in clean_days:
            clean_days.append(d)
    try:
        ZoneInfo(payload.timezone_name)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid timezone '{payload.timezone_name}'.")

    cfg = get_or_create_business_plan_config(db)
    old_val = {
        "working_days": list(cfg.working_days or []),
        "daily_report_deadline_time": cfg.daily_report_deadline_time,
        "timezone_name": cfg.timezone_name,
    }
    cfg.working_days = clean_days
    cfg.daily_report_deadline_time = payload.daily_report_deadline_time
    cfg.timezone_name = payload.timezone_name
    cfg.updated_by_id = actor.id
    cfg.updated_at = _utc_now()
    db.flush()

    log_action(
        db=db,
        action="BUSINESS_PLAN_UPDATED",
        actor_id=actor.id,
        target_type="BusinessPlanConfig",
        target_id=str(cfg.id),
        old_value=old_val,
        new_value={
            "working_days": cfg.working_days,
            "daily_report_deadline_time": cfg.daily_report_deadline_time,
            "timezone_name": cfg.timezone_name,
        },
    )
    return get_business_plan(db)


def add_holiday(db: Session, payload: BusinessPlanHolidayCreate, actor: User) -> BusinessPlanHoliday:
    if actor.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can configure Business Plan holidays.",
        )
    existing = db.execute(
        select(BusinessPlanHoliday).where(BusinessPlanHoliday.holiday_date == payload.holiday_date)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Holiday '{existing.name}' is already configured on {payload.holiday_date}.",
        )
    holiday = BusinessPlanHoliday(
        holiday_date=payload.holiday_date,
        name=payload.name.strip(),
        name_ar=payload.name_ar.strip() if payload.name_ar else None,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_id=actor.id,
    )
    db.add(holiday)
    db.flush()

    log_action(
        db=db,
        action="BUSINESS_PLAN_HOLIDAY_ADDED",
        actor_id=actor.id,
        target_type="BusinessPlanHoliday",
        target_id=str(holiday.id),
        new_value={"holiday_date": str(holiday.holiday_date), "name": holiday.name},
    )
    return holiday


def delete_holiday(db: Session, holiday_id: uuid.UUID, actor: User) -> None:
    if actor.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can remove Business Plan holidays.",
        )
    holiday = db.get(BusinessPlanHoliday, holiday_id)
    if not holiday:
        raise HTTPException(status_code=404, detail="Holiday not found.")
    old_val = {"holiday_date": str(holiday.holiday_date), "name": holiday.name}
    db.delete(holiday)
    db.flush()

    log_action(
        db=db,
        action="BUSINESS_PLAN_HOLIDAY_DELETED",
        actor_id=actor.id,
        target_type="BusinessPlanHoliday",
        target_id=str(holiday_id),
        old_value=old_val,
    )


def get_local_now(db: Session) -> tuple[datetime, BusinessPlanConfig]:
    cfg = get_or_create_business_plan_config(db)
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")
    return datetime.now(tz), cfg


def is_holiday(db: Session, target_date: date) -> Optional[BusinessPlanHoliday]:
    return db.execute(
        select(BusinessPlanHoliday).where(BusinessPlanHoliday.holiday_date == target_date)
    ).scalar_one_or_none()


def is_working_day(db: Session, target_date: date, cfg: BusinessPlanConfig | None = None) -> bool:
    if cfg is None:
        cfg = get_or_create_business_plan_config(db)
    if target_date.weekday() not in (cfg.working_days or []):
        return False
    if is_holiday(db, target_date) is not None:
        return False
    return True


def _record_history(
    db: Session,
    *,
    report: DailyReport,
    event_type: str,
    actor_id: Optional[uuid.UUID],
    previous_status: Optional[str] = None,
    previous_reviewed_by_id: Optional[uuid.UUID] = None,
    previous_reviewed_at: Optional[datetime] = None,
    rejection_reason: Optional[str] = None,
    correction_reason: Optional[str] = None,
    details: Optional[dict] = None,
) -> DailyReportHistory:
    entry = DailyReportHistory(
        report_id=report.id,
        version=report.version or 1,
        event_type=event_type,
        status_at_event=report.status,
        actor_id=actor_id,
        summary_notes=report.summary_notes,
        planned_visits_count=report.planned_visits_count,
        unplanned_visits_count=report.unplanned_visits_count,
        total_visits_count=report.total_visits_count,
        rejection_reason=rejection_reason,
        correction_reason=correction_reason,
        previous_status=previous_status,
        previous_reviewed_by_id=previous_reviewed_by_id,
        previous_reviewed_at=previous_reviewed_at,
        details=details,
    )
    db.add(entry)
    return entry


def _notify_managers_on_submission(db: Session, rep: User, report: DailyReport, is_resubmit: bool) -> None:
    recipients: list[uuid.UUID] = []
    if rep.role == "business_unit_manager":
        # BUM reports route directly to authorized Admins, never to another BUM.
        recipients.extend(NotificationService.get_active_admin_ids(db))
    elif rep.manager_id:
        # Rep and FLM reports route strictly to their actual direct reporting manager.
        recipients.append(rep.manager_id)
    recipients = [uid for uid in recipients if uid != rep.id]
    if not recipients:
        return
    action_word = "resubmitted" if is_resubmit else "submitted"
    action_ar = "إعادة إرسال" if is_resubmit else "إرسال"
    NotificationService.notify_users(
        db=db,
        user_ids=recipients,
        category="visit_plans",
        title=f"Daily Report {action_word.title()}",
        title_ar=f"تم {action_ar} التقرير اليومي",
        message=f"{rep.full_name} {action_word} Daily Report for {report.report_date} (v{report.version}).",
        message_ar=f"قام {rep.full_name} بـ{action_ar} التقرير اليومي بتاريخ {report.report_date} (الإصدار {report.version}).",
        entity_type="DailyReport",
        entity_id=str(report.id),
        action_page="Daily Report",
        event_key=f"daily_report:{action_word}:{report.id}:v{report.version}",
    )


def _count_visits_for_rep_date(db: Session, rep_id: uuid.UUID, report_date: date, tz_name: str) -> tuple[int, int, int]:
    try:
        tz = ZoneInfo(tz_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    visits = db.execute(
        select(Visit).where(
            Visit.rep_id == rep_id,
            Visit.status == "completed",
        )
    ).scalars().all()

    planned = 0
    unplanned = 0
    for v in visits:
        v_date = v.visit_date
        if v_date is None and v.planned_date is not None:
            dt = v.planned_date if v.planned_date.tzinfo else v.planned_date.replace(tzinfo=timezone.utc)
            v_date = dt.astimezone(tz).date()
        if v_date == report_date:
            if v.is_unplanned:
                unplanned += 1
            else:
                planned += 1
    return planned, unplanned, planned + unplanned


def _is_submission_late(now_local: datetime, report_date: date, deadline_str: str) -> bool:
    today_local = now_local.date()
    if report_date < today_local:
        return True
    if report_date > today_local:
        return False
    try:
        hh, mm = (int(x) for x in deadline_str.split(":", 1))
        deadline_t = time(hour=hh, minute=mm)
    except Exception:
        deadline_t = time(hour=18, minute=0)
    return now_local.time() > deadline_t


def submit_daily_report(db: Session, payload: DailyReportSubmitRequest, current_user: User) -> DailyReport:
    if current_user.role not in ("rep", "business_unit_manager"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only field employees and managers (Rep, FLM, BUM) can submit Daily Reports.",
        )

    now_local, cfg = get_local_now(db)
    target_date = payload.report_date or now_local.date()
    if target_date > now_local.date():
        raise HTTPException(status_code=400, detail="Cannot submit a Daily Report for a future date.")

    holiday = is_holiday(db, target_date)
    if holiday is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Daily Report is not required on configured holiday '{holiday.name}' ({target_date}).",
        )
    if target_date.weekday() not in (cfg.working_days or []):
        raise HTTPException(
            status_code=400,
            detail=f"Daily Report is not required on non-working day ({target_date}).",
        )

    existing = db.execute(
        select(DailyReport)
        .where(DailyReport.rep_id == current_user.id, DailyReport.report_date == target_date)
        .with_for_update()
    ).scalar_one_or_none()

    planned, unplanned, total = _count_visits_for_rep_date(db, current_user.id, target_date, cfg.timezone_name)
    now_utc = _utc_now()
    clean_notes = payload.summary_notes.strip() if payload.summary_notes else None

    if existing is not None:
        if existing.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Daily Report for {target_date} has already been submitted.",
            )
        old_status = existing.status
        existing.summary_notes = clean_notes if payload.summary_notes is not None else existing.summary_notes
        existing.planned_visits_count = planned
        existing.unplanned_visits_count = unplanned
        existing.total_visits_count = total
        existing.version = (existing.version or 1) + 1
        existing.updated_at = now_utc
        if payload.save_as_draft:
            existing.status = "draft"
            event_type = "draft_saved"
            audit_action = "DAILY_REPORT_DRAFT_SAVED"
        else:
            existing.status = "submitted"
            existing.submitted_at = now_utc
            existing.is_late = _is_submission_late(now_local, target_date, cfg.daily_report_deadline_time)
            event_type = "submitted"
            audit_action = "DAILY_REPORT_SUBMITTED"
        db.flush()
        _record_history(
            db,
            report=existing,
            event_type=event_type,
            actor_id=current_user.id,
            previous_status=old_status,
            details={"report_date": str(target_date), "is_late": existing.is_late},
        )
        log_action(
            db=db,
            action=audit_action,
            actor_id=current_user.id,
            target_type="DailyReport",
            target_id=str(existing.id),
            old_value={"status": old_status},
            new_value={
                "status": existing.status,
                "version": existing.version,
                "report_date": str(target_date),
                "is_late": existing.is_late,
                "total_visits_count": total,
            },
        )
        if not payload.save_as_draft:
            _notify_managers_on_submission(db, current_user, existing, is_resubmit=False)
        return existing

    is_late = False if payload.save_as_draft else _is_submission_late(now_local, target_date, cfg.daily_report_deadline_time)
    initial_status = "draft" if payload.save_as_draft else "submitted"
    report = DailyReport(
        rep_id=current_user.id,
        report_date=target_date,
        status=initial_status,
        version=1,
        is_late=is_late,
        submitted_at=now_utc,
        summary_notes=clean_notes,
        planned_visits_count=planned,
        unplanned_visits_count=unplanned,
        total_visits_count=total,
    )
    db.add(report)
    db.flush()

    _record_history(
        db,
        report=report,
        event_type="draft_saved" if payload.save_as_draft else "submitted",
        actor_id=current_user.id,
        details={"report_date": str(target_date), "is_late": is_late},
    )
    log_action(
        db=db,
        action="DAILY_REPORT_DRAFT_SAVED" if payload.save_as_draft else "DAILY_REPORT_SUBMITTED",
        actor_id=current_user.id,
        target_type="DailyReport",
        target_id=str(report.id),
        new_value={
            "status": initial_status,
            "version": 1,
            "report_date": str(target_date),
            "is_late": is_late,
            "total_visits_count": total,
        },
    )
    if not payload.save_as_draft:
        _notify_managers_on_submission(db, current_user, report, is_resubmit=False)
    return report


def update_and_resubmit_daily_report(
    db: Session,
    report_id: uuid.UUID,
    payload: DailyReportUpdateRequest,
    current_user: User,
) -> DailyReport:
    report = db.execute(select(DailyReport).where(DailyReport.id == report_id).with_for_update()).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")
    if report.rep_id != current_user.id or current_user.role not in ("rep", "business_unit_manager"):
        raise HTTPException(status_code=403, detail="You can only edit your own Daily Reports.")

    old_status = report.status
    if payload.save_as_draft and old_status != "draft":
        raise HTTPException(status_code=400, detail="Submitted reports cannot be reverted to draft.")

    now_local, cfg = get_local_now(db)
    planned, unplanned, total = _count_visits_for_rep_date(db, report.rep_id, report.report_date, cfg.timezone_name)
    now_utc = _utc_now()

    old_notes = report.summary_notes
    old_planned = report.planned_visits_count
    old_unplanned = report.unplanned_visits_count
    old_total = report.total_visits_count
    old_reviewed_by_id = report.reviewed_by_id
    old_reviewed_at = report.reviewed_at
    old_rejection_reason = report.rejection_reason
    old_version = report.version or 1

    old_val = {
        "status": old_status,
        "version": old_version,
        "summary_notes": old_notes,
        "planned_visits_count": old_planned,
        "unplanned_visits_count": old_unplanned,
        "total_visits_count": old_total,
        "reviewed_by_id": str(old_reviewed_by_id) if old_reviewed_by_id else None,
        "rejection_reason": old_rejection_reason,
    }

    report.summary_notes = payload.summary_notes.strip() if payload.summary_notes is not None else report.summary_notes
    report.planned_visits_count = planned
    report.unplanned_visits_count = unplanned
    report.total_visits_count = total
    report.version = old_version + 1
    report.updated_at = now_utc

    if old_status == "draft" and payload.save_as_draft:
        report.status = "draft"
        event_type = "draft_saved"
        audit_action = "DAILY_REPORT_DRAFT_SAVED"
        is_resubmit = False
    elif old_status == "draft":
        report.status = "submitted"
        report.submitted_at = now_utc
        report.is_late = _is_submission_late(now_local, report.report_date, cfg.daily_report_deadline_time)
        event_type = "submitted"
        audit_action = "DAILY_REPORT_SUBMITTED"
        is_resubmit = False
    else:
        # Editing a submitted, approved, or rejected report creates a new submission
        # and invalidates any previous approval/rejection on the active report state.
        report.status = "submitted"
        report.reviewed_by_id = None
        report.reviewed_at = None
        report.rejection_reason = None
        report.resubmitted_at = now_utc
        event_type = "resubmitted"
        audit_action = "DAILY_REPORT_RESUBMITTED"
        is_resubmit = True

    db.flush()

    _record_history(
        db,
        report=report,
        event_type=event_type,
        actor_id=current_user.id,
        previous_status=old_status,
        previous_reviewed_by_id=old_reviewed_by_id,
        previous_reviewed_at=old_reviewed_at,
        rejection_reason=old_rejection_reason,
        details={
            "previous_version": old_version,
            "previous_summary_notes": old_notes,
            "previous_total_visits_count": old_total,
            "invalidated_approval": old_status == "approved",
            "cleared_rejection": old_status == "rejected",
        },
    )

    log_action(
        db=db,
        action=audit_action,
        actor_id=current_user.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value=old_val,
        new_value={
            "status": report.status,
            "version": report.version,
            "summary_notes": report.summary_notes,
            "total_visits_count": report.total_visits_count,
        },
    )
    if report.status == "submitted":
        _notify_managers_on_submission(db, current_user, report, is_resubmit=is_resubmit)
    return report


def can_user_review_report(db: Session, actor: User, owner_id: uuid.UUID) -> bool:
    if actor.id == owner_id:
        return False
    owner = db.get(User, owner_id)
    if not owner:
        return False
    if owner.role == "business_unit_manager":
        # BUM reports are approved/rejected strictly by an authorized Admin.
        return actor.role == "admin"
    if owner.role == "rep":
        # Rep and FLM reports are approved/rejected strictly by their actual direct reporting manager.
        return owner.manager_id is not None and owner.manager_id == actor.id
    return False


def _ensure_can_review(db: Session, actor: User, rep_id: uuid.UUID) -> None:
    if actor.id == rep_id:
        raise HTTPException(status_code=403, detail="You cannot approve or reject your own Daily Report.")
    owner = db.get(User, rep_id)
    if owner and owner.role == "rep" and owner.manager_id is None:
        raise HTTPException(
            status_code=403,
            detail="No direct reporting manager is assigned for this employee; use Admin Correction if adjustment is required.",
        )
    if not can_user_review_report(db, actor, rep_id):
        raise HTTPException(status_code=403, detail="Daily Report belongs to an employee outside your direct approval authority.")


def approve_daily_report(db: Session, report_id: uuid.UUID, actor: User) -> DailyReport:
    report = db.execute(select(DailyReport).where(DailyReport.id == report_id).with_for_update()).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")
    _ensure_can_review(db, actor, report.rep_id)
    if report.status == "draft":
        raise HTTPException(status_code=400, detail="Draft Daily Reports cannot be approved before submission.")
    if report.status == "approved":
        raise HTTPException(status_code=400, detail="Daily Report is already approved.")

    old_status = report.status
    cfg = get_or_create_business_plan_config(db)
    planned, unplanned, total = _count_visits_for_rep_date(db, report.rep_id, report.report_date, cfg.timezone_name)
    report.planned_visits_count = planned
    report.unplanned_visits_count = unplanned
    report.total_visits_count = total
    report.status = "approved"
    report.reviewed_by_id = actor.id
    report.reviewed_at = _utc_now()
    report.rejection_reason = None
    report.updated_at = _utc_now()
    db.flush()

    _record_history(
        db,
        report=report,
        event_type="approved",
        actor_id=actor.id,
        previous_status=old_status,
    )
    log_action(
        db=db,
        action="DAILY_REPORT_APPROVED",
        actor_id=actor.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value={"status": old_status},
        new_value={"status": "approved", "version": report.version, "total_visits_count": total},
    )
    NotificationService.notify_users(
        db=db,
        user_ids=[report.rep_id] if report.rep_id != actor.id else [],
        category="visit_plans",
        title="Daily Report Approved",
        title_ar="تم اعتماد التقرير اليومي",
        message=f"Your Daily Report for {report.report_date} (v{report.version}) was approved by {actor.full_name}.",
        message_ar=f"تم اعتماد تقريرك اليومي بتاريخ {report.report_date} (الإصدار {report.version}) بواسطة {actor.full_name}.",
        entity_type="DailyReport",
        entity_id=str(report.id),
        action_page="Daily Report",
        event_key=f"daily_report:approved:{report.id}:v{report.version}",
    )
    return report


def reject_daily_report(db: Session, report_id: uuid.UUID, payload: DailyReportRejectRequest, actor: User) -> DailyReport:
    clean_reason = (payload.reason or "").strip()
    if not clean_reason:
        raise HTTPException(status_code=400, detail="A rejection reason is mandatory.")

    report = db.execute(select(DailyReport).where(DailyReport.id == report_id).with_for_update()).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")
    _ensure_can_review(db, actor, report.rep_id)
    if report.status == "draft":
        raise HTTPException(status_code=400, detail="Draft Daily Reports cannot be rejected before submission.")
    if report.status == "approved":
        raise HTTPException(
            status_code=400,
            detail="Approved Daily Reports are locked. Use Admin correction if an adjustment is required.",
        )

    old_status = report.status
    report.status = "rejected"
    report.rejection_reason = clean_reason
    report.reviewed_by_id = actor.id
    report.reviewed_at = _utc_now()
    report.updated_at = _utc_now()
    db.flush()

    _record_history(
        db,
        report=report,
        event_type="rejected",
        actor_id=actor.id,
        previous_status=old_status,
        rejection_reason=clean_reason,
    )
    log_action(
        db=db,
        action="DAILY_REPORT_REJECTED",
        actor_id=actor.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value={"status": old_status},
        new_value={"status": "rejected", "version": report.version, "rejection_reason": clean_reason},
    )
    NotificationService.notify_users(
        db=db,
        user_ids=[report.rep_id] if report.rep_id != actor.id else [],
        category="visit_plans",
        title="Daily Report Rejected",
        title_ar="تم رفض التقرير اليومي",
        message=f"Your Daily Report for {report.report_date} (v{report.version}) was rejected: {clean_reason}",
        message_ar=f"تم رفض تقريرك اليومي بتاريخ {report.report_date} (الإصدار {report.version}): {clean_reason}",
        entity_type="DailyReport",
        entity_id=str(report.id),
        action_page="Daily Report",
        event_key=f"daily_report:rejected:{report.id}:v{report.version}",
    )
    return report


def admin_correct_daily_report(
    db: Session,
    report_id: uuid.UUID,
    payload: DailyReportAdminCorrectRequest,
    actor: User,
) -> DailyReport:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can perform controlled report corrections.")
    clean_reason = (payload.correction_reason or "").strip()
    if not clean_reason:
        raise HTTPException(status_code=400, detail="An administrative correction reason is mandatory.")

    report = db.execute(select(DailyReport).where(DailyReport.id == report_id).with_for_update()).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")

    old_val = {
        "status": report.status,
        "summary_notes": report.summary_notes,
        "planned_visits_count": report.planned_visits_count,
        "unplanned_visits_count": report.unplanned_visits_count,
        "total_visits_count": report.total_visits_count,
    }
    cfg = get_or_create_business_plan_config(db)
    planned, unplanned, total = _count_visits_for_rep_date(db, report.rep_id, report.report_date, cfg.timezone_name)
    report.planned_visits_count = planned
    report.unplanned_visits_count = unplanned
    report.total_visits_count = total
    if payload.summary_notes is not None:
        report.summary_notes = payload.summary_notes.strip()
    if payload.status is not None:
        report.status = payload.status
    report.admin_corrected_by_id = actor.id
    report.admin_corrected_at = _utc_now()
    report.admin_correction_reason = clean_reason
    report.version = (report.version or 1) + 1
    report.updated_at = _utc_now()
    db.flush()

    _record_history(
        db,
        report=report,
        event_type="admin_corrected",
        actor_id=actor.id,
        previous_status=old_val["status"],
        correction_reason=clean_reason,
    )
    log_action(
        db=db,
        action="DAILY_REPORT_ADMIN_CORRECTED",
        actor_id=actor.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value=old_val,
        new_value={
            "status": report.status,
            "summary_notes": report.summary_notes,
            "total_visits_count": total,
            "correction_reason": clean_reason,
        },
    )
    return report


def list_daily_reports(
    db: Session,
    current_user: User,
    rep_id: Optional[uuid.UUID] = None,
    status_filter: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> list[DailyReport]:
    scoped = get_scoped_user_ids(db, current_user, include_inactive=True)
    stmt = select(DailyReport)
    if scoped is not None:
        if not scoped:
            return []
        stmt = stmt.where(DailyReport.rep_id.in_(scoped))
    if rep_id is not None:
        if scoped is not None and rep_id not in scoped:
            raise HTTPException(status_code=403, detail="Employee is outside your organizational scope.")
        stmt = stmt.where(DailyReport.rep_id == rep_id)
    if status_filter:
        stmt = stmt.where(DailyReport.status == status_filter)
    if start_date:
        stmt = stmt.where(DailyReport.report_date >= start_date)
    if end_date:
        stmt = stmt.where(DailyReport.report_date <= end_date)

    return list(db.execute(stmt.order_by(DailyReport.report_date.desc(), DailyReport.submitted_at.desc())).scalars().all())


def get_daily_report_details(
    db: Session,
    report_id: uuid.UUID,
    current_user: User,
) -> dict:
    report = db.execute(select(DailyReport).where(DailyReport.id == report_id)).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")

    scoped = get_scoped_user_ids(db, current_user, include_inactive=True)
    if scoped is not None and report.rep_id not in scoped:
        raise HTTPException(status_code=403, detail="Daily Report belongs to an employee outside your scope.")

    cfg = get_or_create_business_plan_config(db)
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    from sqlalchemy.orm import selectinload
    visits = (
        db.query(Visit)
        .options(selectinload(Visit.hcp), selectinload(Visit.hco))
        .filter(
            Visit.rep_id == report.rep_id,
            Visit.status.in_(["completed", "not_visited"]),
        )
        .order_by(Visit.actual_date.asc().nulls_last(), Visit.planned_date.asc())
        .all()
    )

    activities: list[dict] = []
    planned_completed = 0
    unplanned_completed = 0
    not_visited_count = 0
    follow_ups_count = 0

    for v in visits:
        v_date = v.visit_date
        if v_date is None and (v.actual_date or v.planned_date):
            raw_dt = v.actual_date or v.planned_date
            dt = raw_dt if raw_dt.tzinfo else raw_dt.replace(tzinfo=timezone.utc)
            v_date = dt.astimezone(tz).date()
        if v_date != report.report_date:
            continue
        v_type = "unplanned" if v.is_unplanned else "planned"
        if v.status == "completed":
            if v.is_unplanned:
                unplanned_completed += 1
            else:
                planned_completed += 1
        elif v.status == "not_visited":
            not_visited_count += 1
        if v.next_visit_date is not None:
            follow_ups_count += 1
        activities.append({
            "id": str(v.id),
            "visit_code": v.visit_code,
            "hcp_id": str(v.hcp_id),
            "hcp_name": v.hcp.full_name if v.hcp else None,
            "hcp_name_ar": v.hcp.full_name_ar if v.hcp else None,
            "hco_name": v.hco.name if v.hco else None,
            "visit_type": v_type,
            "status": v.status,
            "outcome": v.outcome,
            "reaction": v.reaction,
            "notes": v.notes,
            "next_visit_date": v.next_visit_date,
            "not_visited_reason": v.not_visited_reason,
            "activity_time": v.actual_date or v.planned_date,
            "samples_quantity": float(v.samples_quantity or 0),
        })

    history = get_daily_report_history(db, report_id, current_user)
    return {
        "report": report,
        "activities": activities,
        "summary": {
            "total_actual_visits": planned_completed + unplanned_completed,
            "planned_completed": planned_completed,
            "unplanned_completed": unplanned_completed,
            "not_visited_count": not_visited_count,
            "follow_ups_count": follow_ups_count,
        },
        "history": history,
    }


def get_daily_report_history(
    db: Session,
    report_id: uuid.UUID,
    current_user: User,
) -> list[DailyReportHistory]:
    report = db.execute(select(DailyReport).where(DailyReport.id == report_id)).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")

    scoped = get_scoped_user_ids(db, current_user, include_inactive=True)
    if scoped is not None and report.rep_id not in scoped:
        raise HTTPException(status_code=403, detail="Daily Report belongs to an employee outside your scope.")

    return list(
        db.execute(
            select(DailyReportHistory)
            .where(DailyReportHistory.report_id == report_id)
            .order_by(DailyReportHistory.created_at.desc(), DailyReportHistory.version.desc())
        )
        .scalars()
        .all()
    )


def get_daily_report_summary(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    rep_id: Optional[uuid.UUID] = None,
) -> dict:
    now_local, cfg = get_local_now(db)
    today_local = now_local.date()
    eff_end = end_date or today_local
    eff_start = start_date or (eff_end - timedelta(days=6))
    if eff_start > eff_end:
        raise HTTPException(status_code=400, detail="start_date cannot be after end_date.")

    scoped = get_scoped_rep_ids(db, current_user, include_inactive=True)
    if rep_id is not None:
        if scoped is not None and rep_id not in scoped:
            raise HTTPException(status_code=403, detail="Representative is outside your organizational scope.")
        target_rep_ids = {rep_id}
    elif scoped is not None:
        target_rep_ids = scoped
    else:
        target_rep_ids = set(
            db.execute(select(User.id).where(User.role == "rep", User.is_active.is_(True))).scalars().all()
        )

    # Configured holidays in range
    holiday_dates = set(
        db.execute(
            select(BusinessPlanHoliday.holiday_date).where(
                BusinessPlanHoliday.holiday_date >= eff_start,
                BusinessPlanHoliday.holiday_date <= eff_end,
            )
        ).scalars().all()
    )

    working_dates: list[date] = []
    cur = eff_start
    while cur <= eff_end:
        if cur.weekday() in (cfg.working_days or []) and cur not in holiday_dates:
            working_dates.append(cur)
        cur += timedelta(days=1)

    reports = list_daily_reports(db, current_user, rep_id=rep_id, start_date=eff_start, end_date=eff_end)
    submitted_report_keys = {(r.rep_id, r.report_date) for r in reports if r.status != "draft"}

    # Count visits directly from Visit & approved VisitPlanItem tables for accurate live KPIs
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    planned_visits = 0             # completed, non-cancelled planned visits
    scheduled_visit_rows = 0       # scheduled, non-cancelled planned visits
    not_visited_visit_rows = 0     # not_visited planned visits
    unplanned_visits = 0           # completed, non-cancelled unplanned visits
    unlinked_plan_items = 0        # approved VisitPlanItem(planned) with no Visit
    unlinked_not_visited_items = 0 # approved VisitPlanItem(not_visited) with no Visit

    obligated_keys: set[tuple[uuid.UUID, date]] = set()

    if target_rep_ids:
        v_rows = db.execute(
            select(Visit).where(
                Visit.rep_id.in_(target_rep_ids),
                Visit.status.notin_(["cancelled", "rescheduled"]),
            )
        ).scalars().all()
        for v in v_rows:
            v_date = v.visit_date
            if v_date is None and v.planned_date is not None:
                dt = v.planned_date if v.planned_date.tzinfo else v.planned_date.replace(tzinfo=timezone.utc)
                v_date = dt.astimezone(tz).date()
            if v_date is not None and eff_start <= v_date <= eff_end:
                obligated_keys.add((v.rep_id, v_date))
                if v.is_unplanned:
                    if v.status == "completed":
                        unplanned_visits += 1
                else:
                    if v.status == "completed":
                        planned_visits += 1
                    elif v.status == "scheduled":
                        scheduled_visit_rows += 1
                    elif v.status == "not_visited":
                        not_visited_visit_rows += 1

        linked_plan_item_ids = select(Visit.plan_item_id).where(Visit.plan_item_id.isnot(None))
        unlinked_items = db.execute(
            select(VisitPlan.rep_id, VisitPlanItem.planned_date, VisitPlanItem.status)
            .join(VisitPlan, VisitPlan.id == VisitPlanItem.plan_id)
            .where(
                VisitPlan.rep_id.in_(target_rep_ids),
                VisitPlan.status == "approved",
                VisitPlanItem.status.in_(["planned", "not_visited"]),
                VisitPlanItem.visit_id.is_(None),
                VisitPlanItem.id.notin_(linked_plan_item_ids),
                VisitPlanItem.planned_date >= eff_start,
                VisitPlanItem.planned_date <= eff_end,
            )
        ).all()
        for p_rep_id, p_date, st in unlinked_items:
            if p_date is not None:
                obligated_keys.add((p_rep_id, p_date))
            if st == "planned":
                unlinked_plan_items += 1
            elif st == "not_visited":
                unlinked_not_visited_items += 1

    scheduled_planned_visits = scheduled_visit_rows + unlinked_plan_items
    not_visited_planned_visits = not_visited_visit_rows + unlinked_not_visited_items
    eligible_planned_visits = planned_visits + scheduled_planned_visits + not_visited_planned_visits
    total_visits = planned_visits + unplanned_visits
    call_rate = round((planned_visits / eligible_planned_visits) * 100, 1) if eligible_planned_visits > 0 else None

    # Missing reports: working days up to yesterday (or today if past deadline),
    # never counting days before the Rep account was created.
    passed_deadline_today = _is_submission_late(now_local, today_local, cfg.daily_report_deadline_time)
    rep_users = (
        {
            u.id: u
            for u in db.execute(select(User).where(User.id.in_(target_rep_ids), User.is_active.is_(True))).scalars().all()
        }
        if target_rep_ids
        else {}
    )

    rep_created_dates = {
        rid: (
            (ru.created_at if ru.created_at.tzinfo else ru.created_at.replace(tzinfo=timezone.utc))
            .astimezone(tz)
            .date()
        )
        for rid, ru in rep_users.items()
    }

    from app.models.field_planning import EmployeeLeave

    active_leaves = (
        db.execute(
            select(EmployeeLeave).where(
                EmployeeLeave.user_id.in_(target_rep_ids),
                EmployeeLeave.status.in_(("active", "approved")),
                EmployeeLeave.start_date <= eff_end,
                EmployeeLeave.end_date >= eff_start,
            )
        )
        .scalars()
        .all()
        if target_rep_ids
        else []
    )
    leave_keys: set[tuple[uuid.UUID, date]] = set()
    for lv in active_leaves:
        cur_d = max(eff_start, lv.start_date)
        end_d = min(eff_end, lv.end_date)
        while cur_d <= end_d:
            leave_keys.add((lv.user_id, cur_d))
            cur_d += timedelta(days=1)

    leave_days_count = sum(
        1
        for wd in working_dates
        for rid in rep_users
        if wd >= rep_created_dates[rid] and (rid, wd) in leave_keys
    )

    missing: list[dict] = []
    for wd in working_dates:
        if wd > today_local:
            continue
        if wd == today_local and not passed_deadline_today:
            continue
        for rid, ru in rep_users.items():
            if wd < rep_created_dates[rid]:
                continue
            if (rid, wd) in leave_keys:
                continue
            if (rid, wd) not in obligated_keys:
                continue
            if (rid, wd) not in submitted_report_keys:
                missing.append({
                    "rep_id": str(rid),
                    "rep_name": ru.full_name,
                    "report_date": wd,
                    "status": "Missing Report",
                })

    return {
        "start_date": eff_start,
        "end_date": eff_end,
        "working_days_count": len(working_dates),
        "planned_visits": planned_visits,
        "scheduled_planned_visits": scheduled_planned_visits,
        "not_visited_planned_visits": not_visited_planned_visits,
        "eligible_planned_visits": eligible_planned_visits,
        "unplanned_visits": unplanned_visits,
        "total_visits": total_visits,
        "call_rate": call_rate,
        "draft_reports": sum(1 for r in reports if r.status == "draft"),
        "submitted_reports": sum(1 for r in reports if r.status == "submitted"),
        "approved_reports": sum(1 for r in reports if r.status == "approved"),
        "rejected_reports": sum(1 for r in reports if r.status == "rejected"),
        "late_reports": sum(1 for r in reports if r.status != "draft" and r.is_late),
        "leave_days_count": leave_days_count,
        "missing_reports_count": len(missing),
        "missing_reports": missing,
    }

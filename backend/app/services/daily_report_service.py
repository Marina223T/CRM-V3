from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.daily_report import BusinessPlanConfig, BusinessPlanHoliday, DailyReport
from app.models.user import User
from app.models.visit import Visit
from app.schemas.daily_report import (
    BusinessPlanConfigUpdate,
    BusinessPlanHolidayCreate,
    DailyReportAdminCorrectRequest,
    DailyReportRejectRequest,
    DailyReportSubmitRequest,
    DailyReportUpdateRequest,
)
from app.services.audit_service import log_action
from app.services.org_scope import get_scoped_rep_ids, is_rep_in_scope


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


def _count_visits_for_rep_date(db: Session, rep_id: uuid.UUID, report_date: date, tz_name: str) -> tuple[int, int, int]:
    try:
        tz = ZoneInfo(tz_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    visits = db.execute(
        select(Visit).where(
            Visit.rep_id == rep_id,
            Visit.status != "cancelled",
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
    if current_user.role != "rep":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Medical Representatives can submit Daily Reports.",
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
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Daily Report for {target_date} has already been submitted.",
        )

    planned, unplanned, total = _count_visits_for_rep_date(db, current_user.id, target_date, cfg.timezone_name)
    is_late = _is_submission_late(now_local, target_date, cfg.daily_report_deadline_time)
    now_utc = _utc_now()

    report = DailyReport(
        rep_id=current_user.id,
        report_date=target_date,
        status="submitted",
        is_late=is_late,
        submitted_at=now_utc,
        summary_notes=payload.summary_notes.strip() if payload.summary_notes else None,
        planned_visits_count=planned,
        unplanned_visits_count=unplanned,
        total_visits_count=total,
    )
    db.add(report)
    db.flush()

    log_action(
        db=db,
        action="DAILY_REPORT_SUBMITTED",
        actor_id=current_user.id,
        target_type="DailyReport",
        target_id=str(report.id),
        new_value={
            "report_date": str(target_date),
            "is_late": is_late,
            "total_visits_count": total,
        },
    )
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
    if report.rep_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own Daily Reports.")
    if report.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Approved Daily Reports are locked and cannot be edited.",
        )

    cfg = get_or_create_business_plan_config(db)
    planned, unplanned, total = _count_visits_for_rep_date(db, report.rep_id, report.report_date, cfg.timezone_name)
    old_val = {
        "status": report.status,
        "summary_notes": report.summary_notes,
        "total_visits_count": report.total_visits_count,
    }
    report.summary_notes = payload.summary_notes.strip() if payload.summary_notes is not None else report.summary_notes
    report.planned_visits_count = planned
    report.unplanned_visits_count = unplanned
    report.total_visits_count = total
    report.status = "submitted"
    report.resubmitted_at = _utc_now()
    report.updated_at = _utc_now()
    db.flush()

    log_action(
        db=db,
        action="DAILY_REPORT_RESUBMITTED",
        actor_id=current_user.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value=old_val,
        new_value={
            "status": report.status,
            "summary_notes": report.summary_notes,
            "total_visits_count": report.total_visits_count,
        },
    )
    return report


def _ensure_can_review(db: Session, actor: User, rep_id: uuid.UUID) -> None:
    if actor.role == "admin":
        return
    if actor.role not in ("first_line_manager", "business_unit_manager"):
        raise HTTPException(status_code=403, detail="Only managers or administrators can review Daily Reports.")
    if not is_rep_in_scope(db, actor, rep_id, include_inactive=True):
        raise HTTPException(status_code=403, detail="Daily Report belongs to a representative outside your scope.")


def approve_daily_report(db: Session, report_id: uuid.UUID, actor: User) -> DailyReport:
    report = db.execute(select(DailyReport).where(DailyReport.id == report_id).with_for_update()).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Daily Report not found.")
    _ensure_can_review(db, actor, report.rep_id)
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

    log_action(
        db=db,
        action="DAILY_REPORT_APPROVED",
        actor_id=actor.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value={"status": old_status},
        new_value={"status": "approved", "total_visits_count": total},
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

    log_action(
        db=db,
        action="DAILY_REPORT_REJECTED",
        actor_id=actor.id,
        target_type="DailyReport",
        target_id=str(report.id),
        old_value={"status": old_status},
        new_value={"status": "rejected", "rejection_reason": clean_reason},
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
    report.updated_at = _utc_now()
    db.flush()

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
    if current_user.role == "marketing_manager":
        raise HTTPException(status_code=403, detail="Marketing Managers do not have access to Daily Reports.")

    scoped = get_scoped_rep_ids(db, current_user, include_inactive=True)
    stmt = select(DailyReport)
    if scoped is not None:
        if not scoped:
            return []
        stmt = stmt.where(DailyReport.rep_id.in_(scoped))
    if rep_id is not None:
        if scoped is not None and rep_id not in scoped:
            raise HTTPException(status_code=403, detail="Representative is outside your organizational scope.")
        stmt = stmt.where(DailyReport.rep_id == rep_id)
    if status_filter:
        stmt = stmt.where(DailyReport.status == status_filter)
    if start_date:
        stmt = stmt.where(DailyReport.report_date >= start_date)
    if end_date:
        stmt = stmt.where(DailyReport.report_date <= end_date)

    return list(db.execute(stmt.order_by(DailyReport.report_date.desc(), DailyReport.submitted_at.desc())).scalars().all())


def get_daily_report_summary(
    db: Session,
    current_user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    rep_id: Optional[uuid.UUID] = None,
) -> dict:
    if current_user.role == "marketing_manager":
        raise HTTPException(status_code=403, detail="Marketing Managers do not have access to Daily Report analytics.")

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
    report_keys = {(r.rep_id, r.report_date) for r in reports}

    # Count visits directly from Visit table for accurate live Call Rate
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    planned_visits = 0
    unplanned_visits = 0
    if target_rep_ids:
        v_rows = db.execute(
            select(Visit).where(Visit.rep_id.in_(target_rep_ids), Visit.status != "cancelled")
        ).scalars().all()
        for v in v_rows:
            v_date = v.visit_date
            if v_date is None and v.planned_date is not None:
                dt = v.planned_date if v.planned_date.tzinfo else v.planned_date.replace(tzinfo=timezone.utc)
                v_date = dt.astimezone(tz).date()
            if v_date is not None and eff_start <= v_date <= eff_end:
                if v.is_unplanned:
                    unplanned_visits += 1
                else:
                    planned_visits += 1

    total_visits = planned_visits + unplanned_visits
    rep_count = max(1, len(target_rep_ids)) if target_rep_ids else 0
    denom = len(working_dates) * rep_count
    call_rate = round(total_visits / denom, 2) if denom > 0 else 0.0

    # Missing reports: working days up to yesterday (or today if past deadline)
    passed_deadline_today = _is_submission_late(now_local, today_local, cfg.daily_report_deadline_time)
    rep_users = (
        {
            u.id: u
            for u in db.execute(select(User).where(User.id.in_(target_rep_ids), User.is_active.is_(True))).scalars().all()
        }
        if target_rep_ids
        else {}
    )

    missing: list[dict] = []
    for wd in working_dates:
        if wd > today_local:
            continue
        if wd == today_local and not passed_deadline_today:
            continue
        for rid, ru in rep_users.items():
            if (rid, wd) not in report_keys:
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
        "unplanned_visits": unplanned_visits,
        "total_visits": total_visits,
        "call_rate": call_rate,
        "submitted_reports": sum(1 for r in reports if r.status == "submitted"),
        "approved_reports": sum(1 for r in reports if r.status == "approved"),
        "rejected_reports": sum(1 for r in reports if r.status == "rejected"),
        "late_reports": sum(1 for r in reports if r.is_late),
        "missing_reports_count": len(missing),
        "missing_reports": missing,
    }

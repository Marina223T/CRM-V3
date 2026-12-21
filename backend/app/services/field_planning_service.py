"""
Service layer for:
A. Per-employee leave (vacations) + enforcement + calendar/report visibility
B. Monthly field days per employee (entered vs derived from Business Plan, minus leave)
C. Company default & per-user daily visit rate + Monthly visit targets (required/done/remaining)
D. Doctor visit caps persisted per customer class + enforcement & admin override
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from typing import Optional
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.daily_report import BusinessPlanConfig, BusinessPlanHoliday
from app.models.field_planning import (
    DoctorVisitCapPolicy,
    EmployeeLeave,
    EmployeeMonthlyFieldDays,
    EmployeeMonthlyFieldDaysLog,
    VisitRateConfig,
)
from app.models.hcp import HCP
from app.models.user import User
from app.models.visit import Visit
from app.schemas.field_planning import (
    DoctorVisitCapPolicyItem,
    EmployeeLeaveCreate,
    FieldDaysSetItem,
)
from app.services.audit_service import log_action
from app.services.org_scope import get_scoped_rep_ids, is_rep_in_scope


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_bp_config(db: Session) -> BusinessPlanConfig:
    cfg = db.execute(select(BusinessPlanConfig).limit(1)).scalar_one_or_none()
    if cfg is None:
        cfg = BusinessPlanConfig(
            working_days=[6, 0, 1, 2, 3],
            daily_report_deadline_time="18:00",
            timezone_name="Africa/Cairo",
        )
        db.add(cfg)
        db.flush()
    return cfg


def _assert_can_manage_user(db: Session, actor: User, target_user_id: uuid.UUID) -> User:
    target = db.execute(select(User).where(User.id == target_user_id)).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Employee not found.")
    if actor.role == "admin":
        return target
    if actor.role in ("first_line_manager", "business_unit_manager"):
        if is_rep_in_scope(db, actor, target_user_id, include_inactive=True):
            return target
        raise HTTPException(status_code=403, detail="Employee is outside your management scope.")
    raise HTTPException(status_code=403, detail="Insufficient permissions to manage this employee.")


def _visible_user_ids(db: Session, actor: User) -> set[uuid.UUID]:
    if actor.role == "admin":
        return set(db.execute(select(User.id).where(User.role == "rep", User.is_active.is_(True))).scalars().all())
    if actor.role in ("first_line_manager", "business_unit_manager"):
        return get_scoped_rep_ids(db, actor, include_inactive=False)
    return {actor.id}


# ─── A. Per-Employee Leave ────────────────────────────────────────────────────

APPROVED_LEAVE_STATUSES = ("active", "approved")
BLOCKING_LEAVE_STATUSES = ("active", "approved", "pending")


def create_leave(db: Session, payload: EmployeeLeaveCreate, actor: User) -> EmployeeLeave:
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Leave end_date must be on or after start_date.")

    target_user_id = payload.user_id or actor.id
    now_utc = _utc_now()

    if actor.role == "rep":
        if target_user_id != actor.id:
            raise HTTPException(status_code=403, detail="You can only request leave for yourself.")
        target = actor
        initial_status = "pending"
        decided_by_id = None
        decided_at = None
    elif actor.role in ("admin", "first_line_manager", "business_unit_manager"):
        target = _assert_can_manage_user(db, actor, target_user_id)
        initial_status = "approved"
        decided_by_id = actor.id
        decided_at = now_utc
    else:
        raise HTTPException(status_code=403, detail="Insufficient permissions to create leave.")

    overlap = db.execute(
        select(EmployeeLeave).where(
            EmployeeLeave.user_id == target.id,
            EmployeeLeave.status.in_(BLOCKING_LEAVE_STATUSES),
            EmployeeLeave.start_date <= payload.end_date,
            EmployeeLeave.end_date >= payload.start_date,
        )
    ).scalar_one_or_none()
    if overlap is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{target.full_name} already has a {overlap.status} leave overlapping {overlap.start_date} to {overlap.end_date}.",
        )

    leave = EmployeeLeave(
        user_id=target.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason.strip() if payload.reason else None,
        status=initial_status,
        created_by_id=actor.id,
        created_at=now_utc,
        decided_by_id=decided_by_id,
        decided_at=decided_at,
    )
    db.add(leave)
    db.flush()

    log_action(
        db=db,
        action="EMPLOYEE_LEAVE_CREATED",
        actor_id=actor.id,
        target_type="EmployeeLeave",
        target_id=str(leave.id),
        new_value={
            "user_id": str(target.id),
            "status": initial_status,
            "start_date": str(payload.start_date),
            "end_date": str(payload.end_date),
            "reason": leave.reason,
            "created_at": now_utc.isoformat(),
        },
    )
    return leave


def list_leaves(
    db: Session,
    actor: User,
    user_id: Optional[uuid.UUID] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    include_cancelled: bool = False,
    status_filter: Optional[str] = None,
) -> list[EmployeeLeave]:
    q = select(EmployeeLeave)
    if status_filter:
        if status_filter == "approved":
            q = q.where(EmployeeLeave.status.in_(APPROVED_LEAVE_STATUSES))
        else:
            q = q.where(EmployeeLeave.status == status_filter)
    elif not include_cancelled:
        q = q.where(EmployeeLeave.status != "cancelled")

    if actor.role == "admin":
        if user_id:
            q = q.where(EmployeeLeave.user_id == user_id)
    elif actor.role in ("first_line_manager", "business_unit_manager"):
        scoped = get_scoped_rep_ids(db, actor, include_inactive=True) | {actor.id}
        if user_id:
            if user_id not in scoped:
                raise HTTPException(status_code=403, detail="Employee is outside your management scope.")
            q = q.where(EmployeeLeave.user_id == user_id)
        else:
            q = q.where(EmployeeLeave.user_id.in_(scoped))
    else:
        if user_id and user_id != actor.id:
            raise HTTPException(status_code=403, detail="You can only view your own leave records.")
        q = q.where(EmployeeLeave.user_id == actor.id)

    if start_date:
        q = q.where(EmployeeLeave.end_date >= start_date)
    if end_date:
        q = q.where(EmployeeLeave.start_date <= end_date)

    return list(db.execute(q.order_by(EmployeeLeave.start_date.desc())).scalars().all())


def cancel_leave(db: Session, leave_id: uuid.UUID, actor: User) -> EmployeeLeave:
    leave = db.execute(select(EmployeeLeave).where(EmployeeLeave.id == leave_id).with_for_update()).scalar_one_or_none()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave record not found.")

    if actor.role == "rep":
        if leave.user_id != actor.id:
            raise HTTPException(status_code=403, detail="You can only cancel your own leave requests.")
        if leave.status != "pending":
            raise HTTPException(status_code=409, detail="Reps can only cancel pending leave requests.")
    else:
        _assert_can_manage_user(db, actor, leave.user_id)
        if leave.status in ("cancelled", "rejected"):
            raise HTTPException(status_code=409, detail=f"Leave record is already {leave.status}.")

    prev_status = leave.status
    now_utc = _utc_now()
    leave.status = "cancelled"
    leave.cancelled_by_id = actor.id
    leave.cancelled_at = now_utc
    db.flush()

    log_action(
        db=db,
        action="EMPLOYEE_LEAVE_CANCELLED",
        actor_id=actor.id,
        target_type="EmployeeLeave",
        target_id=str(leave.id),
        old_value={"status": prev_status},
        new_value={"status": "cancelled", "cancelled_at": now_utc.isoformat()},
    )
    return leave


def decide_leave(
    db: Session,
    leave_id: uuid.UUID,
    actor: User,
    decision: str,
    comment: Optional[str] = None,
) -> EmployeeLeave:
    if decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="Invalid leave decision.")
    if actor.role not in ("admin", "first_line_manager", "business_unit_manager"):
        raise HTTPException(status_code=403, detail="Only administrators or managers can approve or reject leave requests.")

    leave = db.execute(select(EmployeeLeave).where(EmployeeLeave.id == leave_id).with_for_update()).scalar_one_or_none()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave record not found.")
    if leave.user_id == actor.id:
        raise HTTPException(status_code=403, detail="You cannot approve or reject your own leave request.")

    target = _assert_can_manage_user(db, actor, leave.user_id)
    if leave.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Only pending leave requests can be {decision} (current status: {leave.status}).",
        )

    if decision == "approved":
        overlap = db.execute(
            select(EmployeeLeave).where(
                EmployeeLeave.id != leave.id,
                EmployeeLeave.user_id == leave.user_id,
                EmployeeLeave.status.in_(APPROVED_LEAVE_STATUSES),
                EmployeeLeave.start_date <= leave.end_date,
                EmployeeLeave.end_date >= leave.start_date,
            )
        ).scalar_one_or_none()
        if overlap is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{target.full_name} already has an approved leave overlapping {overlap.start_date} to {overlap.end_date}.",
            )

    now_utc = _utc_now()
    clean_comment = comment.strip() if comment and comment.strip() else None
    leave.status = decision
    leave.decided_by_id = actor.id
    leave.decided_at = now_utc
    leave.decision_comment = clean_comment
    db.flush()

    log_action(
        db=db,
        action="EMPLOYEE_LEAVE_APPROVED" if decision == "approved" else "EMPLOYEE_LEAVE_REJECTED",
        actor_id=actor.id,
        target_type="EmployeeLeave",
        target_id=str(leave.id),
        old_value={"status": "pending"},
        new_value={
            "status": decision,
            "decision_comment": clean_comment,
            "decided_at": now_utc.isoformat(),
        },
    )
    return leave


def assert_not_on_leave(db: Session, user_id: uuid.UUID, target_date: date) -> None:
    leave = db.execute(
        select(EmployeeLeave).where(
            EmployeeLeave.user_id == user_id,
            EmployeeLeave.status.in_(APPROVED_LEAVE_STATUSES),
            EmployeeLeave.start_date <= target_date,
            EmployeeLeave.end_date >= target_date,
        )
    ).scalar_one_or_none()
    if leave is not None:
        rep = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
        rep_name = rep.full_name if rep else str(user_id)
        raise HTTPException(
            status_code=400,
            detail=f"{rep_name} is on leave on {target_date}; visits cannot be scheduled or planned on a leave day.",
        )


# ─── B. Monthly Field Days ────────────────────────────────────────────────────

def _month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def get_derived_working_days_in_month(db: Session, year: int, month: int) -> int:
    cfg = _get_bp_config(db)
    m_start, m_end = _month_bounds(year, month)
    holiday_dates = set(
        db.execute(
            select(BusinessPlanHoliday.holiday_date).where(
                BusinessPlanHoliday.holiday_date >= m_start,
                BusinessPlanHoliday.holiday_date <= m_end,
            )
        ).scalars().all()
    )
    working_days_set = set(cfg.working_days or [])
    count = 0
    for day in range(1, m_end.day + 1):
        d = date(year, month, day)
        if d.weekday() in working_days_set and d not in holiday_dates:
            count += 1
    return count


def count_user_leave_days_in_month(db: Session, user_id: uuid.UUID, year: int, month: int) -> int:
    """Count distinct working days in (year, month) covered by active leave for user_id."""
    cfg = _get_bp_config(db)
    m_start, m_end = _month_bounds(year, month)
    holiday_dates = set(
        db.execute(
            select(BusinessPlanHoliday.holiday_date).where(
                BusinessPlanHoliday.holiday_date >= m_start,
                BusinessPlanHoliday.holiday_date <= m_end,
            )
        ).scalars().all()
    )
    working_days_set = set(cfg.working_days or [])
    leaves = db.execute(
        select(EmployeeLeave).where(
            EmployeeLeave.user_id == user_id,
            EmployeeLeave.status.in_(APPROVED_LEAVE_STATUSES),
            EmployeeLeave.start_date <= m_end,
            EmployeeLeave.end_date >= m_start,
        )
    ).scalars().all()
    if not leaves:
        return 0
    leave_dates: set[date] = set()
    for lv in leaves:
        s = max(m_start, lv.start_date)
        e = min(m_end, lv.end_date)
        for day in range(s.day, e.day + 1):
            d = date(year, month, day)
            if d.weekday() in working_days_set and d not in holiday_dates:
                leave_dates.add(d)
    return len(leave_dates)


def set_field_days(db: Session, item: FieldDaysSetItem, actor: User) -> EmployeeMonthlyFieldDays:
    target = _assert_can_manage_user(db, actor, item.user_id)
    if target.role != "rep":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot set field days for {target.full_name} ({target.role}); only medical representatives (rep) can have monthly field days.",
        )
    now_utc = _utc_now()

    rec = db.execute(
        select(EmployeeMonthlyFieldDays)
        .where(
            EmployeeMonthlyFieldDays.user_id == item.user_id,
            EmployeeMonthlyFieldDays.year == item.year,
            EmployeeMonthlyFieldDays.month == item.month,
        )
        .with_for_update()
    ).scalar_one_or_none()

    prev_val = rec.field_days if rec is not None else None
    if rec is None:
        rec = EmployeeMonthlyFieldDays(
            user_id=item.user_id,
            year=item.year,
            month=item.month,
            field_days=item.field_days,
            set_by_id=actor.id,
            set_at=now_utc,
            updated_at=now_utc,
        )
        db.add(rec)
        db.flush()
    else:
        rec.field_days = item.field_days
        rec.set_by_id = actor.id
        rec.set_at = now_utc
        rec.updated_at = now_utc
        db.flush()

    db.add(
        EmployeeMonthlyFieldDaysLog(
            record_id=rec.id,
            user_id=item.user_id,
            year=item.year,
            month=item.month,
            previous_field_days=prev_val,
            new_field_days=item.field_days,
            changed_by_id=actor.id,
            changed_at=now_utc,
        )
    )
    log_action(
        db=db,
        action="EMPLOYEE_FIELD_DAYS_SET",
        actor_id=actor.id,
        target_type="EmployeeMonthlyFieldDays",
        target_id=str(rec.id),
        old_value={"field_days": prev_val},
        new_value={"user_id": str(item.user_id), "year": item.year, "month": item.month, "field_days": item.field_days},
    )
    return rec


def bulk_set_field_days(
    db: Session,
    items: list[FieldDaysSetItem],
    actor: User,
) -> tuple[list[str], list[dict]]:
    saved_user_ids: list[str] = []
    skipped: list[dict] = []
    for item in items:
        target = _assert_can_manage_user(db, actor, item.user_id)
        if target.role != "rep":
            skipped.append({
                "user_id": str(target.id),
                "user_name": target.full_name,
                "role": target.role,
                "reason": (
                    f"User {target.full_name} has role '{target.role}'; "
                    "only medical representatives (rep) can have monthly field days."
                ),
            })
            continue
        set_field_days(db, item, actor)
        saved_user_ids.append(str(target.id))
    return saved_user_ids, skipped


def get_field_days_summary(
    db: Session,
    actor: User,
    year: int,
    month: int,
    user_id: Optional[uuid.UUID] = None,
) -> list[dict]:
    visible_ids = _visible_user_ids(db, actor)
    if user_id is not None:
        if actor.role != "admin" and user_id not in visible_ids:
            raise HTTPException(status_code=403, detail="Employee is outside your scope.")
        target_ids = [user_id]
    else:
        target_ids = sorted(visible_ids, key=str)

    if not target_ids:
        return []

    users = {
        u.id: u
        for u in db.execute(select(User).where(User.id.in_(target_ids)).order_by(User.full_name)).scalars().all()
    }
    entered_map = {
        r.user_id: r
        for r in db.execute(
            select(EmployeeMonthlyFieldDays).where(
                EmployeeMonthlyFieldDays.user_id.in_(target_ids),
                EmployeeMonthlyFieldDays.year == year,
                EmployeeMonthlyFieldDays.month == month,
            )
        ).scalars().all()
    }
    derived = get_derived_working_days_in_month(db, year, month)

    out: list[dict] = []
    for uid, u in users.items():
        rec = entered_map.get(uid)
        source = "entered" if rec is not None else "derived"
        entered_val = rec.field_days if rec is not None else None
        base_val = entered_val if entered_val is not None else derived
        leave_days = count_user_leave_days_in_month(db, uid, year, month)
        effective = max(0, base_val - leave_days)
        out.append({
            "user_id": str(uid),
            "user_name": u.full_name,
            "role": u.role,
            "year": year,
            "month": month,
            "source": source,
            "entered_field_days": entered_val,
            "derived_field_days": derived,
            "base_field_days": base_val,
            "leave_days": leave_days,
            "effective_field_days": effective,
            "set_by_id": str(rec.set_by_id) if rec and rec.set_by_id else None,
            "set_by_name": rec.set_by.full_name if rec and rec.set_by else None,
            "set_at": rec.set_at if rec else None,
        })
    return out


# ─── C. Visit Rate & Monthly Visit Targets ────────────────────────────────────

def get_visit_rates(db: Session) -> dict:
    rows = db.execute(select(VisitRateConfig)).scalars().all()
    company_rate: Optional[int] = None
    overrides: list[dict] = []
    for r in rows:
        if r.user_id is None:
            company_rate = r.daily_rate
        else:
            overrides.append({
                "user_id": str(r.user_id),
                "user_name": r.user.full_name if r.user else None,
                "daily_rate": r.daily_rate,
                "updated_at": r.updated_at,
            })
    return {"company_daily_rate": company_rate, "overrides": overrides}


def set_company_visit_rate(db: Session, daily_rate: int, actor: User) -> dict:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can configure the daily visit rate.")
    rec = db.execute(select(VisitRateConfig).where(VisitRateConfig.user_id.is_(None)).with_for_update()).scalar_one_or_none()
    now_utc = _utc_now()
    old_rate = rec.daily_rate if rec else None
    if rec is None:
        rec = VisitRateConfig(user_id=None, daily_rate=daily_rate, updated_by_id=actor.id, updated_at=now_utc)
        db.add(rec)
    else:
        rec.daily_rate = daily_rate
        rec.updated_by_id = actor.id
        rec.updated_at = now_utc
    db.flush()
    log_action(
        db=db,
        action="COMPANY_VISIT_RATE_UPDATED",
        actor_id=actor.id,
        target_type="VisitRateConfig",
        target_id=str(rec.id),
        old_value={"daily_rate": old_rate},
        new_value={"daily_rate": daily_rate},
    )
    return get_visit_rates(db)


def set_user_visit_rate(db: Session, user_id: uuid.UUID, daily_rate: int, actor: User) -> dict:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can configure per-user visit rate overrides.")
    target = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Employee not found.")
    rec = db.execute(select(VisitRateConfig).where(VisitRateConfig.user_id == user_id).with_for_update()).scalar_one_or_none()
    now_utc = _utc_now()
    old_rate = rec.daily_rate if rec else None
    if rec is None:
        rec = VisitRateConfig(user_id=user_id, daily_rate=daily_rate, updated_by_id=actor.id, updated_at=now_utc)
        db.add(rec)
    else:
        rec.daily_rate = daily_rate
        rec.updated_by_id = actor.id
        rec.updated_at = now_utc
    db.flush()
    log_action(
        db=db,
        action="USER_VISIT_RATE_OVERRIDE_UPDATED",
        actor_id=actor.id,
        target_type="VisitRateConfig",
        target_id=str(rec.id),
        old_value={"user_id": str(user_id), "daily_rate": old_rate},
        new_value={"user_id": str(user_id), "daily_rate": daily_rate},
    )
    return get_visit_rates(db)


def delete_user_visit_rate(db: Session, user_id: uuid.UUID, actor: User) -> dict:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can remove per-user visit rate overrides.")
    rec = db.execute(select(VisitRateConfig).where(VisitRateConfig.user_id == user_id)).scalar_one_or_none()
    if rec:
        db.delete(rec)
        db.flush()
    return get_visit_rates(db)


def get_monthly_visit_targets(
    db: Session,
    actor: User,
    year: int,
    month: int,
    user_id: Optional[uuid.UUID] = None,
) -> list[dict]:
    fd_items = get_field_days_summary(db, actor, year, month, user_id=user_id)
    if not fd_items:
        return []

    rates = get_visit_rates(db)
    company_rate = rates["company_daily_rate"]
    override_map = {o["user_id"]: o["daily_rate"] for o in rates["overrides"]}

    cfg = _get_bp_config(db)
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")
    m_start, m_end = _month_bounds(year, month)

    uid_objs = [uuid.UUID(i["user_id"]) for i in fd_items]
    completed_visits = db.execute(
        select(Visit).where(Visit.rep_id.in_(uid_objs), Visit.status == "completed")
    ).scalars().all()

    done_by_rep: dict[str, int] = {str(uid): 0 for uid in uid_objs}
    for v in completed_visits:
        v_date = v.visit_date
        if v_date is None and v.planned_date is not None:
            dt = v.planned_date if v.planned_date.tzinfo else v.planned_date.replace(tzinfo=timezone.utc)
            v_date = dt.astimezone(tz).date()
        if v_date is not None and m_start <= v_date <= m_end:
            rid_str = str(v.rep_id)
            done_by_rep[rid_str] = done_by_rep.get(rid_str, 0) + 1

    out: list[dict] = []
    for item in fd_items:
        uid_str = item["user_id"]
        done = done_by_rep.get(uid_str, 0)
        if uid_str in override_map:
            eff_rate: Optional[int] = override_map[uid_str]
            rate_source = "user_override"
        elif company_rate is not None:
            eff_rate = company_rate
            rate_source = "company_default"
        else:
            eff_rate = None
            rate_source = "not_configured"

        if eff_rate is None:
            required: Optional[int] = None
            remaining: Optional[int] = None
            progress_pct: Optional[float] = None
            below_target = False
        else:
            required = item["effective_field_days"] * eff_rate
            remaining = max(0, required - done)
            progress_pct = round((done / required) * 100, 1) if required > 0 else None
            below_target = required > 0 and done < required

        out.append({
            "user_id": uid_str,
            "user_name": item["user_name"],
            "year": year,
            "month": month,
            "field_days_source": item["source"],
            "base_field_days": item["base_field_days"],
            "leave_days": item["leave_days"],
            "effective_field_days": item["effective_field_days"],
            "effective_daily_rate": eff_rate,
            "rate_source": rate_source,
            "required_visits": required,
            "done_visits": done,
            "remaining_visits": remaining,
            "gap_visits": remaining,
            "progress_pct": progress_pct,
            "below_target": below_target,
        })
    return out


def compute_monthly_target_team_totals(items: list[dict]) -> dict:
    configured = [i for i in items if i["rate_source"] != "not_configured" and i["required_visits"] is not None]
    unconfigured_count = len(items) - len(configured)
    if not configured:
        return {
            "configured_reps_count": 0,
            "unconfigured_reps_count": unconfigured_count,
            "total_required_visits": None,
            "total_done_visits": None,
            "total_remaining_visits": None,
            "team_progress_pct": None,
        }
    total_req = sum(int(i["required_visits"]) for i in configured)
    total_done = sum(int(i["done_visits"]) for i in configured)
    total_rem = max(0, total_req - total_done)
    pct = round((total_done / total_req) * 100, 1) if total_req > 0 else None
    return {
        "configured_reps_count": len(configured),
        "unconfigured_reps_count": unconfigured_count,
        "total_required_visits": total_req,
        "total_done_visits": total_done,
        "total_remaining_visits": total_rem,
        "team_progress_pct": pct,
    }


# ─── D. Doctor Visit Cap Policies & Enforcement ───────────────────────────────

def normalize_customer_class(raw: Optional[str]) -> str:
    val = (raw or "").strip()
    upper = val.upper()
    if upper in ("A", "CLASS A"):
        return "Class A"
    if upper in ("B", "CLASS B"):
        return "Class B"
    if upper in ("C", "CLASS C"):
        return "Class C"
    return val or "Class A"


def get_doctor_visit_caps(db: Session) -> list[DoctorVisitCapPolicy]:
    return list(
        db.execute(select(DoctorVisitCapPolicy).order_by(DoctorVisitCapPolicy.customer_class)).scalars().all()
    )


def update_doctor_visit_caps(
    db: Session,
    policies: list[DoctorVisitCapPolicyItem],
    actor: User,
) -> list[DoctorVisitCapPolicy]:
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can configure doctor visit cap policies.")

    now_utc = _utc_now()
    existing = {
        p.customer_class: p
        for p in db.execute(select(DoctorVisitCapPolicy).with_for_update()).scalars().all()
    }
    for p_in in policies:
        cls_name = normalize_customer_class(p_in.customer_class)
        rec = existing.get(cls_name)
        if rec is None:
            rec = DoctorVisitCapPolicy(
                customer_class=cls_name,
                target_visits=p_in.target_visits,
                period_months=p_in.period_months,
                updated_by_id=actor.id,
                updated_at=now_utc,
            )
            db.add(rec)
        else:
            rec.target_visits = p_in.target_visits
            rec.period_months = p_in.period_months
            rec.updated_by_id = actor.id
            rec.updated_at = now_utc
    db.flush()

    log_action(
        db=db,
        action="DOCTOR_VISIT_CAP_POLICIES_UPDATED",
        actor_id=actor.id,
        target_type="DoctorVisitCapPolicy",
        target_id="bulk",
        new_value=[
            {
                "customer_class": normalize_customer_class(p.customer_class),
                "target_visits": p.target_visits,
                "period_months": p.period_months,
            }
            for p in policies
        ],
    )
    return get_doctor_visit_caps(db)


def _period_bounds_for_months(ref_date: date, period_months: int) -> tuple[date, date]:
    total_months = ref_date.year * 12 + (ref_date.month - 1) - (period_months - 1)
    start_year, start_month_zero = divmod(total_months, 12)
    start_date = date(start_year, start_month_zero + 1, 1)
    end_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
    end_date = date(ref_date.year, ref_date.month, end_day)
    return start_date, end_date


def check_and_enforce_doctor_visit_cap(
    db: Session,
    *,
    hcp: HCP,
    ref_date: date,
    actor: User,
    override_reason: Optional[str] = None,
    exclude_visit_id: Optional[uuid.UUID] = None,
) -> None:
    cls_name = normalize_customer_class(hcp.classification)
    policy = db.execute(
        select(DoctorVisitCapPolicy).where(DoctorVisitCapPolicy.customer_class == cls_name)
    ).scalar_one_or_none()
    if policy is None:
        return

    p_start, p_end = _period_bounds_for_months(ref_date, policy.period_months)
    cfg = _get_bp_config(db)
    try:
        tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
    except Exception:
        tz = ZoneInfo("Africa/Cairo")

    q = select(Visit).where(
        Visit.hcp_id == hcp.id,
        Visit.status.notin_(["cancelled", "rescheduled"]),
    )
    if exclude_visit_id is not None:
        q = q.where(Visit.id != exclude_visit_id)
    visits = db.execute(q).scalars().all()

    recorded = 0
    for v in visits:
        vd = v.visit_date
        if vd is None and v.planned_date is not None:
            dt = v.planned_date if v.planned_date.tzinfo else v.planned_date.replace(tzinfo=timezone.utc)
            vd = dt.astimezone(tz).date()
        if vd is not None and p_start <= vd <= p_end:
            recorded += 1

    if recorded >= policy.target_visits:
        clean_override = (override_reason or "").strip()
        if actor.role == "admin" and clean_override:
            log_action(
                db=db,
                action="VISIT_CAP_ADMIN_OVERRIDDEN",
                actor_id=actor.id,
                target_type="HCP",
                target_id=str(hcp.id),
                new_value={
                    "doctor_name": hcp.full_name,
                    "customer_class": cls_name,
                    "cap": policy.target_visits,
                    "period_months": policy.period_months,
                    "recorded_visits": recorded,
                    "reason": clean_override,
                },
            )
            return True
        raise HTTPException(
            status_code=400,
            detail=(
                f"Visit cap exceeded for {hcp.full_name} ({cls_name}): "
                f"{recorded} visits already recorded against cap of {policy.target_visits} "
                f"per {policy.period_months} month(s)."
            ),
        )
    return False

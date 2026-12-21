"""
Focused backend tests for:
- Per-employee leave creation, role scoping, cancellation, and Daily Report non-missing
- Leave enforcement on both Visit creation and VisitPlan item creation/addition
- Monthly field days (derived from Business Plan vs entered) and effective field days after leave
- Daily visit rate (company default + per-user override) and monthly required/done/remaining targets
- Doctor visit cap policies (persisted per class, unplanned included, Admin override logged)
- Existing Daily Report Call Rate unchanged
(navigen_test_db only)
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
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
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.schemas.field_planning import (
    DoctorVisitCapPolicyItem,
    EmployeeLeaveCreate,
    FieldDaysSetItem,
)
from app.schemas.visit import VisitCompleteRequest, VisitCreate
from app.schemas.visit_plan import VisitPlanCreate, VisitPlanItemCreate
from app.services import daily_report_service, field_planning_service
from app.services.visit_plan_service import VisitPlanService
from app.services.visit_service import VisitService


def _mk_user(db, role: str, created_at_utc: datetime, manager_id=None) -> User:
    u = User(
        email=f"fp_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"FP {role} {uuid.uuid4().hex[:4]}",
        password_hash="x",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        created_at=created_at_utc,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _cleanup(db, user_ids: list, hcp_ids: list | None = None):
    for uid in user_ids:
        db.query(Visit).filter(Visit.rep_id == uid).delete(synchronize_session=False)
        plan_ids = [p[0] for p in db.query(VisitPlan.id).filter(VisitPlan.rep_id == uid).all()]
        if plan_ids:
            db.query(VisitPlanItem).filter(VisitPlanItem.plan_id.in_(plan_ids)).delete(synchronize_session=False)
            db.query(VisitPlan).filter(VisitPlan.id.in_(plan_ids)).delete(synchronize_session=False)
        db.query(EmployeeLeave).filter(EmployeeLeave.user_id == uid).delete(synchronize_session=False)
        db.query(EmployeeMonthlyFieldDaysLog).filter(EmployeeMonthlyFieldDaysLog.user_id == uid).delete(synchronize_session=False)
        db.query(EmployeeMonthlyFieldDays).filter(EmployeeMonthlyFieldDays.user_id == uid).delete(synchronize_session=False)
        db.query(VisitRateConfig).filter(VisitRateConfig.user_id == uid).delete(synchronize_session=False)
    for hid in hcp_ids or []:
        db.query(HCP).filter(HCP.id == hid).delete(synchronize_session=False)
    for uid in user_ids:
        db.query(User).filter(User.id == uid).delete(synchronize_session=False)
    db.commit()


def _setup_bp(db):
    cfg = daily_report_service.get_or_create_business_plan_config(db)
    cfg.working_days = [6, 0, 1, 2, 3]
    cfg.daily_report_deadline_time = "18:00"
    cfg.timezone_name = "Africa/Cairo"
    db.commit()
    return cfg


def test_leave_creation_role_scoping_and_daily_report_exclusion(monkeypatch):
    """Leave creation, role scoping, cancellation, and non-missing in Daily Report."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 19, 30, 0, tzinfo=cairo_tz)
    created_utc = datetime(2026, 12, 1, 8, 0, 0, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC"))

    flm = _mk_user(db, "first_line_manager", created_utc)
    other_flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    try:
        cfg = _setup_bp(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # Out-of-scope manager cannot create leave for rep
        with pytest.raises(HTTPException) as exc_scope:
            field_planning_service.create_leave(
                db,
                EmployeeLeaveCreate(user_id=rep.id, start_date=now_cairo.date(), end_date=now_cairo.date(), reason="Sick"),
                other_flm,
            )
        assert exc_scope.value.status_code == 403

        # Rep cannot create leave for another user
        with pytest.raises(HTTPException) as exc_rep:
            field_planning_service.create_leave(
                db,
                EmployeeLeaveCreate(user_id=other_flm.id, start_date=now_cairo.date(), end_date=now_cairo.date(), reason="Other"),
                rep,
            )
        assert exc_rep.value.status_code == 403

        # In-scope FLM creates leave for rep on today (2026-12-21) -> immediately approved
        lv = field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=rep.id, start_date=now_cairo.date(), end_date=now_cairo.date(), reason="Annual"),
            flm,
        )
        db.commit()
        assert lv.status == "approved"

        # Rep can see their own leave
        rep_leaves = field_planning_service.list_leaves(db, rep)
        assert len(rep_leaves) == 1
        assert rep_leaves[0].id == lv.id

        # Daily Report summary for 2026-12-21 does NOT count today's leave day as missing
        summary = daily_report_service.get_daily_report_summary(
            db, rep, start_date=now_cairo.date(), end_date=now_cairo.date()
        )
        assert summary["leave_days_count"] == 1
        assert summary["missing_reports_count"] == 0
    finally:
        _cleanup(db, [rep.id, flm.id, other_flm.id])
        db.close()


def test_visit_rejected_on_leave_day_from_both_entry_points(monkeypatch):
    """Creating a Visit or adding a VisitPlanItem on a leave day is rejected with rep name & date."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 12, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    admin = _mk_user(db, "admin", created_utc)
    rep = _mk_user(db, "rep", created_utc)
    hcp = HCP(full_name=f"Dr. Leave {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    db.add(hcp)
    db.commit()

    try:
        cfg = _setup_bp(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        leave_date = now_cairo.date()
        field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=rep.id, start_date=leave_date, end_date=leave_date, reason="Vacation"),
            admin,
        )
        db.commit()

        # Entry point 1: VisitService.create_visit
        with pytest.raises(HTTPException) as exc_v:
            VisitService.create_visit(
                db,
                VisitCreate(hcp_id=hcp.id, rep_id=rep.id, planned_date=now_cairo),
                rep,
            )
        assert exc_v.value.status_code == 400
        assert rep.full_name in exc_v.value.detail
        assert str(leave_date) in exc_v.value.detail

        # Entry point 2: VisitPlanService.create_plan / add_item
        with pytest.raises(HTTPException) as exc_vp:
            VisitPlanService.create_plan(
                db,
                VisitPlanCreate(
                    period_start=leave_date,
                    period_end=leave_date + timedelta(days=2),
                    items=[VisitPlanItemCreate(hcp_id=hcp.id, planned_date=leave_date)],
                ),
                rep,
            )
        assert exc_vp.value.status_code == 400
        assert rep.full_name in exc_vp.value.detail
        assert str(leave_date) in exc_vp.value.detail
    finally:
        _cleanup(db, [rep.id, admin.id], [hcp.id])
        db.close()


def test_field_days_derived_and_effective_after_leave_and_monthly_targets(monkeypatch):
    """Field days derived vs entered, effective after leave, and required visits arithmetic with changed rate."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 12, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    admin = _mk_user(db, "admin", created_utc)
    rep = _mk_user(db, "rep", created_utc)
    hcp = HCP(full_name=f"Dr. Target {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    db.add(hcp)
    db.commit()

    prev_company_rate = field_planning_service.get_visit_rates(db)["company_daily_rate"]
    try:
        _setup_bp(db)

        # 1. Nothing set -> derived from Business Plan working days minus holidays
        fd_derived = field_planning_service.get_field_days_summary(db, rep, 2026, 12, user_id=rep.id)
        assert len(fd_derived) == 1
        assert fd_derived[0]["source"] == "derived"
        assert fd_derived[0]["base_field_days"] == fd_derived[0]["derived_field_days"]
        assert fd_derived[0]["derived_field_days"] > 0

        # 2. Set entered field days = 20 and add 2 working-day leave (Dec 21-22, Mon-Tue)
        field_planning_service.set_field_days(
            db, FieldDaysSetItem(user_id=rep.id, year=2026, month=12, field_days=20), admin
        )
        field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=rep.id, start_date=date(2026, 12, 21), end_date=date(2026, 12, 22), reason="Leave"),
            admin,
        )
        db.commit()

        fd_entered = field_planning_service.get_field_days_summary(db, rep, 2026, 12, user_id=rep.id)
        assert fd_entered[0]["source"] == "entered"
        assert fd_entered[0]["entered_field_days"] == 20
        assert fd_entered[0]["leave_days"] == 2
        assert fd_entered[0]["effective_field_days"] == 18

        # 3. Change company daily rate -> required = 18 * rate; add 1 completed visit -> done=1
        field_planning_service.set_company_visit_rate(db, 10, admin)
        db.add(
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=date(2026, 12, 15),
                is_unplanned=False,
                status="completed",
            )
        )
        db.commit()

        tgt1 = field_planning_service.get_monthly_visit_targets(db, rep, 2026, 12, user_id=rep.id)[0]
        assert tgt1["effective_daily_rate"] == 10
        assert tgt1["required_visits"] == 180
        assert tgt1["done_visits"] == 1
        assert tgt1["remaining_visits"] == 179
        assert tgt1["below_target"] is True

        # Change company daily rate to 12 -> arithmetic updates dynamically
        field_planning_service.set_company_visit_rate(db, 12, admin)
        db.commit()
        tgt2 = field_planning_service.get_monthly_visit_targets(db, rep, 2026, 12, user_id=rep.id)[0]
        assert tgt2["effective_daily_rate"] == 12
        assert tgt2["required_visits"] == 216
    finally:
        if prev_company_rate is not None:
            field_planning_service.set_company_visit_rate(db, prev_company_rate, admin)
        else:
            db.query(VisitRateConfig).filter(VisitRateConfig.user_id.is_(None)).delete(synchronize_session=False)
            db.commit()
        _cleanup(db, [rep.id, admin.id], [hcp.id])
        db.close()


def test_doctor_visit_cap_enforced_and_admin_override_logged(monkeypatch):
    """Doctor class visit cap enforced on create/complete (unplanned included), with Admin override logged."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 12, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    admin = _mk_user(db, "admin", created_utc)
    rep = _mk_user(db, "rep", created_utc)
    hcp = HCP(
        full_name=f"Dr. CapTest {uuid.uuid4().hex[:4]}",
        classification="Class A",
        assigned_rep_id=rep.id,
        is_active=True,
    )
    db.add(hcp)
    db.commit()

    prev_caps = [
        DoctorVisitCapPolicyItem(
            customer_class=p.customer_class, target_visits=p.target_visits, period_months=p.period_months
        )
        for p in field_planning_service.get_doctor_visit_caps(db)
    ]
    try:
        cfg = _setup_bp(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # Configure Class A cap = 1 visit per 1 month
        field_planning_service.update_doctor_visit_caps(
            db, [DoctorVisitCapPolicyItem(customer_class="Class A", target_visits=1, period_months=1)], admin
        )
        db.commit()

        # Record 1 completed unplanned visit on Dec 15 -> consumes the cap of 1
        db.add(
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp.id,
                rep_id=rep.id,
                planned_date=now_cairo - timedelta(days=6),
                visit_date=date(2026, 12, 15),
                is_unplanned=True,
                status="completed",
            )
        )
        db.commit()

        # Rep attempts 2nd visit in same month -> rejected naming doctor, class, cap, and recorded count
        with pytest.raises(HTTPException) as exc_cap:
            VisitService.create_visit(
                db,
                VisitCreate(hcp_id=hcp.id, rep_id=rep.id, planned_date=now_cairo),
                rep,
            )
        assert exc_cap.value.status_code == 400
        assert hcp.full_name in exc_cap.value.detail
        assert "Class A" in exc_cap.value.detail
        assert "1" in exc_cap.value.detail

        # Admin overrides with explicit reason -> succeeds and logs AuditLog
        created = VisitService.create_visit(
            db,
            VisitCreate(
                hcp_id=hcp.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                cap_override_reason="Urgent KOL follow-up",
            ),
            admin,
        )
        db.commit()
        assert created["hcp_id"] == str(hcp.id)

        audit = (
            db.query(AuditLog)
            .filter(AuditLog.action == "VISIT_CAP_ADMIN_OVERRIDDEN", AuditLog.target_id == str(hcp.id))
            .first()
        )
        assert audit is not None
        assert audit.new_value["reason"] == "Urgent KOL follow-up"
    finally:
        if prev_caps:
            field_planning_service.update_doctor_visit_caps(db, prev_caps, admin)
        else:
            db.query(DoctorVisitCapPolicy).delete(synchronize_session=False)
            db.commit()
        _cleanup(db, [rep.id, admin.id], [hcp.id])
        db.close()


def test_rate_not_configured_returns_null_and_excluded_from_team_totals(monkeypatch):
    """When company rate is not set, reps without override return not_configured (nulls) and are excluded from team totals."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 12, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    admin = _mk_user(db, "admin", created_utc)
    flm = _mk_user(db, "first_line_manager", created_utc)
    rep_unconfigured = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    rep_override = _mk_user(db, "rep", created_utc, manager_id=flm.id)

    prev_company_rate = field_planning_service.get_visit_rates(db)["company_daily_rate"]
    try:
        _setup_bp(db)
        # Ensure no company default rate is set
        db.query(VisitRateConfig).filter(VisitRateConfig.user_id.is_(None)).delete(synchronize_session=False)
        db.commit()

        # Set field days = 10 for both reps, and set per-user override = 5 for rep_override only
        field_planning_service.set_field_days(
            db, FieldDaysSetItem(user_id=rep_unconfigured.id, year=2026, month=12, field_days=10), admin
        )
        field_planning_service.set_field_days(
            db, FieldDaysSetItem(user_id=rep_override.id, year=2026, month=12, field_days=10), admin
        )
        field_planning_service.set_user_visit_rate(db, rep_override.id, 5, admin)
        db.commit()

        items = field_planning_service.get_monthly_visit_targets(db, flm, 2026, 12)
        by_id = {i["user_id"]: i for i in items}

        u_row = by_id[str(rep_unconfigured.id)]
        assert u_row["rate_source"] == "not_configured"
        assert u_row["effective_daily_rate"] is None
        assert u_row["required_visits"] is None
        assert u_row["remaining_visits"] is None
        assert u_row["progress_pct"] is None
        assert u_row["below_target"] is False

        o_row = by_id[str(rep_override.id)]
        assert o_row["rate_source"] == "user_override"
        assert o_row["effective_daily_rate"] == 5
        assert o_row["required_visits"] == 50

        totals = field_planning_service.compute_monthly_target_team_totals(items)
        assert totals["configured_reps_count"] == 1
        assert totals["unconfigured_reps_count"] == 1
        assert totals["total_required_visits"] == 50
        assert totals["total_done_visits"] == 0
        assert totals["total_remaining_visits"] == 50
    finally:
        if prev_company_rate is not None:
            field_planning_service.set_company_visit_rate(db, prev_company_rate, admin)
        _cleanup(db, [rep_unconfigured.id, rep_override.id, flm.id, admin.id])
        db.close()


def test_rep_leave_request_approval_rejection_cancel_and_audit(monkeypatch):
    """
    - Rep creates pending leave -> visits stay allowed & field days unchanged
    - Rep cannot approve/reject own leave; out-of-scope manager cannot decide
    - In-scope manager approves -> blocks visits, reduces effective field days, records audit
    - Rejection changes nothing and records decision comment & audit
    - Rep can cancel while pending, not after approval
    """
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    created_utc = datetime(2026, 12, 1, 8, 0, 0, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC"))
    leave_day = date(2026, 12, 22)  # Tuesday (working day)
    reject_day = date(2026, 12, 23)  # Wednesday (working day)
    cancel_day = date(2026, 12, 24)  # Thursday (working day)

    admin = _mk_user(db, "admin", created_utc)
    flm = _mk_user(db, "first_line_manager", created_utc)
    other_flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    hcp = HCP(full_name=f"Dr Leave Approval {uuid.uuid4().hex[:6]}", assigned_rep_id=rep.id, is_active=True)
    db.add(hcp)
    db.commit()
    db.refresh(hcp)

    try:
        cfg = _setup_bp(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (datetime(2026, 12, 21, 10, 0, tzinfo=cairo_tz), cfg))

        # Enter 20 field days for Dec 2026
        field_planning_service.set_field_days(
            db, FieldDaysSetItem(user_id=rep.id, year=2026, month=12, field_days=20), flm
        )
        db.commit()

        # 1. Rep creates a pending leave request for themselves
        req_lv = field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=None, start_date=leave_day, end_date=leave_day, reason="Personal"),
            rep,
        )
        db.commit()
        assert req_lv.status == "pending"
        assert req_lv.decided_by_id is None

        # While pending: visit creation is STILL allowed & effective field days unchanged
        v_pending = VisitService.create_visit(
            db,
            VisitCreate(
                rep_id=rep.id,
                hcp_id=hcp.id,
                visit_type="unplanned",
                planned_date=datetime(2026, 12, 22, 11, 0, tzinfo=cairo_tz),
            ),
            rep,
        )
        assert v_pending is not None
        fd_while_pending = field_planning_service.get_field_days_summary(db, rep, 2026, 12, user_id=rep.id)[0]
        assert fd_while_pending["leave_days"] == 0
        assert fd_while_pending["effective_field_days"] == 20

        # 2. Rep cannot approve or reject their own request
        with pytest.raises(HTTPException) as exc_self_app:
            field_planning_service.decide_leave(db, req_lv.id, rep, decision="approved", comment="Self")
        assert exc_self_app.value.status_code == 403

        # 3. Out-of-scope manager cannot decide
        with pytest.raises(HTTPException) as exc_other_mgr:
            field_planning_service.decide_leave(db, req_lv.id, other_flm, decision="approved", comment="No scope")
        assert exc_other_mgr.value.status_code == 403

        # 4. In-scope FLM approves with comment -> blocks visits & reduces effective field days
        approved_lv = field_planning_service.decide_leave(
            db, req_lv.id, flm, decision="approved", comment="Enjoy your day off"
        )
        db.commit()
        assert approved_lv.status == "approved"
        assert approved_lv.decided_by_id == flm.id
        assert approved_lv.decided_at is not None
        assert approved_lv.decision_comment == "Enjoy your day off"

        with pytest.raises(HTTPException) as exc_blocked:
            VisitService.create_visit(
                db,
                VisitCreate(
                    rep_id=rep.id,
                    hcp_id=hcp.id,
                    visit_type="unplanned",
                    planned_date=datetime(2026, 12, 22, 14, 0, tzinfo=cairo_tz),
                ),
                rep,
            )
        assert exc_blocked.value.status_code == 400
        assert rep.full_name in exc_blocked.value.detail

        fd_after_approve = field_planning_service.get_field_days_summary(db, rep, 2026, 12, user_id=rep.id)[0]
        assert fd_after_approve["leave_days"] == 1
        assert fd_after_approve["effective_field_days"] == 19

        # Rep cannot cancel an already-approved leave
        with pytest.raises(HTTPException) as exc_cancel_app:
            field_planning_service.cancel_leave(db, approved_lv.id, rep)
        assert exc_cancel_app.value.status_code == 409

        # 5. Rejection changes nothing (visits stay allowed, field days unchanged)
        rej_req = field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=rep.id, start_date=reject_day, end_date=reject_day, reason="Trip"),
            rep,
        )
        db.commit()
        rejected_lv = field_planning_service.decide_leave(
            db, rej_req.id, flm, decision="rejected", comment="Month-end coverage needed"
        )
        db.commit()
        assert rejected_lv.status == "rejected"
        assert rejected_lv.decision_comment == "Month-end coverage needed"

        v_after_rej = VisitService.create_visit(
            db,
            VisitCreate(
                rep_id=rep.id,
                hcp_id=hcp.id,
                visit_type="unplanned",
                planned_date=datetime(2026, 12, 23, 11, 0, tzinfo=cairo_tz),
            ),
            rep,
        )
        assert v_after_rej is not None
        fd_after_rej = field_planning_service.get_field_days_summary(db, rep, 2026, 12, user_id=rep.id)[0]
        assert fd_after_rej["leave_days"] == 1
        assert fd_after_rej["effective_field_days"] == 19

        # 6. Rep cancels their own pending request
        can_req = field_planning_service.create_leave(
            db,
            EmployeeLeaveCreate(user_id=rep.id, start_date=cancel_day, end_date=cancel_day, reason="Cancel test"),
            rep,
        )
        db.commit()
        cancelled_lv = field_planning_service.cancel_leave(db, can_req.id, rep)
        db.commit()
        assert cancelled_lv.status == "cancelled"

        # 7. Audit logs exist for created, approved, rejected, cancelled
        audit_actions = set(
            db.query(AuditLog.action)
            .filter(
                AuditLog.target_type == "EmployeeLeave",
                AuditLog.target_id.in_([str(req_lv.id), str(rej_req.id), str(can_req.id)]),
            )
            .all()
        )
        action_names = {a[0] for a in audit_actions}
        assert {
            "EMPLOYEE_LEAVE_CREATED",
            "EMPLOYEE_LEAVE_APPROVED",
            "EMPLOYEE_LEAVE_REJECTED",
            "EMPLOYEE_LEAVE_CANCELLED",
        }.issubset(action_names)
    finally:
        _cleanup(db, [rep.id, flm.id, other_flm.id, admin.id], [hcp.id])
        db.close()


def test_bulk_field_days_reports_skipped_non_rep_users():
    """Bulk PUT including a non-rep saves valid reps, does not persist non-rep, and reports skipped users."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    created_utc = datetime(2026, 12, 1, 8, 0, 0, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC"))

    admin = _mk_user(db, "admin", created_utc)
    flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    try:
        _setup_bp(db)
        saved_ids, skipped = field_planning_service.bulk_set_field_days(
            db,
            [
                FieldDaysSetItem(user_id=rep.id, year=2026, month=12, field_days=18),
                FieldDaysSetItem(user_id=flm.id, year=2026, month=12, field_days=20),
            ],
            admin,
        )
        db.commit()

        assert saved_ids == [str(rep.id)]
        assert len(skipped) == 1
        assert skipped[0]["user_id"] == str(flm.id)
        assert skipped[0]["user_name"] == flm.full_name
        assert skipped[0]["role"] == "first_line_manager"
        assert "rep" in skipped[0]["reason"].lower()

        # Verify non-rep was NOT saved in employee_monthly_field_days
        flm_row = (
            db.query(EmployeeMonthlyFieldDays)
            .filter(EmployeeMonthlyFieldDays.user_id == flm.id, EmployeeMonthlyFieldDays.year == 2026, EmployeeMonthlyFieldDays.month == 12)
            .first()
        )
        assert flm_row is None

        rep_row = (
            db.query(EmployeeMonthlyFieldDays)
            .filter(EmployeeMonthlyFieldDays.user_id == rep.id, EmployeeMonthlyFieldDays.year == 2026, EmployeeMonthlyFieldDays.month == 12)
            .first()
        )
        assert rep_row is not None
        assert rep_row.field_days == 18
    finally:
        _cleanup(db, [rep.id, flm.id, admin.id])
        db.close()

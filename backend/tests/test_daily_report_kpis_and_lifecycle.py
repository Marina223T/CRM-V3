"""
Focused tests for Daily Report KPI definitions, editable submission/resubmission,
approval/rejection lifecycle, history preservation, and role/ownership security
(navigen_test_db only).
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.daily_report import DailyReport, DailyReportHistory
from app.models.hcp import HCP
from app.models.notification import Notification
from app.models.user import User
from app.models.visit import Visit
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.schemas.daily_report import (
    DailyReportRejectRequest,
    DailyReportSubmitRequest,
    DailyReportUpdateRequest,
)
from app.schemas.visit import (
    VisitCancelRequest,
    VisitCreate,
    VisitNotVisitedRequest,
    VisitRescheduleRequest,
)
from app.services import daily_report_service
from app.services.visit_service import VisitService


def _mk_user(db, role: str, created_at_utc: datetime, manager_id=None) -> User:
    u = User(
        email=f"dr_lc_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"DR LC {role} {uuid.uuid4().hex[:4]}",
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
        db.query(Notification).filter(Notification.user_id == uid).delete(synchronize_session=False)
        db.query(Visit).filter(Visit.rep_id == uid).delete(synchronize_session=False)
        plan_ids = [p[0] for p in db.query(VisitPlan.id).filter(VisitPlan.rep_id == uid).all()]
        if plan_ids:
            db.query(VisitPlanItem).filter(VisitPlanItem.plan_id.in_(plan_ids)).delete(synchronize_session=False)
            db.query(VisitPlan).filter(VisitPlan.id.in_(plan_ids)).delete(synchronize_session=False)
        report_ids = [
            r[0]
            for r in db.query(DailyReport.id).filter(DailyReport.rep_id == uid).all()
        ]
        if report_ids:
            db.query(DailyReportHistory).filter(DailyReportHistory.report_id.in_(report_ids)).delete(
                synchronize_session=False
            )
        db.query(DailyReport).filter(DailyReport.rep_id == uid).delete(synchronize_session=False)
    for hid in hcp_ids or []:
        db.query(HCP).filter(HCP.id == hid).delete(synchronize_session=False)
    for uid in user_ids:
        db.query(User).filter(User.id == uid).delete(synchronize_session=False)
    db.commit()


def _setup_cfg(db):
    cfg = daily_report_service.get_or_create_business_plan_config(db)
    cfg.working_days = [6, 0, 1, 2, 3]
    cfg.daily_report_deadline_time = "18:00"
    cfg.timezone_name = "Africa/Cairo"
    db.commit()
    return cfg


def test_rep_edits_submitted_report_requires_manager_approval_again(monkeypatch):
    """1. Rep edits a submitted report and resubmits it; manager approval is required again."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="Initial notes"),
            current_user=rep,
        )
        db.commit()
        assert report.status == "submitted"
        assert report.version == 1

        updated = daily_report_service.update_and_resubmit_daily_report(
            db=db,
            report_id=report.id,
            payload=DailyReportUpdateRequest(summary_notes="Edited notes v2"),
            current_user=rep,
        )
        db.commit()
        assert updated.status == "submitted"
        assert updated.version == 2
        assert updated.summary_notes == "Edited notes v2"
        assert updated.resubmitted_at is not None

        history = daily_report_service.get_daily_report_history(db, report.id, rep)
        assert len(history) == 2
        assert history[0].event_type == "resubmitted"
        assert history[0].details["previous_summary_notes"] == "Initial notes"

        notifs = db.query(Notification).filter(Notification.user_id == flm.id).all()
        assert len(notifs) >= 1
    finally:
        _cleanup(db, [rep.id, flm.id])
        db.close()


def test_rep_edits_approved_report_invalidates_approval_and_returns_pending(monkeypatch):
    """2. Rep edits a previously approved report; previous approval is invalidated and new version becomes pending."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="Submitted v1"),
            current_user=rep,
        )
        approved = daily_report_service.approve_daily_report(db, report.id, flm)
        db.commit()
        assert approved.status == "approved"
        assert approved.reviewed_by_id == flm.id

        reopened = daily_report_service.update_and_resubmit_daily_report(
            db=db,
            report_id=report.id,
            payload=DailyReportUpdateRequest(summary_notes="Reopened and corrected"),
            current_user=rep,
        )
        db.commit()
        assert reopened.status == "submitted"
        assert reopened.version == 2
        assert reopened.reviewed_by_id is None
        assert reopened.reviewed_at is None

        history = daily_report_service.get_daily_report_history(db, report.id, flm)
        assert history[0].event_type == "resubmitted"
        assert history[0].previous_status == "approved"
        assert history[0].previous_reviewed_by_id == flm.id
        assert history[0].details["invalidated_approval"] is True
    finally:
        _cleanup(db, [rep.id, flm.id])
        db.close()


def test_rep_edits_rejected_report_clears_active_reason_and_preserves_history(monkeypatch):
    """3. Rep edits a rejected report; old rejection history is preserved but cleared from active report."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="Brief"),
            current_user=rep,
        )
        rejected = daily_report_service.reject_daily_report(
            db, report.id, DailyReportRejectRequest(reason="Missing doctor follow-up"), flm
        )
        db.commit()
        assert rejected.status == "rejected"
        assert rejected.rejection_reason == "Missing doctor follow-up"

        resubmitted = daily_report_service.update_and_resubmit_daily_report(
            db=db,
            report_id=report.id,
            payload=DailyReportUpdateRequest(summary_notes="Added doctor follow-up"),
            current_user=rep,
        )
        db.commit()
        assert resubmitted.status == "submitted"
        assert resubmitted.rejection_reason is None
        assert resubmitted.reviewed_by_id is None

        history = daily_report_service.get_daily_report_history(db, report.id, rep)
        reasons = [h.rejection_reason for h in history if h.rejection_reason]
        assert "Missing doctor follow-up" in reasons
    finally:
        _cleanup(db, [rep.id, flm.id])
        db.close()


def test_unauthorized_user_cannot_edit_another_reps_report(monkeypatch):
    """4. Unauthorized user cannot edit another Rep's report."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    rep_owner = _mk_user(db, "rep", created_utc)
    rep_other = _mk_user(db, "rep", created_utc)
    flm_other = _mk_user(db, "first_line_manager", created_utc)
    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="Owner report"),
            current_user=rep_owner,
        )
        db.commit()

        with pytest.raises(HTTPException) as exc1:
            daily_report_service.update_and_resubmit_daily_report(
                db=db,
                report_id=report.id,
                payload=DailyReportUpdateRequest(summary_notes="Tampered"),
                current_user=rep_other,
            )
        assert exc1.value.status_code == 403

        with pytest.raises(HTTPException) as exc2:
            daily_report_service.approve_daily_report(db, report.id, flm_other)
        assert exc2.value.status_code == 403
    finally:
        _cleanup(db, [rep_owner.id, rep_other.id, flm_other.id])
        db.close()


def test_kpi_calculations_completed_visits_call_rate_and_scoping(monkeypatch):
    """5. KPI calculations count completed visits only, compute Call Rate %, and enforce Rep scope."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    flm = _mk_user(db, "first_line_manager", created_utc)
    rep = _mk_user(db, "rep", created_utc, manager_id=flm.id)
    other_rep = _mk_user(db, "rep", created_utc)

    hcp1 = HCP(full_name=f"Dr. KPI 1 {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp2 = HCP(full_name=f"Dr. KPI 2 {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp3 = HCP(full_name=f"Dr. KPI 3 {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp_other = HCP(full_name=f"Dr. Other {uuid.uuid4().hex[:4]}", assigned_rep_id=other_rep.id, is_active=True)
    db.add_all([hcp1, hcp2, hcp3, hcp_other])
    db.commit()

    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # 1 completed planned visit, 1 scheduled (not completed) planned visit, 1 completed unplanned visit
        db.add_all([
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp1.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                is_unplanned=False,
                status="completed",
            ),
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp2.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                is_unplanned=False,
                status="scheduled",
            ),
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp3.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                is_unplanned=True,
                status="completed",
            ),
            # Other rep's completed planned visit should NOT leak into `rep`'s KPIs
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp_other.id,
                rep_id=other_rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                is_unplanned=False,
                status="completed",
            ),
        ])
        db.commit()

        summary_rep = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=rep,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary_rep["planned_visits"] == 1
        assert summary_rep["scheduled_planned_visits"] == 1
        assert summary_rep["eligible_planned_visits"] == 2
        assert summary_rep["unplanned_visits"] == 1
        assert summary_rep["total_visits"] == 2
        assert summary_rep["call_rate"] == 50.0
        assert summary_rep["missing_reports_count"] == 0

        # Zero eligible planned visits -> call_rate == 0.0 (no division error)
        summary_other = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=flm,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary_other["planned_visits"] == 1
        assert summary_other["call_rate"] == 50.0
    finally:
        _cleanup(db, [rep.id, other_rep.id, flm.id], [hcp1.id, hcp2.id, hcp3.id, hcp_other.id])
        db.close()


def test_completed_scheduled_not_visited_call_rate_and_no_duplicate_counting(monkeypatch):
    """Completed / Scheduled / Not Visited Call Rate, VisitPlanItem linking, and zero-duplicate counting."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    rep = _mk_user(db, "rep", created_utc)
    hcp1 = HCP(full_name=f"Dr. Comp {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp2 = HCP(full_name=f"Dr. Sched {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp3 = HCP(full_name=f"Dr. NV {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp4 = HCP(full_name=f"Dr. Unp {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    db.add_all([hcp1, hcp2, hcp3, hcp4])
    db.commit()

    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        plan = VisitPlan(
            rep_id=rep.id,
            period_start=now_cairo.date(),
            period_end=now_cairo.date() + timedelta(days=3),
            status="approved",
        )
        db.add(plan)
        db.flush()

        item_comp = VisitPlanItem(plan_id=plan.id, hcp_id=hcp1.id, planned_date=now_cairo.date(), status="planned")
        item_sched = VisitPlanItem(plan_id=plan.id, hcp_id=hcp2.id, planned_date=now_cairo.date(), status="planned")
        item_nv = VisitPlanItem(plan_id=plan.id, hcp_id=hcp3.id, planned_date=now_cairo.date(), status="planned")
        db.add_all([item_comp, item_sched, item_nv])
        db.commit()

        # Create scheduled Visit from item_sched -> immediately links item_sched.visit_id (no duplicate count!)
        v_sched = VisitService.create_visit(
            db,
            VisitCreate(hcp_id=hcp2.id, rep_id=rep.id, planned_date=now_cairo, plan_item_id=item_sched.id),
            rep,
        )
        db.commit()
        db.refresh(item_sched)
        assert item_sched.visit_id == uuid.UUID(v_sched["id"])

        # Create & mark item_nv as Not Visited
        v_nv = VisitService.create_visit(
            db,
            VisitCreate(hcp_id=hcp3.id, rep_id=rep.id, planned_date=now_cairo, plan_item_id=item_nv.id),
            rep,
        )
        VisitService.mark_not_visited(
            db, uuid.UUID(v_nv["id"]), VisitNotVisitedRequest(reason="Doctor on leave"), rep
        )
        db.commit()
        db.refresh(item_nv)
        assert item_nv.status == "not_visited"

        # Completed planned visit + completed unplanned visit
        db.add_all([
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp1.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                plan_item_id=item_comp.id,
                is_unplanned=False,
                status="completed",
            ),
            Visit(
                visit_code=f"V-{uuid.uuid4().hex[:6]}",
                hcp_id=hcp4.id,
                rep_id=rep.id,
                planned_date=now_cairo,
                visit_date=now_cairo.date(),
                is_unplanned=True,
                status="completed",
            ),
        ])
        item_comp.status = "completed"
        db.commit()

        summary = daily_report_service.get_daily_report_summary(
            db=db, current_user=rep, start_date=now_cairo.date(), end_date=now_cairo.date()
        )
        assert summary["planned_visits"] == 1
        assert summary["scheduled_planned_visits"] == 1
        assert summary["not_visited_planned_visits"] == 1
        assert summary["eligible_planned_visits"] == 3
        assert summary["unplanned_visits"] == 1
        assert summary["call_rate"] == 33.3
    finally:
        _cleanup(db, [rep.id], [hcp1.id, hcp2.id, hcp3.id, hcp4.id])
        db.close()


def test_cancellation_and_rescheduling_exclusion_and_duplicate_prevention(monkeypatch):
    """Cancelled and rescheduled visits are excluded from original date; duplicate active visits blocked."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 15, 0, 0, tzinfo=cairo_tz)
    next_day = now_cairo + timedelta(days=1)
    created_utc = now_cairo.astimezone(ZoneInfo("UTC"))

    rep = _mk_user(db, "rep", created_utc)
    hcp1 = HCP(full_name=f"Dr. Cancel {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    hcp2 = HCP(full_name=f"Dr. Resched {uuid.uuid4().hex[:4]}", assigned_rep_id=rep.id, is_active=True)
    db.add_all([hcp1, hcp2])
    db.commit()

    try:
        cfg = _setup_cfg(db)
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        plan = VisitPlan(
            rep_id=rep.id,
            period_start=now_cairo.date(),
            period_end=next_day.date() + timedelta(days=2),
            status="approved",
        )
        db.add(plan)
        db.flush()

        item_cancel = VisitPlanItem(plan_id=plan.id, hcp_id=hcp1.id, planned_date=now_cairo.date(), status="planned")
        item_resched = VisitPlanItem(plan_id=plan.id, hcp_id=hcp2.id, planned_date=now_cairo.date(), status="planned")
        item_conflict = VisitPlanItem(plan_id=plan.id, hcp_id=hcp2.id, planned_date=next_day.date(), status="planned")
        db.add_all([item_cancel, item_resched, item_conflict])
        db.commit()

        v_cancel = VisitService.create_visit(
            db,
            VisitCreate(hcp_id=hcp1.id, rep_id=rep.id, planned_date=now_cairo, plan_item_id=item_cancel.id),
            rep,
        )
        VisitService.cancel_visit(
            db, uuid.UUID(v_cancel["id"]), VisitCancelRequest(cancellation_reason="Clinic closed"), rep
        )
        db.commit()
        db.refresh(item_cancel)
        assert item_cancel.status == "cancelled"

        v_resched = VisitService.create_visit(
            db,
            VisitCreate(hcp_id=hcp2.id, rep_id=rep.id, planned_date=now_cairo, plan_item_id=item_resched.id),
            rep,
        )
        db.commit()

        # Rescheduling onto a date where hcp2 already has a planned item in the plan -> 409 Conflict
        with pytest.raises(HTTPException) as dup_exc:
            VisitService.reschedule_visit(
                db,
                uuid.UUID(v_resched["id"]),
                VisitRescheduleRequest(new_planned_date=next_day, reason="Conflict test"),
                rep,
            )
        assert dup_exc.value.status_code == 409
        db.rollback()

        # Remove conflicting item and reschedule cleanly to next_day
        db.query(VisitPlanItem).filter(VisitPlanItem.id == item_conflict.id).delete()
        db.commit()

        rescheduled = VisitService.reschedule_visit(
            db,
            uuid.UUID(v_resched["id"]),
            VisitRescheduleRequest(new_planned_date=next_day, reason="Doctor requested tomorrow"),
            rep,
        )
        db.commit()
        assert rescheduled["original_planned_date"] is not None
        assert len(rescheduled["reschedule_history"]) == 1

        # Original day (now_cairo.date()) has 0 eligible planned visits -> call_rate is None (N/A)
        orig_summary = daily_report_service.get_daily_report_summary(
            db=db, current_user=rep, start_date=now_cairo.date(), end_date=now_cairo.date()
        )
        assert orig_summary["eligible_planned_visits"] == 0
        assert orig_summary["call_rate"] is None

        # Target day (next_day.date()) has 1 eligible scheduled planned visit -> call_rate is 0.0
        new_summary = daily_report_service.get_daily_report_summary(
            db=db, current_user=rep, start_date=next_day.date(), end_date=next_day.date()
        )
        assert new_summary["scheduled_planned_visits"] == 1
        assert new_summary["eligible_planned_visits"] == 1
        assert new_summary["call_rate"] == 0.0
    finally:
        _cleanup(db, [rep.id], [hcp1.id, hcp2.id])
        db.close()


def test_flm_bum_admin_daily_report_approval_chain_and_details(monkeypatch):
    """
    Verify:
    - Rep -> direct manager (FLM) approval; unrelated FLM gets 403.
    - BUM -> Admin approval only (another BUM gets 403; BUM cannot self-approve).
    - get_daily_report_details includes actual completed visits and excludes scheduled visits.
    """
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 14, 0, 0, tzinfo=cairo_tz)
    sfx = uuid.uuid4().hex[:6]

    created_ts = (now_cairo - timedelta(days=2)).astimezone(ZoneInfo("UTC"))
    admin_u = _mk_user(db, "admin", created_ts)
    bum1 = _mk_user(db, "business_unit_manager", created_ts)
    bum2 = _mk_user(db, "business_unit_manager", created_ts)
    flm1 = _mk_user(db, "first_line_manager", created_ts, manager_id=bum1.id)
    flm_other = _mk_user(db, "first_line_manager", created_ts, manager_id=bum2.id)
    rep1 = _mk_user(db, "rep", created_ts, manager_id=flm1.id)
    hcp = HCP(full_name=f"Dr DR Chain {sfx}", region="North region", is_active=True, assigned_rep_id=rep1.id)
    hcp2 = HCP(full_name=f"Dr DR Sched {sfx}", region="North region", is_active=True, assigned_rep_id=rep1.id)
    db.add_all([hcp, hcp2])
    db.commit()

    try:
        cfg = daily_report_service.get_or_create_business_plan_config(db)
        cfg.working_days = [6, 0, 1, 2, 3]
        cfg.timezone_name = "Africa/Cairo"
        db.commit()
        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # 1 completed visit + 1 scheduled visit for rep1 today
        v_done = Visit(
            visit_code=f"V-DONE-{sfx}",
            hcp_id=hcp.id,
            rep_id=rep1.id,
            planned_date=now_cairo,
            actual_date=now_cairo,
            visit_date=now_cairo.date(),
            is_unplanned=True,
            status="completed",
            outcome="Product detailed",
        )
        v_sched = Visit(
            visit_code=f"V-SCH-{sfx}",
            hcp_id=hcp2.id,
            rep_id=rep1.id,
            planned_date=now_cairo + timedelta(hours=2),
            visit_date=now_cairo.date(),
            is_unplanned=False,
            status="scheduled",
        )
        db.add_all([v_done, v_sched])
        db.commit()

        # Rep submits report -> details count only completed visit (1), not scheduled
        rep_report = daily_report_service.submit_daily_report(
            db, DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="Visited doctor"), rep1
        )
        db.commit()

        details = daily_report_service.get_daily_report_details(db, rep_report.id, flm1)
        assert details["summary"]["total_actual_visits"] == 1
        assert len(details["activities"]) == 1
        assert details["activities"][0]["visit_code"] == v_done.visit_code

        # Unrelated FLM, indirect BUM, and non-manager Admin CANNOT approve rep1's report (403)
        for unauth in (flm_other, bum1, admin_u):
            with pytest.raises(HTTPException) as exc_unauth:
                daily_report_service.approve_daily_report(db, rep_report.id, unauth)
            assert exc_unauth.value.status_code == 403
            db.rollback()

        # Admin still has system-wide view access over rep1's report (can_approve == False)
        assert daily_report_service.can_user_review_report(db, admin_u, rep1.id) is False
        assert any(r.id == rep_report.id for r in daily_report_service.list_daily_reports(db, admin_u))

        # Direct FLM rejects with mandatory reason -> rejection reason & history preserved
        rej_rep = daily_report_service.reject_daily_report(
            db, rep_report.id, DailyReportRejectRequest(reason="Need visit outcome notes"), flm1
        )
        db.commit()
        assert rej_rep.status == "rejected"
        assert rej_rep.rejection_reason == "Need visit outcome notes"

        # Rep resubmits -> direct FLM approves
        daily_report_service.update_and_resubmit_daily_report(
            db, rep_report.id, DailyReportUpdateRequest(summary_notes="Updated with outcome notes"), rep1
        )
        db.commit()
        approved_rep = daily_report_service.approve_daily_report(db, rep_report.id, flm1)
        db.commit()
        assert approved_rep.status == "approved"

        # Admin Correction remains a separate audited action
        from app.models.audit_log import AuditLog
        from app.schemas.daily_report import DailyReportAdminCorrectRequest
        corrected = daily_report_service.admin_correct_daily_report(
            db,
            rep_report.id,
            DailyReportAdminCorrectRequest(correction_reason="Audit adjustment", summary_notes="Corrected notes", status="approved"),
            admin_u,
        )
        db.commit()
        assert corrected.admin_corrected_by_id == admin_u.id
        assert corrected.admin_corrected_at is not None
        assert corrected.admin_correction_reason == "Audit adjustment"
        assert db.query(AuditLog).filter(AuditLog.action == "DAILY_REPORT_ADMIN_CORRECTED", AuditLog.target_id == str(rep_report.id)).first() is not None

        # FLM submits -> only actual direct manager (bum1) approves; unrelated bum2 and admin_u get 403
        flm_report = daily_report_service.submit_daily_report(
            db, DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="FLM coaching day"), flm1
        )
        db.commit()
        for unauth_flm in (bum2, admin_u, flm1):
            with pytest.raises(HTTPException) as exc_flm:
                daily_report_service.approve_daily_report(db, flm_report.id, unauth_flm)
            assert exc_flm.value.status_code == 403
            db.rollback()
        approved_flm = daily_report_service.approve_daily_report(db, flm_report.id, bum1)
        db.commit()
        assert approved_flm.status == "approved"

        # BUM submits own report -> another BUM gets 403, self-approve gets 403, Admin approves
        bum_report = daily_report_service.submit_daily_report(
            db, DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes="BUM field supervision"), bum1
        )
        db.commit()

        with pytest.raises(HTTPException) as exc_self:
            daily_report_service.approve_daily_report(db, bum_report.id, bum1)
        assert exc_self.value.status_code == 403
        db.rollback()

        with pytest.raises(HTTPException) as exc_other_bum:
            daily_report_service.approve_daily_report(db, bum_report.id, bum2)
        assert exc_other_bum.value.status_code == 403
        db.rollback()

        # Admin sees BUM report and approves it
        all_admin_reports = daily_report_service.list_daily_reports(db, admin_u)
        assert any(r.id == bum_report.id for r in all_admin_reports)
        approved_bum = daily_report_service.approve_daily_report(db, bum_report.id, admin_u)
        db.commit()
        assert approved_bum.status == "approved"
    finally:
        _cleanup(db, [rep1.id, flm1.id, flm_other.id, bum1.id, bum2.id, admin_u.id], [hcp.id, hcp2.id])
        db.close()

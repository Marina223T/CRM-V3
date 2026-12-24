"""
Focused tests for Daily Report KPIs, deadline lateness, zero-visit submission,
and Rep-level scope isolation (navigen_test_db only).
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.daily_report import DailyReport
from app.models.user import User
from app.schemas.daily_report import DailyReportSubmitRequest
from app.services import daily_report_service


def _mk_rep(db, created_at_utc: datetime) -> User:
    u = User(
        email=f"dr_kpi_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"DR KPI Rep {uuid.uuid4().hex[:4]}",
        password_hash="x",
        role="rep",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        created_at=created_at_utc,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _cleanup_rep(db, rep_id):
    db.query(DailyReport).filter(DailyReport.rep_id == rep_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == rep_id).delete(synchronize_session=False)
    db.commit()


def test_zero_visit_report_before_deadline_not_late_and_not_missing(monkeypatch):
    """Scenario 1: A valid zero-visit report submitted before 18:00 Africa/Cairo."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    # Monday, 2026-12-21 15:30 Africa/Cairo (working day, before 18:00 deadline)
    now_cairo = datetime(2026, 12, 21, 15, 30, 0, tzinfo=cairo_tz)
    rep = _mk_rep(db, now_cairo.astimezone(ZoneInfo("UTC")))
    try:
        cfg = daily_report_service.get_or_create_business_plan_config(db)
        cfg.working_days = [6, 0, 1, 2, 3]  # Sun-Thu
        cfg.daily_report_deadline_time = "18:00"
        cfg.timezone_name = "Africa/Cairo"
        db.commit()

        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # Submit zero-visit report without summary_notes (optional)
        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes=None),
            current_user=rep,
        )
        assert report.total_visits_count == 0
        assert report.planned_visits_count == 0
        assert report.unplanned_visits_count == 0
        assert report.is_late is False

        summary = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=rep,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary["late_reports"] == 0
        assert summary["missing_reports_count"] == 0
        assert summary["planned_visits"] == 0
        assert summary["unplanned_visits"] == 0
        assert summary["call_rate"] is None
    finally:
        _cleanup_rep(db, rep.id)
        db.close()


def test_report_submitted_after_deadline_counts_as_late_not_missing(monkeypatch):
    """Scenario 2: A report submitted after 18:00 Africa/Cairo counts as Late=1 and Missing=0."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    # Monday, 2026-12-21 19:23:37 Africa/Cairo (after 18:00 deadline)
    now_cairo = datetime(2026, 12, 21, 19, 23, 37, tzinfo=cairo_tz)
    rep = _mk_rep(db, datetime(2026, 12, 21, 16, 13, 51, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC")))
    try:
        cfg = daily_report_service.get_or_create_business_plan_config(db)
        cfg.working_days = [6, 0, 1, 2, 3]
        cfg.daily_report_deadline_time = "18:00"
        cfg.timezone_name = "Africa/Cairo"
        db.commit()

        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        report = daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date(), summary_notes=None),
            current_user=rep,
        )
        assert report.is_late is True

        summary = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=rep,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary["late_reports"] == 1
        assert summary["missing_reports_count"] == 0
    finally:
        _cleanup_rep(db, rep.id)
        db.close()


def test_rep_kpis_exclude_pre_creation_days_and_other_reps(monkeypatch):
    """Scenario 3: Rep KPIs must not count pre-creation working days or leak other Reps' reports."""
    db = SessionLocal()
    cairo_tz = ZoneInfo("Africa/Cairo")
    now_cairo = datetime(2026, 12, 21, 19, 25, 0, tzinfo=cairo_tz)

    # Rep A created today (2026-12-21)
    rep_a = _mk_rep(db, datetime(2026, 12, 21, 16, 0, 0, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC")))
    # Rep B created 10 days ago with missed working days and a late report
    rep_b = _mk_rep(db, datetime(2026, 12, 10, 10, 0, 0, tzinfo=cairo_tz).astimezone(ZoneInfo("UTC")))
    try:
        cfg = daily_report_service.get_or_create_business_plan_config(db)
        cfg.working_days = [6, 0, 1, 2, 3]
        cfg.daily_report_deadline_time = "18:00"
        cfg.timezone_name = "Africa/Cairo"
        db.commit()

        monkeypatch.setattr(daily_report_service, "get_local_now", lambda db_arg: (now_cairo, cfg))

        # Rep B submits a late report for 2026-12-20, leaving other days missing
        daily_report_service.submit_daily_report(
            db=db,
            payload=DailyReportSubmitRequest(report_date=now_cairo.date() - timedelta(days=1), summary_notes="Rep B report"),
            current_user=rep_b,
        )

        # Rep A has no visits or approved plan items on today -> 0 missing reports (days with no work are not flagged).
        summary_a_empty = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=rep_a,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary_a_empty["late_reports"] == 0
        assert summary_a_empty["missing_reports_count"] == 0

        # Once Rep A has an approved VisitPlanItem on today (2026-12-21) after deadline -> only today (1 missing),
        # NOT 4 prior pre-creation days, and NOT Rep B's late/missing reports.
        from app.models.hcp import HCP
        from app.models.visit_plan import VisitPlan, VisitPlanItem

        hcp = HCP(full_name=f"Dr Missing {uuid.uuid4().hex[:5]}", region="North region", is_active=True)
        db.add(hcp)
        db.flush()
        vp = VisitPlan(
            rep_id=rep_a.id,
            title="Plan For Missing Check",
            period_start=now_cairo.date(),
            period_end=now_cairo.date(),
            status="approved",
        )
        db.add(vp)
        db.flush()
        vpi = VisitPlanItem(plan_id=vp.id, hcp_id=hcp.id, planned_date=now_cairo.date(), status="planned")
        db.add(vpi)
        db.commit()

        summary_a = daily_report_service.get_daily_report_summary(
            db=db,
            current_user=rep_a,
            start_date=now_cairo.date() - timedelta(days=6),
            end_date=now_cairo.date(),
        )
        assert summary_a["late_reports"] == 0
        assert summary_a["missing_reports_count"] == 1
        assert all(m["rep_id"] == str(rep_a.id) for m in summary_a["missing_reports"])
        assert summary_a["missing_reports"][0]["report_date"] == now_cairo.date()
    finally:
        from app.models.hcp import HCP
        from app.models.visit_plan import VisitPlan, VisitPlanItem

        vp_ids = [r[0] for r in db.query(VisitPlan.id).filter(VisitPlan.rep_id == rep_a.id).all()]
        if vp_ids:
            db.query(VisitPlanItem).filter(VisitPlanItem.plan_id.in_(vp_ids)).delete(synchronize_session=False)
            db.query(VisitPlan).filter(VisitPlan.id.in_(vp_ids)).delete(synchronize_session=False)
        db.commit()
        _cleanup_rep(db, rep_a.id)
        _cleanup_rep(db, rep_b.id)
        db.close()

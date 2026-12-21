"""
Comprehensive Backend Verification Tests for Phases 1-5 (navigen_test_db only).
Covers:
- Phase 1: Centralized org_scope across services (BUM->FLM->Rep and direct BUM->Rep)
- Phase 2: FLM/BUM permission equivalence, manager_shared RolePermissionConfig, session revocation
- Phase 3: Doctor creation, specialty normalization, visibility, editing, transfer, created_by_id
- Phase 4: Daily Reports, Business Plan working days/holidays, unplanned visits, same-day duplicate prevention, review & admin correction
- Phase 5: Budget parent-cap for BUM & FLM, Rep target constraints & scoping
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.budget import Budget
from app.models.daily_report import BusinessPlanConfig, BusinessPlanHoliday, DailyReport
from app.models.hcp import HCP
from app.models.role_permission import RolePermissionConfig
from app.models.session import Session as SessionModel
from app.models.specialty import Specialty
from app.models.target import Target
from app.models.user import User
from app.models.visit import Visit
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.services import admin_service, daily_report_service, org_scope
from app.services.visit_plan_service import VisitPlanService


def _auth(u: User):
    return SimpleNamespace(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        is_active=u.is_active,
        is_email_verified=u.is_email_verified,
        approval_status=u.approval_status,
        region=u.region,
        manager_id=u.manager_id,
        deactivated_at=u.deactivated_at,
    )


def _mk_user(db, role: str, manager_id=None, region: str | None = None) -> User:
    u = User(
        email=f"p15_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"P15 {role} {uuid.uuid4().hex[:4]}",
        password_hash="x",
        role=role,
        manager_id=manager_id,
        region=region,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _client_as(user: User) -> TestClient:
    app.dependency_overrides[get_current_user] = lambda: _auth(user)
    return TestClient(app)


def test_phase1_and_2_org_scope_and_flm_bum_permission_equivalence():
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager")
        flm = _mk_user(db, "first_line_manager", manager_id=bum.id)
        rep_under_flm = _mk_user(db, "rep", manager_id=flm.id)
        rep_direct_bum = _mk_user(db, "rep", manager_id=bum.id)
        other_bum = _mk_user(db, "business_unit_manager")
        other_rep = _mk_user(db, "rep", manager_id=other_bum.id)

        # Hierarchy scoping: BUM sees direct rep + FLM's rep (even without matching business_unit string)
        assert org_scope.get_scoped_rep_ids(db, admin) is None
        bum_reps = org_scope.get_scoped_rep_ids(db, bum)
        assert rep_under_flm.id in bum_reps
        assert rep_direct_bum.id in bum_reps
        assert other_rep.id not in bum_reps

        flm_reps = org_scope.get_scoped_rep_ids(db, flm)
        assert flm_reps == {rep_under_flm.id}

        # VisitPlanService uses centralized org_scope
        vp_bum = VisitPlanService._visible_rep_ids(db, bum)
        assert rep_under_flm.id in vp_bum and rep_direct_bum.id in vp_bum and other_rep.id not in vp_bum

        # Active sessions for FLM and BUM must be revoked when manager_shared RolePermissionConfig updates
        s_flm = SessionModel(
            user_id=flm.id,
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            absolute_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            is_revoked=False,
        )
        s_bum = SessionModel(
            user_id=bum.id,
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            absolute_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            is_revoked=False,
        )
        db.add_all([s_flm, s_bum])
        db.commit()

        client = _client_as(admin)
        # Disable shared transfer doctor permission
        r = client.put("/api/v1/admin/role-permissions/manager_shared", json={"can_transfer_doctor": False})
        assert r.status_code == 200, r.text
        db.expire_all()
        assert org_scope.can_user_transfer_doctor(db, flm) is False
        assert org_scope.can_user_transfer_doctor(db, bum) is False
        assert db.get(SessionModel, s_flm.id).is_revoked is True
        assert db.get(SessionModel, s_bum.id).is_revoked is True

        # Re-enable shared transfer doctor permission
        r2 = client.put("/api/v1/admin/role-permissions/manager_shared", json={"can_transfer_doctor": True})
        assert r2.status_code == 200, r2.text
        db.expire_all()
        assert org_scope.can_user_transfer_doctor(db, flm) is True
        assert org_scope.can_user_transfer_doctor(db, bum) is True
        assert org_scope.can_user_transfer_doctor(db, rep_under_flm) is False
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_phase3_doctor_specialty_visibility_edit_and_transfer():
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager")
        flm = _mk_user(db, "first_line_manager", manager_id=bum.id)
        rep1 = _mk_user(db, "rep", manager_id=flm.id)
        rep2 = _mk_user(db, "rep", manager_id=bum.id)
        outsider_rep = _mk_user(db, "rep")

        # Ensure manager_shared allows transfer
        _client_as(admin).put("/api/v1/admin/role-permissions/manager_shared", json={"can_transfer_doctor": True})

        # Rep creates specialty + normalized duplicate rejected
        spec_name = f"Neurology {uuid.uuid4().hex[:5]}"
        r_spec = _client_as(rep1).post("/api/v1/crm/specialties", json={"name": f"  {spec_name}  "})
        assert r_spec.status_code == 201, r_spec.text
        spec_id = r_spec.json()["id"]

        r_dup = _client_as(rep2).post("/api/v1/crm/specialties", json={"name": f"  {spec_name.lower()}  "})
        assert r_dup.status_code == 409

        # Rep1 creates doctor -> assigned_rep_id=rep1.id, created_by_id=rep1.id
        r_hcp = _client_as(rep1).post(
            "/api/v1/crm/hcps",
            json={"full_name": f"Dr. Test {uuid.uuid4().hex[:6]}", "specialty_id": spec_id},
        )
        assert r_hcp.status_code == 201, r_hcp.text
        hcp_data = r_hcp.json()
        hcp_id = hcp_data["id"]
        assert hcp_data["assigned_rep_id"] == str(rep1.id)
        assert hcp_data["created_by_id"] == str(rep1.id)

        # Visibility: rep1, flm, bum, admin see it; rep2 & outsider_rep do not
        assert _client_as(rep1).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 200
        assert _client_as(flm).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 200
        assert _client_as(bum).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 200
        assert _client_as(admin).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 200
        assert _client_as(rep2).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 403
        assert _client_as(outsider_rep).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 403

        # List endpoint includes created_by_id
        list_res = _client_as(rep1).get("/api/v1/crm/hcps").json()
        found = next((x for x in list_res["items"] if x["id"] == hcp_id), None)
        assert found is not None and found["created_by_id"] == str(rep1.id)

        # FLM edits doctor within scope
        r_edit = _client_as(flm).put(f"/api/v1/crm/hcps/{hcp_id}", json={"classification": "Class B"})
        assert r_edit.status_code == 200
        assert r_edit.json()["classification"] == "Class B"
        assert r_edit.json()["created_by_id"] == str(rep1.id)

        # Transfer out-of-scope rep blocked (403)
        r_bad_xfer = _client_as(bum).post(
            f"/api/v1/crm/hcps/{hcp_id}/transfer",
            json={"new_rep_id": str(outsider_rep.id), "reason": "Should fail"},
        )
        assert r_bad_xfer.status_code == 403

        # BUM transfers doctor from rep1 to rep2 (both in BUM scope)
        r_xfer = _client_as(bum).post(
            f"/api/v1/crm/hcps/{hcp_id}/transfer",
            json={"new_rep_id": str(rep2.id)},
        )
        assert r_xfer.status_code == 200, r_xfer.text
        assert r_xfer.json()["assigned_rep_id"] == str(rep2.id)
        assert _client_as(rep2).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 200
        assert _client_as(rep1).get(f"/api/v1/crm/hcps/{hcp_id}").status_code == 403

        # Audit log recorded DOCTOR_TRANSFERRED
        audit = db.query(AuditLog).filter(AuditLog.target_id == hcp_id, AuditLog.action == "DOCTOR_TRANSFERRED").first()
        assert audit is not None
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_phase4_daily_report_holidays_unplanned_visits_and_review():
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager")
        flm = _mk_user(db, "first_line_manager", manager_id=bum.id)
        rep = _mk_user(db, "rep", manager_id=flm.id)

        now_local, cfg = daily_report_service.get_local_now(db)
        today_local = now_local.date()

        # Ensure today is a working day and deadline is in the past so submission is marked late (or test normal)
        all_days = [0, 1, 2, 3, 4, 5, 6]
        r_bp = _client_as(admin).put(
            "/api/v1/daily-reports/business-plan",
            json={"working_days": all_days, "daily_report_deadline_time": "00:01", "timezone_name": "Africa/Cairo"},
        )
        assert r_bp.status_code == 200, r_bp.text

        # Configure a future holiday (remove any leftover test holiday on that date first)
        hol_date = today_local + timedelta(days=5)
        existing_hol = db.query(BusinessPlanHoliday).filter(BusinessPlanHoliday.holiday_date == hol_date).first()
        if existing_hol:
            db.delete(existing_hol)
            db.commit()
        r_hol = _client_as(admin).post(
            "/api/v1/daily-reports/business-plan/holidays",
            json={"holiday_date": str(hol_date), "name": f"QA Holiday {uuid.uuid4().hex[:4]}"},
        )
        assert r_hol.status_code == 201, r_hol.text
        hol_id = r_hol.json()["id"]

        hcp = HCP(full_name=f"Dr. Visit {uuid.uuid4().hex[:6]}", assigned_rep_id=rep.id, is_active=True)
        db.add(hcp)
        db.commit()
        db.refresh(hcp)

        # Visit on holiday blocked
        r_v_hol = _client_as(rep).post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep.id),
                "planned_date": datetime.combine(hol_date, time(10, 0), tzinfo=timezone.utc).isoformat(),
            },
        )
        assert r_v_hol.status_code == 400

        # Backdated visit blocked
        yesterday = today_local - timedelta(days=1)
        r_v_back = _client_as(rep).post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep.id),
                "planned_date": datetime.combine(yesterday, time(10, 0), tzinfo=timezone.utc).isoformat(),
            },
        )
        assert r_v_back.status_code == 400

        # Unplanned visit today succeeds, duplicate same-day doctor visit blocked (409)
        r_v1 = _client_as(rep).post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert r_v1.status_code == 201, r_v1.text
        assert r_v1.json()["is_unplanned"] is True
        v1_id = r_v1.json()["id"]

        r_v1_complete = _client_as(rep).post(
            f"/api/v1/visits/{v1_id}/complete",
            json={"actual_date": datetime.now(timezone.utc).isoformat()},
        )
        assert r_v1_complete.status_code == 200, r_v1_complete.text

        r_v_dup = _client_as(rep).post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert r_v_dup.status_code == 409

        # Submit Daily Report -> marked late (deadline 00:01), counts 1 unplanned visit
        r_dr = _client_as(rep).post("/api/v1/daily-reports", json={"summary_notes": "End of day summary"})
        assert r_dr.status_code == 201, r_dr.text
        dr = r_dr.json()
        assert dr["is_late"] is True
        assert dr["unplanned_visits_count"] == 1
        assert dr["total_visits_count"] == 1
        dr_id = dr["id"]

        # Reject without reason -> 400; reject with reason -> rejected; rep resubmits -> submitted; FLM approves -> approved & locked
        assert _client_as(flm).post(f"/api/v1/daily-reports/{dr_id}/reject", json={"reason": "   "}).status_code == 400
        r_rej = _client_as(flm).post(f"/api/v1/daily-reports/{dr_id}/reject", json={"reason": "Add details"})
        assert r_rej.status_code == 200 and r_rej.json()["status"] == "rejected"

        r_resub = _client_as(rep).put(f"/api/v1/daily-reports/{dr_id}", json={"summary_notes": "Updated summary"})
        assert r_resub.status_code == 200 and r_resub.json()["status"] == "submitted"

        r_app = _client_as(bum).post(f"/api/v1/daily-reports/{dr_id}/approve")
        assert r_app.status_code == 200 and r_app.json()["status"] == "approved"

        # Rep reopening an approved report invalidates previous approval and returns it to submitted
        r_reopen = _client_as(rep).put(f"/api/v1/daily-reports/{dr_id}", json={"summary_notes": "Reopened"})
        assert r_reopen.status_code == 200 and r_reopen.json()["status"] == "submitted"
        assert r_reopen.json()["reviewed_by_id"] is None

        # Admin controlled correction
        r_corr = _client_as(admin).post(
            f"/api/v1/daily-reports/{dr_id}/admin-correct",
            json={"summary_notes": "Admin corrected", "correction_reason": "Audit adjustment"},
        )
        assert r_corr.status_code == 200 and r_corr.json()["admin_correction_reason"] == "Audit adjustment"

        # Cleanup holiday
        assert _client_as(admin).delete(f"/api/v1/daily-reports/business-plan/holidays/{hol_id}").status_code == 204
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_phase5_budgets_and_targets_flm_bum_equivalence_and_caps():
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager")
        flm = _mk_user(db, "first_line_manager", manager_id=bum.id)
        rep1 = _mk_user(db, "rep", manager_id=flm.id)
        rep2 = _mk_user(db, "rep", manager_id=bum.id)
        outsider_rep = _mk_user(db, "rep")

        p_start = date(2026, 1, 1)
        p_end = date(2026, 12, 31)

        # Admin creates BU budget (1000)
        r_bu_b = _client_as(admin).post(
            "/api/v1/budgets",
            json={
                "name": "BU Promo Budget",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "bum",
                "scope_id": str(bum.id),
                "category": "promotional",
                "amount_allocated": "1000.00",
                "notes": "Annual BU budget",
            },
        )
        assert r_bu_b.status_code == 201, r_bu_b.text
        bu_budget_id = r_bu_b.json()["id"]

        # BUM cannot modify BU budget (403)
        assert _client_as(bum).patch(f"/api/v1/budgets/{bu_budget_id}", json={"amount_allocated": "2000.00"}).status_code == 403

        # BUM allocates 600 to rep2 (direct rep) -> ok; allocating 500 to rep1 would exceed 1000 -> 400
        r_rep2_b = _client_as(bum).post(
            "/api/v1/budgets",
            json={
                "name": "Rep2 Budget",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(rep2.id),
                "category": "promotional",
                "amount_allocated": "600.00",
                "notes": "Q1-Q4 events",
            },
        )
        assert r_rep2_b.status_code == 201, r_rep2_b.text
        assert r_rep2_b.json()["parent_budget_id"] == bu_budget_id
        assert r_rep2_b.json()["notes"] == "Q1-Q4 events"

        r_exceed = _client_as(bum).post(
            "/api/v1/budgets",
            json={
                "name": "Rep1 Exceed",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(rep1.id),
                "category": "promotional",
                "amount_allocated": "500.00",
            },
        )
        assert r_exceed.status_code == 400

        # FLM without explicit FLM budget cannot allocate to rep1 (400)
        r_flm_no_parent = _client_as(flm).post(
            "/api/v1/budgets",
            json={
                "name": "FLM Unbacked",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(rep1.id),
                "category": "samples",
                "amount_allocated": "100.00",
            },
        )
        assert r_flm_no_parent.status_code == 400

        # Admin assigns an explicit budget to FLM (300); FLM can allocate 200 to rep1, but not 350 or to outsider_rep
        r_flm_parent = _client_as(admin).post(
            "/api/v1/budgets",
            json={
                "name": "FLM Pool",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(flm.id),
                "category": "samples",
                "amount_allocated": "300.00",
            },
        )
        assert r_flm_parent.status_code == 201, r_flm_parent.text

        r_flm_ok = _client_as(flm).post(
            "/api/v1/budgets",
            json={
                "name": "Rep1 From FLM",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(rep1.id),
                "category": "samples",
                "amount_allocated": "200.00",
                "notes": "Samples for territory",
            },
        )
        assert r_flm_ok.status_code == 201, r_flm_ok.text

        assert _client_as(flm).post(
            "/api/v1/budgets",
            json={
                "name": "Outsider",
                "period_start": str(p_start),
                "period_end": str(p_end),
                "scope_type": "rep",
                "scope_id": str(outsider_rep.id),
                "category": "samples",
                "amount_allocated": "50.00",
            },
        ).status_code == 403

        # Targets: Admin creates BU target (1000) & FLM team target (400)
        t_start = "2026-01-01T00:00:00+02:00"
        t_end = "2026-12-31T23:59:59+02:00"
        assert _client_as(admin).post(
            "/api/v1/targets",
            json={
                "name": "BU Sales Target",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(bum.id),
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "1000",
            },
        ).status_code == 201

        assert _client_as(admin).post(
            "/api/v1/targets",
            json={
                "name": "FLM Team Target",
                "target_type": "sales_value",
                "scope_type": "flm_team",
                "scope_id": str(flm.id),
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "400",
            },
        ).status_code == 201

        # FLM sets rep1 target = 350 (ok), cannot set 500 (>400 -> 400), cannot set company target (403)
        assert _client_as(flm).post(
            "/api/v1/targets",
            json={
                "name": "Rep1 Target",
                "target_type": "sales_value",
                "scope_type": "rep",
                "scope_id": str(rep1.id),
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "350",
            },
        ).status_code == 201

        assert _client_as(flm).post(
            "/api/v1/targets",
            json={
                "name": "Rep1 Over",
                "target_type": "sales_value",
                "scope_type": "rep",
                "scope_id": str(rep1.id),
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "100",
            },
        ).status_code == 400

        assert _client_as(flm).post(
            "/api/v1/targets",
            json={
                "name": "Company Hack",
                "target_type": "sales_value",
                "scope_type": "company",
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "9999",
            },
        ).status_code == 403

        # BUM sets direct rep2 target = 500 (350 + 500 <= 1000 -> ok) and sees both rep1 & rep2 targets
        assert _client_as(bum).post(
            "/api/v1/targets",
            json={
                "name": "Rep2 Target",
                "target_type": "sales_value",
                "scope_type": "rep",
                "scope_id": str(rep2.id),
                "period_type": "yearly",
                "period_start": t_start,
                "period_end": t_end,
                "target_value": "500",
            },
        ).status_code == 201

        bum_list = _client_as(bum).get("/api/v1/targets").json()
        bum_scope_ids = {t["scope_id"] for t in bum_list["items"]}
        assert str(rep1.id) in bum_scope_ids and str(rep2.id) in bum_scope_ids
    finally:
        app.dependency_overrides.clear()
        db.close()

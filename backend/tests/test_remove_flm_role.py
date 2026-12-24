"""
Focused tests verifying complete removal of the first_line_manager (FLM) role
and the new Admin -> BUM -> Rep hierarchy across DB, auth, RBAC, targets, and budgets.
(Runs strictly against navigen_test_db.)
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.user import User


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
    )


def _create_user(db, role: str, manager_id=None) -> User:
    u = User(
        email=f"flm_rem_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"Test {role}",
        password_hash="x",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_flm_removed_from_db_enum_and_no_active_flm_records():
    db = SessionLocal()
    try:
        enum_vals = db.execute(
            text(
                "SELECT e.enumlabel FROM pg_enum e "
                "JOIN pg_type t ON e.enumtypid = t.oid "
                "WHERE t.typname = 'user_role' ORDER BY e.enumsortorder"
            )
        ).scalars().all()
        assert set(enum_vals) == {"admin", "business_unit_manager", "rep"}
        assert "first_line_manager" not in enum_vals

        flm_users = db.execute(
            text("SELECT count(*) FROM users WHERE role::text = 'first_line_manager'")
        ).scalar()
        assert flm_users == 0

        flm_invs = db.execute(
            text("SELECT count(*) FROM invitations WHERE role::text = 'first_line_manager'")
        ).scalar()
        assert flm_invs == 0

        flm_cfgs = db.execute(
            text(
                "SELECT count(*) FROM role_permission_configs "
                "WHERE role_key IN ('first_line_manager', 'manager_shared')"
            )
        ).scalar()
        assert flm_cfgs == 0
    finally:
        db.close()


def test_flm_rejected_in_api_and_auth_and_role_boundaries_enforced():
    db = SessionLocal()
    try:
        admin = _create_user(db, "admin")
        bum = _create_user(db, "business_unit_manager", manager_id=admin.id)
        rep = _create_user(db, "rep", manager_id=bum.id)
        client = TestClient(app)

        # 1. Admin cannot invite or update user to first_line_manager (422)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        inv_res = client.post(
            "/api/v1/admin/invitations",
            json={
                "email": f"blocked_flm_{uuid.uuid4().hex[:6]}@test.local",
                "full_name": "Blocked FLM",
                "role": "first_line_manager",
            },
        )
        assert inv_res.status_code == 422

        upd_res = client.put(
            f"/api/v1/admin/users/{rep.id}",
            json={"role": "first_line_manager"},
        )
        assert upd_res.status_code == 422

        # Role permission configs only expose business_unit_manager and rep
        cfg_res = client.get("/api/v1/admin/role-permissions")
        assert cfg_res.status_code == 200, cfg_res.text
        role_keys = {r["role_key"] for r in cfg_res.json().get("configs", [])}
        assert role_keys == {"business_unit_manager", "rep"}

        # 2. BUM cannot access Admin-only endpoints (403)
        app.dependency_overrides[get_current_user] = lambda: _auth(bum)
        assert client.get("/api/v1/admin/users").status_code == 403
        assert client.get("/api/v1/admin/role-permissions").status_code == 403

        # 3. Rep cannot access BUM-only operations (403)
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        assert client.get("/api/v1/admin/users").status_code == 403

        # 4. get_current_user rejects any legacy first_line_manager session (403)
        from fastapi import HTTPException
        from app.api.deps import get_current_user as real_get_current_user
        from app.api import deps as deps_mod

        fake_flm = SimpleNamespace(
            id=uuid.uuid4(),
            email="old_flm@test.local",
            full_name="Old FLM",
            role="first_line_manager",
            is_active=True,
        )
        orig_validate = deps_mod.validate_session
        deps_mod.validate_session = lambda _db, _tok: (fake_flm, SimpleNamespace(id=uuid.uuid4()))
        try:
            req = SimpleNamespace(
                headers={"Authorization": "Bearer fake-token"},
                cookies={},
                method="GET",
                url=SimpleNamespace(path="/api/v1/auth/me"),
                client=SimpleNamespace(host="127.0.0.1"),
            )
            try:
                real_get_current_user(request=req, db=db)
                assert False, "Expected HTTPException 403 for first_line_manager"
            except HTTPException as exc:
                assert exc.status_code == 403
        finally:
            deps_mod.validate_session = orig_validate
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_bum_can_manage_direct_reps_and_obey_target_and_budget_limits():
    db = SessionLocal()
    try:
        admin = _create_user(db, "admin")
        bum = _create_user(db, "business_unit_manager", manager_id=admin.id)
        rep = _create_user(db, "rep", manager_id=bum.id)
        other_rep = _create_user(db, "rep")  # outside BUM scope
        client = TestClient(app)

        # Admin creates BUM target (1000) and BUM budget (500)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        p_start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        p_end = datetime(2026, 12, 31, tzinfo=timezone.utc)
        t_res = client.post(
            "/api/v1/targets",
            json={
                "name": f"BUM Target {uuid.uuid4().hex[:6]}",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(bum.id),
                "period_type": "monthly",
                "period_start": p_start.isoformat(),
                "period_end": p_end.isoformat(),
                "target_value": "1000",
            },
        )
        assert t_res.status_code == 201, t_res.text
        bum_target_id = t_res.json()["id"]

        b_res = client.post(
            "/api/v1/budgets",
            json={
                "name": f"BUM Budget {uuid.uuid4().hex[:6]}",
                "scope_type": "bum",
                "scope_id": str(bum.id),
                "category": "events",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "amount_allocated": "500",
            },
        )
        assert b_res.status_code == 201, b_res.text
        bum_budget_id = b_res.json()["id"]

        # BUM can view scope-options (direct rep included, no flms key)
        app.dependency_overrides[get_current_user] = lambda: _auth(bum)
        opts_res = client.get("/api/v1/targets/scope-options")
        assert opts_res.status_code == 200, opts_res.text
        opts = opts_res.json()
        assert "flms" not in opts
        assert str(rep.id) in {r["id"] for r in opts["reps"]}
        assert str(other_rep.id) not in {r["id"] for r in opts["reps"]}

        # BUM allocates target to direct Rep (600 <= 1000 succeeds; 500 more > 1000 rejected; other_rep rejected)
        alloc_ok = client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(rep.id), "amount": "600"},
        )
        assert alloc_ok.status_code == 201, alloc_ok.text

        alloc_over = client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(rep.id), "amount": "500"},
        )
        assert alloc_over.status_code == 400

        alloc_out = client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(other_rep.id), "amount": "100"},
        )
        assert alloc_out.status_code == 403

        # BUM allocates budget to direct Rep (300 <= 500 succeeds; 300 more > 500 rejected)
        b_alloc_ok = client.post(
            "/api/v1/budgets",
            json={
                "name": "Rep Sub Budget",
                "scope_type": "rep",
                "scope_id": str(rep.id),
                "category": "events",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "amount_allocated": "300",
                "parent_budget_id": bum_budget_id,
            },
        )
        assert b_alloc_ok.status_code == 201, b_alloc_ok.text

        b_alloc_over = client.post(
            "/api/v1/budgets",
            json={
                "name": "Rep Over Budget",
                "scope_type": "rep",
                "scope_id": str(rep.id),
                "category": "events",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "amount_allocated": "300",
                "parent_budget_id": bum_budget_id,
            },
        )
        assert b_alloc_over.status_code == 400

        # Rep cannot allocate targets or create budgets (403)
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        rep_alloc = client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(rep.id), "amount": "50"},
        )
        assert rep_alloc.status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()

"""
Focused tests verifying complete removal of the marketing_manager role
across DB enum, schemas, user creation/update, role permissions, auth, and audit logs.
(Runs strictly against navigen_test_db.)
"""

from __future__ import annotations

import os
import sys
import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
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


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"rmm_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"Test {role}",
        password_hash="x",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_marketing_manager_removed_from_db_enum_and_no_active_accounts():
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
        assert "marketing_manager" not in enum_vals

        mm_users = db.execute(
            text("SELECT count(*) FROM users WHERE role::text = 'marketing_manager'")
        ).scalar()
        assert mm_users == 0

        mm_configs = db.execute(
            text("SELECT count(*) FROM role_permission_configs WHERE role_key = 'marketing_manager'")
        ).scalar()
        assert mm_configs == 0
    finally:
        db.close()


def test_admin_cannot_create_or_assign_marketing_manager_and_role_not_in_lists():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        # 1. User invitation/creation with marketing_manager is rejected (422)
        create_res = client.post(
            "/api/v1/admin/invitations",
            json={
                "email": f"blocked_mm_{uuid.uuid4().hex[:6]}@test.local",
                "full_name": "Blocked MM",
                "role": "marketing_manager",
            },
        )
        assert create_res.status_code == 422

        # 2. Updating an existing user to marketing_manager is rejected (422)
        upd_res = client.put(
            f"/api/v1/admin/users/{rep.id}",
            json={"role": "marketing_manager"},
        )
        assert upd_res.status_code == 422

        # 3. Role permission configs do not include marketing_manager
        cfg_res = client.get("/api/v1/admin/role-permissions")
        assert cfg_res.status_code == 200, cfg_res.text
        role_keys = {r["role_key"] for r in cfg_res.json().get("configs", [])}
        assert "marketing_manager" not in role_keys
        assert "rep" in role_keys
        assert "business_unit_manager" in role_keys

        # 4. User list does not contain marketing_manager
        list_res = client.get("/api/v1/admin/users")
        assert list_res.status_code == 200, list_res.text
        for item in list_res.json().get("items", []):
            assert item["role"] != "marketing_manager"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_supported_roles_and_audit_logs_continue_working_and_removed_role_blocked_in_auth():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        bum = _get_or_create_user(db, "business_unit_manager")
        rep = _get_or_create_user(db, "rep")

        # Verify all 3 supported roles remain valid and active
        for u in (admin, bum, rep):
            assert u.role in ("admin", "business_unit_manager", "rep")
            assert u.is_active is True

        # Verify historical audit logs remain accessible to Admin
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        audit_res = client.get("/api/v1/admin/audit-logs")
        assert audit_res.status_code == 200, audit_res.text

        # Verify get_current_user defense-in-depth rejects any unsupported role
        from fastapi import HTTPException
        from app.api.deps import get_current_user as real_get_current_user
        from app.api import deps as deps_mod

        fake_mm = SimpleNamespace(
            id=uuid.uuid4(),
            email="old_mm@test.local",
            full_name="Old MM",
            role="marketing_manager",
            is_active=True,
        )
        orig_validate = deps_mod.validate_session
        deps_mod.validate_session = lambda _db, _tok: (fake_mm, SimpleNamespace(id=uuid.uuid4()))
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
                assert False, "Expected HTTPException 403 for unsupported role"
            except HTTPException as exc:
                assert exc.status_code == 403
        finally:
            deps_mod.validate_session = orig_validate
    finally:
        app.dependency_overrides.clear()
        db.close()

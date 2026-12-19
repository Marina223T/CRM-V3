"""
HCP create FK validation tests (navigen_test_db only).
"""

from __future__ import annotations

import os
import sys
import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.hcp import HCP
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
        business_unit=u.business_unit,
        region=u.region,
    )


def _get_or_create_admin(db) -> User:
    u = (
        db.query(User)
        .filter(User.role == "admin", User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"hcp_fk_admin_{uuid.uuid4().hex[:6]}@test.local",
        full_name="HCP FK Admin",
        password_hash="x",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_create_hcp_invalid_foreign_keys_return_4xx_and_create_nothing():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        client = TestClient(app, raise_server_exceptions=False)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        unique_name = f"Dr. FK Probe {uuid.uuid4().hex[:8]}"

        # 1. Invalid assigned_rep_id
        res_rep = client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": unique_name,
                "assigned_rep_id": str(uuid.uuid4()),
            },
        )
        assert res_rep.status_code in (404, 422), f"Expected 404/422, got {res_rep.status_code}: {res_rep.text}"
        assert res_rep.json().get("detail")

        # 2. Invalid specialty_id
        res_spec = client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": unique_name,
                "specialty_id": str(uuid.uuid4()),
            },
        )
        assert res_spec.status_code in (404, 422), f"Expected 404/422, got {res_spec.status_code}: {res_spec.text}"
        assert res_spec.json().get("detail")

        # 3. Invalid territory_id
        res_terr = client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": unique_name,
                "territory_id": str(uuid.uuid4()),
            },
        )
        assert res_terr.status_code in (404, 422), f"Expected 404/422, got {res_terr.status_code}: {res_terr.text}"
        assert res_terr.json().get("detail")

        # Verify nothing was created
        db.expire_all()
        assert db.query(HCP).filter(HCP.full_name == unique_name).count() == 0
    finally:
        app.dependency_overrides.clear()
        db.close()

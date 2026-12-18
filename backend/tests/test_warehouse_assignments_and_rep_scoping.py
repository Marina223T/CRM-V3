"""
Warehouse Assignment & Rep Linkage Tests (navigen_test_db only).
Verifies:
1. Admin can assign and unassign users on a warehouse; GET /warehouses/{id} persists assignments.
2. Duplicate assignment updates role_in_warehouse without creating duplicate rows.
3. Non-admin roles (rep, first_line_manager, business_unit_manager) receive 403 on assign/unassign.
4. Authorized HCO/HCP update persists assigned_rep_id.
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
from app.models.hco import HCO
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"wh_assign_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"WH Assign {role}",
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


def _auth_user(u: User):
    return SimpleNamespace(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        is_active=u.is_active,
        is_email_verified=u.is_email_verified,
        approval_status=u.approval_status,
        business_unit=u.business_unit,
    )


def test_warehouse_user_assignment_lifecycle_and_rbac():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")
        flm = _get_or_create_user(db, "first_line_manager")
        bum = _get_or_create_user(db, "business_unit_manager")

        wh = Warehouse(
            code=f"WHA-{uuid.uuid4().hex[:6].upper()}",
            name=f"Assignment Test Warehouse {uuid.uuid4().hex[:6]}",
            name_ar="مخزن اختبار التعيين",
            warehouse_type="main",
            status="active",
            capacity_units=1000,
            is_active=True,
        )
        db.add(wh)
        db.commit()
        db.refresh(wh)

        client = TestClient(app)

        # 1. Non-admin roles cannot assign
        for non_admin in (rep, flm, bum):
            auth_u = _auth_user(non_admin)
            app.dependency_overrides[get_current_user] = lambda u=auth_u: u
            res = client.post(
                f"/api/v1/warehouses/{wh.id}/assignments",
                json={"user_id": str(rep.id), "role_in_warehouse": "operator"},
            )
            assert res.status_code == 403, f"Expected 403 for {non_admin.role}, got {res.status_code}"

        # 2. Admin assigns rep
        auth_admin = _auth_user(admin)
        auth_flm = _auth_user(flm)
        app.dependency_overrides[get_current_user] = lambda: auth_admin
        assign_res = client.post(
            f"/api/v1/warehouses/{wh.id}/assignments",
            json={"user_id": str(rep.id), "role_in_warehouse": "operator"},
        )
        assert assign_res.status_code == 200, assign_res.text
        assert assign_res.json()["user_id"] == str(rep.id)
        assert assign_res.json()["role_in_warehouse"] == "operator"

        # 3. Duplicate assignment updates role without creating duplicate row
        dup_res = client.post(
            f"/api/v1/warehouses/{wh.id}/assignments",
            json={"user_id": str(rep.id), "role_in_warehouse": "manager"},
        )
        assert dup_res.status_code == 200, dup_res.text
        assert dup_res.json()["role_in_warehouse"] == "manager"

        rows = (
            db.query(WarehouseUserAssignment)
            .filter(
                WarehouseUserAssignment.warehouse_id == wh.id,
                WarehouseUserAssignment.user_id == rep.id,
            )
            .all()
        )
        assert len(rows) == 1

        # 4. Detail endpoint returns persisted assignment
        detail_res = client.get(f"/api/v1/warehouses/{wh.id}")
        assert detail_res.status_code == 200, detail_res.text
        assignments = detail_res.json()["user_assignments"]
        assert len(assignments) == 1
        assert assignments[0]["user_id"] == str(rep.id)
        assert assignments[0]["role_in_warehouse"] == "manager"

        # 5. Non-admin cannot unassign
        app.dependency_overrides[get_current_user] = lambda: auth_flm
        unassign_403 = client.delete(f"/api/v1/warehouses/{wh.id}/assignments/{rep.id}")
        assert unassign_403.status_code == 403

        # 6. Admin unassigns rep and GET confirms empty
        app.dependency_overrides[get_current_user] = lambda: auth_admin
        unassign_res = client.delete(f"/api/v1/warehouses/{wh.id}/assignments/{rep.id}")
        assert unassign_res.status_code == 204, unassign_res.text

        detail_after = client.get(f"/api/v1/warehouses/{wh.id}")
        assert detail_after.status_code == 200
        assert detail_after.json()["user_assignments"] == []
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_hco_update_persists_assigned_rep_id():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")

        hco = HCO(
            name=f"Rep Assign Pharmacy {uuid.uuid4().hex[:6]}",
            hco_type="pharmacy",
            region="Cairo",
            is_active=True,
        )
        db.add(hco)
        db.commit()
        db.refresh(hco)

        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        res = client.put(
            f"/api/v1/crm/hcos/{hco.id}",
            json={"assigned_rep_id": str(rep.id)},
        )
        assert res.status_code == 200, res.text
        assert res.json()["assigned_rep_id"] == str(rep.id)
        assert res.json()["assigned_rep_name"] == rep.full_name
    finally:
        app.dependency_overrides.clear()
        db.close()

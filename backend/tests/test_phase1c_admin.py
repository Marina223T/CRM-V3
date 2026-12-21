import sys
import unittest
from unittest.mock import patch
import uuid
from pathlib import Path

# Ensure backend root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.security import hash_otp
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.email_verification_token import EmailVerificationToken
from app.models.invitation import Invitation
from app.models.session import SessionModel
from app.models.user import User
from app.models.user_permission import UserPermission


class TestPhase1CUserManagementAndPermissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(
                text("TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, password_reset_tokens, invitations, user_permissions, users CASCADE;")
            )
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text("TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, password_reset_tokens, invitations, user_permissions, users CASCADE;")
            )
        # Reset rate limiter to prevent cross-test contamination
        from app.core.rate_limiter import limiter
        limiter.reset()
        self._email_patcher = patch("app.services.admin_service.EmailService.send_invitation", return_value=None)
        self._email_patcher.start()

    def tearDown(self):
        self._email_patcher.stop()
        self.db.close()

    def _login(self, email: str, password: str = "Admin123!"):
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200)
        return res

    # ─────────────────────────────────────────────────────────────
    # 1. User Management & Listing
    # ─────────────────────────────────────────────────────────────
    def test_01_admin_user_listing_and_filtering(self):
        bootstrap_first_admin("admin_mgr@navigen.com", "Admin Manager", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_mgr@navigen.com")

        # Create two employees via invitation
        self.client.post(
            "/api/v1/admin/invitations",
            json={
                "email": "bum1@navigen.com",
                "full_name": "BUM One",
                "role": "business_unit_manager",
                "business_unit": "Cardio",
            },
        )
        self.client.post(
            "/api/v1/admin/invitations",
            json={
                "email": "rep1@navigen.com",
                "full_name": "Rep One",
                "role": "rep",
                "business_unit": "Respiratory",
            },
        )

        # List all
        res = self.client.get("/api/v1/admin/users")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["total"], 3)  # Admin + BUM + Rep

        # Filter by role
        res_role = self.client.get("/api/v1/admin/users?role=rep")
        self.assertEqual(res_role.status_code, 200)
        self.assertEqual(res_role.json()["total"], 1)
        self.assertEqual(res_role.json()["items"][0]["email"], "rep1@navigen.com")

        # Search by name
        res_search = self.client.get("/api/v1/admin/users?search=BUM")
        self.assertEqual(res_search.status_code, 200)
        self.assertEqual(res_search.json()["total"], 1)

    def test_02_non_admin_cannot_manage_users(self):
        bootstrap_first_admin("admin_sec@navigen.com", "Admin Security", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_sec@navigen.com")

        # Invite rep
        self.client.post("/api/v1/admin/invitations", json={"email": "regular_rep@navigen.com", "full_name": "Regular Rep", "role": "rep"})
        rep = self.db.query(User).filter_by(email="regular_rep@navigen.com").one()
        
        # Manually activate rep with password
        from datetime import datetime, timezone
        from app.core.security import hash_password
        rep.invitation_accepted_at = datetime.now(timezone.utc)
        rep.password_hash = hash_password("RepPassword123!")
        rep.approval_status = "approved"
        rep.is_active = True
        rep.is_email_verified = True
        self.db.commit()

        # Login as rep
        self._login("regular_rep@navigen.com", "RepPassword123!")

        # Attempt to access admin endpoints
        res = self.client.get("/api/v1/admin/users")
        self.assertEqual(res.status_code, 403)

        res2 = self.client.put(f"/api/v1/admin/users/{rep.id}", json={"full_name": "Hacked Name"})
        self.assertEqual(res2.status_code, 403)

    # ─────────────────────────────────────────────────────────────
    # 2. Hierarchy Validation
    # ─────────────────────────────────────────────────────────────
    def test_03_hierarchy_rules_and_assignments(self):
        bootstrap_first_admin("admin_hier@navigen.com", "Admin Hier", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        admin = self.db.query(User).filter_by(email="admin_hier@navigen.com").one()
        self._login("admin_hier@navigen.com")

        # 1. BUM reports to Admin
        bum_res = self.client.post(
            "/api/v1/admin/invitations",
            json={"email": "bum_hier@navigen.com", "full_name": "BUM Hier", "role": "business_unit_manager", "manager_id": str(admin.id)},
        )
        self.assertEqual(bum_res.status_code, 201)
        bum = self.db.query(User).filter_by(email="bum_hier@navigen.com").one()

        # BUM must be active to be a manager for subordinates
        bum.is_active = True
        bum.is_email_verified = True
        self.db.commit()

        # 2. FLM reports to BUM
        flm_res = self.client.post(
            "/api/v1/admin/invitations",
            json={"email": "flm_hier@navigen.com", "full_name": "FLM Hier", "role": "first_line_manager", "manager_id": str(bum.id)},
        )
        self.assertEqual(flm_res.status_code, 201)
        flm = self.db.query(User).filter_by(email="flm_hier@navigen.com").one()
        flm.is_active = True
        flm.is_email_verified = True
        self.db.commit()

        # 3. Rep reports to FLM
        rep_res = self.client.post(
            "/api/v1/admin/invitations",
            json={"email": "rep_hier@navigen.com", "full_name": "Rep Hier", "role": "rep", "manager_id": str(flm.id)},
        )
        self.assertEqual(rep_res.status_code, 201)

        # 4. Invalid hierarchy: FLM cannot manage BUM
        invalid_res = self.client.put(
            f"/api/v1/admin/users/{bum.id}",
            json={"manager_id": str(flm.id)},
        )
        self.assertEqual(invalid_res.status_code, 400)
        self.assertIn("Business Unit Manager must report directly to an Administrator", invalid_res.json()["detail"])

        # 5. Marketing Manager reports directly to Admin
        mkt_res = self.client.post(
            "/api/v1/admin/invitations",
            json={"email": "mkt_hier@navigen.com", "full_name": "MKT Hier", "role": "marketing_manager", "manager_id": str(admin.id)},
        )
        self.assertEqual(mkt_res.status_code, 201)

        # Marketing Manager reporting to FLM must fail
        mkt_user = self.db.query(User).filter_by(email="mkt_hier@navigen.com").one()
        mkt_fail = self.client.put(
            f"/api/v1/admin/users/{mkt_user.id}",
            json={"manager_id": str(flm.id)},
        )
        self.assertEqual(mkt_fail.status_code, 400)
        self.assertIn("Marketing Manager must report directly to an Administrator", mkt_fail.json()["detail"])

        # 6. Circular reporting check
        circ_res = self.client.put(
            f"/api/v1/admin/users/{bum.id}",
            json={"manager_id": str(bum.id)},
        )
        self.assertEqual(circ_res.status_code, 400)
        self.assertIn("cannot be their own manager", circ_res.json()["detail"])

    # ─────────────────────────────────────────────────────────────
    # 3. Safe Activation, Deactivation, and Session Revocation
    # ─────────────────────────────────────────────────────────────
    def test_04_deactivation_session_revocation_and_safeguards(self):
        bootstrap_first_admin("sole_admin@navigen.com", "Sole Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        admin = self.db.query(User).filter_by(email="sole_admin@navigen.com").one()
        self._login("sole_admin@navigen.com")

        # A. Cannot deactivate last active Admin
        deact_admin = self.client.post(f"/api/v1/admin/users/{admin.id}/deactivate")
        self.assertEqual(deact_admin.status_code, 400)
        self.assertIn("Cannot deactivate the last active Administrator", deact_admin.json()["detail"])

        # Create manager and subordinate
        self.client.post("/api/v1/admin/invitations", json={"email": "mgr_deact@navigen.com", "full_name": "Mgr", "role": "first_line_manager"})
        mgr = self.db.query(User).filter_by(email="mgr_deact@navigen.com").one()
        mgr.is_active = True
        mgr.is_email_verified = True
        self.db.commit()

        self.client.post("/api/v1/admin/invitations", json={"email": "sub_deact@navigen.com", "full_name": "Sub", "role": "rep", "manager_id": str(mgr.id)})
        sub = self.db.query(User).filter_by(email="sub_deact@navigen.com").one()
        sub.is_active = True
        sub.is_email_verified = True
        self.db.commit()

        # B. Cannot deactivate manager with active subordinates
        deact_mgr = self.client.post(f"/api/v1/admin/users/{mgr.id}/deactivate")
        self.assertEqual(deact_mgr.status_code, 400)
        self.assertIn("active subordinate(s) report to this employee", deact_mgr.json()["detail"])

        # Deactivate subordinate first
        deact_sub = self.client.post(f"/api/v1/admin/users/{sub.id}/deactivate")
        self.assertEqual(deact_sub.status_code, 200)

        # Now manager can be deactivated
        deact_mgr_ok = self.client.post(f"/api/v1/admin/users/{mgr.id}/deactivate")
        self.assertEqual(deact_mgr_ok.status_code, 200)

        # Check DB state
        self.db.refresh(mgr)
        self.assertFalse(mgr.is_active)
        self.assertIsNotNone(mgr.deactivated_at)
        self.assertEqual(mgr.deactivated_by_id, admin.id)

    # ─────────────────────────────────────────────────────────────
    # 4. Permission Ceilings & Overrides
    # ─────────────────────────────────────────────────────────────
    def test_05_permission_ceilings_and_overrides(self):
        bootstrap_first_admin("admin_perms@navigen.com", "Admin Perms", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        admin = self.db.query(User).filter_by(email="admin_perms@navigen.com").one()
        self._login("admin_perms@navigen.com")

        # Create a rep
        self.client.post("/api/v1/admin/invitations", json={"email": "rep_perm@navigen.com", "full_name": "Rep Perm", "role": "rep"})
        rep = self.db.query(User).filter_by(email="rep_perm@navigen.com").one()

        # Check default permissions for rep: can_export is False
        rep_perm = self.db.query(UserPermission).filter_by(user_id=rep.id).one()
        self.assertFalse(rep_perm.can_export)
        self.assertFalse(rep_perm.can_approve_invoices)

        # 1. Admin grants can_export=True to rep (allowed within ceiling)
        upd_res = self.client.put(
            f"/api/v1/admin/users/{rep.id}/permissions",
            json={"can_export": True},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertTrue(upd_res.json()["can_export"])

        # 2. Admin can also grant operational permissions beyond role defaults (e.g. can_approve_invoices)
        inv_res = self.client.put(
            f"/api/v1/admin/users/{rep.id}/permissions",
            json={"can_approve_invoices": True},
        )
        self.assertEqual(inv_res.status_code, 200)
        self.assertTrue(inv_res.json()["can_approve_invoices"])

        # 3. Self-modification check: Admin cannot modify their own permissions
        self_mod = self.client.put(
            f"/api/v1/admin/users/{admin.id}/permissions",
            json={"can_delete_data": False},
        )
        self.assertEqual(self_mod.status_code, 400)
        self.assertIn("Administrators cannot modify their own permissions", self_mod.json()["detail"])

    # ─────────────────────────────────────────────────────────────
    # 5. Audit Logging Verification
    # ─────────────────────────────────────────────────────────────
    def test_06_audit_logging_of_management_actions(self):
        bootstrap_first_admin("audit_adm@navigen.com", "Audit Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("audit_adm@navigen.com")

        # Perform an employee update
        self.client.post("/api/v1/admin/invitations", json={"email": "audit_emp@navigen.com", "full_name": "Emp", "role": "rep"})
        emp = self.db.query(User).filter_by(email="audit_emp@navigen.com").one()

        self.client.put(f"/api/v1/admin/users/{emp.id}", json={"full_name": "Updated Emp Name", "region": "Giza"})

        # Check AuditLog table
        audit_entry = (
            self.db.query(AuditLog)
            .filter_by(target_id=str(emp.id), action="employee_updated")
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        self.assertIsNotNone(audit_entry)
        self.assertEqual(audit_entry.new_value["full_name"], "Updated Emp Name")
        self.assertEqual(audit_entry.new_value["region"], "Giza")


if __name__ == "__main__":
    unittest.main()

import importlib
import sys
import unittest
from unittest.mock import patch
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure backend root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.security import hash_otp, hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.email_verification_token import EmailVerificationToken
from app.models.invitation import Invitation
from app.models.password_reset_token import PasswordResetToken
from app.models.session import SessionModel
from app.models.user import User
from app.models.user_permission import UserPermission


class TestAuthAndAccountLifecycleAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        # Ensure tables exist
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        # Clean up test rows
        with cls.engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE sessions, email_verification_tokens, password_reset_tokens, invitations, user_permissions, users CASCADE;"))
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        # Clean state between test methods
        with self.db.begin():
            self.db.execute(text("TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, password_reset_tokens, invitations, user_permissions, users CASCADE;"))
        # Reset rate limiter to prevent cross-test contamination
        from app.core.rate_limiter import limiter
        limiter.reset()
        self._email_patchers = [
            patch("app.services.auth_service.EmailService.send_verification_otp", return_value=None),
            patch("app.services.auth_service.EmailService.send_password_reset", return_value=None),
            patch("app.services.admin_service.EmailService.send_invitation", return_value=None),
        ]
        for p in self._email_patchers:
            p.start()

    def tearDown(self):
        for p in getattr(self, "_email_patchers", []):
            p.stop()
        self.db.close()

    # ─────────────────────────────────────────────────────────────
    # 1. Bootstrap First Admin
    # ─────────────────────────────────────────────────────────────
    def test_01_bootstrap_first_admin(self):
        # Unauthorized bootstrap
        with self.assertRaises(SystemExit) as cm:
            bootstrap_first_admin("admin@navigen.com", "Admin", "Admin123!", secret="wrong-secret")
        self.assertEqual(cm.exception.code, 1)

        # Successful bootstrap
        bootstrap_first_admin("admin@navigen.com", "System Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        admin = self.db.query(User).filter_by(email="admin@navigen.com").one()
        self.assertTrue(admin.is_active)
        self.assertTrue(admin.is_email_verified)
        self.assertEqual(admin.approval_status, "approved")
        self.assertEqual(admin.role, "admin")

        # Refuse duplicate bootstrap when an active Admin exists
        with self.assertRaises(SystemExit) as cm2:
            bootstrap_first_admin("admin2@navigen.com", "Admin Two", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self.assertEqual(cm2.exception.code, 2)

    # ─────────────────────────────────────────────────────────────
    # 2. Registration
    # ─────────────────────────────────────────────────────────────
    def test_02_registration_lifecycle(self):
        # A. Invalid password (less than 8 characters fails schema validation 422, or weak 8+ chars fails service 400)
        res = self.client.post(
            "/api/v1/auth/register",
            json={"email": "rep1@navigen.com", "full_name": "Rep One", "password": "weakpassword"},
        )
        self.assertEqual(res.status_code, 400)

        # B. Successful registration
        res2 = self.client.post(
            "/api/v1/auth/register",
            json={"email": "rep1@navigen.com", "full_name": "Rep One", "password": "Password123!"},
        )
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(res2.json()["email"], "rep1@navigen.com")

        # Check DB state
        u = self.db.query(User).filter_by(email="rep1@navigen.com").one()
        self.assertEqual(u.role, "rep")  # Always rep
        self.assertFalse(u.is_active)
        self.assertFalse(u.is_email_verified)
        self.assertEqual(u.approval_status, "pending")
        self.assertEqual(u.registration_source, "self_registration")

        # C. Duplicate email
        res3 = self.client.post(
            "/api/v1/auth/register",
            json={"email": "rep1@navigen.com", "full_name": "Duplicate", "password": "Password123!"},
        )
        self.assertEqual(res3.status_code, 409)

    # ─────────────────────────────────────────────────────────────
    # 3. Email Verification (OTP)
    # ─────────────────────────────────────────────────────────────
    def test_03_email_verification_otp(self):
        # Register user
        self.client.post(
            "/api/v1/auth/register",
            json={"email": "otp_test@navigen.com", "full_name": "OTP Tester", "password": "Password123!"},
        )
        u = self.db.query(User).filter_by(email="otp_test@navigen.com").one()
        token_row = self.db.query(EmailVerificationToken).filter_by(user_id=u.id, used_at=None).one()

        # Let's set a known OTP hash for testing
        known_otp = "852963"
        token_row.token_hash = hash_otp(known_otp)
        self.db.commit()

        # A. Incorrect OTP
        res_bad = self.client.post(
            "/api/v1/auth/verify-email",
            json={"email": "otp_test@navigen.com", "code": "111111"},
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertIn("remaining", res_bad.json()["detail"])

        # B. Correct OTP
        res_ok = self.client.post(
            "/api/v1/auth/verify-email",
            json={"email": "otp_test@navigen.com", "code": known_otp},
        )
        self.assertEqual(res_ok.status_code, 200)

        # Check DB state
        self.db.refresh(u)
        self.assertTrue(u.is_email_verified)
        self.assertFalse(u.is_active)  # Still inactive until Admin approval!
        self.assertEqual(u.approval_status, "pending")

    def test_04_otp_max_attempts_exceeded(self):
        self.client.post(
            "/api/v1/auth/register",
            json={"email": "max_attempts@navigen.com", "full_name": "Max Attempts", "password": "Password123!"},
        )
        u = self.db.query(User).filter_by(email="max_attempts@navigen.com").one()
        token_row = self.db.query(EmailVerificationToken).filter_by(user_id=u.id, used_at=None).one()
        token_row.token_hash = hash_otp("999999")
        self.db.commit()

        for _ in range(4):
            self.client.post("/api/v1/auth/verify-email", json={"email": "max_attempts@navigen.com", "code": "000000"})

        # 5th attempt: marks used_at and fails
        res5 = self.client.post("/api/v1/auth/verify-email", json={"email": "max_attempts@navigen.com", "code": "000000"})
        self.assertEqual(res5.status_code, 400)
        self.assertIn("Maximum attempts reached", res5.json()["detail"])

        # Subsequent attempt: no active token
        res6 = self.client.post("/api/v1/auth/verify-email", json={"email": "max_attempts@navigen.com", "code": "999999"})
        self.assertEqual(res6.status_code, 400)
        self.assertIn("No active verification code found", res6.json()["detail"])

    # ─────────────────────────────────────────────────────────────
    # 4. Admin Approval & Rejection
    # ─────────────────────────────────────────────────────────────
    def test_05_admin_approval_and_rejection(self):
        # Create Admin via bootstrap
        bootstrap_first_admin("superadmin@navigen.com", "Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        admin = self.db.query(User).filter_by(email="superadmin@navigen.com").one()

        # Login admin to obtain cookie
        login_res = self.client.post("/api/v1/auth/login", json={"email": "superadmin@navigen.com", "password": "Admin123!"})
        self.assertEqual(login_res.status_code, 200)

        # Register applicant 1 (unverified)
        self.client.post("/api/v1/auth/register", json={"email": "applicant1@navigen.com", "full_name": "App One", "password": "Password123!"})
        app1 = self.db.query(User).filter_by(email="applicant1@navigen.com").one()

        # Approval before email verification MUST fail
        appr_res1 = self.client.post(f"/api/v1/admin/registrations/{app1.id}/approve", json={})
        self.assertEqual(appr_res1.status_code, 400)
        self.assertIn("Email verification must be completed first", appr_res1.json()["detail"])

        # Verify applicant 1
        tok1 = self.db.query(EmailVerificationToken).filter_by(user_id=app1.id).one()
        tok1.token_hash = hash_otp("123456")
        self.db.commit()
        self.client.post("/api/v1/auth/verify-email", json={"email": "applicant1@navigen.com", "code": "123456"})

        # Approval after verification succeeds
        appr_res2 = self.client.post(
            f"/api/v1/admin/registrations/{app1.id}/approve",
            json={"region": "Cairo", "business_unit": "Cardio"},
        )
        self.assertEqual(appr_res2.status_code, 200)

        self.db.refresh(app1)
        self.assertTrue(app1.is_active)
        self.assertEqual(app1.approval_status, "approved")
        self.assertEqual(app1.region, "Cairo")

        # Register applicant 2 and reject with reason
        self.client.post("/api/v1/auth/register", json={"email": "applicant2@navigen.com", "full_name": "App Two", "password": "Password123!"})
        app2 = self.db.query(User).filter_by(email="applicant2@navigen.com").one()

        rej_res = self.client.post(
            f"/api/v1/admin/registrations/{app2.id}/reject",
            json={"reason": "Profile incomplete"},
        )
        self.assertEqual(rej_res.status_code, 200)

        self.db.refresh(app2)
        self.assertFalse(app2.is_active)
        self.assertEqual(app2.approval_status, "rejected")
        self.assertEqual(app2.rejection_reason, "Profile incomplete")

        # Rejected user cannot log in
        login_rej = self.client.post("/api/v1/auth/login", json={"email": "applicant2@navigen.com", "password": "Password123!"})
        self.assertEqual(login_rej.status_code, 403)
        self.assertIn("REJECTED", login_rej.json()["detail"])

    # ─────────────────────────────────────────────────────────────
    # 5. Invitations
    # ─────────────────────────────────────────────────────────────
    def test_06_invitation_lifecycle(self):
        bootstrap_first_admin("boss@navigen.com", "Boss", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self.client.post("/api/v1/auth/login", json={"email": "boss@navigen.com", "password": "Admin123!"})

        # Admin invites new employee with FLM role
        inv_res = self.client.post(
            "/api/v1/admin/invitations",
            json={
                "email": "invited_flm@navigen.com",
                "full_name": "Invited FLM",
                "role": "first_line_manager",
                "region": "Delta",
                "business_unit": "Respiratory",
            },
        )
        self.assertEqual(inv_res.status_code, 201)
        inv_data = inv_res.json()
        inv_id = inv_data["id"]

        user = self.db.query(User).filter_by(email="invited_flm@navigen.com").one()
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_email_verified)
        self.assertEqual(user.approval_status, "approved")
        self.assertEqual(user.role, "first_line_manager")
        self.assertIsNone(user.password_hash)

        # Resend invitation
        resend_res = self.client.post(f"/api/v1/admin/invitations/{inv_id}/resend")
        self.assertEqual(resend_res.status_code, 200)

        # Verify old invitation was revoked
        old_inv = self.db.query(Invitation).filter_by(id=uuid.UUID(inv_id)).one()
        self.assertIsNotNone(old_inv.revoked_at)

        # Accept new invitation
        new_inv = self.db.query(Invitation).filter_by(user_id=user.id, revoked_at=None, accepted_at=None).one()
        
        # Test acceptance via raw token
        from app.core.security import generate_secure_token
        import hmac, hashlib
        raw_test_token = "valid_secure_acceptance_token_123456"
        new_inv.token_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            raw_test_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        self.db.commit()

        # Non-admin accepts invitation and sets password
        accept_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_test_token, "password": "NewEmployee123!"},
        )
        self.assertEqual(accept_res.status_code, 200)

        self.db.refresh(user)
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        self.assertIsNotNone(user.password_hash)

        # Now invited user can log in
        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "invited_flm@navigen.com", "password": "NewEmployee123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertEqual(login_res.json()["user"]["role"], "first_line_manager")

    # ─────────────────────────────────────────────────────────────
    # 6. Login, Sessions, Logout, /me
    # ─────────────────────────────────────────────────────────────
    def test_07_sessions_and_logout(self):
        bootstrap_first_admin("sess_admin@navigen.com", "Sess Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        # Login
        login_res = self.client.post("/api/v1/auth/login", json={"email": "sess_admin@navigen.com", "password": "Admin123!"})
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(settings.COOKIE_NAME, login_res.cookies)

        # /me endpoint
        me_res = self.client.get("/api/v1/auth/me")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "sess_admin@navigen.com")

        # Logout
        logout_res = self.client.post("/api/v1/auth/logout")
        self.assertEqual(logout_res.status_code, 200)

        # After logout, /me should fail with 401
        me_res2 = self.client.get("/api/v1/auth/me")
        self.assertEqual(me_res2.status_code, 401)

    # ─────────────────────────────────────────────────────────────
    # 7. Password Reset
    # ─────────────────────────────────────────────────────────────
    def test_08_password_reset(self):
        bootstrap_first_admin("pw_user@navigen.com", "PW User", "OldPassword123!", secret=settings.BOOTSTRAP_SECRET)
        user = self.db.query(User).filter_by(email="pw_user@navigen.com").one()

        # Request reset
        req_res = self.client.post("/api/v1/auth/forgot-password", json={"email": "pw_user@navigen.com"})
        self.assertEqual(req_res.status_code, 200)

        # Check token created in DB
        reset_row = self.db.query(PasswordResetToken).filter_by(user_id=user.id, used_at=None).one()
        raw_token = "raw_secure_reset_token_test_12345"
        import hmac, hashlib
        reset_row.token_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            raw_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        self.db.commit()

        # Reset password
        reset_res = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_token, "new_password": "NewBrandNewPassword123!"},
        )
        self.assertEqual(reset_res.status_code, 200)

        # Old password fails
        login_old = self.client.post("/api/v1/auth/login", json={"email": "pw_user@navigen.com", "password": "OldPassword123!"})
        self.assertEqual(login_old.status_code, 401)

        # New password succeeds
        login_new = self.client.post("/api/v1/auth/login", json={"email": "pw_user@navigen.com", "password": "NewBrandNewPassword123!"})
        self.assertEqual(login_new.status_code, 200)


if __name__ == "__main__":
    unittest.main()


import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.rate_limiter import limiter
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.invitation import Invitation
from app.models.user import User
from app.services.email_service import EmailDeliveryError, EmailService


class TestInvitationDeliveryStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert "test" in settings.DATABASE_URL.lower(), "Must run against test DB"
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )
        cls.engine.dispose()

    def setUp(self):
        limiter.reset()
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )

        bootstrap_first_admin(
            "admin@navigen.com",
            "Marina Admin",
            "AdminPassword123!",
            secret=settings.BOOTSTRAP_SECRET,
        )
        self.db.commit()

        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "admin@navigen.com", "password": "AdminPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        self.admin_cookies = dict(login_res.cookies)

    def tearDown(self):
        self.db.close()

    def test_01_successful_invitation_updates_status_to_sent(self):
        captured: list[dict] = []

        def _capture(**kwargs):
            captured.append(kwargs)

        with patch.object(EmailService, "send_invitation", side_effect=_capture):
            res = self.client.post(
                "/api/v1/admin/invitations",
                json={
                    "email": "qarep_sent@navigen.com",
                    "full_name": "QA Rep Sent",
                    "role": "rep",
                    "region": "Central region",
                },
                cookies=self.admin_cookies,
                headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
            )
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        self.assertEqual(data["delivery_status"], "sent")
        self.assertEqual(data["invitation_status"], "Sent")
        self.assertIsNone(data["delivery_error"])
        self.assertEqual(len(captured), 1)

        users_res = self.client.get("/api/v1/admin/users?search=qarep_sent", cookies=self.admin_cookies)
        self.assertEqual(users_res.status_code, 200)
        u = users_res.json()["items"][0]
        self.assertFalse(u["is_active"])
        self.assertFalse(u["is_email_verified"])
        self.assertEqual(u["latest_invitation"]["status"], "Sent")

    def test_02_email_failure_updates_status_and_resend_reuses_user(self):
        with patch.object(
            EmailService,
            "send_invitation",
            side_effect=EmailDeliveryError("SMTP 535 authentication failed"),
        ):
            res = self.client.post(
                "/api/v1/admin/invitations",
                json={
                    "email": "qarep_fail@navigen.com",
                    "full_name": "QA Rep Fail",
                    "role": "rep",
                    "region": "Central region",
                },
                cookies=self.admin_cookies,
                headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
            )
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        self.assertEqual(data["delivery_status"], "delivery_failed")
        self.assertEqual(data["invitation_status"], "Delivery Failed")
        self.assertIn("SMTP 535", data["delivery_error"])

        user_id = data["user_id"]
        old_inv_id = data["id"]

        # Resend via user endpoint succeeds without duplicating the user
        captured: list[dict] = []
        with patch.object(EmailService, "send_invitation", side_effect=lambda **kw: captured.append(kw)):
            resend_res = self.client.post(
                f"/api/v1/admin/users/{user_id}/resend-invitation",
                cookies=self.admin_cookies,
                headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
            )
        self.assertEqual(resend_res.status_code, 200, resend_res.text)
        rdata = resend_res.json()
        self.assertEqual(rdata["user_id"], user_id)
        self.assertNotEqual(rdata["id"], old_inv_id)
        self.assertEqual(rdata["delivery_status"], "sent")
        self.assertEqual(rdata["invitation_status"], "Sent")
        self.assertIsNone(rdata["delivery_error"])
        self.assertEqual(len(captured), 1)

        # Verify no duplicate user and old invitation was revoked
        users_count = self.db.execute(select(User).where(User.email == "qarep_fail@navigen.com")).scalars().all()
        self.assertEqual(len(users_count), 1)
        old_inv = self.db.execute(select(Invitation).where(Invitation.id == old_inv_id)).scalar_one()
        self.assertIsNotNone(old_inv.revoked_at)

    def test_03_accepting_valid_invitation_verifies_email_and_activates_account(self):
        captured: list[dict] = []
        with patch.object(EmailService, "send_invitation", side_effect=lambda **kw: captured.append(kw)):
            res = self.client.post(
                "/api/v1/admin/invitations",
                json={
                    "email": "qarep_accept@navigen.com",
                    "full_name": "QA Rep Accept",
                    "role": "rep",
                    "region": "Central region",
                },
                cookies=self.admin_cookies,
                headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
            )
        self.assertEqual(res.status_code, 201)
        raw_token = captured[0]["raw_token"]

        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(acc_res.status_code, 200, acc_res.text)

        users_res = self.client.get("/api/v1/admin/users?search=qarep_accept", cookies=self.admin_cookies)
        self.assertEqual(users_res.status_code, 200)
        u = users_res.json()["items"][0]
        self.assertTrue(u["is_active"])
        self.assertTrue(u["is_email_verified"])
        self.assertEqual(u["latest_invitation"]["status"], "Accepted")

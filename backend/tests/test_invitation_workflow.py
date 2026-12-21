import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.security import hash_secure_token
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.invitation import Invitation
from app.models.user import User
from app.services.email_service import EmailService


class TestInvitationWorkflowAndPermissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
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
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )
        from app.core.rate_limiter import limiter

        limiter.reset()
        self.captured_invitations: list[dict] = []

        def _capture_invite(**kwargs):
            self.captured_invitations.append(kwargs)

        self._email_patcher = patch(
            "app.services.admin_service.EmailService.send_invitation",
            side_effect=_capture_invite,
        )
        self._email_patcher.start()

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
        self._email_patcher.stop()
        self.db.close()

    def _invite_qa_bum(self, pages=None):
        payload = {
            "email": "qabum@navigen.com",
            "full_name": "QA BUM 1",
            "role": "business_unit_manager",
            "region": "Central",
            "pages": pages
            if pages is not None
            else ["Dashboard", "Home", "Clients", "Visits", "Reports"],
            "can_export": True,
            "can_approve_invoices": False,
        }
        res = self.client.post(
            "/api/v1/admin/invitations",
            json=payload,
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(res.status_code, 201, res.text)
        raw_token = self.captured_invitations[-1]["raw_token"]
        return res.json(), raw_token

    def test_01_email_url_uses_frontend_url_setting(self):
        self._email_patcher.stop()
        with (
            patch.object(settings, "FRONTEND_URL", "https://crm.navigen.example"),
            patch.object(EmailService, "_send_smtp", return_value={"status": "sent"}) as mock_smtp,
        ):
            EmailService.send_invitation(
                to_email="qabum@navigen.com",
                full_name="QA BUM 1",
                raw_token="tok_example_1234567890",
                role_display="business_unit_manager",
            )
            mock_smtp.assert_called_once()
            _, _, text_body, html_body = mock_smtp.call_args[0]
        self.assertIn("https://crm.navigen.example/invite?token=tok_example_1234567890", text_body)
        self.assertIn("https://crm.navigen.example/invite?token=tok_example_1234567890", html_body)

    def test_02_validate_invalid_expired_and_consumed_tokens(self):
        _, raw_token = self._invite_qa_bum()

        # Invalid token
        bad_res = self.client.post(
            "/api/v1/auth/validate-invitation",
            json={"token": "invalid-token-that-does-not-exist-12345"},
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertFalse(bad_res.json()["valid"])
        self.assertEqual(bad_res.json()["status"], "invalid")

        # Valid token
        ok_res = self.client.post(
            "/api/v1/auth/validate-invitation",
            json={"token": raw_token},
        )
        self.assertEqual(ok_res.status_code, 200)
        body = ok_res.json()
        self.assertTrue(body["valid"])
        self.assertEqual(body["status"], "valid")
        self.assertEqual(body["full_name"], "QA BUM 1")
        self.assertEqual(body["role"], "business_unit_manager")
        self.assertNotIn("token_hash", body)
        self.assertNotIn("password_hash", body)

        # Weak password rejected
        weak_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "onlyletters"},
        )
        self.assertEqual(weak_res.status_code, 400)

        # Successful acceptance
        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(acc_res.status_code, 200, acc_res.text)

        # Token cannot be reused; validate reports accepted; accept returns 409
        reval_res = self.client.post(
            "/api/v1/auth/validate-invitation",
            json={"token": raw_token},
        )
        self.assertEqual(reval_res.status_code, 200)
        self.assertFalse(reval_res.json()["valid"])
        self.assertEqual(reval_res.json()["status"], "accepted")

        reuse_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "AnotherPassword123!"},
        )
        self.assertEqual(reuse_res.status_code, 409)

        # No duplicate user created; email verified and active
        users = self.db.execute(select(User).where(User.email == "qabum@navigen.com")).scalars().all()
        self.assertEqual(len(users), 1)
        self.assertTrue(users[0].is_active)
        self.assertTrue(users[0].is_email_verified)
        self.assertIsNotNone(users[0].invitation_accepted_at)

    def test_03_expired_token_rejected(self):
        inv_json, raw_token = self._invite_qa_bum()
        inv = self.db.execute(
            select(Invitation).where(Invitation.id == uuid.UUID(inv_json["id"]))
        ).scalar_one()
        inv.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        self.db.commit()

        val_res = self.client.post(
            "/api/v1/auth/validate-invitation",
            json={"token": raw_token},
        )
        self.assertEqual(val_res.status_code, 200)
        self.assertFalse(val_res.json()["valid"])
        self.assertEqual(val_res.json()["status"], "expired")

        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(acc_res.status_code, 400)

    def test_04_resend_invalidates_previous_token_and_new_token_works(self):
        inv_json, first_token = self._invite_qa_bum()
        resend_res = self.client.post(
            f"/api/v1/admin/invitations/{inv_json['id']}/resend",
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(resend_res.status_code, 200, resend_res.text)
        second_token = self.captured_invitations[-1]["raw_token"]
        self.assertNotEqual(first_token, second_token)

        old_val = self.client.post(
            "/api/v1/auth/validate-invitation",
            json={"token": first_token},
        )
        self.assertFalse(old_val.json()["valid"])
        self.assertEqual(old_val.json()["status"], "revoked")

        old_acc = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": first_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(old_acc.status_code, 400)

        new_acc = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": second_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(new_acc.status_code, 200)

    def test_05_permissions_enforced_after_acceptance_and_revocation(self):
        configured_pages = ["Dashboard", "Clients", "Visits"]
        _, raw_token = self._invite_qa_bum(pages=configured_pages)

        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(acc_res.status_code, 200)

        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200, login_res.text)
        bum_cookies = dict(login_res.cookies)
        user_data = login_res.json()["user"]

        # Exact configured permissions returned, not all modules
        self.assertEqual(user_data["role"], "business_unit_manager")
        self.assertEqual(set(user_data["permissions"]["pages"]), set(configured_pages))
        self.assertFalse(user_data["permissions"]["can_approve_invoices"])
        self.assertTrue(user_data["permissions"]["can_export"])

        # Unauthorized admin endpoint is rejected
        admin_res = self.client.get("/api/v1/admin/users", cookies=bum_cookies)
        self.assertEqual(admin_res.status_code, 403)

        # Admin revokes a permission (removes Visits, even tests empty or subset)
        user_id = user_data["id"]
        upd_res = self.client.put(
            f"/api/v1/admin/users/{user_id}/permissions",
            json={"pages": ["Dashboard"], "can_export": False},
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)

        # Old session must be immediately invalidated (401)
        stale_me = self.client.get("/api/v1/auth/me", cookies=bum_cookies)
        self.assertEqual(stale_me.status_code, 401)

        # Re-login reflects updated permissions
        relogin = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(relogin.status_code, 200)
        new_perms = relogin.json()["user"]["permissions"]
        self.assertEqual(set(new_perms["pages"]), {"Dashboard"})
        self.assertFalse(new_perms["can_export"])

    def test_06_bum_profile_load_and_safe_update(self):
        _, raw_token = self._invite_qa_bum()
        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token, "password": "StrongPassword123!"},
        )
        self.assertEqual(acc_res.status_code, 200)

        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        bum_cookies = dict(login_res.cookies)

        me_res = self.client.get("/api/v1/auth/me", cookies=bum_cookies)
        self.assertEqual(me_res.status_code, 200)
        me_data = me_res.json()
        self.assertEqual(me_data["role"], "business_unit_manager")
        self.assertNotIn("business_unit", me_data)
        self.assertEqual(me_data["region"], "Central")

        # Update supported fields
        upd_res = self.client.patch(
            "/api/v1/auth/me",
            json={"full_name": "QA BUM Updated", "phone": "+201001234567"},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)
        self.assertEqual(upd_res.json()["full_name"], "QA BUM Updated")
        self.assertEqual(upd_res.json()["phone"], "+201001234567")

        # Verify persistence
        me_after = self.client.get("/api/v1/auth/me", cookies=bum_cookies)
        self.assertEqual(me_after.status_code, 200)
        self.assertEqual(me_after.json()["full_name"], "QA BUM Updated")
        self.assertEqual(me_after.json()["phone"], "+201001234567")

        # Unauthorized/immutable fields must be rejected
        esc_res = self.client.patch(
            "/api/v1/auth/me",
            json={"role": "admin"},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(esc_res.status_code, 422)

    def test_07_admin_full_authority_over_per_user_permissions_and_revocation(self):
        _, raw_token_1 = self._invite_qa_bum()
        self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token_1, "password": "StrongPassword123!"},
        )
        bum1 = self.db.execute(select(User).where(User.email == "qabum@navigen.com")).scalar_one()

        # Invite a second BUM with default permissions (no Invoices, no can_approve_invoices)
        res2 = self.client.post(
            "/api/v1/admin/invitations",
            json={
                "email": "qabum2@navigen.com",
                "full_name": "QA BUM 2",
                "role": "business_unit_manager",
                "region": "Central",
            },
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(res2.status_code, 201)
        raw_token_2 = self.captured_invitations[-1]["raw_token"]
        self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_token_2, "password": "StrongPassword123!"},
        )

        # Admin grants Invoices page + can_approve_invoices + can_edit_prices to QA BUM 1,
        # and explicitly revokes can_export (False must not fall back to role default True)
        upd_res = self.client.put(
            f"/api/v1/admin/users/{bum1.id}/permissions",
            json={
                "pages": ["Dashboard", "Clients", "Invoices", "Territories"],
                "can_approve_invoices": True,
                "can_edit_prices": True,
                "can_export": False,
            },
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)
        self.assertTrue(upd_res.json()["can_approve_invoices"])
        self.assertTrue(upd_res.json()["can_edit_prices"])
        self.assertFalse(upd_res.json()["can_export"])
        self.assertIn("Invoices", upd_res.json()["pages"])

        # BUM 1 logs in and receives exact effective permissions
        login1 = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login1.status_code, 200)
        bum1_cookies = dict(login1.cookies)
        bum1_perms = login1.json()["user"]["permissions"]
        self.assertTrue(bum1_perms["can_approve_invoices"])
        self.assertTrue(bum1_perms["can_edit_prices"])
        self.assertFalse(bum1_perms["can_export"])
        self.assertIn("Invoices", bum1_perms["pages"])

        # Export endpoint rejects BUM 1 when can_export is explicitly False
        exp_res = self.client.get(
            "/api/v1/reports/export?report_type=sales_distribution&export_format=csv",
            cookies=bum1_cookies,
        )
        self.assertEqual(exp_res.status_code, 403)

        # BUM 2 (same role) remains isolated without Invoices / can_approve_invoices
        login2 = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum2@navigen.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login2.status_code, 200)
        bum2_perms = login2.json()["user"]["permissions"]
        self.assertFalse(bum2_perms["can_approve_invoices"])
        self.assertNotIn("Invoices", bum2_perms["pages"])

        # Non-admin cannot grant themselves permissions (403)
        self_esc = self.client.put(
            f"/api/v1/admin/users/{bum1.id}/permissions",
            json={"can_delete_data": True},
            cookies=bum1_cookies,
            headers={"X-CSRF-Token": bum1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(self_esc.status_code, 403)

        # Admin revokes can_approve_invoices from BUM 1 -> old session invalidated (401)
        rev_res = self.client.put(
            f"/api/v1/admin/users/{bum1.id}/permissions",
            json={"can_approve_invoices": False, "pages": ["Dashboard", "Clients"]},
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(rev_res.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", cookies=bum1_cookies).status_code, 401)

        # Audit log recorded permissions_updated
        from app.models.audit_log import AuditLog

        audits = self.db.execute(
            select(AuditLog).where(AuditLog.action == "permissions_updated")
        ).scalars().all()
        self.assertGreaterEqual(len(audits), 2)

    def test_08_export_authorization_runs_before_data_queries(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        _, raw_tok = self._invite_qa_bum()
        acc_res = self.client.post(
            "/api/v1/auth/accept-invitation",
            json={"token": raw_tok, "password": "Password123!"},
        )
        self.assertEqual(acc_res.status_code, 200)
        bum = self.db.execute(select(User).where(User.email == "qabum@navigen.com")).scalar_one()

        # Admin explicitly sets can_export = False for this BUM
        dis_res = self.client.put(
            f"/api/v1/admin/users/{bum.id}/permissions",
            json={"can_export": False, "pages": ["Dashboard", "Invoices"]},
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(dis_res.status_code, 200)

        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "Password123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        bum_cookies = dict(login_res.cookies)

        # 1 & 3. can_export = False -> HTTP 403 BEFORE querying invoices (even when exportable records exist or not)
        with patch("app.services.invoice_service.InvoiceService.list_invoices") as mock_list_invoices:
            mock_list_invoices.return_value = ([SimpleNamespace(id="1", status="issued")], 1)
            res_with_data = self.client.get("/api/v1/invoices/export", cookies=bum_cookies)
            self.assertEqual(res_with_data.status_code, 403)
            self.assertIn("permission to export", res_with_data.json().get("detail", "").lower())
            mock_list_invoices.assert_not_called()

        with patch("app.services.invoice_service.InvoiceService.list_invoices") as mock_list_empty:
            mock_list_empty.return_value = ([], 0)
            res_empty = self.client.get("/api/v1/invoices/export", cookies=bum_cookies)
            self.assertEqual(res_empty.status_code, 403)
            mock_list_empty.assert_not_called()

        # Reports export also blocks BEFORE report data queries
        with patch("app.services.report_service.get_sales_distribution_report") as mock_rep:
            res_rep = self.client.get(
                "/api/v1/reports/export?report_type=sales_distribution&export_format=csv",
                cookies=bum_cookies,
            )
            self.assertEqual(res_rep.status_code, 403)
            mock_rep.assert_not_called()

        # 6. Admin enables can_export = True -> re-login
        grant_res = self.client.put(
            f"/api/v1/admin/users/{bum.id}/permissions",
            json={"can_export": True},
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(grant_res.status_code, 200)
        login_res2 = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "Password123!"},
        )
        self.assertEqual(login_res2.status_code, 200)
        bum_cookies2 = dict(login_res2.cookies)

        # 4. can_export = True and no eligible invoices -> 404 empty-data response
        with patch("app.services.invoice_service.InvoiceService.list_invoices") as mock_list_none:
            mock_list_none.return_value = ([SimpleNamespace(id="d1", status="draft")], 1)
            res_404 = self.client.get("/api/v1/invoices/export", cookies=bum_cookies2)
            self.assertEqual(res_404.status_code, 404)
            self.assertEqual(res_404.json().get("detail"), "No confirmed invoices available to export.")
            mock_list_none.assert_called_once()

        # 5. can_export = True and eligible invoices -> 200 XLSX download
        with patch("app.services.invoice_service.InvoiceService.list_invoices") as mock_list_ok:
            mock_list_ok.return_value = (
                [
                    SimpleNamespace(
                        id="inv-1",
                        invoice_number="INV-1001",
                        order_number="ORD-1",
                        distributor_name="Dist A",
                        issue_date="2026-12-01",
                        status="issued",
                        subtotal="100.00",
                        tax_amount="14.00",
                        total_amount="114.00",
                        paid_amount="0.00",
                        remaining_balance="114.00",
                    )
                ],
                1,
            )
            res_ok = self.client.get("/api/v1/invoices/export", cookies=bum_cookies2)
            self.assertEqual(res_ok.status_code, 200)
            self.assertEqual(res_ok.headers.get("X-Exported-Count"), "1")
            self.assertIn("spreadsheetml.sheet", res_ok.headers.get("content-type", ""))
            mock_list_ok.assert_called_once()

        # 7. Admin revokes can_export = False -> old session 401, new session 403 without query
        rev_res = self.client.put(
            f"/api/v1/admin/users/{bum.id}/permissions",
            json={"can_export": False},
            cookies=self.admin_cookies,
            headers={"X-CSRF-Token": self.admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(rev_res.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/invoices/export", cookies=bum_cookies2).status_code, 401)
        login_res3 = self.client.post(
            "/api/v1/auth/login",
            json={"email": "qabum@navigen.com", "password": "Password123!"},
        )
        self.assertEqual(login_res3.status_code, 200)
        with patch("app.services.invoice_service.InvoiceService.list_invoices") as mock_list_revoked:
            res_revoked = self.client.get("/api/v1/invoices/export", cookies=dict(login_res3.cookies))
            self.assertEqual(res_revoked.status_code, 403)
            mock_list_revoked.assert_not_called()


if __name__ == "__main__":
    unittest.main()

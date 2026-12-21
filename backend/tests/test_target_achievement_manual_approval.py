import sys
import unittest
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.invoice import Invoice
from app.models.user import User


class TestTargetAchievementAndManualApproval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert "test" in settings.DATABASE_URL.lower(), "Must run against test DB"
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        limiter.reset()
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, invoices, hcos, "
                    "target_manual_achievements, target_audit_logs, targets, user_permissions, users CASCADE;"
                )
            )

        self.admin = User(
            id=uuid.uuid4(),
            email="admin_ma@navigen.com",
            full_name="MA Admin",
            password_hash=hash_password("Password123!"),
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.bum = User(
            id=uuid.uuid4(),
            email="bum_ma@navigen.com",
            full_name="MA BUM",
            password_hash=hash_password("Password123!"),
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.other_flm = User(
            id=uuid.uuid4(),
            email="other_flm_ma@navigen.com",
            full_name="Other FLM",
            password_hash=hash_password("Password123!"),
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add_all([self.admin, self.bum, self.other_flm])
        self.db.flush()

        self.flm = User(
            id=uuid.uuid4(),
            email="flm_ma@navigen.com",
            full_name="MA FLM",
            password_hash=hash_password("Password123!"),
            role="first_line_manager",
            manager_id=self.bum.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add(self.flm)
        self.db.flush()

        self.rep = User(
            id=uuid.uuid4(),
            email="rep_ma@navigen.com",
            full_name="MA Rep",
            password_hash=hash_password("Password123!"),
            role="rep",
            manager_id=self.flm.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.hco = HCO(name="MA Clinic", hco_type="clinic", is_active=True)
        self.db.add_all([self.rep, self.hco])
        self.db.commit()

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _login(self, email: str) -> dict:
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(res.status_code, 200, res.text)
        return dict(res.cookies)

    def test_invoice_attribution_manual_submission_approval_and_no_double_count(self):
        admin_cookies = self._login("admin_ma@navigen.com")
        bum_cookies = self._login("bum_ma@navigen.com")
        flm_cookies = self._login("flm_ma@navigen.com")
        other_flm_cookies = self._login("other_flm_ma@navigen.com")
        rep_cookies = self._login("rep_ma@navigen.com")

        # Admin creates BUM target (100,000) and allocates 50,000 to Rep via BUM
        bum_t = self.client.post(
            "/api/v1/targets",
            json={
                "name": "BUM Dec Goal",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(self.bum.id),
                "period_type": "monthly",
                "period_start": "2026-12-01T00:00:00Z",
                "period_end": "2026-12-31T23:59:59Z",
                "target_value": 100000,
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        ).json()
        bum_target_id = bum_t["id"]

        rep_t = self.client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(self.rep.id), "amount": 50000},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        ).json()
        rep_target_id = rep_t["id"]

        # 1 & 2. Issued invoice attributed to Rep (even though created_by_id is Admin) counts; draft & voided do not
        self.db.add_all([
            Invoice(
                invoice_number="INV-MA-ISSUED",
                employee_id=self.rep.id,
                hco_id=self.hco.id,
                issue_date=date(2026, 12, 5),
                status="issued",
                subtotal=Decimal("20000.00"),
                total_amount=Decimal("20000.00"),
                credited_amount=Decimal("2000.00"),  # net = 18,000
                remaining_receivable=Decimal("18000.00"),
                created_by_id=self.admin.id,
            ),
            Invoice(
                invoice_number="INV-MA-DRAFT",
                employee_id=self.rep.id,
                hco_id=self.hco.id,
                issue_date=date(2026, 12, 5),
                status="draft",
                subtotal=Decimal("10000.00"),
                total_amount=Decimal("10000.00"),
                remaining_receivable=Decimal("10000.00"),
                created_by_id=self.rep.id,
            ),
            Invoice(
                invoice_number="INV-MA-VOID",
                employee_id=self.rep.id,
                hco_id=self.hco.id,
                issue_date=date(2026, 12, 5),
                status="voided",
                subtotal=Decimal("10000.00"),
                total_amount=Decimal("10000.00"),
                remaining_receivable=Decimal("10000.00"),
                created_by_id=self.rep.id,
            ),
        ])
        self.db.commit()

        ach1 = self.client.get(f"/api/v1/targets/{rep_target_id}/achievement", cookies=rep_cookies).json()
        self.assertEqual(Decimal(ach1["automatic_achieved"]), Decimal("18000.00"))
        self.assertEqual(Decimal(ach1["approved_manual_achieved"]), Decimal("0.00"))
        self.assertEqual(Decimal(ach1["achieved_value"]), Decimal("18000.00"))

        # 9. Claiming an already-counted issued invoice in manual submission is blocked (409)
        dup_inv = self.client.post(
            f"/api/v1/targets/{rep_target_id}/manual-achievements",
            json={
                "amount": 18000,
                "achievement_date": "2026-12-05",
                "description": "Duplicate invoice claim",
                "invoice_reference": "INV-MA-ISSUED",
            },
            cookies=rep_cookies,
            headers={"X-CSRF-Token": rep_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(dup_inv.status_code, 409)

        # 3. Rep submits manual achievement (7,000) -> pending, does NOT increase achievement
        sub_res = self.client.post(
            f"/api/v1/targets/{rep_target_id}/manual-achievements",
            json={
                "amount": 7000,
                "achievement_date": "2026-12-10",
                "description": "Offline hospital contract delivery",
                "invoice_reference": "EXT-2026-01",
            },
            cookies=rep_cookies,
            headers={"X-CSRF-Token": rep_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(sub_res.status_code, 201, sub_res.text)
        entry_id = sub_res.json()["id"]

        # Duplicate manual submission blocked (409)
        dup_sub = self.client.post(
            f"/api/v1/targets/{rep_target_id}/manual-achievements",
            json={
                "amount": 7000,
                "achievement_date": "2026-12-10",
                "description": "Offline hospital contract delivery",
                "invoice_reference": "EXT-2026-01",
            },
            cookies=rep_cookies,
            headers={"X-CSRF-Token": rep_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(dup_sub.status_code, 409)

        ach_pending = self.client.get(f"/api/v1/targets/{rep_target_id}/achievement", cookies=rep_cookies).json()
        self.assertEqual(Decimal(ach_pending["achieved_value"]), Decimal("18000.00"))
        self.assertEqual(Decimal(ach_pending["pending_manual_achieved"]), Decimal("7000.00"))

        # 7. Unauthorized manager cannot approve another manager's Rep
        unauth_app = self.client.post(
            f"/api/v1/targets/manual-achievements/{entry_id}/decide",
            json={"decision": "approved"},
            cookies=other_flm_cookies,
            headers={"X-CSRF-Token": other_flm_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(unauth_app.status_code, 403)

        # 4. Direct responsible manager (FLM) approves -> achievement becomes 25,000 (50%)
        app_res = self.client.post(
            f"/api/v1/targets/manual-achievements/{entry_id}/decide",
            json={"decision": "approved", "comment": "Verified with distributor"},
            cookies=flm_cookies,
            headers={"X-CSRF-Token": flm_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(app_res.status_code, 200, app_res.text)
        ach_approved = self.client.get(f"/api/v1/targets/{rep_target_id}/achievement", cookies=rep_cookies).json()
        self.assertEqual(Decimal(ach_approved["automatic_achieved"]), Decimal("18000.00"))
        self.assertEqual(Decimal(ach_approved["approved_manual_achieved"]), Decimal("7000.00"))
        self.assertEqual(Decimal(ach_approved["achieved_value"]), Decimal("25000.00"))
        self.assertEqual(Decimal(ach_approved["achievement_pct"]), Decimal("50.00"))

        # 5. Rejected submission does NOT contribute
        sub_rej = self.client.post(
            f"/api/v1/targets/{rep_target_id}/manual-achievements",
            json={"amount": 5000, "achievement_date": "2026-12-12", "description": "Unverified claim"},
            cookies=rep_cookies,
            headers={"X-CSRF-Token": rep_cookies.get("navigen_csrf", "")},
        ).json()
        self.assertEqual(
            self.client.post(
                f"/api/v1/targets/manual-achievements/{sub_rej['id']}/decide",
                json={"decision": "rejected", "comment": "Missing proof"},
                cookies=flm_cookies,
                headers={"X-CSRF-Token": flm_cookies.get("navigen_csrf", "")},
            ).status_code,
            200,
        )
        ach_after_rej = self.client.get(f"/api/v1/targets/{rep_target_id}/achievement", cookies=rep_cookies).json()
        self.assertEqual(Decimal(ach_after_rej["achieved_value"]), Decimal("25000.00"))

        # 6 & 8. BUM submits manual achievement on BUM target -> cannot self-approve, requires Admin
        bum_sub = self.client.post(
            f"/api/v1/targets/{bum_target_id}/manual-achievements",
            json={"amount": 10000, "achievement_date": "2026-12-15", "description": "Direct tender"},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        ).json()
        self.assertEqual(
            self.client.post(
                f"/api/v1/targets/manual-achievements/{bum_sub['id']}/decide",
                json={"decision": "approved"},
                cookies=bum_cookies,
                headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/targets/manual-achievements/{bum_sub['id']}/decide",
                json={"decision": "approved", "comment": "Admin approved"},
                cookies=admin_cookies,
                headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
            ).status_code,
            200,
        )

        # 10. Parent/child summary does NOT double-count (BUM summary = 100,000 target, 18k auto + 17k manual = 35,000 achieved)
        bum_sum = self.client.get("/api/v1/targets/summary", cookies=bum_cookies).json()
        self.assertEqual(Decimal(bum_sum["total_target_value"]), Decimal("100000.00"))
        self.assertEqual(Decimal(bum_sum["total_automatic_achieved"]), Decimal("18000.00"))
        self.assertEqual(Decimal(bum_sum["total_approved_manual_achieved"]), Decimal("17000.00"))
        self.assertEqual(Decimal(bum_sum["total_achieved_value"]), Decimal("35000.00"))

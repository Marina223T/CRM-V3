import sys
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.budget import BudgetAllocation, BudgetExpense
from app.models.hco import HCO
from app.models.invoice import Invoice
from app.models.user import User


class TestTargetsAndBudgetsRules(unittest.TestCase):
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
                    "TRUNCATE TABLE audit_logs, sessions, invoices, hcos, budget_allocations, budget_expenses, "
                    "budgets, target_audit_logs, targets, user_permissions, users CASCADE;"
                )
            )

        self.admin = User(
            id=uuid.uuid4(),
            email="admin_tb@navigen.com",
            full_name="TB Admin",
            password_hash=hash_password("Password123!"),
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.bum = User(
            id=uuid.uuid4(),
            email="bum_tb@navigen.com",
            full_name="Cardio BUM",
            password_hash=hash_password("Password123!"),
            role="business_unit_manager",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.flm1 = User(
            id=uuid.uuid4(),
            email="flm1_tb@navigen.com",
            full_name="FLM One",
            password_hash=hash_password("Password123!"),
            role="first_line_manager",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.flm2 = User(
            id=uuid.uuid4(),
            email="flm2_tb@navigen.com",
            full_name="FLM Two",
            password_hash=hash_password("Password123!"),
            role="first_line_manager",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.rep1 = User(
            id=uuid.uuid4(),
            email="rep1_tb@navigen.com",
            full_name="Rep One",
            password_hash=hash_password("Password123!"),
            role="rep",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.rep2 = User(
            id=uuid.uuid4(),
            email="rep2_tb@navigen.com",
            full_name="Rep Two",
            password_hash=hash_password("Password123!"),
            role="rep",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.other_rep = User(
            id=uuid.uuid4(),
            email="other_rep_tb@navigen.com",
            full_name="Other BU Rep",
            password_hash=hash_password("Password123!"),
            role="rep",
            region="Delta",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add_all([self.admin, self.bum, self.flm1, self.flm2, self.rep1, self.rep2, self.other_rep])
        self.db.flush()
        self.flm1.manager_id = self.bum.id
        self.flm2.manager_id = self.bum.id
        self.rep1.manager_id = self.flm1.id
        self.rep2.manager_id = self.flm2.id
        self.db.commit()

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _login(self, email: str) -> dict:
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(res.status_code, 200, res.text)
        return dict(res.cookies)

    def test_01_and_02_target_partial_allocation_and_overshoot_rejection(self):
        admin_cookies = self._login("admin_tb@navigen.com")
        bum_cookies = self._login("bum_tb@navigen.com")

        # 1. Admin assigns EGP 1,000,000 directly to BUM
        t_res = self.client.post(
            "/api/v1/targets",
            json={
                "name": "Q4 Cardio BUM Target",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(self.bum.id),
                "period_type": "monthly",
                "period_start": "2026-12-01T00:00:00Z",
                "period_end": "2026-12-31T23:59:59Z",
                "target_value": 1000000,
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(t_res.status_code, 201, t_res.text)
        parent_id = t_res.json()["id"]

        # BUM partially allocates 500,000 to FLM 1 and 300,000 to FLM 2
        a1 = self.client.post(
            f"/api/v1/targets/{parent_id}/allocate",
            json={"recipient_scope_type": "flm_team", "recipient_scope_id": str(self.flm1.id), "amount": 500000},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(a1.status_code, 201, a1.text)
        a2 = self.client.post(
            f"/api/v1/targets/{parent_id}/allocate",
            json={"recipient_scope_type": "flm_team", "recipient_scope_id": str(self.flm2.id), "amount": 300000},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(a2.status_code, 201, a2.text)

        parent_after = self.client.get(f"/api/v1/targets/{parent_id}", cookies=bum_cookies)
        self.assertEqual(parent_after.status_code, 200)
        self.assertEqual(Decimal(parent_after.json()["allocated_amount"]), Decimal("800000"))
        self.assertEqual(Decimal(parent_after.json()["unallocated_amount"]), Decimal("200000"))

        # 2. Allocation exceeding remaining 200,000 is rejected
        over = self.client.post(
            f"/api/v1/targets/{parent_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(self.rep1.id), "amount": 250000},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(over.status_code, 400)
        self.assertIn("200000", over.json()["detail"])

    def test_03_04_05_06_budget_direct_spending_reallocation_and_permissions(self):
        admin_cookies = self._login("admin_tb@navigen.com")
        bum_cookies = self._login("bum_tb@navigen.com")
        rep1_cookies = self._login("rep1_tb@navigen.com")

        # Admin assigns EGP 20,000 directly to BUM
        bu_b = self.client.post(
            "/api/v1/budgets",
            json={
                "name": "Cardio Travel Budget",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "scope_type": "bum",
                "scope_id": str(self.bum.id),
                "category": "Travel & Visits",
                "amount_allocated": 20000,
                "status": "active",
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(bu_b.status_code, 201, bu_b.text)
        bu_budget_id = bu_b.json()["id"]

        # BUM allocates EGP 20,000 to Rep 1
        r1_b = self.client.post(
            "/api/v1/budgets",
            json={
                "name": "Rep 1 Travel",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "scope_type": "rep",
                "scope_id": str(self.rep1.id),
                "parent_budget_id": bu_budget_id,
                "category": "Travel & Visits",
                "amount_allocated": 20000,
                "status": "active",
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(r1_b.status_code, 201, r1_b.text)
        rep1_budget_id = r1_b.json()["id"]

        # 3. Rep 1 spends EGP 8,000 directly -> EGP 12,000 remains
        exp_ok = self.client.post(
            f"/api/v1/budgets/{rep1_budget_id}/expenses",
            json={
                "amount": 8000,
                "expense_date": "2026-12-10",
                "category": "Travel & Visits",
                "description": "Cairo HCP visits",
            },
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(exp_ok.status_code, 201, exp_ok.text)
        sum_res = self.client.get(f"/api/v1/budgets/{rep1_budget_id}/summary", cookies=rep1_cookies)
        self.assertEqual(Decimal(sum_res.json()["spent"]), Decimal("8000.00"))
        self.assertEqual(Decimal(sum_res.json()["remaining"]), Decimal("12000.00"))

        # 5. Overspending (EGP 13,000 > 12,000) is rejected without creating an expense
        exp_over = self.client.post(
            f"/api/v1/budgets/{rep1_budget_id}/expenses",
            json={
                "amount": 13000,
                "expense_date": "2026-12-11",
                "category": "Travel & Visits",
                "description": "Overspend attempt",
            },
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(exp_over.status_code, 400)
        exps = self.db.execute(select(BudgetExpense).where(BudgetExpense.budget_id == rep1_budget_id)).scalars().all()
        self.assertEqual(len(exps), 1)

        # 4. BUM cannot reallocate spent portion (15,000 > 12,000 available)
        realloc_bad = self.client.post(
            "/api/v1/budgets/reallocate",
            json={
                "source_budget_id": rep1_budget_id,
                "recipient_user_id": str(self.rep2.id),
                "amount": 15000,
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(realloc_bad.status_code, 400)
        self.assertIn("12000", realloc_bad.json()["detail"])

        # BUM reallocates EGP 5,000 from remaining 12,000 to Rep 2 -> Rep 1 has 15,000 allocated (7,000 avail), Rep 2 has 5,000
        realloc_ok = self.client.post(
            "/api/v1/budgets/reallocate",
            json={
                "source_budget_id": rep1_budget_id,
                "recipient_user_id": str(self.rep2.id),
                "amount": 5000,
                "notes": "Rebalance Q4",
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(realloc_ok.status_code, 200, realloc_ok.text)
        self.assertEqual(Decimal(realloc_ok.json()["amount"]), Decimal("5000.00"))
        self.assertEqual(realloc_ok.json()["action_type"], "reallocate")

        # Verify immutable BudgetAllocation records exist (1 allocate + 1 reallocate)
        allocs = self.db.execute(select(BudgetAllocation)).scalars().all()
        self.assertEqual(len(allocs), 2)

        # 6. Permissions: Rep cannot allocate/reallocate, and BUM cannot allocate to Other BU Rep
        rep_realloc = self.client.post(
            "/api/v1/budgets/reallocate",
            json={
                "source_budget_id": rep1_budget_id,
                "recipient_user_id": str(self.rep2.id),
                "amount": 1000,
            },
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(rep_realloc.status_code, 403)

        cross_bu = self.client.post(
            "/api/v1/budgets",
            json={
                "name": "Cross BU Attempt",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "scope_type": "rep",
                "scope_id": str(self.other_rep.id),
                "category": "Travel & Visits",
                "amount_allocated": 1000,
                "status": "active",
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(cross_bu.status_code, 403)

    def test_06_admin_bum_target_assignment_and_direct_rep_distribution(self):
        # Add an inactive BUM
        inactive_bum = User(
            id=uuid.uuid4(),
            email="inactive_bum@navigen.com",
            full_name="Inactive BUM",
            password_hash=hash_password("Password123!"),
            role="business_unit_manager",
            region="Central",
            is_active=False,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add(inactive_bum)
        self.db.commit()

        admin_cookies = self._login("admin_tb@navigen.com")
        bum_cookies = self._login("bum_tb@navigen.com")
        rep1_cookies = self._login("rep1_tb@navigen.com")

        # 1. Scope options return real BUM full name and omit businessUnits
        opts_res = self.client.get("/api/v1/targets/scope-options", cookies=admin_cookies)
        self.assertEqual(opts_res.status_code, 200, opts_res.text)
        self.assertNotIn("businessUnits", opts_res.json())
        bums_list = opts_res.json().get("bums", [])
        bum_ids = {b["id"] for b in bums_list}
        self.assertIn(str(self.bum.id), bum_ids)
        self.assertNotIn(str(inactive_bum.id), bum_ids)
        cardio_bum_opt = next(b for b in bums_list if b["id"] == str(self.bum.id))
        self.assertEqual(cardio_bum_opt["name"], "Cardio BUM")

        # 2. Inactive BUM and legacy 'business_unit' scope rejected
        bad_inactive = self.client.post(
            "/api/v1/targets",
            json={
                "name": "Inactive BUM Target",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(inactive_bum.id),
                "period_type": "monthly",
                "period_start": "2026-12-01T00:00:00Z",
                "period_end": "2026-12-31T23:59:59Z",
                "target_value": 500000,
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(bad_inactive.status_code, 400)

        bad_bu_scope = self.client.post(
            "/api/v1/targets",
            json={
                "name": "Legacy BU Target",
                "target_type": "sales_value",
                "scope_type": "business_unit",
                "scope_id": "Cardio-Metabolic",
                "period_type": "monthly",
                "period_start": "2026-12-01T00:00:00Z",
                "period_end": "2026-12-31T23:59:59Z",
                "target_value": 500000,
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(bad_bu_scope.status_code, 422)

        # 3. Admin assigns EGP 1,000,000 directly to Cardio BUM without BU
        create_res = self.client.post(
            "/api/v1/targets",
            json={
                "name": "Cardio BUM Dec Target",
                "target_type": "sales_value",
                "scope_type": "bum",
                "scope_id": str(self.bum.id),
                "period_type": "monthly",
                "period_start": "2026-12-01T00:00:00Z",
                "period_end": "2026-12-31T23:59:59Z",
                "target_value": 1000000,
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(create_res.status_code, 201, create_res.text)
        bum_target = create_res.json()
        self.assertEqual(bum_target["scope_type"], "bum")
        self.assertEqual(bum_target["scope_name"], "Cardio BUM")
        parent_id = bum_target["id"]

        # 4. BUM allocates EGP 300,000 directly to subordinate Rep 1 (without FLM)
        alloc_res = self.client.post(
            f"/api/v1/targets/{parent_id}/allocate",
            json={
                "recipient_scope_type": "rep",
                "recipient_scope_id": str(self.rep1.id),
                "amount": 300000,
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(alloc_res.status_code, 201, alloc_res.text)
        self.assertEqual(Decimal(alloc_res.json()["target_value"]), Decimal("300000.00"))

        # Check remaining unallocated on parent
        parent_after = self.client.get(f"/api/v1/targets/{parent_id}", cookies=bum_cookies)
        self.assertEqual(parent_after.status_code, 200)
        self.assertEqual(Decimal(parent_after.json()["allocated_amount"]), Decimal("300000.00"))
        self.assertEqual(Decimal(parent_after.json()["unallocated_amount"]), Decimal("700000.00"))

        # 5. Cross-BU Rep allocation rejected
        cross_alloc = self.client.post(
            f"/api/v1/targets/{parent_id}/allocate",
            json={
                "recipient_scope_type": "rep",
                "recipient_scope_id": str(self.other_rep.id),
                "amount": 100000,
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(cross_alloc.status_code, 403)

        # 6. Rep sees only own target, and BUM summary does not double-count parent + child
        rep_list = self.client.get("/api/v1/targets", cookies=rep1_cookies)
        self.assertEqual(rep_list.status_code, 200)
        self.assertEqual(rep_list.json()["total"], 1)
        self.assertEqual(Decimal(rep_list.json()["items"][0]["target_value"]), Decimal("300000.00"))

        bum_summary = self.client.get("/api/v1/targets/summary", cookies=bum_cookies)
        self.assertEqual(bum_summary.status_code, 200)
        self.assertEqual(Decimal(bum_summary.json()["total_target_value"]), Decimal("1000000.00"))

    def test_07_end_to_end_target_budget_sales_and_expense_separation(self):
        admin_cookies = self._login("admin_tb@navigen.com")
        bum_cookies = self._login("bum_tb@navigen.com")
        rep1_cookies = self._login("rep1_tb@navigen.com")
        rep2_cookies = self._login("rep2_tb@navigen.com")

        # 1. Admin assigns Target (100,000) & Budget (10,000) directly to BUM without BU
        t_res = self.client.post(
            "/api/v1/targets",
            json={
                "name": "BUM Dec Target",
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
        )
        self.assertEqual(t_res.status_code, 201, t_res.text)
        bum_target_id = t_res.json()["id"]

        b_res = self.client.post(
            "/api/v1/budgets",
            json={
                "name": "BUM Dec Budget",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "scope_type": "bum",
                "scope_id": str(self.bum.id),
                "category": "Transportation",
                "amount_allocated": 10000,
                "status": "active",
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(b_res.status_code, 201, b_res.text)
        bum_budget_id = b_res.json()["id"]

        # 2. BUM sees both allocations
        bum_tgts = self.client.get("/api/v1/targets", cookies=bum_cookies)
        self.assertEqual(bum_tgts.status_code, 200)
        self.assertEqual(bum_tgts.json()["total"], 1)
        bum_bgs = self.client.get("/api/v1/budgets/overview", cookies=bum_cookies)
        self.assertEqual(bum_bgs.status_code, 200)
        self.assertEqual(Decimal(bum_bgs.json()["total_assigned"]), Decimal("10000.00"))

        # 3. BUM distributes Target (60,000) & Budget (6,000) directly to subordinate Rep 1
        rt_res = self.client.post(
            f"/api/v1/targets/{bum_target_id}/allocate",
            json={"recipient_scope_type": "rep", "recipient_scope_id": str(self.rep1.id), "amount": 60000},
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(rt_res.status_code, 201, rt_res.text)
        rep_target_id = rt_res.json()["id"]

        rb_res = self.client.post(
            "/api/v1/budgets",
            json={
                "name": "Rep 1 Dec Budget",
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "scope_type": "rep",
                "scope_id": str(self.rep1.id),
                "category": "Transportation",
                "amount_allocated": 6000,
                "status": "active",
                "parent_budget_id": bum_budget_id,
            },
            cookies=bum_cookies,
            headers={"X-CSRF-Token": bum_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(rb_res.status_code, 201, rb_res.text)
        rep_budget_id = rb_res.json()["id"]

        # 4. Rep 1 sees both; Rep 2 cannot see Rep 1's private Target or Budget
        self.assertEqual(self.client.get("/api/v1/targets", cookies=rep1_cookies).json()["total"], 1)
        self.assertEqual(len(self.client.get("/api/v1/budgets/overview", cookies=rep1_cookies).json()["budgets"]), 1)
        self.assertEqual(self.client.get(f"/api/v1/targets/{rep_target_id}", cookies=rep2_cookies).status_code, 403)
        self.assertEqual(
            self.client.post(
                f"/api/v1/budgets/{rep_budget_id}/expenses",
                json={"amount": 100, "expense_date": "2026-12-10", "category": "Transportation", "description": "Steal"},
                cookies=rep2_cookies,
                headers={"X-CSRF-Token": rep2_cookies.get("navigen_csrf", "")},
            ).status_code,
            403,
        )

        # 5. Real eligible issued sales (30,000) increase Target achievement; draft invoice (50,000) is excluded
        hco = HCO(name="TB Test Clinic", hco_type="clinic", is_active=True)
        self.db.add(hco)
        self.db.flush()
        issued_inv = Invoice(
            invoice_number="INV-TB-001",
            employee_id=self.rep1.id,
            hco_id=hco.id,
            issue_date=date(2026, 12, 10),
            status="issued",
            subtotal=Decimal("30000.00"),
            total_amount=Decimal("30000.00"),
            remaining_receivable=Decimal("30000.00"),
            created_by_id=self.rep1.id,
        )
        draft_inv = Invoice(
            invoice_number="INV-TB-DRAFT",
            employee_id=self.rep1.id,
            hco_id=hco.id,
            issue_date=date(2026, 12, 10),
            status="draft",
            subtotal=Decimal("50000.00"),
            total_amount=Decimal("50000.00"),
            remaining_receivable=Decimal("50000.00"),
            created_by_id=self.rep1.id,
        )
        self.db.add_all([issued_inv, draft_inv])
        self.db.commit()

        t_after_sale = self.client.get(f"/api/v1/targets/{rep_target_id}", cookies=rep1_cookies).json()
        self.assertEqual(Decimal(t_after_sale["achieved_value"]), Decimal("30000.00"))
        self.assertEqual(Decimal(t_after_sale["achievement_pct"]), Decimal("50.00"))

        # 6 & 7. Recording expense (1,500) reduces Budget availability only and does NOT affect Target achievement
        exp_ok = self.client.post(
            f"/api/v1/budgets/{rep_budget_id}/expenses",
            json={"amount": 1500, "expense_date": "2026-12-12", "category": "Transportation", "description": "Field visits"},
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(exp_ok.status_code, 201, exp_ok.text)
        rep_ov = self.client.get("/api/v1/budgets/overview", cookies=rep1_cookies).json()
        self.assertEqual(Decimal(rep_ov["total_spent"]), Decimal("1500.00"))
        self.assertEqual(Decimal(rep_ov["total_remaining"]), Decimal("4500.00"))

        t_after_exp = self.client.get(f"/api/v1/targets/{rep_target_id}", cookies=rep1_cookies).json()
        self.assertEqual(Decimal(t_after_exp["achieved_value"]), Decimal("30000.00"))

        # 8. Out-of-period expense & overspending blocked
        exp_bad_date = self.client.post(
            f"/api/v1/budgets/{rep_budget_id}/expenses",
            json={"amount": 100, "expense_date": "2026-11-15", "category": "Transportation", "description": "Out of period"},
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(exp_bad_date.status_code, 400)

        exp_over = self.client.post(
            f"/api/v1/budgets/{rep_budget_id}/expenses",
            json={"amount": 5000, "expense_date": "2026-12-15", "category": "Transportation", "description": "Overspend"},
            cookies=rep1_cookies,
            headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(exp_over.status_code, 400)

        # 9. Parent/child totals & allocation history remain accurate
        bum_ov_after = self.client.get("/api/v1/budgets/overview", cookies=bum_cookies).json()
        self.assertEqual(Decimal(bum_ov_after["total_assigned"]), Decimal("10000.00"))
        self.assertEqual(Decimal(bum_ov_after["total_allocated_to_team"]), Decimal("6000.00"))
        self.assertEqual(Decimal(bum_ov_after["unallocated_amount"]), Decimal("4000.00"))
        self.assertEqual(Decimal(bum_ov_after["total_spent"]), Decimal("1500.00"))
        self.assertEqual(len(bum_ov_after["allocations_history"]), 1)

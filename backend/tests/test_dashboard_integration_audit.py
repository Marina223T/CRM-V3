import sys
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.hcp import HCP
from app.models.invoice import Invoice, InvoiceLine
from app.models.sell_out import Distributor
from app.models.target import Target
from app.models.user import User
from app.models.visit import Visit


class TestDashboardIntegrationAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.core.rate_limiter import limiter
        assert "test" in settings.DATABASE_URL.lower(), "Must run against test DB"
        limiter.reset()
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        from app.core.rate_limiter import limiter
        limiter.reset()
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, invoice_lines, invoices, "
                    "visits, targets, hcps, user_permissions, users CASCADE;"
                )
            )

        self.admin = User(
            id=uuid.uuid4(),
            email="admin_audit@navigen.com",
            full_name="Audit Admin",
            password_hash=hash_password("AdminPassword123!"),
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.bum = User(
            id=uuid.uuid4(),
            email="bum_cardio@navigen.com",
            full_name="Cardio BUM",
            password_hash=hash_password("Password123!"),
            role="business_unit_manager",
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.rep1 = User(
            id=uuid.uuid4(),
            email="rep_cardio@navigen.com",
            full_name="Cardio Rep 1",
            password_hash=hash_password("Password123!"),
            role="rep",
            manager_id=self.bum.id,
            region="Central",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.rep2 = User(
            id=uuid.uuid4(),
            email="rep_resp@navigen.com",
            full_name="Respiratory Rep 2",
            password_hash=hash_password("Password123!"),
            role="rep",
            region="Delta",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add_all([self.admin, self.bum, self.rep1, self.rep2])
        self.db.flush()
        self.rep1.manager_id = self.bum.id

        # HCPs
        hcp1 = HCP(id=uuid.uuid4(), full_name="Dr. Cardio One", assigned_rep_id=self.rep1.id)
        hcp2 = HCP(id=uuid.uuid4(), full_name="Dr. Resp Two", assigned_rep_id=self.rep2.id)
        dist = Distributor(id=uuid.uuid4(), name="Audit Distributor", code="DIST-AUD-1")
        self.db.add_all([hcp1, hcp2, dist])
        self.db.flush()

        today = date(2026, 12, 21)
        now_dt = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

        # Issued standalone invoice for Rep 1 (1,500 EGP) + Draft invoice for Rep 1 (9,999 EGP - must be excluded)
        inv1 = Invoice(
            id=uuid.uuid4(),
            invoice_number="INV-AUD-1",
            distributor_id=dist.id,
            customer_name="Audit Customer 1",
            employee_id=self.rep1.id,
            created_by_id=self.rep1.id,
            issue_date=today,
            status="issued",
            subtotal=Decimal("1500.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("1500.00"),
            credited_amount=Decimal("0.00"),
        )
        inv1_line = InvoiceLine(
            id=uuid.uuid4(),
            invoice_id=inv1.id,
            product_name="Cardio Drug A",
            invoiced_package_quantity=Decimal("10"),
            invoiced_quantity=Decimal("10"),
            unit_price=Decimal("150.00"),
            line_subtotal=Decimal("1500.00"),
            line_total=Decimal("1500.00"),
            credited_quantity=Decimal("0"),
            credited_amount=Decimal("0.00"),
        )
        inv_draft = Invoice(
            id=uuid.uuid4(),
            invoice_number="INV-AUD-DRAFT",
            distributor_id=dist.id,
            customer_name="Audit Draft Customer",
            employee_id=self.rep1.id,
            created_by_id=self.rep1.id,
            issue_date=today,
            status="draft",
            subtotal=Decimal("9999.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("9999.00"),
            credited_amount=Decimal("0.00"),
        )
        inv_draft_line = InvoiceLine(
            id=uuid.uuid4(),
            invoice_id=inv_draft.id,
            product_name="Draft Drug",
            invoiced_package_quantity=Decimal("1"),
            invoiced_quantity=Decimal("1"),
            unit_price=Decimal("9999.00"),
            line_subtotal=Decimal("9999.00"),
            line_total=Decimal("9999.00"),
            credited_quantity=Decimal("0"),
            credited_amount=Decimal("0.00"),
        )
        # Issued invoice for unrelated Respiratory Rep 2 (5,000 EGP - must NOT leak to Rep 1 or Cardio BUM)
        inv2 = Invoice(
            id=uuid.uuid4(),
            invoice_number="INV-AUD-2",
            distributor_id=dist.id,
            customer_name="Audit Customer 2",
            employee_id=self.rep2.id,
            created_by_id=self.rep2.id,
            issue_date=today,
            status="issued",
            subtotal=Decimal("5000.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("5000.00"),
            credited_amount=Decimal("0.00"),
        )
        inv2_line = InvoiceLine(
            id=uuid.uuid4(),
            invoice_id=inv2.id,
            product_name="Resp Drug B",
            invoiced_package_quantity=Decimal("20"),
            invoiced_quantity=Decimal("20"),
            unit_price=Decimal("250.00"),
            line_subtotal=Decimal("5000.00"),
            line_total=Decimal("5000.00"),
            credited_quantity=Decimal("0"),
            credited_amount=Decimal("0.00"),
        )
        self.db.add_all([inv1, inv1_line, inv_draft, inv_draft_line, inv2, inv2_line])

        # Completed visit with 4 samples for Rep 1, and completed visit with 9 samples for Rep 2
        v1 = Visit(
            id=uuid.uuid4(),
            visit_code="V-AUD-1",
            hcp_id=hcp1.id,
            rep_id=self.rep1.id,
            planned_date=now_dt,
            visit_date=today,
            actual_date=now_dt,
            is_unplanned=False,
            status="completed",
            samples_quantity=4,
        )
        v2 = Visit(
            id=uuid.uuid4(),
            visit_code="V-AUD-2",
            hcp_id=hcp2.id,
            rep_id=self.rep2.id,
            planned_date=now_dt,
            visit_date=today,
            actual_date=now_dt,
            is_unplanned=False,
            status="completed",
            samples_quantity=9,
        )
        self.db.add_all([v1, v2])

        # Targets: Rep 1 current month target + Rep 1 out-of-period target (2025) + Rep 2 target
        t1 = Target(
            id=uuid.uuid4(),
            name="Rep1 Dec Target",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(self.rep1.id),
            period_type="monthly",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            target_value=Decimal("3000.00"),
            status="active",
            created_by_id=self.admin.id,
        )
        t1_old = Target(
            id=uuid.uuid4(),
            name="Rep1 Old 2025 Target",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(self.rep1.id),
            period_type="monthly",
            period_start=date(2025, 1, 1),
            period_end=date(2025, 1, 31),
            target_value=Decimal("9000.00"),
            status="active",
            created_by_id=self.admin.id,
        )
        t2 = Target(
            id=uuid.uuid4(),
            name="Rep2 Resp Target",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(self.rep2.id),
            period_type="monthly",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            target_value=Decimal("7000.00"),
            status="active",
            created_by_id=self.admin.id,
        )
        self.db.add_all([t1, t1_old, t2])
        self.db.commit()

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _login(self, email: str) -> dict:
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(res.status_code, 200, res.text)
        return dict(res.cookies)

    def test_rep_and_bum_dashboard_reconciliation_and_scope(self):
        rep1_cookies = self._login("rep_cardio@navigen.com")
        bum_cookies = self._login("bum_cardio@navigen.com")

        qs = "start_date=2026-12-01&end_date=2026-12-21"

        # 1. Rep 1 Sales (1,500 issued; draft 9,999 excluded; Rep 2 5,000 excluded)
        rep_sales = self.client.get(f"/api/v1/reports/sales-distribution?{qs}", cookies=rep1_cookies)
        self.assertEqual(rep_sales.status_code, 200)
        self.assertEqual(Decimal(rep_sales.json()["standalone_invoiced_egp"]), Decimal("1500.00"))
        self.assertEqual(rep_sales.json()["invoiced_count"], 1)

        # 2. Rep 1 Visits & Samples (1 completed visit, 4 samples; Rep 2's 9 samples excluded)
        rep_visits = self.client.get(f"/api/v1/reports/visits-medical?{qs}", cookies=rep1_cookies)
        self.assertEqual(rep_visits.status_code, 200)
        self.assertEqual(rep_visits.json()["kpis"]["completed_visits"], 1)
        self.assertEqual(Decimal(rep_visits.json()["kpis"]["total_samples_distributed"]), Decimal("4"))

        # 3. Rep 1 Targets (only Dec 2026 target returned, NOT 2025 target or Rep 2 target)
        rep_targets = self.client.get(f"/api/v1/reports/targets-performance?{qs}", cookies=rep1_cookies)
        self.assertEqual(rep_targets.status_code, 200)
        t_names = [item["name"] for item in rep_targets.json()["items"]]
        self.assertEqual(t_names, ["Rep1 Dec Target"])

        # 4. Rep 1 cannot access BUM/admin rep-leaderboard (403)
        self.assertEqual(self.client.get("/api/v1/targets/rep-leaderboard", cookies=rep1_cookies).status_code, 403)

        # 5. Cardio BUM sees Cardio Rep 1's 1,500 sales, 4 samples, and Dec target — NEVER Respiratory Rep 2's data
        bum_sales = self.client.get(f"/api/v1/reports/sales-distribution?{qs}", cookies=bum_cookies)
        self.assertEqual(bum_sales.status_code, 200)
        self.assertEqual(Decimal(bum_sales.json()["standalone_invoiced_egp"]), Decimal("1500.00"))
        self.assertEqual(bum_sales.json()["invoiced_count"], 1)

        bum_visits = self.client.get(f"/api/v1/reports/visits-medical?{qs}", cookies=bum_cookies)
        self.assertEqual(bum_visits.status_code, 200)
        self.assertEqual(bum_visits.json()["kpis"]["completed_visits"], 1)
        self.assertEqual(Decimal(bum_visits.json()["kpis"]["total_samples_distributed"]), Decimal("4"))

        bum_targets = self.client.get(f"/api/v1/reports/targets-performance?{qs}", cookies=bum_cookies)
        self.assertEqual(bum_targets.status_code, 200)
        self.assertEqual([item["name"] for item in bum_targets.json()["items"]], ["Rep1 Dec Target"])

        bum_lb = self.client.get(f"/api/v1/targets/rep-leaderboard?period_start=2026-12-01&period_end=2026-12-21", cookies=bum_cookies)
        self.assertEqual(bum_lb.status_code, 200)
        lb_names = [item["rep_name"] for item in bum_lb.json()["items"]]
        self.assertEqual(lb_names, ["Cardio Rep 1"])

    def test_targets_scope_options_role_enforcement(self):
        # Unauthenticated -> 401
        self.assertEqual(self.client.get("/api/v1/targets/scope-options").status_code, 401)

        # Rep receives ONLY themselves and their own BU (never Rep 2 or FLMs)
        rep1_cookies = self._login("rep_cardio@navigen.com")
        rep_res = self.client.get("/api/v1/targets/scope-options", cookies=rep1_cookies)
        self.assertEqual(rep_res.status_code, 200, rep_res.text)
        rep_data = rep_res.json()
        self.assertEqual([r["name"] for r in rep_data["reps"]], ["Cardio Rep 1"])
        self.assertEqual(rep_data["flms"], [])
        self.assertEqual(rep_data["bums"], [])

        # BUM receives ONLY Cardio-Metabolic subordinate reps & BU (never Respiratory Rep 2)
        bum_cookies = self._login("bum_cardio@navigen.com")
        bum_res = self.client.get("/api/v1/targets/scope-options", cookies=bum_cookies)
        self.assertEqual(bum_res.status_code, 200, bum_res.text)
        bum_data = bum_res.json()
        self.assertEqual([r["name"] for r in bum_data["reps"]], ["Cardio Rep 1"])
        self.assertEqual([b["name"] for b in bum_data["bums"]], ["Cardio BUM"])

        # Marketing manager -> 403 Forbidden
        mm = User(
            id=uuid.uuid4(),
            email="mm_audit@navigen.com",
            full_name="MM Audit",
            password_hash=hash_password("Password123!"),
            role="marketing_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add(mm)
        self.db.commit()
        mm_cookies = self._login("mm_audit@navigen.com")
        self.assertEqual(self.client.get("/api/v1/targets/scope-options", cookies=mm_cookies).status_code, 403)

    def test_total_targets_kpi_matches_authorized_scope_and_excludes_unrelated_or_archived(self):
        # Add an archived target for Rep 1 and a territory target outside Rep 1 / Cardio BUM scope
        t_archived = Target(
            id=uuid.uuid4(),
            name="Rep1 Archived Target",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(self.rep1.id),
            period_type="monthly",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            target_value=Decimal("5000.00"),
            status="archived",
            created_by_id=self.admin.id,
        )
        t_territory = Target(
            id=uuid.uuid4(),
            name="El Mahalla El Kubra",
            target_type="sales_value",
            scope_type="territory",
            scope_id=str(uuid.uuid4()),
            period_type="monthly",
            period_start=date(2026, 12, 15),
            period_end=date(2027, 1, 2),
            target_value=Decimal("100000.00"),
            status="active",
            created_by_id=self.admin.id,
        )
        self.db.add_all([t_archived, t_territory])
        self.db.commit()

        # Archive t1_old so Rep 1 has exactly 1 active non-archived target in scope (t1)
        t1_old = self.db.query(Target).filter(Target.name == "Rep1 Old 2025 Target").one()
        t1_old.status = "archived"
        self.db.commit()

        bum_cookies = self._login("bum_cardio@navigen.com")
        list_res = self.client.get("/api/v1/targets", cookies=bum_cookies)
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["total"], 1)

        summary_res = self.client.get("/api/v1/targets/summary", cookies=bum_cookies)
        self.assertEqual(summary_res.status_code, 200)
        s = summary_res.json()
        self.assertEqual(s["total_targets"], 1)
        self.assertEqual(s["active_targets"], 1)
        self.assertEqual(Decimal(s["total_target_value"]), Decimal("3000.00"))

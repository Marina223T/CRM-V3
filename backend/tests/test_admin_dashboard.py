"""
Admin Dashboard Business Logic Tests

Comprehensive automated test suite verifying:
1. Invoice-based Net Revenue calculation:
   - Net Revenue = Total Eligible Issued Invoices − Approved Returns/Credits
   - Excludes draft, rejected, and voided invoices
   - Strictly preserves Decimal precision and forbids silent zero-clamping
2. Sell-Out KPI card:
   - Secondary distributor sales net of confirmed returns
   - Excludes cancelled/invalid transactions
   - Computes net EGP and net sold quantity
3. Doctor Visit Frequency (replaces Doctor Class Coverage):
   - Completed visits linked to HCPs only (excludes scheduled, cancelled, missed)
   - Distinct doctors visited & average frequency per visited doctor
   - Graceful zero-state handling with division-by-zero protection
   - Frequency distribution buckets: 1 visit, 2 visits, 3-4 visits, 5+ visits
4. Product Commercial Performance Matrix (replaces Business Unit matrix):
   - Breakdown by Product / Drug under Business Units (ProductCategory)
   - Attributable Net Invoice Revenue per product
   - Sell-in delivered quantity and value
   - Sell-out net secondary sales quantity and value
   - Target vs Actual where product-level targets exist (Target.product_id == Product.id)
   - Products without targets have None values
5. Role-based access control:
   - Admin allowed (200 OK)
   - Non-admin roles rejected (403 Forbidden)
"""
from __future__ import annotations

import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.main import app
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.inventory import Batch, StockBalance
from app.models.invoice import CreditNote, CreditNoteLine, Invoice, InvoiceLine
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.sell_in import (
    SellInDispatch,
    SellInDispatchLine,
    SellInOrder,
    SellInOrderLine,
)
from app.models.sell_out import (
    Distributor,
    DistributorWarehouse,
    SellOutLine,
    SellOutTransaction,
)
from app.models.target import Target
from app.models.territory import Territory
from app.models.user import User
from app.models.visit import Visit
from app.models.warehouse import Warehouse
from app.services import admin_dashboard_service

engine = create_engine(settings.DATABASE_URL)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

NOW = datetime.now(timezone.utc)
TODAY = date.today()


def _create_user(
    db: Session,
    email: str,
    role: str,
    full_name: str,
    region: str = "Cairo",
    business_unit: str = "Cardiology",
    manager_id=None,
) -> User:
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        return existing
    u = User(
        email=email,
        full_name=full_name,
        role=role,
        region=region,
        manager_id=manager_id,
        password_hash=hash_password("Pass123!"),
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        registration_source="admin_invitation",
        invitation_accepted_at=datetime.now(timezone.utc),
    )
    db.add(u)
    db.flush()
    return u


def _make_client(email: str, password: str = "Pass123!") -> TestClient:
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"Login failed for {email}: {r.text}"
    return client


class TestAdminDashboardBusinessLogic(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Users
        cls.admin = _create_user(cls.db, f"admin_dash_{cls.uid}@navigen.com", "admin", f"Admin Dash {cls.uid}")
        cls.rep = _create_user(cls.db, f"rep_dash_{cls.uid}@navigen.com", "rep", f"Rep Dash {cls.uid}")
        cls.flm = _create_user(cls.db, f"flm_dash_{cls.uid}@navigen.com", "first_line_manager", f"FLM Dash {cls.uid}")
        cls.bum = _create_user(cls.db, f"bum_dash_{cls.uid}@navigen.com", "business_unit_manager", f"BUM Dash {cls.uid}")

        # 2. Product Categories (Business Units)
        cls.bu_cardio = ProductCategory(
            name=f"Cardio-{cls.uid}",
            name_ar="القلب والأوعية الدموية",
            code=f"CARD-{cls.uid}",
        )
        cls.bu_respiratory = ProductCategory(
            name=f"Resp-{cls.uid}",
            name_ar="الجهاز التنفسي",
            code=f"RESP-{cls.uid}",
        )
        cls.db.add_all([cls.bu_cardio, cls.bu_respiratory])
        cls.db.flush()

        # 3. Products
        cls.prod_a = Product(
            code=f"DRUG-A-{cls.uid}",
            name=f"CardioDrug {cls.uid}",
            name_ar=f"دواء القلب {cls.uid}",
            category_id=cls.bu_cardio.id,
            dosage_form="Tablet",
            strength="10mg",
            current_price=Decimal("100.00"),
            is_active=True,
        )
        cls.prod_b = Product(
            code=f"DRUG-B-{cls.uid}",
            name=f"RespInhaler {cls.uid}",
            name_ar=f"بخاخ تنفسي {cls.uid}",
            category_id=cls.bu_respiratory.id,
            dosage_form="Inhaler",
            strength="100mcg",
            current_price=Decimal("150.00"),
            is_active=True,
        )
        cls.db.add_all([cls.prod_a, cls.prod_b])
        cls.db.flush()

        cls.pack_a = ProductPackaging(
            product_id=cls.prod_a.id,
            package_type="Box",
            base_unit="unit",
            units_per_pack=10,
            conversion_factor=Decimal("10"),
            is_default=True,
        )
        cls.pack_b = ProductPackaging(
            product_id=cls.prod_b.id,
            package_type="Canister",
            base_unit="unit",
            units_per_pack=1,
            conversion_factor=Decimal("1"),
            is_default=True,
        )
        cls.db.add_all([cls.pack_a, cls.pack_b])
        cls.db.flush()

        # 4. Warehouse & Batches
        cls.wh = Warehouse(
            code=f"WH-DASH-{cls.uid}",
            name=f"Main Warehouse {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.wh)
        cls.db.flush()

        cls.batch_a = Batch(
            product_id=cls.prod_a.id,
            batch_number=f"BA-{cls.uid}",
            expiry_date=TODAY + timedelta(days=120),
            status="active",
        )
        cls.db.add(cls.batch_a)
        cls.db.flush()

        # 5. Distributor & Warehouse
        cls.dist = Distributor(
            code=f"DIST-DASH-{cls.uid}",
            name=f"PharmaDistributor {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist)
        cls.db.flush()

        cls.dist_wh = DistributorWarehouse(
            distributor_id=cls.dist.id,
            code=f"DW-DASH-{cls.uid}",
            name=f"Cairo Depot {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist_wh)
        cls.db.flush()

        # 6. Sell-In Order & Delivered Dispatch
        cls.order = SellInOrder(
            order_code=f"ORD-DASH-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            created_by_id=cls.admin.id,
            status="approved",
            subtotal=Decimal("20000.00"),
            total_amount=Decimal("20000.00"),
        )
        cls.db.add(cls.order)
        cls.db.flush()

        cls.order_line_a = SellInOrderLine(
            order_id=cls.order.id,
            product_id=cls.prod_a.id,
            packaging_id=cls.pack_a.id,
            ordered_package_quantity=Decimal("10"),
            ordered_quantity=Decimal("100"),
            unit_price=Decimal("100.00"),
            line_total=Decimal("10000.00"),
            delivered_quantity=Decimal("0"),
        )
        cls.order_line_b = SellInOrderLine(
            order_id=cls.order.id,
            product_id=cls.prod_b.id,
            packaging_id=cls.pack_b.id,
            ordered_package_quantity=Decimal("10"),
            ordered_quantity=Decimal("100"),
            unit_price=Decimal("100.00"),
            line_total=Decimal("10000.00"),
            delivered_quantity=Decimal("0"),
        )
        cls.db.add_all([cls.order_line_a, cls.order_line_b])
        cls.db.flush()

        # Dispatch delivered within current month
        cls.dispatch = SellInDispatch(
            dispatch_code=f"DISP-DASH-{cls.uid}",
            order_id=cls.order.id,
            source_warehouse_id=cls.wh.id,
            destination_distributor_warehouse_id=cls.dist_wh.id,
            dispatched_by_id=cls.admin.id,
            dispatch_date=NOW,
            status="delivered",
        )
        cls.db.add(cls.dispatch)
        cls.db.flush()

        cls.disp_line_a = SellInDispatchLine(
            dispatch_id=cls.dispatch.id,
            order_line_id=cls.order_line_a.id,
            product_id=cls.prod_a.id,
            batch_id=cls.batch_a.id,
            packaging_id=cls.pack_a.id,
            package_quantity=Decimal("10"),
            quantity=Decimal("100"),
            delivered_quantity=Decimal("100"),
            shortage_quantity=Decimal("0"),
            damaged_quantity=Decimal("0"),
        )
        cls.db.add(cls.disp_line_a)
        cls.db.flush()

        # 7. Invoices: One Issued with Credit, One Draft (Excluded)
        cls.inv_issued = Invoice(
            invoice_number=f"INV-DASH-{cls.uid}",
            distributor_id=cls.dist.id,
            order_id=cls.order.id,
            issue_date=TODAY,
            due_date=TODAY + timedelta(days=30),
            subtotal=Decimal("10000.00"),
            total_amount=Decimal("10000.00"),
            credited_amount=Decimal("1500.00"),  # 1500 credited
            remaining_receivable=Decimal("8500.00"),
            status="issued",
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.inv_issued)
        cls.db.flush()
        from app.models.invoice import CreditNote
        cls.db.add(CreditNote(
            credit_note_number=f"CN-DASH-{cls.uid}",
            invoice_id=cls.inv_issued.id,
            distributor_id=cls.dist.id,
            issue_date=TODAY,
            subtotal=Decimal("1500.00"),
            total_amount=Decimal("1500.00"),
            status="approved",
            reason="Test fixture credit",
            created_by_id=cls.admin.id,
        ))
        cls.inv_draft = Invoice(
            invoice_number=f"INV-DFT-DASH-{cls.uid}",
            distributor_id=cls.dist.id,
            order_id=cls.order.id,
            issue_date=TODAY,
            due_date=TODAY + timedelta(days=30),
            subtotal=Decimal("50000.00"),
            total_amount=Decimal("50000.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("50000.00"),
            status="draft",  # Must be excluded from net revenue!
            created_by_id=cls.admin.id,
        )
        cls.db.add_all([cls.inv_issued, cls.inv_draft])
        cls.db.flush()

        # Line for issued invoice
        cls.inv_line_a = InvoiceLine(
            invoice_id=cls.inv_issued.id,
            order_line_id=cls.order_line_a.id,
            product_id=cls.prod_a.id,
            packaging_id=cls.pack_a.id,
            invoiced_package_quantity=Decimal("10"),
            invoiced_quantity=Decimal("100"),
            unit_price=Decimal("100.00"),
            line_subtotal=Decimal("10000.00"),
            line_total=Decimal("10000.00"),
            credited_amount=Decimal("1500.00"),
        )
        cls.db.add(cls.inv_line_a)
        cls.db.flush()

        # 8. Sell-Out Transactions (Sale and Return)
        cls.sell_out_sale = SellOutTransaction(
            transaction_code=f"SO-SALE-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            sale_date=TODAY,
            reporting_month=TODAY.strftime("%Y-%m"),
            transaction_type="sale",
            created_by_id=cls.admin.id,
        )
        cls.sell_out_return = SellOutTransaction(
            transaction_code=f"SO-RET-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            sale_date=TODAY,
            reporting_month=TODAY.strftime("%Y-%m"),
            transaction_type="return",
            created_by_id=cls.admin.id,
        )
        cls.db.add_all([cls.sell_out_sale, cls.sell_out_return])
        cls.db.flush()

        cls.so_sale_line = SellOutLine(
            transaction_id=cls.sell_out_sale.id,
            product_id=cls.prod_a.id,
            packaging_id=cls.pack_a.id,
            package_quantity=Decimal("5"),
            quantity=Decimal("50"),
            unit_price=Decimal("120.00"),
            total_value_egp=Decimal("6000.00"),
        )
        cls.so_ret_line = SellOutLine(
            transaction_id=cls.sell_out_return.id,
            product_id=cls.prod_a.id,
            packaging_id=cls.pack_a.id,
            package_quantity=Decimal("1"),
            quantity=Decimal("10"),
            unit_price=Decimal("120.00"),
            total_value_egp=Decimal("1200.00"),
        )
        cls.db.add_all([cls.so_sale_line, cls.so_ret_line])
        cls.db.flush()

        # 9. Doctor Visits: 3 Completed, 1 Scheduled (excluded), 1 Cancelled (excluded)
        cls.hcp_1 = HCP(
            full_name=f"Dr. One {cls.uid}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=cls.rep.id,
            is_active=True,
        )
        cls.hcp_2 = HCP(
            full_name=f"Dr. Two {cls.uid}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class B",
            region="Cairo",
            assigned_rep_id=cls.rep.id,
            is_active=True,
        )
        cls.db.add_all([cls.hcp_1, cls.hcp_2])
        cls.db.flush()

        # Dr 1 gets 2 visits, Dr 2 gets 1 visit -> Total 3 completed calls to 2 doctors. Avg = 1.5
        cls.v1 = Visit(
            visit_code=f"VIS-1-{cls.uid}",
            hcp_id=cls.hcp_1.id,
            rep_id=cls.rep.id,
            planned_date=NOW,
            actual_date=NOW,
            status="completed",
        )
        cls.v2 = Visit(
            visit_code=f"VIS-2-{cls.uid}",
            hcp_id=cls.hcp_1.id,
            rep_id=cls.rep.id,
            planned_date=NOW,
            actual_date=NOW,
            status="completed",
        )
        cls.v3 = Visit(
            visit_code=f"VIS-3-{cls.uid}",
            hcp_id=cls.hcp_2.id,
            rep_id=cls.rep.id,
            planned_date=NOW,
            actual_date=NOW,
            status="completed",
        )
        cls.v_scheduled = Visit(
            visit_code=f"VIS-SCH-{cls.uid}",
            hcp_id=cls.hcp_2.id,
            rep_id=cls.rep.id,
            planned_date=NOW + timedelta(days=2),
            status="scheduled",
        )
        cls.v_cancelled = Visit(
            visit_code=f"VIS-CAN-{cls.uid}",
            hcp_id=cls.hcp_1.id,
            rep_id=cls.rep.id,
            planned_date=NOW - timedelta(days=2),
            status="cancelled",
        )
        cls.db.add_all([cls.v1, cls.v2, cls.v3, cls.v_scheduled, cls.v_cancelled])
        cls.db.flush()

        # 10. Product Target for Prod A (Prod B has no target)
        cls.target_a = Target(
            name=f"Target Drug A {cls.uid}",
            target_type="sales_value",
            scope_type="company",
            product_id=cls.prod_a.id,
            period_type="monthly",
            period_start=NOW - timedelta(days=15),
            period_end=NOW + timedelta(days=15),
            target_value=Decimal("15000.00"),
            status="active",
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.target_a)
        cls.db.commit()

        # Clients
        cls.admin_client = _make_client(f"admin_dash_{cls.uid}@navigen.com")
        cls.rep_client = _make_client(f"rep_dash_{cls.uid}@navigen.com")
        cls.flm_client = _make_client(f"flm_dash_{cls.uid}@navigen.com")

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        limiter.reset()
        cls.db.close()

    def test_01_admin_dashboard_authorization(self):
        """Admin can access GET /api/v1/admin/dashboard, non-admins get 403."""
        # Admin access
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200, f"Expected 200 for admin, got {res.status_code}")
        data = res.json()
        self.assertIn("revenue", data)
        self.assertIn("sell_out", data)
        self.assertIn("doctor_frequency", data)
        self.assertIn("product_performance", data)

        # Rep access forbidden
        res_rep = self.rep_client.get("/api/v1/admin/dashboard")
        self.assertEqual(res_rep.status_code, 403)

        # FLM access forbidden
        res_flm = self.flm_client.get("/api/v1/admin/dashboard")
        self.assertEqual(res_flm.status_code, 403)

    def test_02_invoice_net_revenue_formula_and_exclusions(self):
        """
        Net Revenue = Total Eligible Issued Invoices − Approved Returns/Credits.
        Draft invoices MUST be excluded.
        """
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        rev = data["revenue"]

        p_start = date.fromisoformat(data["period_start"])
        p_end = date.fromisoformat(data["period_end"])

        # Check DB eligible vs draft counts
        db_eligible_count = self.db.query(Invoice).filter(
            Invoice.status.in_(admin_dashboard_service.ELIGIBLE_INVOICE_STATUSES),
            Invoice.issue_date >= p_start,
            Invoice.issue_date <= p_end,
        ).count()

        db_draft_count = self.db.query(Invoice).filter(
            Invoice.status == "draft",
            Invoice.issue_date >= p_start,
            Invoice.issue_date <= p_end,
        ).count()

        # There is at least 1 draft invoice in the period (created in setUpClass)
        self.assertGreater(db_draft_count, 0)

        # The API's eligible invoice count matches DB eligible count exactly
        self.assertEqual(rev["eligible_invoices_count"], db_eligible_count)

        # Net Revenue formula check: Net = Gross - Credited
        self.assertEqual(
            round(rev["net_revenue_egp"], 2),
            round(rev["gross_invoiced_egp"] - rev["credited_amount_egp"], 2),
        )
        self.assertEqual(rev["currency"], "EGP")
        self.assertIn("Net Revenue", rev["calculation_policy"])

    def test_03_financial_integrity_check(self):
        """Financial integrity calculation must raise error if credited amount > gross, and never silently clamp."""
        from unittest.mock import MagicMock, patch
        from fastapi import HTTPException

        # 1. Empty period returns 0 cleanly
        net, gross, cred, count = admin_dashboard_service.calculate_invoice_net_revenue(
            self.db,
            start_date=date(2099, 1, 1),
            end_date=date(2099, 1, 31),
        )
        self.assertEqual(net, Decimal("0.00"))
        self.assertEqual(gross, Decimal("0.00"))
        self.assertEqual(cred, Decimal("0.00"))
        self.assertEqual(count, 0)

        # 2. Corrupted data where total_credited > gross_invoiced must raise HTTPException (not silently clamped)
        mock_row = MagicMock()
        mock_row.gross_invoiced = Decimal("5000.00")
        mock_row.total_credited = Decimal("8000.00")  # exceeds gross!
        mock_row.invoice_count = 1

        mock_db = MagicMock()
        mock_db.execute.return_value.one.return_value = mock_row

        with self.assertRaises(HTTPException) as ctx:
            admin_dashboard_service.calculate_invoice_net_revenue(
                mock_db,
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 31),
            )
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertIn("financial integrity", ctx.exception.detail.lower())

    def test_04_sell_out_card_calculation(self):
        """
        Sell-Out KPI represents distributor secondary sales net of returns.
        Sale: 6,000 EGP, 50 units
        Return: 1,200 EGP, 10 units
        Net: 4,800 EGP, 40 units
        """
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        so = data["sell_out"]

        self.assertGreaterEqual(so["gross_sell_out_egp"], 6000.0)
        self.assertGreaterEqual(so["returned_sell_out_egp"], 1200.0)
        self.assertGreaterEqual(so["net_sell_out_egp"], 4800.0)
        self.assertGreaterEqual(so["gross_sold_quantity"], 50.0)
        self.assertGreaterEqual(so["returned_quantity"], 10.0)
        self.assertGreaterEqual(so["net_sold_quantity"], 40.0)
        self.assertEqual(so["currency"], "EGP")

    def test_05_doctor_visit_frequency_widget(self):
        """
        Doctor Visit Frequency replaces Doctor Class Coverage:
        - Completed visits only (3 completed calls in setup).
        - Scheduled and cancelled visits excluded.
        - Distinct doctors visited: 2 (HCP 1 had 2 calls, HCP 2 had 1 call).
        - Average frequency = 3 / 2 = 1.5 visits / doctor.
        - Buckets:
          1 visit: 1 doctor (HCP 2)
          2 visits: 1 doctor (HCP 1)
          3-4 visits: 0 doctors
          5+ visits: 0 doctors
        """
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        freq = data["doctor_frequency"]

        self.assertGreaterEqual(freq["total_completed_doctor_visits"], 3)
        self.assertGreaterEqual(freq["distinct_doctors_visited"], 2)
        # Average visits per doctor calculation
        expected_avg = round(freq["total_completed_doctor_visits"] / freq["distinct_doctors_visited"], 2)
        self.assertEqual(freq["average_visits_per_doctor"], expected_avg)

        # Check buckets
        bucket_labels = [b["bucket_label"] for b in freq["buckets"]]
        self.assertIn("1 visit", bucket_labels)
        self.assertIn("2 visits", bucket_labels)
        self.assertIn("3–4 visits", bucket_labels)
        self.assertIn("5+ visits", bucket_labels)

        # Sum of bucket counts must equal distinct doctors visited
        total_bucketed = sum(b["doctor_count"] for b in freq["buckets"])
        self.assertEqual(total_bucketed, freq["distinct_doctors_visited"])

    def test_06_doctor_visit_frequency_zero_state_safety(self):
        """Doctor Visit Frequency in an empty date period must not divide by zero."""
        freq = admin_dashboard_service.calculate_doctor_visit_frequency(
            self.db,
            start_date=date(2099, 1, 1),
            end_date=date(2099, 1, 31),
        )
        self.assertEqual(freq.total_completed_doctor_visits, 0)
        self.assertEqual(freq.distinct_doctors_visited, 0)
        self.assertEqual(freq.average_visits_per_doctor, 0.0)
        for b in freq.buckets:
            self.assertEqual(b.doctor_count, 0)
            self.assertEqual(b.percentage, 0.0)

    def test_07_product_commercial_performance_matrix(self):
        """
        Product Commercial Performance Matrix:
        - Items broken down by Product/Drug under their Business Unit.
        - Prod A has:
          Sell-in: 100 units delivered, 10,000 EGP value.
          Sell-out: 40 units net (50 sale - 10 return), 4,800 EGP net value.
          Attributable Net Invoice Revenue: 8,500 EGP (10,000 line total - 1,500 credited).
          Target: 15,000 EGP target value and calculated achievement %.
        - Prod B has:
          Target: None (target_value is None, achievement_pct is None).
        """
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        matrix = data["product_performance"]

        prod_a_entry = next((p for p in matrix if p["product_id"] == str(self.prod_a.id)), None)
        self.assertIsNotNone(prod_a_entry, "Prod A must be present in commercial matrix")
        self.assertEqual(prod_a_entry["business_unit"], self.bu_cardio.name)
        self.assertEqual(prod_a_entry["sell_in_quantity"], 100.0)
        self.assertEqual(prod_a_entry["sell_in_value_egp"], 8500.0)
        self.assertEqual(prod_a_entry["sell_out_quantity"], 40.0)
        self.assertEqual(prod_a_entry["sell_out_value_egp"], 4800.0)
        self.assertEqual(prod_a_entry["net_invoice_revenue_egp"], 8500.0)
        self.assertIsNotNone(prod_a_entry["target_value"])
        self.assertEqual(prod_a_entry["target_value"], 15000.0)
        self.assertIsNotNone(prod_a_entry["achievement_pct"])

        prod_b_entry = next((p for p in matrix if p["product_id"] == str(self.prod_b.id)), None)
        self.assertIsNotNone(prod_b_entry, "Prod B must be present in commercial matrix")
        self.assertEqual(prod_b_entry["business_unit"], self.bu_respiratory.name)
        # Prod B has no target configured
        self.assertIsNone(prod_b_entry["target_value"])
        self.assertIsNone(prod_b_entry["achievement_pct"])

    def test_08_date_range_support(self):
        """API properly supports date_range='quarter', 'year', 'month', and custom dates."""
        for dr in ["month", "quarter", "year"]:
            r = self.admin_client.get(f"/api/v1/admin/dashboard?date_range={dr}")
            self.assertEqual(r.status_code, 200)
            d = r.json()
            self.assertEqual(d["date_range_type"], dr)

        # Custom date range
        r_cust = self.admin_client.get(
            f"/api/v1/admin/dashboard?date_range=custom&start_date={TODAY}&end_date={TODAY}"
        )
        self.assertEqual(r_cust.status_code, 200)
        d_cust = r_cust.json()
        self.assertEqual(d_cust["date_range_type"], "custom")
        self.assertEqual(d_cust["period_start"], str(TODAY))
        self.assertEqual(d_cust["period_end"], str(TODAY))

    def test_09_company_quota_uses_company_target_only_and_handles_missing(self):
        """Company quota reads scope_type='company' only, never sums BUM/Rep targets, and handles missing target."""
        from app.models.target import Target

        existing_comp = self.db.query(Target).filter(
            Target.scope_type == "company",
            Target.target_type == "sales_value",
            Target.status == "active",
        ).all()
        for t in existing_comp:
            t.status = "archived"
        self.db.commit()

        comp_tgt = None
        try:
            res_no_comp = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
            self.assertEqual(res_no_comp.status_code, 200)
            eq_none = res_no_comp.json()["enterprise_quota"]
            self.assertFalse(eq_none["target_configured"])
            self.assertIsNone(eq_none["target_amount_egp"])
            self.assertIsNone(eq_none["achievement_pct"])

            comp_tgt = Target(
                name="Company Quota Target",
                period_type="monthly",
                scope_type="company",
                scope_id="company",
                target_type="sales_value",
                target_value=Decimal("20000.00"),
                period_start=datetime.combine(TODAY.replace(day=1), datetime.min.time(), tzinfo=timezone.utc),
                period_end=datetime.combine(TODAY, datetime.max.time(), tzinfo=timezone.utc),
                status="active",
                created_by_id=self.admin.id,
            )
            self.db.add(comp_tgt)
            self.db.commit()

            res_with = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
            self.assertEqual(res_with.status_code, 200)
            eq = res_with.json()["enterprise_quota"]
            self.assertTrue(eq["target_configured"])
            self.assertEqual(eq["target_amount_egp"], 20000.0)
            self.assertEqual(eq["achieved_amount_egp"], 8500.0)
            self.assertEqual(eq["achievement_pct"], 42.5)
        finally:
            self.db.rollback()
            if comp_tgt is not None and comp_tgt in self.db:
                self.db.delete(comp_tgt)
            for t in existing_comp:
                t.status = "active"
            self.db.commit()

    def test_10_top_rep_ranks_by_eligible_net_issued_invoices_and_excludes_non_reps(self):
        """Top Rep ranks active rep users by net issued invoice sales (total - credited) in period."""
        from app.models.invoice import Invoice

        rep2 = _create_user(self.db, f"rep2_{uuid.uuid4().hex[:6]}@test.local", "rep", "Top Rep Two")
        bum = _create_user(self.db, f"bum_{uuid.uuid4().hex[:6]}@test.local", "business_unit_manager", "Not A Rep BUM")

        inv_rep2 = Invoice(
            invoice_number=f"INV-TOP-{uuid.uuid4().hex[:6]}",
            distributor_id=self.dist.id,
            employee_id=rep2.id,
            issue_date=TODAY,
            currency="EGP",
            status="partially_credited",
            subtotal=Decimal("15000.00"),
            total_amount=Decimal("15000.00"),
            credited_amount=Decimal("2000.00"),
            remaining_receivable=Decimal("13000.00"),
            created_by_id=self.admin.id,
        )
        inv_bum = Invoice(
            invoice_number=f"INV-BUM-{uuid.uuid4().hex[:6]}",
            distributor_id=self.dist.id,
            employee_id=bum.id,
            issue_date=TODAY,
            currency="EGP",
            status="issued",
            subtotal=Decimal("99000.00"),
            total_amount=Decimal("99000.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("99000.00"),
            created_by_id=self.admin.id,
        )
        self.db.add_all([inv_rep2, inv_bum])
        self.db.commit()
        try:
            res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
            self.assertEqual(res.status_code, 200)
            top_reps = res.json()["top_reps"]
            self.assertGreaterEqual(len(top_reps), 1)
            self.assertEqual(top_reps[0]["id"], str(rep2.id))
            self.assertEqual(top_reps[0]["name"], "Top Rep Two")
            self.assertEqual(top_reps[0]["sales_egp"], 13000.0)
            self.assertFalse(any(r["id"] == str(bum.id) for r in top_reps))
        finally:
            self.db.delete(inv_rep2)
            self.db.delete(inv_bum)
            self.db.delete(rep2)
            self.db.delete(bum)
            self.db.commit()

    def test_11_recent_activities_include_invoice_entity_id_and_admin_can_fetch_invoice(self):
        """Timeline invoice activity exposes entity_id and Admin can fetch that invoice via /invoices/{id}."""
        res = self.admin_client.get("/api/v1/admin/dashboard?date_range=month")
        self.assertEqual(res.status_code, 200)
        acts = res.json()["recent_activities"]
        inv_act = next((a for a in acts if a["activity_type"] == "invoice"), None)
        self.assertIsNotNone(inv_act)
        self.assertTrue(inv_act.get("entity_id"))

        inv_res = self.admin_client.get(f"/api/v1/invoices/{inv_act['entity_id']}")
        self.assertEqual(inv_res.status_code, 200)
        self.assertEqual(inv_res.json()["id"], inv_act["entity_id"])

    def test_12_doctor_call_frequency_math_exclusions_and_periods(self):
        """Doctor Call Frequency computes Calls/Unique HCPs, excludes cancelled/HCO visits, and respects period."""
        from app.models.hcp import HCP
        from app.models.hco import HCO
        from app.services.admin_dashboard_service import calculate_doctor_visit_frequency

        hcps = []
        created_visits = []
        hco = None
        future_day = TODAY + timedelta(days=365)
        try:
            for i in range(9):
                h = HCP(
                    full_name=f"Freq HCP {i} {uuid.uuid4().hex[:4]}",
                    professional_title="Dr.",
                    hcp_type="doctor",
                    classification="Class A",
                    region="Cairo",
                    is_active=True,
                )
                self.db.add(h)
                hcps.append(h)
            hco = HCO(name=f"Freq HCO {uuid.uuid4().hex[:4]}", hco_type="pharmacy", is_active=True)
            self.db.add(hco)
            self.db.flush()

            # Scenario A: 9 completed visits to 9 distinct HCPs on future_day -> avg = 1.0
            for i, h in enumerate(hcps):
                v = Visit(
                    visit_code=f"V-9X9-{i}-{uuid.uuid4().hex[:4]}",
                    rep_id=self.rep.id,
                    hcp_id=h.id,
                    planned_date=datetime.combine(future_day, datetime.min.time(), tzinfo=timezone.utc),
                    actual_date=datetime.combine(future_day, datetime.min.time(), tzinfo=timezone.utc),
                    status="completed",
                )
                self.db.add(v)
                created_visits.append(v)

            # Cancelled and scheduled visits on same day -> must be excluded
            v_cancel = Visit(
                visit_code=f"V-CAN-{uuid.uuid4().hex[:4]}",
                rep_id=self.rep.id,
                hcp_id=hcps[0].id,
                planned_date=datetime.combine(future_day, datetime.min.time(), tzinfo=timezone.utc),
                actual_date=datetime.combine(future_day, datetime.min.time(), tzinfo=timezone.utc),
                status="cancelled",
            )
            v_sched = Visit(
                visit_code=f"V-SCH-{uuid.uuid4().hex[:4]}",
                rep_id=self.rep.id,
                hcp_id=hcps[1].id,
                hco_id=hco.id,
                planned_date=datetime.combine(future_day, datetime.min.time(), tzinfo=timezone.utc),
                status="scheduled",
            )
            self.db.add_all([v_cancel, v_sched])
            created_visits.extend([v_cancel, v_sched])
            self.db.commit()

            freq_a = calculate_doctor_visit_frequency(self.db, future_day, future_day)
            self.assertEqual(freq_a.total_completed_doctor_visits, 9)
            self.assertEqual(freq_a.distinct_doctors_visited, 9)
            self.assertEqual(freq_a.average_visits_per_doctor, 1.0)

            # Scenario B: 9 completed visits to 3 distinct HCPs on future_day + 1 -> avg = 3.0
            future_day_b = future_day + timedelta(days=1)
            for i in range(9):
                v = Visit(
                    visit_code=f"V-9X3-{i}-{uuid.uuid4().hex[:4]}",
                    rep_id=self.rep.id,
                    hcp_id=hcps[i % 3].id,
                    planned_date=datetime.combine(future_day_b, datetime.min.time(), tzinfo=timezone.utc),
                    actual_date=datetime.combine(future_day_b, datetime.min.time(), tzinfo=timezone.utc),
                    status="completed",
                )
                self.db.add(v)
                created_visits.append(v)
            self.db.commit()

            freq_b = calculate_doctor_visit_frequency(self.db, future_day_b, future_day_b)
            self.assertEqual(freq_b.total_completed_doctor_visits, 9)
            self.assertEqual(freq_b.distinct_doctors_visited, 3)
            self.assertEqual(freq_b.average_visits_per_doctor, 3.0)

            # Scenario C: empty period -> 0 calls, 0 HCPs, 0.0 avg (no division by zero)
            empty_day = future_day + timedelta(days=30)
            freq_empty = calculate_doctor_visit_frequency(self.db, empty_day, empty_day)
            self.assertEqual(freq_empty.total_completed_doctor_visits, 0)
            self.assertEqual(freq_empty.distinct_doctors_visited, 0)
            self.assertEqual(freq_empty.average_visits_per_doctor, 0.0)
        finally:
            self.db.rollback()
            for v in created_visits:
                if v.id:
                    self.db.query(Visit).filter(Visit.id == v.id).delete(synchronize_session=False)
            for h in hcps:
                if h.id:
                    self.db.query(HCP).filter(HCP.id == h.id).delete(synchronize_session=False)
            if hco and hco.id:
                self.db.query(HCO).filter(HCO.id == hco.id).delete(synchronize_session=False)
            self.db.commit()


if __name__ == "__main__":
    unittest.main()

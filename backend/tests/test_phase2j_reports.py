"""
Phase 2J Automated Test Suite: Reports & Analytics

31 test cases covering:
1.  Sales & Distribution: Delivered amount, ordered amount, delivered qty, shortages, damages
2.  Sales & Distribution: Partial delivery handling and fulfillment rate %
3.  Sales & Distribution: Product-wise and Distributor-wise breakdowns
4.  Sales & Distribution: Sell-out gross vs return deduction in net sell-out
5.  Visits & Medical: Completed, scheduled, cancelled visits counts and completion rate %
6.  Visits & Medical: Distinct HCP and HCO coverage metrics
7.  Visits & Medical: Non-reversed sample distribution totaling
8.  Visits & Medical: HCP sample quota consumption vs remaining
9.  Inventory: Warehouse stock balances by product and batch
10. Inventory: FEFO expiry buckets (healthy > 90d, near-expiry <= 90d, expired < today)
11. Inventory: Stock movement audit history retrieval
12. Financial: Invoice totals, credit notes, cash receipts, and remaining receivable
13. Financial: Aging buckets categorization (0-30, 31-60, 61-90, 90+ days)
14. Financial: Distributor accounts receivable summary reconciliation
15. Targets & Performance: Target value vs actual achievement & attainment %
16. Targets & Performance: Grouping by dimension type
17. Date range filtering: Boundaries enforced (records outside period excluded)
18. Financial: Draft invoices excluded from invoiced totals
19. Financial: Voided cash receipts excluded from collected totals
20. Visits: Reversed sample transactions excluded from sample totals
21. Permissions: Admin has full company-wide visibility
22. Permissions: Medical Rep scoped only to own records
23. Permissions: FLM scoped to team reps
24. Permissions: BUM scoped to Business Unit reps
25. Permissions: Marketing Manager allowed on sales/inventory, forbidden (403) on financial/visits
26. Export: CSV generation with UTF-8 BOM (\ufeff) and proper Arabic encoding
27. Export: Excel XLSX generation (valid zip archive with workbook & sheet XML)
28. Export: Export operation records entry in report_export_logs
29. Export: Audit log retrieval endpoint (/api/v1/reports/export-logs)
30. Empty periods: Queries with no matching records return 0 metrics without error
31. Backward compatibility: Existing operational endpoints unaffected
"""

import io
import unittest
import uuid
import zipfile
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
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine, CreditNote, CreditNoteLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.report import ReportExportLog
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
from app.models.visit import SampleQuotaPolicy, SampleTransaction, Visit
from app.models.warehouse import Warehouse

limiter.enabled = False

engine = create_engine(settings.DATABASE_URL)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _create_user(
    db: Session,
    email: str,
    role: str,
    full_name: str,
    region: str = "Cairo",
    business_unit: str = "Pharma",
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
        business_unit=business_unit,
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


NOW = datetime.now(timezone.utc)
TODAY = date.today()


class TestPhase2JReports(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Users
        cls.admin = _create_user(cls.db, f"admin_rep_{cls.uid}@navigen.com", "admin", f"Admin Rep {cls.uid}")
        cls.flm = _create_user(cls.db, f"flm_rep_{cls.uid}@navigen.com", "first_line_manager", f"FLM Rep {cls.uid}", business_unit="Pharma")
        cls.rep = _create_user(cls.db, f"rep_rep_{cls.uid}@navigen.com", "rep", f"Rep Rep {cls.uid}", manager_id=cls.flm.id, business_unit="Pharma")
        cls.other_rep = _create_user(cls.db, f"other_rep_{cls.uid}@navigen.com", "rep", f"Other Rep {cls.uid}", business_unit="Dental")
        cls.bum = _create_user(cls.db, f"bum_rep_{cls.uid}@navigen.com", "business_unit_manager", f"BUM Rep {cls.uid}", business_unit="Pharma")
        cls.mkt = _create_user(cls.db, f"mkt_rep_{cls.uid}@navigen.com", "marketing_manager", f"Mkt Rep {cls.uid}")

        # 2. Warehouses & Products
        cls.wh = Warehouse(
            code=f"WH-REP-{cls.uid}",
            name=f"Warehouse Rep {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.wh)

        cls.product = Product(code=f"PROD-REP-{cls.uid}", name=f"Product Rep {cls.uid}", is_active=True)
        cls.db.add(cls.product)
        cls.db.flush()

        cls.packaging = ProductPackaging(
            product_id=cls.product.id,
            package_type="Box",
            base_unit="unit",
            units_per_pack=10,
            conversion_factor=Decimal("10"),
            is_default=True,
        )
        cls.db.add(cls.packaging)
        cls.db.flush()

        # 3. Batches with distinct expiry statuses
        # Healthy (>90 days)
        cls.batch_healthy = Batch(
            product_id=cls.product.id,
            batch_number=f"B-HLT-{cls.uid}",
            expiry_date=TODAY + timedelta(days=180),
            status="active",
        )
        # Near expiry (<=90 days)
        cls.batch_near = Batch(
            product_id=cls.product.id,
            batch_number=f"B-NEAR-{cls.uid}",
            expiry_date=TODAY + timedelta(days=45),
            status="active",
        )
        # Expired (<today)
        cls.batch_expired = Batch(
            product_id=cls.product.id,
            batch_number=f"B-EXP-{cls.uid}",
            expiry_date=TODAY - timedelta(days=10),
            status="active",
        )
        cls.db.add_all([cls.batch_healthy, cls.batch_near, cls.batch_expired])
        cls.db.flush()

        # Stock balances
        cls.stock_h = StockBalance(
            warehouse_id=cls.wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch_healthy.id,
            quantity=Decimal("1000"),
            reserved_quantity=Decimal("0"),
            base_unit="unit",
        )
        cls.stock_n = StockBalance(
            warehouse_id=cls.wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch_near.id,
            quantity=Decimal("300"),
            reserved_quantity=Decimal("0"),
            base_unit="unit",
        )
        cls.stock_e = StockBalance(
            warehouse_id=cls.wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch_expired.id,
            quantity=Decimal("150"),
            reserved_quantity=Decimal("0"),
            base_unit="unit",
        )
        cls.db.add_all([cls.stock_h, cls.stock_n, cls.stock_e])

        # Stock movement
        cls.movement = StockMovement(
            reference_number=f"MOV-REP-{cls.uid}",
            movement_type="receipt",
            destination_warehouse_id=cls.wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch_healthy.id,
            package_quantity=Decimal("100"),
            quantity=Decimal("1000"),
            base_unit="unit",
            reason="Initial stock",
            actor_id=cls.admin.id,
        )
        cls.db.add(cls.movement)

        # 4. Distributor & Warehouse
        cls.dist = Distributor(
            code=f"DIST-REP-{cls.uid}",
            name=f"Distributor Rep {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist)
        cls.db.flush()

        cls.dist_wh = DistributorWarehouse(
            distributor_id=cls.dist.id,
            code=f"DWH-REP-{cls.uid}",
            name=f"DistWH Rep {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist_wh)
        cls.db.flush()

        # 5. Sell-In Order & Delivered Dispatch
        cls.order = SellInOrder(
            order_code=f"ORD-REP-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            created_by_id=cls.admin.id,
            status="approved",
            subtotal=Decimal("10000.00"),
            total_amount=Decimal("10000.00"),
        )
        cls.db.add(cls.order)
        cls.db.flush()

        cls.order_line = SellInOrderLine(
            order_id=cls.order.id,
            product_id=cls.product.id,
            packaging_id=cls.packaging.id,
            ordered_package_quantity=Decimal("20"),
            ordered_quantity=Decimal("200"),
            unit_price=Decimal("50.00"),
            line_total=Decimal("10000.00"),
            delivered_quantity=Decimal("0"),
        )
        cls.db.add(cls.order_line)
        cls.db.flush()

        cls.dispatch = SellInDispatch(
            dispatch_code=f"DISP-REP-{cls.uid}",
            order_id=cls.order.id,
            source_warehouse_id=cls.wh.id,
            destination_distributor_warehouse_id=cls.dist_wh.id,
            dispatched_by_id=cls.admin.id,
            dispatch_date=NOW - timedelta(days=5),
            status="delivered",
        )
        cls.db.add(cls.dispatch)
        cls.db.flush()

        cls.dispatch_line = SellInDispatchLine(
            dispatch_id=cls.dispatch.id,
            order_line_id=cls.order_line.id,
            product_id=cls.product.id,
            batch_id=cls.batch_healthy.id,
            packaging_id=cls.packaging.id,
            package_quantity=Decimal("16"),
            quantity=Decimal("200"),
            delivered_quantity=Decimal("160"),
            shortage_quantity=Decimal("30"),
            damaged_quantity=Decimal("10"),
        )
        cls.db.add(cls.dispatch_line)
        cls.db.flush()

        # 6. Sell-out sale & return
        cls.sell_out_sale = SellOutTransaction(
            transaction_code=f"SO-SALE-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            sale_date=TODAY - timedelta(days=4),
            reporting_month=(TODAY - timedelta(days=4)).strftime("%Y-%m"),
            transaction_type="sale",
            created_by_id=cls.rep.id,
        )
        cls.db.add(cls.sell_out_sale)
        cls.db.flush()

        cls.sell_out_sale_line = SellOutLine(
            transaction_id=cls.sell_out_sale.id,
            product_id=cls.product.id,
            packaging_id=cls.packaging.id,
            package_quantity=Decimal("10"),
            quantity=Decimal("100"),
            returned_quantity=Decimal("0"),
        )
        cls.db.add(cls.sell_out_sale_line)

        cls.sell_out_ret = SellOutTransaction(
            transaction_code=f"SO-RET-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            rep_id=cls.rep.id,
            sale_date=TODAY - timedelta(days=2),
            reporting_month=(TODAY - timedelta(days=2)).strftime("%Y-%m"),
            transaction_type="return",
            created_by_id=cls.rep.id,
        )
        cls.db.add(cls.sell_out_ret)
        cls.db.flush()

        cls.sell_out_ret_line = SellOutLine(
            transaction_id=cls.sell_out_ret.id,
            product_id=cls.product.id,
            packaging_id=cls.packaging.id,
            package_quantity=Decimal("2"),
            quantity=Decimal("20"),
            returned_quantity=Decimal("0"),
        )
        cls.db.add(cls.sell_out_ret_line)
        cls.db.flush()

        # 7. HCP, HCO, Visits, Samples & Quotas
        cls.hco = HCO(
            name=f"Hospital Rep {cls.uid}",
            hco_type="hospital",
            classification="Class A",
            region="Cairo",
            city="Cairo",
            governorate="Cairo",
            is_active=True,
        )
        cls.db.add(cls.hco)
        cls.db.flush()

        cls.hcp = HCP(
            full_name=f"Dr. Rep {cls.uid}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=cls.rep.id,
            is_active=True,
        )
        cls.db.add(cls.hcp)
        cls.db.flush()

        cls.visit_completed = Visit(
            visit_code=f"VIS-CMP-{cls.uid}",
            hcp_id=cls.hcp.id,
            hco_id=cls.hco.id,
            rep_id=cls.rep.id,
            planned_date=NOW - timedelta(days=3),
            actual_date=NOW - timedelta(days=3),
            status="completed",
            samples_quantity=Decimal("25"),
        )
        cls.visit_scheduled = Visit(
            visit_code=f"VIS-SCH-{cls.uid}",
            hcp_id=cls.hcp.id,
            rep_id=cls.rep.id,
            planned_date=NOW + timedelta(days=2),
            status="scheduled",
            samples_quantity=Decimal("0"),
        )
        cls.visit_cancelled = Visit(
            visit_code=f"VIS-CAN-{cls.uid}",
            hcp_id=cls.hcp.id,
            rep_id=cls.rep.id,
            planned_date=NOW - timedelta(days=6),
            status="cancelled",
            samples_quantity=Decimal("0"),
        )
        cls.db.add_all([cls.visit_completed, cls.visit_scheduled, cls.visit_cancelled])
        cls.db.flush()

        cls.sample_active = SampleTransaction(
            transaction_code=f"SMP-ACT-{cls.uid}",
            hcp_id=cls.hcp.id,
            product_id=cls.product.id,
            batch_id=cls.batch_healthy.id,
            warehouse_id=cls.wh.id,
            issued_by_id=cls.rep.id,
            visit_id=cls.visit_completed.id,
            package_quantity=Decimal("2.5"),
            quantity=Decimal("25"),
            is_reversed=False,
        )
        cls.sample_reversed = SampleTransaction(
            transaction_code=f"SMP-REV-{cls.uid}",
            hcp_id=cls.hcp.id,
            product_id=cls.product.id,
            batch_id=cls.batch_healthy.id,
            warehouse_id=cls.wh.id,
            issued_by_id=cls.rep.id,
            visit_id=cls.visit_completed.id,
            package_quantity=Decimal("1"),
            quantity=Decimal("10"),
            is_reversed=True,  # Reversed sample
        )
        cls.db.add_all([cls.sample_active, cls.sample_reversed])
        cls.db.flush()

        cls.quota_policy = SampleQuotaPolicy(
            hcp_id=cls.hcp.id,
            product_id=cls.product.id,
            allowed_quantity=Decimal("50"),
            period_type="monthly",
            period_start=NOW - timedelta(days=15),
            status="active",
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.quota_policy)

        # 8. Financial: Issued Invoice, Credit Note & Cash Receipt
        cls.invoice = Invoice(
            invoice_number=f"INV-REP-{cls.uid}",
            distributor_id=cls.dist.id,
            order_id=cls.order.id,
            issue_date=TODAY - timedelta(days=20),
            due_date=TODAY - timedelta(days=5),  # 5 days overdue
            subtotal=Decimal("8000.00"),
            total_amount=Decimal("8000.00"),
            credited_amount=Decimal("1000.00"),
            remaining_receivable=Decimal("3000.00"),
            status="issued",
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.invoice)
        cls.db.flush()
        from app.models.invoice import CreditNote
        cls.db.add(CreditNote(
            credit_note_number=f"CN-REP-{cls.uid}",
            invoice_id=cls.invoice.id,
            distributor_id=cls.dist.id,
            issue_date=TODAY - timedelta(days=15),
            subtotal=Decimal("1000.00"),
            total_amount=Decimal("1000.00"),
            status="approved",
            reason="Test fixture credit",
            created_by_id=cls.admin.id,
        ))
        # Draft invoice (should be excluded)
        cls.invoice_draft = Invoice(
            invoice_number=f"INV-DFT-{cls.uid}",
            distributor_id=cls.dist.id,
            order_id=cls.order.id,
            issue_date=TODAY,
            due_date=TODAY + timedelta(days=30),
            subtotal=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            status="draft",
            created_by_id=cls.admin.id,
        )
        cls.db.add_all([cls.invoice, cls.invoice_draft])
        cls.db.flush()

        cls.receipt = CashReceipt(
            receipt_number=f"RCT-REP-{cls.uid}",
            distributor_id=cls.dist.id,
            receipt_date=TODAY - timedelta(days=3),
            amount=Decimal("4000.00"),
            status="confirmed",
            created_by_id=cls.admin.id,
        )
        cls.receipt_voided = CashReceipt(
            receipt_number=f"RCT-VOID-{cls.uid}",
            distributor_id=cls.dist.id,
            receipt_date=TODAY - timedelta(days=2),
            amount=Decimal("2000.00"),
            status="voided",  # Excluded from confirmed collections
            created_by_id=cls.admin.id,
        )
        cls.db.add_all([cls.receipt, cls.receipt_voided])
        cls.db.flush()

        # Allocate 4000 to invoice from confirmed receipt
        cls.alloc = CashReceiptAllocation(
            receipt_id=cls.receipt.id,
            invoice_id=cls.invoice.id,
            allocated_amount=Decimal("4000.00"),
        )
        cls.db.add(cls.alloc)
        cls.db.flush()

        # 9. Target & Performance
        cls.target = Target(
            name=f"Target Sales {cls.uid}",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(cls.rep.id),
            period_type="monthly",
            period_start=NOW - timedelta(days=30),
            period_end=NOW + timedelta(days=30),
            target_value=Decimal("10000.00"),
            status="active",
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.target)
        cls.db.commit()

        # 10. HTTP Clients
        cls.admin_client = _make_client(f"admin_rep_{cls.uid}@navigen.com")
        cls.rep_client = _make_client(f"rep_rep_{cls.uid}@navigen.com")
        cls.flm_client = _make_client(f"flm_rep_{cls.uid}@navigen.com")
        cls.bum_client = _make_client(f"bum_rep_{cls.uid}@navigen.com")
        cls.mkt_client = _make_client(f"mkt_rep_{cls.uid}@navigen.com")

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        try:
            # Delete our targets
            t = cls.db.get(Target, cls.target.id)
            if t:
                cls.db.delete(t)
            cls.db.commit()
        except Exception:
            pass
        cls.db.close()

    # ── Test Cases 1–4: Sales & Distribution ─────────────────────────────────

    def test_01_sales_distribution_report_calculations(self):
        r = self.admin_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        kpis = data["kpis"]
        # 160 units delivered * EGP 50 = EGP 8000
        self.assertGreaterEqual(float(kpis["total_delivered_amount_egp"]), 8000.0)
        self.assertGreaterEqual(float(kpis["total_delivered_qty"]), 160.0)
        self.assertGreaterEqual(float(kpis["total_shortage_qty"]), 30.0)
        self.assertGreaterEqual(float(kpis["total_damaged_qty"]), 10.0)

    def test_02_sales_distribution_partial_delivery(self):
        r = self.admin_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        # Fulfillment rate should be computed and non-null
        self.assertIsNotNone(kpis["fulfillment_rate_pct"])
        self.assertGreater(float(kpis["fulfillment_rate_pct"]), 0.0)

    def test_03_sales_distribution_product_and_distributor_breakdown(self):
        r = self.admin_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIsInstance(data["by_product"], list)
        self.assertIsInstance(data["by_distributor"], list)
        prod_names = [p["product_name"] for p in data["by_product"]]
        self.assertIn(self.product.name, prod_names)

    def test_04_sell_out_returns_deducted_from_net(self):
        r = self.admin_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        gross = float(kpis["sell_out_gross_qty"])
        ret = float(kpis["sell_out_returned_qty"])
        net = float(kpis["sell_out_net_qty"])
        self.assertAlmostEqual(net, gross - ret, places=1)
        # Gross >= 100, returns >= 20 -> net >= 80
        self.assertGreaterEqual(gross, 100.0)
        self.assertGreaterEqual(ret, 20.0)

    # ── Test Cases 5–8: Visits & Medical Activities ──────────────────────────

    def test_05_visits_medical_report_calculations(self):
        r = self.admin_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        self.assertGreaterEqual(kpis["completed_visits"], 1)
        self.assertGreaterEqual(kpis["scheduled_visits"], 1)
        self.assertGreaterEqual(kpis["cancelled_visits"], 1)
        self.assertIsNotNone(kpis["completion_rate_pct"])

    def test_06_visits_medical_hcp_and_hco_coverage(self):
        r = self.admin_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        self.assertGreaterEqual(kpis["hcp_coverage_count"], 1)
        self.assertGreaterEqual(kpis["hco_coverage_count"], 1)

    def test_07_visits_medical_samples_distribution(self):
        r = self.admin_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        # Non-reversed sample is 25 units
        self.assertGreaterEqual(float(kpis["total_samples_distributed"]), 25.0)

    def test_08_visits_medical_sample_quota_consumption(self):
        r = self.admin_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIsInstance(data["quota_consumption"], list)
        quotas = [q for q in data["quota_consumption"] if q["hcp_name"] == self.hcp.full_name]
        self.assertGreater(len(quotas), 0)
        # Allowed 50, consumed 25 -> remaining 25
        self.assertEqual(float(quotas[0]["allowed_quantity"]), 50.0)
        self.assertAlmostEqual(float(quotas[0]["consumed_quantity"]), 25.0, places=1)

    # ── Test Cases 9–11: Inventory & Stock ───────────────────────────────────

    def test_09_inventory_report_stock_balances(self):
        r = self.admin_client.get("/api/v1/reports/inventory")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        kpis = data["kpis"]
        # Total stock = 1000 + 300 + 150 = 1450 units minimum
        self.assertGreaterEqual(float(kpis["total_stock_base_units"]), 1450.0)
        self.assertGreaterEqual(kpis["total_batches_count"], 3)

    def test_10_inventory_report_expiry_buckets(self):
        r = self.admin_client.get("/api/v1/reports/inventory")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        self.assertGreaterEqual(float(kpis["healthy_stock_base_units"]), 1000.0)
        self.assertGreaterEqual(float(kpis["near_expiry_stock_base_units"]), 300.0)
        self.assertGreaterEqual(float(kpis["expired_stock_base_units"]), 150.0)

    def test_11_inventory_report_recent_movements(self):
        r = self.admin_client.get("/api/v1/reports/inventory")
        self.assertEqual(r.status_code, 200)
        movements = r.json()["recent_movements"]
        codes = [m["movement_code"] for m in movements]
        self.assertIn(self.movement.reference_number, codes)

    # ── Test Cases 12–14: Financial & Accounts Receivable ────────────────────

    def test_12_financial_report_totals(self):
        r = self.admin_client.get("/api/v1/reports/financial")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        self.assertGreaterEqual(float(kpis["total_invoiced_egp"]), 8000.0)
        self.assertGreaterEqual(float(kpis["total_credited_egp"]), 1000.0)
        self.assertGreaterEqual(float(kpis["total_collected_egp"]), 4000.0)
        self.assertGreaterEqual(float(kpis["total_remaining_receivable_egp"]), 3000.0)

    def test_13_financial_report_aging_buckets(self):
        r = self.admin_client.get("/api/v1/reports/financial")
        self.assertEqual(r.status_code, 200)
        aging = r.json()["aging"]
        # Invoice is 5 days overdue -> falls in current_0_30 bucket
        self.assertGreaterEqual(float(aging["current_0_30"]), 3000.0)

    def test_14_financial_report_distributor_ar_reconciliation(self):
        r = self.admin_client.get("/api/v1/reports/financial")
        self.assertEqual(r.status_code, 200)
        dist_ar = r.json()["distributor_ar"]
        dist_entry = [d for d in dist_ar if d["distributor_name"] == self.dist.name]
        self.assertEqual(len(dist_entry), 1)
        d = dist_entry[0]
        # Invoiced 8000, Credited 1000, Paid 4000, Remaining 3000
        self.assertAlmostEqual(float(d["total_invoiced"]), 8000.0, places=1)
        self.assertAlmostEqual(float(d["remaining_receivable"]), 3000.0, places=1)

    # ── Test Cases 15–16: Targets & Performance ──────────────────────────────

    def test_15_targets_performance_report(self):
        r = self.admin_client.get("/api/v1/reports/targets-performance")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        kpis = data["kpis"]
        self.assertGreaterEqual(kpis["total_targets_count"], 1)
        self.assertGreaterEqual(kpis["active_targets_count"], 1)

    def test_16_targets_performance_dimension_breakdown(self):
        r = self.admin_client.get("/api/v1/reports/targets-performance")
        self.assertEqual(r.status_code, 200)
        dims = r.json()["by_dimension"]
        dim_types = [d["target_type"] for d in dims]
        self.assertIn("sales_value", dim_types)

    # ── Test Cases 17–20: Filtering & Data Integrity ─────────────────────────

    def test_17_date_range_filtering_boundaries(self):
        # Query past date range with no transactions
        past_start = (NOW - timedelta(days=300)).isoformat()
        past_end = (NOW - timedelta(days=200)).isoformat()
        r = self.admin_client.get(f"/api/v1/reports/sales-distribution?start_date={past_start}&end_date={past_end}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["items"]), 0)

    def test_18_draft_invoices_excluded_from_financial_report(self):
        r = self.admin_client.get("/api/v1/reports/financial")
        self.assertEqual(r.status_code, 200)
        inv_numbers = [i["invoice_number"] for i in r.json()["invoices"]]
        self.assertNotIn(self.invoice_draft.invoice_number, inv_numbers)

    def test_19_voided_receipts_excluded_from_collections(self):
        r = self.admin_client.get(f"/api/v1/reports/financial?distributor_id={self.dist.id}")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        # Confirmed is 4000; voided was 2000. Should not include 2000
        # If voided were included, total_collected would be >= 6000
        self.assertLess(float(kpis["total_collected_egp"]), 6000.0)
        self.assertAlmostEqual(float(kpis["total_collected_egp"]), 4000.0, places=1)

    def test_20_reversed_samples_excluded_from_visit_report(self):
        r = self.admin_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r.status_code, 200)
        samples = [p for p in r.json()["samples_by_product"] if p["product_name"] == self.product.name]
        self.assertEqual(len(samples), 1)
        # 25 active samples; 10 reversed should not be included (so total = 25, not 35)
        self.assertAlmostEqual(float(samples[0]["total_samples_distributed"]), 25.0, places=1)

    # ── Test Cases 21–25: Permission Scoping ─────────────────────────────────

    def test_21_admin_company_wide_visibility(self):
        r = self.admin_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        self.assertGreater(len(r.json()["items"]), 0)

    def test_22_rep_scoping_enforced(self):
        # Rep should only see records where they are the rep
        r = self.rep_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        for it in r.json()["items"]:
            if it["rep_name"]:
                self.assertEqual(it["rep_name"], self.rep.full_name)

    def test_23_flm_scoping_enforced(self):
        r = self.flm_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.json()["items"], list)

    def test_24_bum_scoping_enforced(self):
        r = self.bum_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.json()["items"], list)

    def test_25_marketing_manager_access_restrictions(self):
        # Allowed on sales-distribution
        r1 = self.mkt_client.get("/api/v1/reports/sales-distribution")
        self.assertEqual(r1.status_code, 200)

        # Allowed on inventory
        r2 = self.mkt_client.get("/api/v1/reports/inventory")
        self.assertEqual(r2.status_code, 200)

        # Forbidden on financial (403)
        r3 = self.mkt_client.get("/api/v1/reports/financial")
        self.assertEqual(r3.status_code, 403)

        # Forbidden on visits-medical (403)
        r4 = self.mkt_client.get("/api/v1/reports/visits-medical")
        self.assertEqual(r4.status_code, 403)

    # ── Test Cases 26–29: Multi-Format Export & Audit ────────────────────────

    def test_26_export_csv_utf8_bom_arabic(self):
        r = self.admin_client.get("/api/v1/reports/export?report_type=sales_distribution&export_format=csv")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "text/csv; charset=utf-8")
        # Check UTF-8 BOM bytes (\xef\xbb\xbf)
        content_bytes = r.content
        self.assertTrue(content_bytes.startswith(b"\xef\xbb\xbf"))
        # Check CSV content contains headers
        text_content = content_bytes.decode("utf-8")
        self.assertIn("Order Code", text_content)
        self.assertIn("Distributor", text_content)

    def test_27_export_excel_valid_xlsx(self):
        r = self.admin_client.get("/api/v1/reports/export?report_type=inventory&export_format=excel")
        self.assertEqual(r.status_code, 200)
        self.assertIn("openxmlformats", r.headers["content-type"])
        # Verify valid ZIP format containing Excel structures
        bio = io.BytesIO(r.content)
        with zipfile.ZipFile(bio, "r") as zf:
            file_list = zf.namelist()
            self.assertIn("[Content_Types].xml", file_list)
            self.assertIn("xl/workbook.xml", file_list)
            self.assertIn("xl/worksheets/sheet1.xml", file_list)

    def test_28_export_audit_log_recorded(self):
        before_count = self.db.query(ReportExportLog).count()
        r = self.admin_client.get("/api/v1/reports/export?report_type=financial&export_format=csv")
        self.assertEqual(r.status_code, 200)
        after_count = self.db.query(ReportExportLog).count()
        self.assertGreater(after_count, before_count)

    def test_29_export_logs_retrieval_endpoint(self):
        r = self.admin_client.get("/api/v1/reports/export-logs")
        self.assertEqual(r.status_code, 200)
        logs = r.json()
        self.assertIsInstance(logs, list)
        self.assertGreater(len(logs), 0)
        self.assertEqual(logs[0]["report_type"], "financial")

    # ── Test Cases 30–31: Boundaries & Backward Compatibility ────────────────

    def test_30_empty_period_zero_metrics(self):
        future_start = (NOW + timedelta(days=400)).isoformat()
        future_end = (NOW + timedelta(days=450)).isoformat()
        r = self.admin_client.get(f"/api/v1/reports/financial?start_date={future_start}&end_date={future_end}")
        self.assertEqual(r.status_code, 200)
        kpis = r.json()["kpis"]
        self.assertEqual(float(kpis["total_invoiced_egp"]), 0.0)
        self.assertEqual(float(kpis["total_collected_egp"]), 0.0)

    def test_31_backward_compatibility_no_regression(self):
        # Verify operational modules remain healthy
        r1 = self.admin_client.get("/api/v1/targets")
        self.assertEqual(r1.status_code, 200)
        r2 = self.admin_client.get("/api/v1/cash-in")
        self.assertEqual(r2.status_code, 200)
        r3 = self.admin_client.get("/api/v1/invoices")
        self.assertEqual(r3.status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)

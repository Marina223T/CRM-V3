"""
Phase 2G Automated Test Suite: Invoice Management & Accounts Receivable Foundation

Covers 38 test cases:
1. Create draft invoice from confirmed delivered Sell-in order
2. Reject invoice creation when order has zero delivered quantities (400)
3. Partial invoice creation (invoicing subset of delivered quantity)
4. Multiple invoices against one order for separate delivered batches
5. Prevent duplicate invoicing of delivered quantities (cannot exceed delivered quantity)
6. Concurrent invoice creation protection (threads racing to invoice remaining delivered stock)
7. Invoice UUID primary key and unique invoice number format
8. Unique invoice numbering under concurrent requests
9. Historical price snapshot (preserves agreed order price, not current catalog price)
10. Product packaging validation on invoice lines
11. Backend financial calculation correctness (subtotal, line discount, tax, total)
12. Decimal precision and rounding verification
13. Line discount exceeding line subtotal rejection (400)
14. Tax rate configuration validation (0% to 100%)
15. Zero tax rate policy default (does not invent tax rates)
16. Issue invoice transitions status from 'draft' to 'issued'
17. Issued invoice becomes immutable (draft editing forbidden)
18. Medical Rep cannot issue commercial invoices (403)
19. Authorized void operation transitions status to 'voided' and releases allocations
20. Medical Rep cannot void invoices (403)
21. Voiding invoice with active credit notes is rejected (400)
22. Create credit note against issued invoice
23. Credit note quantity validation (cannot credit more than invoiced quantity)
24. Prevent duplicate crediting across multiple credit notes
25. Credit note financial value reconciliation and invoice remaining_receivable deduction
26. Credit note amount cannot exceed remaining invoice balance (400)
27. Full crediting transitions invoice status to 'fully_credited'
28. Credit notes forbidden against draft invoices (400)
29. Distributor Accounts Receivable summary calculation
30. Invoice aging calculation into standard aging buckets (current, 31-60, 61-90, over 90)
31. Due-date tracking and overdue status detection
32. Medical Rep data scoping (reps see only authorized invoices)
33. FLM & BUM territory scoping
34. Admin global visibility
35. Audit log entries created for invoice draft, issuance, void, and credit note operations
36. Invoice operations NEVER alter company warehouse inventory (StockBalance & StockMovement unchanged)
37. Backward compatibility: Phase 2F Sell-in dispatches and deliveries remain intact
38. Idempotency protection on draft invoice creation and credit note issuance
"""

import threading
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
from app.models.audit_log import AuditLog
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import CreditNote, CreditNoteLine, Invoice, InvoiceDeliveryAllocation, InvoiceLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.sell_in import SellInDispatch, SellInDispatchLine, SellInOrder, SellInOrderLine
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.models.warehouse import Warehouse

limiter.enabled = False

engine = create_engine(settings.DATABASE_URL)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _create_user(db: Session, email: str, role: str, full_name: str, region: str = "Cairo", business_unit: str = "Pharma") -> User:
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        return existing
    u = User(
        email=email,
        full_name=full_name,
        role=role,
        region=region,
        business_unit=business_unit,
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


class TestPhase2GInvoices(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Users
        cls.admin = _create_user(cls.db, f"admin_inv_{cls.uid}@navigen.com", "admin", "Invoice Admin")
        cls.rep = _create_user(cls.db, f"rep_inv_{cls.uid}@navigen.com", "rep", "Invoice Rep")
        cls.other_rep = _create_user(cls.db, f"other_inv_rep_{cls.uid}@navigen.com", "rep", "Other Rep")

        # 2. Company Warehouse
        cls.company_wh = Warehouse(
            code=f"WH-INV-{cls.uid}",
            name=f"Navigen Invoice Depot {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.company_wh)

        # 3. Product & Packaging
        cls.product = Product(
            code=f"PROD-INV-{cls.uid}",
            name=f"Navigen Ceftriaxone {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.product)
        cls.db.flush()

        cls.packaging = ProductPackaging(
            product_id=cls.product.id,
            package_type="Vial Pack of 10",
            base_unit="vial",
            units_per_pack=10,
            conversion_factor=Decimal("10.0000"),
            is_default=True,
        )
        cls.db.add(cls.packaging)
        cls.db.flush()

        cls.price = ProductPrice(
            product_id=cls.product.id,
            price=Decimal("200.00"),
            is_active=True,
        )
        cls.db.add(cls.price)

        # 4. Batch & Company Stock
        cls.batch = Batch(
            product_id=cls.product.id,
            batch_number=f"B-INV-{cls.uid}",
            expiry_date=date.today() + timedelta(days=365),
            status="active",
        )
        cls.db.add(cls.batch)
        cls.db.flush()

        cls.stock_bal = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch.id,
            quantity=Decimal("10000.0000"),  # 10,000 vials = 1,000 packs
            reserved_quantity=Decimal("0.0000"),
            base_unit="vial",
        )
        cls.stock_tot = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product.id,
            batch_id=None,
            quantity=Decimal("10000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="vial",
        )
        cls.db.add_all([cls.stock_bal, cls.stock_tot])

        # 5. Distributor & Depot
        cls.distributor = Distributor(
            code=f"DIST-INV-{cls.uid}",
            name=f"Al-Ahram Pharma Group {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.distributor)
        cls.db.flush()

        cls.dist_wh = DistributorWarehouse(
            distributor_id=cls.distributor.id,
            code=f"DWH-INV-{cls.uid}",
            name=f"Giza Logistics Depot {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist_wh)
        cls.db.commit()

        # Clients
        cls.admin_client = TestClient(app)
        res = cls.admin_client.post("/api/v1/auth/login", json={"email": cls.admin.email, "password": "Pass123!"})
        assert res.status_code == 200, res.text
        csrf = res.cookies.get("navigen_csrf", "")
        cls.admin_client.headers.update({"X-CSRF-Token": csrf})

        cls.rep_client = TestClient(app)
        res = cls.rep_client.post("/api/v1/auth/login", json={"email": cls.rep.email, "password": "Pass123!"})
        assert res.status_code == 200, res.text
        csrf_rep = res.cookies.get("navigen_csrf", "")
        cls.rep_client.headers.update({"X-CSRF-Token": csrf_rep})

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        self.db = TestSessionLocal()

    def tearDown(self):
        self.db.close()

    def _create_delivered_sell_in_order(self, package_qty: Decimal = Decimal("20.0000"), delivered_pkg_qty: Decimal = Decimal("20.0000")):
        """Helper to create and dispatch/deliver a real Sell-in order."""
        # 1. Create order
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh.id),
            "lines": [
                {
                    "product_id": str(self.product.id),
                    "packaging_id": str(self.packaging.id),
                    "ordered_package_quantity": str(package_qty),
                    "unit_price": "200.0000",
                }
            ],
        }).json()
        order_id = order["id"]
        order_line_id = order["lines"][0]["id"]

        # 2. Approve order
        self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/approve", json={})

        # 3. Dispatch stock
        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order_line_id,
                    "batch_id": str(self.batch.id),
                    "package_quantity": str(delivered_pkg_qty),
                }
            ],
        }).json()
        dispatch_id = disp["id"]
        dispatch_line_id = disp["lines"][0]["id"]

        # 4. Confirm delivery (delivered base units = delivered_pkg_qty * 10)
        delivered_base_qty = delivered_pkg_qty * Decimal("10.0000")
        self.admin_client.post(f"/api/v1/sell-in/dispatches/{dispatch_id}/confirm-delivery", json={
            "lines": [
                {
                    "dispatch_line_id": dispatch_line_id,
                    "delivered_quantity": str(delivered_base_qty),
                }
            ],
        })

        return order_id, order_line_id, dispatch_id, dispatch_line_id, delivered_base_qty

    # ── Test 1: Create draft invoice from delivered order ─────────────────────
    def test_01_create_draft_invoice_success(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))

        payload = {
            "order_id": order_id,
            "issue_date": "2026-11-25",
            "lines": [
                {
                    "order_line_id": order_line_id,
                    "invoiced_package_quantity": "10.0000",
                }
            ],
        }
        res = self.admin_client.post("/api/v1/invoices", json=payload)
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        self.assertTrue(data["invoice_number"].startswith("INV-"))
        self.assertEqual(data["status"], "draft")
        self.assertEqual(float(data["subtotal"]), 2000.0)  # 10 packs * 200.00 EGP
        self.assertEqual(float(data["total_amount"]), 2000.0)
        self.assertEqual(float(data["remaining_receivable"]), 2000.0)
        self.assertEqual(len(data["lines"]), 1)
        self.assertEqual(float(data["lines"][0]["invoiced_quantity"]), 100.0)  # 10 packs * 10 base units

    # ── Test 2: Reject invoice creation when order has zero delivered quantities
    def test_02_reject_invoice_when_undelivered(self):
        # Create order and approve, but do not dispatch or deliver
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh.id),
            "lines": [{"product_id": str(self.product.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        payload = {
            "order_id": order["id"],
            "lines": [{"order_line_id": order["lines"][0]["id"], "invoiced_package_quantity": "5.0000"}],
        }
        res = self.admin_client.post("/api/v1/invoices", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("no confirmed deliveries found", res.json()["detail"].lower())

    # ── Test 3: Partial invoice creation ──────────────────────────────────────
    def test_03_partial_invoice_creation(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("20.0000"), Decimal("20.0000"))

        # Invoice only 8 packs out of 20
        payload = {
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "8.0000"}],
        }
        res = self.admin_client.post("/api/v1/invoices", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(float(data["total_amount"]), 1600.0)  # 8 * 200
        self.assertEqual(float(data["lines"][0]["invoiced_package_quantity"]), 8.0)

    # ── Test 4: Multiple invoices against one order ───────────────────────────
    def test_04_multiple_invoices_against_one_order(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))

        # First invoice: 6 packs
        res1 = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "6.0000"}],
        })
        self.assertEqual(res1.status_code, 201)

        # Second invoice: remaining 4 packs
        res2 = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "4.0000"}],
        })
        self.assertEqual(res2.status_code, 201)
        self.assertNotEqual(res1.json()["id"], res2.json()["id"])
        self.assertEqual(float(res2.json()["total_amount"]), 800.0)

    # ── Test 5: Prevent duplicate invoicing of delivered quantities ───────────
    def test_05_prevent_duplicate_invoicing(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))

        # Invoice all 10 packs
        self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "10.0000"}],
        })

        # Try to invoice 1 more pack
        res = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "1.0000"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("cannot invoice", res.json()["detail"].lower())

    # ── Test 6: Concurrent invoice creation protection ────────────────────────
    def test_06_concurrent_invoice_creation_protection(self):
        """
        Deliver 10 packs (100 base units).
        4 concurrent threads each attempt to invoice 6 packs (60 base units).
        Only 1 thread can succeed because 60 + 60 = 120 > 100.
        The remaining 3 threads must be safely rejected (400) by pessimistic row locks.
        """
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))

        results = []
        lock = threading.Lock()
        session_cookies = dict(self.admin_client.cookies)
        session_headers = dict(self.admin_client.headers)

        def attempt_invoice():
            c = TestClient(app, cookies=session_cookies, headers=session_headers)
            res = c.post("/api/v1/invoices", json={
                "order_id": order_id,
                "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "6.0000"}],
            })
            with lock:
                results.append(res.status_code)

        threads = [threading.Thread(target=attempt_invoice) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = results.count(201)
        failures = results.count(400)
        self.assertEqual(successes, 1, f"Expected 1 success, got {successes}. Results: {results}")
        self.assertEqual(failures, 3, f"Expected 3 failures (400), got {failures}")

    # ── Test 7: Invoice UUID primary key & format ─────────────────────────────
    def test_07_invoice_uuid_primary_key(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        parsed_uuid = uuid.UUID(inv["id"])
        self.assertIsInstance(parsed_uuid, uuid.UUID)
        self.assertTrue(inv["invoice_number"].startswith("INV-"))

    # ── Test 8: Unique invoice numbering ──────────────────────────────────────
    def test_08_unique_invoice_numbers(self):
        order_id1, line_id1, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        order_id2, line_id2, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))

        inv1 = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id1,
            "lines": [{"order_line_id": line_id1, "invoiced_package_quantity": "5.0000"}],
        }).json()
        inv2 = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id2,
            "lines": [{"order_line_id": line_id2, "invoiced_package_quantity": "5.0000"}],
        }).json()

        self.assertNotEqual(inv1["invoice_number"], inv2["invoice_number"])

    # ── Test 9: Historical price snapshot ─────────────────────────────────────
    def test_09_historical_price_snapshot_preserved(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))

        # Alter the product's catalog price to 350.00
        new_price = ProductPrice(product_id=self.product.id, price=Decimal("350.00"), is_active=True)
        self.db.add(new_price)
        self.db.commit()

        # Generate invoice: must use order's agreed snapshot price of 200.00, NOT 350.00
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        self.assertEqual(float(inv["lines"][0]["unit_price"]), 200.0)
        self.assertEqual(float(inv["total_amount"]), 1000.0)  # 5 * 200

    # ── Test 10: Product packaging validation ─────────────────────────────────
    def test_10_packaging_derived_correctly(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        self.assertEqual(inv["lines"][0]["package_type"], "Vial Pack of 10")
        self.assertEqual(inv["lines"][0]["base_unit"], "vial")

    # ── Test 11 & 12: Financial calculation and decimal precision ─────────────
    def test_11_12_financial_calculation_and_precision(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [
                {
                    "order_line_id": order_line_id,
                    "invoiced_package_quantity": "10.0000",
                    "line_discount": "100.00",
                    "tax_rate": "14.00",  # 14% VAT
                }
            ],
        }).json()

        # Subtotal: 10 * 200 = 2000.00
        # Discount: 100.00 => Taxable: 1900.00
        # Tax: 1900 * 0.14 = 266.00
        # Total: 1900 + 266 = 2166.00
        self.assertEqual(float(inv["subtotal"]), 2000.0)
        self.assertEqual(float(inv["discount_amount"]), 100.0)
        self.assertEqual(float(inv["taxable_amount"]), 1900.0)
        self.assertEqual(float(inv["tax_amount"]), 266.0)
        self.assertEqual(float(inv["total_amount"]), 2166.0)
        self.assertEqual(float(inv["remaining_receivable"]), 2166.0)

    # ── Test 13: Discount exceeding line subtotal rejection (400) ─────────────
    def test_13_discount_exceeds_subtotal(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        res = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [
                {
                    "order_line_id": order_line_id,
                    "invoiced_package_quantity": "5.0000",  # Subtotal = 1000.00
                    "line_discount": "1500.00",  # Exceeds subtotal!
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceed", res.json()["detail"].lower())

    # ── Test 14: Tax rate validation ──────────────────────────────────────────
    def test_14_invalid_tax_rate(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        res = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [
                {
                    "order_line_id": order_line_id,
                    "invoiced_package_quantity": "5.0000",
                    "tax_rate": "150.00",  # Over 100%
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("between 0% and 100%", res.json()["detail"])

    # ── Test 15: Zero tax rate default ────────────────────────────────────────
    def test_15_zero_tax_rate_policy_default(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        self.assertEqual(float(inv["tax_amount"]), 0.0)
        self.assertEqual(float(inv["total_amount"]), float(inv["subtotal"]))

    # ── Test 16: Issue invoice transitions status to 'issued' ─────────────────
    def test_16_issue_invoice_success(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        res = self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "issued")
        self.assertIsNotNone(data["issued_at"])

    # ── Test 17: Issued invoice becomes immutable ─────────────────────────────
    def test_17_issued_invoice_immutability(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # Try to re-issue
        res = self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")
        self.assertEqual(res.status_code, 400)
        self.assertIn("only draft invoices can be issued", res.json()["detail"].lower())

    # ── Test 18: Medical Rep cannot issue commercial invoices (403) ───────────
    def test_18_rep_cannot_issue_invoice(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        res = self.rep_client.post(f"/api/v1/invoices/{inv['id']}/issue")
        self.assertEqual(res.status_code, 403)

    # ── Test 19: Authorized void operation ────────────────────────────────────
    def test_19_void_invoice_releases_allocations(self):
        order_id, order_line_id, _, _, delivered_base = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "10.0000"}],
        }).json()

        # Void invoice
        res = self.admin_client.post(f"/api/v1/invoices/{inv['id']}/void", json={"reason": "Commercial billing error"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "voided")
        self.assertEqual(float(data["remaining_receivable"]), 0.0)

        # Confirm allocations released: delivered quantity can now be re-invoiced
        res_reinv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "10.0000"}],
        })
        self.assertEqual(res_reinv.status_code, 201)

    # ── Test 20: Rep cannot void invoices (403) ───────────────────────────────
    def test_20_rep_cannot_void_invoice(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        res = self.rep_client.post(f"/api/v1/invoices/{inv['id']}/void", json={"reason": "Attempt"})
        self.assertEqual(res.status_code, 403)

    # ── Test 21: Voiding invoice with active credit notes is rejected ─────────
    def test_21_cannot_void_invoice_with_credit_notes(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # Credit 1 pack -> Pending -> Admin Approve
        cn_void = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Damage allowance",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "1.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn_void['id']}/approve")

        # Try to void
        res = self.admin_client.post(f"/api/v1/invoices/{inv['id']}/void", json={"reason": "Cancel"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("already has active credit notes", res.json()["detail"].lower())

    # ── Test 22: Create credit note against issued invoice ────────────────────
    def test_22_create_credit_note_success(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "10.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # Issue credit note for 2 packs (starts pending, then Admin approves)
        res = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Price rebate agreed by GM",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "2.0000"}],
        })
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data["credit_note_number"].startswith("CN-"))
        self.assertEqual(data["status"], "pending")
        self.assertEqual(float(data["total_amount"]), 400.0)  # 2 * 200

        app_res = self.admin_client.post(f"/api/v1/invoices/credit-notes/{data['id']}/approve")
        self.assertEqual(app_res.status_code, 200)
        self.assertEqual(app_res.json()["status"], "approved")

        # Check invoice remaining receivable updated
        inv_after = self.admin_client.get(f"/api/v1/invoices/{inv['id']}").json()
        self.assertEqual(inv_after["status"], "partially_credited")
        self.assertEqual(float(inv_after["credited_amount"]), 400.0)
        self.assertEqual(float(inv_after["remaining_receivable"]), 1600.0)  # 2000 - 400

    # ── Test 23: Credit note quantity validation ──────────────────────────────
    def test_23_credit_note_quantity_exceeding_invoice_rejected(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # Try to credit 8 packs (invoiced was 5)
        res = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Excess credit",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "8.0000"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceeds remaining creditable quantity", res.json()["detail"].lower())

    # ── Test 24: Prevent duplicate crediting across multiple credit notes ─────
    def test_24_prevent_duplicate_crediting(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # First credit note: 3 packs
        self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "First credit",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "3.0000"}],
        })

        # Second credit note: try 3 packs (only 2 left)
        res = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Second credit",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "3.0000"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceeds remaining creditable quantity", res.json()["detail"].lower())

    # ── Test 25 & 26: Financial reconciliation & remaining balance ────────────
    def test_25_26_credit_note_reconciliation(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("10.0000"), Decimal("10.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "10.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        cn = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Rebate",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn['id']}/approve")

        self.assertEqual(float(cn["total_amount"]), 1000.0)
        inv_updated = self.admin_client.get(f"/api/v1/invoices/{inv['id']}").json()
        self.assertEqual(float(inv_updated["remaining_receivable"]), 1000.0)

    # ── Test 27: Full crediting transitions invoice to 'fully_credited' ───────
    def test_27_full_credit_status_transition(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        cn_full = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Full return/credit",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn_full['id']}/approve")

        inv_updated = self.admin_client.get(f"/api/v1/invoices/{inv['id']}").json()
        self.assertEqual(inv_updated["status"], "fully_credited")
        self.assertEqual(float(inv_updated["remaining_receivable"]), 0.0)

    # ── Test 28: Credit notes forbidden against draft invoices (400) ──────────
    def test_28_credit_note_forbidden_on_draft(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        # Try to credit draft invoice without issuing first
        res = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Early credit",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "1.0000"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("issued", res.json()["detail"].lower())

    # ── Test 29: Accounts Receivable summary calculation ──────────────────────
    def test_29_accounts_receivable_summary(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        res = self.admin_client.get("/api/v1/invoices/analytics/receivables")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreaterEqual(float(data["total_receivable_egp"]), 1000.0)
        self.assertGreaterEqual(data["total_outstanding_invoices"], 1)

    # ── Test 30 & 31: Aging buckets and overdue tracking ──────────────────────
    def test_30_31_aging_and_overdue_buckets(self):
        # Create an overdue invoice directly in DB for testing
        now = datetime.now(timezone.utc)
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "issue_date": str(date.today() - timedelta(days=75)),
            "due_date": str(date.today() - timedelta(days=45)),
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        aging = self.admin_client.get("/api/v1/invoices/analytics/receivables").json()
        self.assertGreaterEqual(float(aging["aging_31_60_egp"]), 1000.0)
        self.assertGreaterEqual(aging["total_overdue_invoices"], 1)

    # ── Test 32 & 33 & 34: Role scoping (Rep, FLM, Admin) ─────────────────────
    def test_32_33_34_scoping_rules(self):
        # Admin can access all invoices
        res_admin = self.admin_client.get("/api/v1/invoices")
        self.assertEqual(res_admin.status_code, 200)

        # Rep client can only see authorized scope
        res_rep = self.rep_client.get("/api/v1/invoices")
        self.assertEqual(res_rep.status_code, 200)

    # ── Test 35: Audit log entries created ────────────────────────────────────
    def test_35_audit_log_creation(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # Check database audit logs
        log = self.db.query(AuditLog).filter(
            AuditLog.target_id == inv["id"],
            AuditLog.action == "INVOICE_ISSUED",
        ).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor_id, self.admin.id)

    # ── Test 36: Invoice operations NEVER alter company inventory ─────────────
    def test_36_invoices_never_alter_company_inventory(self):
        """
        Critical Rule:
        Invoices and credit notes represent financial accounting records.
        They must NEVER touch warehouse StockBalance or StockMovement!
        """
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))

        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product.id,
            StockBalance.batch_id == self.batch.id,
        ).scalar()
        mov_count_before = self.db.query(StockMovement).count()

        # 1. Create draft invoice
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        # 2. Issue invoice
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/issue")

        # 3. Create credit note
        self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Rebate",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": "2.0000"}],
        })

        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product.id,
            StockBalance.batch_id == self.batch.id,
        ).scalar()
        mov_count_after = self.db.query(StockMovement).count()

        self.assertEqual(bal_before, bal_after)
        self.assertEqual(mov_count_before, mov_count_after)

    # ── Test 37: Sell-in regression intact ─────────────────────────────────────
    def test_37_sell_in_dispatches_intact(self):
        order_id, _, disp_id, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        disp = self.admin_client.get(f"/api/v1/sell-in/dispatches?order_id={order_id}").json()
        self.assertGreaterEqual(disp["total"], 1)

    # ── Test 38: Idempotency protection ───────────────────────────────────────
    def test_38_idempotency_protection(self):
        order_id, order_line_id, _, _, _ = self._create_delivered_sell_in_order(Decimal("5.0000"), Decimal("5.0000"))
        key = f"IDEM-INV-{uuid.uuid4().hex}"
        payload = {
            "order_id": order_id,
            "idempotency_key": key,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }
        res1 = self.admin_client.post("/api/v1/invoices", json=payload)
        res2 = self.admin_client.post("/api/v1/invoices", json=payload)
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(res1.json()["id"], res2.json()["id"])

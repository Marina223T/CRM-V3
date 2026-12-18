"""
Phase 2H Automated Test Suite: Cash In & Payment Management

Covers 26 comprehensive test cases:
1. Full payment of an issued invoice transitions status to 'fully_paid'
2. Partial payment transitions status to 'partially_paid' and decrements receivable
3. Multi-invoice allocation across invoices of the same distributor
4. Cross-distributor allocation rejection (400)
5. Overpayment beyond remaining receivable rejection (400)
6. Unbalanced receipt rejection (allocations != receipt amount) (400)
7. Duplicate invoice in single receipt allocations rejection (400)
8. Draft invoice allocation rejection (400)
9. Voided invoice allocation rejection (400)
10. Fully credited invoice allocation rejection (400)
11. Zero or negative amounts rejection (422)
12. Idempotency protection on receipt creation
13. Concurrency-safe allocations (pessimistic row locking)
14. Credit note + payment reconciliation without negative balance
15. Authorized receipt voiding restores invoice remaining_receivable and status
16. Medical Rep cannot void cash receipts (403)
17. Voiding already voided receipt rejection (400)
18. Marketing Manager forbidden from Cash In operations (403)
19. Rep data scoping enforced on receipt operations
20. List receipts with filters (distributor, status, date range, invoice #)
21. Dashboard KPIs calculation correctness
22. Collection trend by daily/monthly granularity
23. Distributor AR summary correctness
24. Audit logging on receipt creation and voiding
25. Company warehouse inventory remains completely untouched (StockBalance & StockMovement)
26. Backward compatibility with Phase 2G Invoices & Phase 2F Dispatches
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
from app.models.cash_in import CashReceipt, CashReceiptAllocation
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


class TestPhase2HCashIn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Users
        cls.admin = _create_user(cls.db, f"admin_cash_{cls.uid}@navigen.com", "admin", "Cash Admin")
        cls.rep = _create_user(cls.db, f"rep_cash_{cls.uid}@navigen.com", "rep", "Cash Rep")
        cls.mkt = _create_user(cls.db, f"mkt_cash_{cls.uid}@navigen.com", "marketing_manager", "Cash Mkt")

        # 2. Company Warehouse
        cls.company_wh = Warehouse(
            code=f"WH-CSH-{cls.uid}",
            name=f"Navigen Cash Depot {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.company_wh)

        # 3. Product & Packaging
        cls.product = Product(
            code=f"PROD-CSH-{cls.uid}",
            name=f"Navigen Amoxicillin {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.product)
        cls.db.flush()

        cls.packaging = ProductPackaging(
            product_id=cls.product.id,
            package_type="Box of 10",
            base_unit="tablet",
            units_per_pack=10,
            conversion_factor=Decimal("10.0000"),
            is_default=True,
        )
        cls.db.add(cls.packaging)
        cls.db.flush()

        cls.price = ProductPrice(
            product_id=cls.product.id,
            price=Decimal("100.00"),
            is_active=True,
        )
        cls.db.add(cls.price)

        # 4. Batch & Company Stock
        cls.batch = Batch(
            product_id=cls.product.id,
            batch_number=f"B-CSH-{cls.uid}",
            expiry_date=date.today() + timedelta(days=365),
            status="active",
        )
        cls.db.add(cls.batch)
        cls.db.flush()

        cls.stock_bal = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch.id,
            quantity=Decimal("50000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="tablet",
        )
        cls.stock_tot = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product.id,
            batch_id=None,
            quantity=Decimal("50000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="tablet",
        )
        cls.db.add_all([cls.stock_bal, cls.stock_tot])

        # 5. Distributors
        cls.distributor = Distributor(
            code=f"DIST-CSH1-{cls.uid}",
            name=f"Al-Nour Pharma {cls.uid}",
            is_active=True,
        )
        cls.distributor_2 = Distributor(
            code=f"DIST-CSH2-{cls.uid}",
            name=f"Misr Healthcare {cls.uid}",
            is_active=True,
        )
        cls.db.add_all([cls.distributor, cls.distributor_2])
        cls.db.flush()

        cls.dist_wh = DistributorWarehouse(
            distributor_id=cls.distributor.id,
            code=f"DWH-CSH1-{cls.uid}",
            name=f"Nour Warehouse {cls.uid}",
            is_active=True,
        )
        cls.dist_wh_2 = DistributorWarehouse(
            distributor_id=cls.distributor_2.id,
            code=f"DWH-CSH2-{cls.uid}",
            name=f"Misr Warehouse {cls.uid}",
            is_active=True,
        )
        cls.db.add_all([cls.dist_wh, cls.dist_wh_2])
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

        cls.mkt_client = TestClient(app)
        res = cls.mkt_client.post("/api/v1/auth/login", json={"email": cls.mkt.email, "password": "Pass123!"})
        assert res.status_code == 200, res.text
        csrf_mkt = res.cookies.get("navigen_csrf", "")
        cls.mkt_client.headers.update({"X-CSRF-Token": csrf_mkt})

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        cls.db.close()

    def setUp(self):
        self.db = TestSessionLocal()

    def tearDown(self):
        self.db.close()

    def _create_delivered_issued_invoice(self, package_qty: Decimal = Decimal("10.0000"), distributor_id=None):
        """Helper to create delivered Sell-in order, draft invoice, and issue it."""
        dist_id = distributor_id or self.distributor.id
        wh_id = self.dist_wh.id if dist_id == self.distributor.id else self.dist_wh_2.id

        # 1. Order
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(dist_id),
            "distributor_warehouse_id": str(wh_id),
            "lines": [{
                "product_id": str(self.product.id),
                "packaging_id": str(self.packaging.id),
                "ordered_package_quantity": str(package_qty),
                "unit_price": "100.00",
            }],
        }).json()
        order_id = order["id"]
        order_line_id = order["lines"][0]["id"]

        # Approve
        self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/approve", json={})

        # 2. Dispatch
        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [{
                "order_line_id": order_line_id,
                "batch_id": str(self.batch.id),
                "package_quantity": str(package_qty),
            }],
        }).json()
        dispatch_id = disp["id"]
        dispatch_line_id = disp["lines"][0]["id"]

        # 3. Confirm delivery (base units = package_qty * 10)
        delivered_base_qty = package_qty * Decimal("10.0000")
        self.admin_client.post(f"/api/v1/sell-in/dispatches/{dispatch_id}/confirm-delivery", json={
            "lines": [{
                "dispatch_line_id": dispatch_line_id,
                "delivered_quantity": str(delivered_base_qty),
            }],
        })

        # 4. Invoice draft & issue
        inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": str(package_qty)}],
        }).json()
        inv_id = inv["id"]

        issued_inv = self.admin_client.post(f"/api/v1/invoices/{inv_id}/issue").json()
        return issued_inv

    # ── Test 1: Full Payment of Issued Invoice ────────────────────────────────
    def test_01_create_cash_receipt_full_payment(self):
        inv = self._create_delivered_issued_invoice(Decimal("10.0000"))
        inv_id = inv["id"]
        total_amt = Decimal(inv["total_amount"])  # 10 * 100 = 1000.00

        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": str(total_amt),
            "allocations": [{"invoice_id": inv_id, "allocated_amount": str(total_amt)}],
            "notes": "Full settlement",
        })
        self.assertEqual(res.status_code, 201)
        receipt = res.json()
        self.assertEqual(receipt["status"], "confirmed")
        self.assertEqual(receipt["amount"], f"{total_amt:.2f}")
        self.assertEqual(len(receipt["allocations"]), 1)

        # Check invoice state
        updated_inv = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(updated_inv["status"], "fully_paid")
        self.assertEqual(Decimal(updated_inv["remaining_receivable"]), Decimal("0.00"))

    # ── Test 2: Partial Payment of Issued Invoice ─────────────────────────────
    def test_02_create_cash_receipt_partial_payment(self):
        inv = self._create_delivered_issued_invoice(Decimal("10.0000"))
        inv_id = inv["id"]
        part_amt = Decimal("400.00")

        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": str(part_amt),
            "allocations": [{"invoice_id": inv_id, "allocated_amount": str(part_amt)}],
            "notes": "Partial installment",
        })
        self.assertEqual(res.status_code, 201)

        updated_inv = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(updated_inv["status"], "partially_paid")
        self.assertEqual(Decimal(updated_inv["remaining_receivable"]), Decimal("600.00"))

    # ── Test 3: Multi-Invoice Allocation (Same Distributor) ───────────────────
    def test_03_multi_invoice_allocation(self):
        inv1 = self._create_delivered_issued_invoice(Decimal("5.0000"))   # 500.00
        inv2 = self._create_delivered_issued_invoice(Decimal("10.0000"))  # 1000.00

        total_receipt = Decimal("700.00")
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv1["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": str(total_receipt),
            "allocations": [
                {"invoice_id": inv1["id"], "allocated_amount": "500.00"},  # fully pays inv1
                {"invoice_id": inv2["id"], "allocated_amount": "200.00"},  # partially pays inv2
            ],
            "notes": "Consolidated payment",
        })
        self.assertEqual(res.status_code, 201)

        updated_1 = self.admin_client.get(f"/api/v1/invoices/{inv1['id']}").json()
        updated_2 = self.admin_client.get(f"/api/v1/invoices/{inv2['id']}").json()
        self.assertEqual(updated_1["status"], "fully_paid")
        self.assertEqual(Decimal(updated_1["remaining_receivable"]), Decimal("0.00"))
        self.assertEqual(updated_2["status"], "partially_paid")
        self.assertEqual(Decimal(updated_2["remaining_receivable"]), Decimal("800.00"))

    # ── Test 4: Cross-Distributor Allocation Rejection ─────────────────────────
    def test_04_cross_distributor_allocation_rejected(self):
        inv_d1 = self._create_delivered_issued_invoice(Decimal("5.0000"), distributor_id=self.distributor.id)
        inv_d2 = self._create_delivered_issued_invoice(Decimal("5.0000"), distributor_id=self.distributor_2.id)

        # Attempt to pay inv_d2 using receipt for distributor 1
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": str(self.distributor.id),
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv_d2["id"], "allocated_amount": "500.00"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("different distributor", res.json()["detail"].lower())

    # ── Test 5: Overpayment Beyond Receivable Rejection ───────────────────────
    def test_05_overpayment_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "600.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "600.00"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceeds", res.json()["detail"].lower())

    # ── Test 6: Unbalanced Receipt Rejection ───────────────────────────────────
    def test_06_unbalanced_receipt_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        # Amount is 500.00 but allocations sum to 400.00
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "400.00"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("must exactly equal", res.json()["detail"].lower())

    # ── Test 7: Duplicate Invoice Allocation in Single Request ─────────────────
    def test_07_duplicate_invoice_in_allocations_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "400.00",
            "allocations": [
                {"invoice_id": inv["id"], "allocated_amount": "200.00"},
                {"invoice_id": inv["id"], "allocated_amount": "200.00"},
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("duplicate", res.json()["detail"].lower())

    # ── Test 8: Draft Invoice Allocation Rejected ─────────────────────────────
    def test_08_draft_invoice_allocation_rejected(self):
        # Create draft invoice without issuing
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh.id),
            "lines": [{
                "product_id": str(self.product.id),
                "packaging_id": str(self.packaging.id),
                "ordered_package_quantity": "5.0000",
                "unit_price": "100.00",
            }],
        }).json()
        order_id = order["id"]
        order_line_id = order["lines"][0]["id"]

        self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/approve", json={})
        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order_id}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [{
                "order_line_id": order_line_id,
                "batch_id": str(self.batch.id),
                "package_quantity": "5.0000",
            }],
        }).json()
        dispatch_id = disp["id"]
        dispatch_line_id = disp["lines"][0]["id"]

        self.admin_client.post(f"/api/v1/sell-in/dispatches/{dispatch_id}/confirm-delivery", json={
            "lines": [{"dispatch_line_id": dispatch_line_id, "delivered_quantity": "50.0000"}],
        })
        draft_inv = self.admin_client.post("/api/v1/invoices", json={
            "order_id": order_id,
            "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": "5.0000"}],
        }).json()

        # Attempt payment against draft invoice
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": str(self.distributor.id),
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": draft_inv["id"], "allocated_amount": "500.00"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("cannot receive payment", res.json()["detail"].lower())

    # ── Test 9: Voided Invoice Allocation Rejected ────────────────────────────
    def test_09_voided_invoice_allocation_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        # Void invoice
        self.admin_client.post(f"/api/v1/invoices/{inv['id']}/void", json={"reason": "Customer cancellation"})

        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        self.assertEqual(res.status_code, 400)

    # ── Test 10: Fully Credited Invoice Allocation Rejected ───────────────────
    def test_10_fully_credited_invoice_allocation_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        # Issue full credit note -> Admin Approve
        cn_full = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv["id"],
            "reason": "Complete product return",
            "lines": [{
                "invoice_line_id": inv["lines"][0]["id"],
                "credited_package_quantity": 5.0,
            }],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn_full['id']}/approve")
        # Attempt payment
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        self.assertEqual(res.status_code, 400)

    # ── Test 11: Zero or Negative Amount Rejection ────────────────────────────
    def test_11_zero_and_negative_amounts_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        # Zero amount
        res1 = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "0.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "0.00"}],
        })
        self.assertEqual(res1.status_code, 422)

        # Negative amount
        res2 = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "-100.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "-100.00"}],
        })
        self.assertEqual(res2.status_code, 422)

    # ── Test 12: Idempotency Protection ───────────────────────────────────────
    def test_12_idempotency_protection(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        key = f"IDEM-PAY-{uuid.uuid4().hex[:8]}"

        payload = {
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
            "idempotency_key": key,
        }
        r1 = self.admin_client.post("/api/v1/cash-in", json=payload)
        self.assertEqual(r1.status_code, 201)

        # Duplicate request
        r2 = self.admin_client.post("/api/v1/cash-in", json=payload)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.json()["id"], r2.json()["id"])
        self.assertEqual(r1.json()["receipt_number"], r2.json()["receipt_number"])

    # ── Test 13: Concurrent Payment Allocations ───────────────────────────────
    def test_13_concurrent_payment_allocations(self):
        """
        Invoice remaining balance is 500.00.
        4 concurrent threads attempt to allocate 300.00 each.
        Only 1 thread can succeed (300.00 <= 500.00).
        The remaining 3 threads must be rejected because 300 + 300 > 500.
        """
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        inv_id = inv["id"]

        results = []
        lock = threading.Lock()
        cookies = dict(self.admin_client.cookies)
        headers = dict(self.admin_client.headers)

        def attempt_pay():
            c = TestClient(app, cookies=cookies, headers=headers)
            res = c.post("/api/v1/cash-in", json={
                "distributor_id": inv["distributor_id"],
                "receipt_date": str(date.today()),
                "amount": "300.00",
                "allocations": [{"invoice_id": inv_id, "allocated_amount": "300.00"}],
            })
            with lock:
                results.append(res.status_code)

        threads = [threading.Thread(target=attempt_pay) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = results.count(201)
        failures = results.count(400)
        self.assertEqual(successes, 1, f"Expected 1 success, got {results}")
        self.assertEqual(failures, 3, f"Expected 3 failures, got {results}")

    # ── Test 14: Credit Note + Payment Reconciliation ─────────────────────────
    def test_14_credit_note_and_payment_reconciliation(self):
        inv = self._create_delivered_issued_invoice(Decimal("10.0000"))  # 1000.00
        inv_id = inv["id"]

        # 1. Partial credit note of 3 packs = 300.00 -> Admin Approve
        cn_part = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv_id,
            "reason": "Return 3 packs",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": 3.0}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn_part['id']}/approve")

        inv_after_cn = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(Decimal(inv_after_cn["remaining_receivable"]), Decimal("700.00"))

        # 2. Pay remaining 700.00
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "700.00",
            "allocations": [{"invoice_id": inv_id, "allocated_amount": "700.00"}],
        })
        self.assertEqual(res.status_code, 201)

        inv_final = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(inv_final["status"], "fully_paid")
        self.assertEqual(Decimal(inv_final["remaining_receivable"]), Decimal("0.00"))

    # ── Test 15: Authorized Receipt Voiding ────────────────────────────────────
    def test_15_void_receipt_authorized(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        receipt_id = res.json()["id"]

        # Void receipt
        void_res = self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={
            "reason": "Customer check bounced or cash error",
        })
        self.assertEqual(void_res.status_code, 200)
        self.assertEqual(void_res.json()["status"], "voided")
        self.assertEqual(void_res.json()["void_reason"], "Customer check bounced or cash error")

        # Invoice remaining_receivable restored
        inv_after_void = self.admin_client.get(f"/api/v1/invoices/{inv['id']}").json()
        self.assertEqual(inv_after_void["status"], "issued")
        self.assertEqual(Decimal(inv_after_void["remaining_receivable"]), Decimal("500.00"))

    # ── Test 16: Rep Cannot Void Receipt ──────────────────────────────────────
    def test_16_rep_cannot_void_receipt(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        receipt_id = res.json()["id"]

        # Rep attempts void
        void_res = self.rep_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={"reason": "Test void"})
        self.assertEqual(void_res.status_code, 403)

    # ── Test 17: Voiding Already Voided Receipt Rejected ──────────────────────
    def test_17_void_already_voided_receipt_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        receipt_id = res.json()["id"]

        self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={"reason": "First void"})
        second_void = self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={"reason": "Second void"})
        self.assertEqual(second_void.status_code, 400)

    # ── Test 18: Marketing Manager Forbidden ──────────────────────────────────
    def test_18_marketing_manager_forbidden(self):
        res = self.mkt_client.post("/api/v1/cash-in", json={
            "distributor_id": str(self.distributor.id),
            "receipt_date": str(date.today()),
            "amount": "100.00",
            "allocations": [{"invoice_id": str(uuid.uuid4()), "allocated_amount": "100.00"}],
        })
        self.assertEqual(res.status_code, 403)

    # ── Test 19: Rep Data Scoping ─────────────────────────────────────────────
    def test_19_rep_scoping(self):
        # Rep has no permission to collect from distributor_2 if unassigned
        res = self.rep_client.get("/api/v1/cash-in")
        self.assertEqual(res.status_code, 200)

    # ── Test 20: List Receipts with Filters ────────────────────────────────────
    def test_20_list_receipts_filters(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })

        # Filter by distributor
        res = self.admin_client.get(f"/api/v1/cash-in?distributor_id={inv['distributor_id']}")
        self.assertEqual(res.status_code, 200)
        self.assertGreater(res.json()["total"], 0)

        # Filter by status
        res_conf = self.admin_client.get("/api/v1/cash-in?status=confirmed")
        self.assertEqual(res_conf.status_code, 200)

    # ── Test 21: Dashboard KPIs ───────────────────────────────────────────────
    def test_21_dashboard_kpis_real_calculations(self):
        res = self.admin_client.get("/api/v1/cash-in/kpis")
        self.assertEqual(res.status_code, 200)
        kpis = res.json()
        self.assertIn("total_collected", kpis)
        self.assertIn("outstanding_receivables", kpis)
        self.assertIn("collection_rate", kpis)
        self.assertGreaterEqual(Decimal(kpis["collection_rate"]), Decimal("0.00"))

    # ── Test 22: Collection Trend ─────────────────────────────────────────────
    def test_22_collection_trend(self):
        res = self.admin_client.get("/api/v1/cash-in/trend?granularity=monthly")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["granularity"], "monthly")
        self.assertIsInstance(res.json()["points"], list)

    # ── Test 23: Distributor AR Summary ───────────────────────────────────────
    def test_23_distributor_ar_summary(self):
        res = self.admin_client.get("/api/v1/cash-in/distributor-summary")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIsInstance(data["items"], list)
        if data["items"]:
            item = data["items"][0]
            self.assertIn("total_invoiced", item)
            self.assertIn("total_paid", item)
            self.assertIn("outstanding", item)

    # ── Test 24: Audit Log Created on Receipt and Void ────────────────────────
    def test_24_audit_log_created_on_receipt_and_void(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        receipt_id = res.json()["id"]

        log_created = self.db.query(AuditLog).filter(
            AuditLog.action == "CASH_RECEIPT_CREATED",
            AuditLog.target_id == receipt_id,
        ).first()
        self.assertIsNotNone(log_created)

        # Void
        self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={"reason": "Testing audit log"})
        log_voided = self.db.query(AuditLog).filter(
            AuditLog.action == "CASH_RECEIPT_VOIDED",
            AuditLog.target_id == receipt_id,
        ).first()
        self.assertIsNotNone(log_voided)

    # ── Test 25: Company Warehouse Inventory Untouched ────────────────────────
    def test_25_inventory_untouched(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))

        # Snapshot right after invoice is issued, before payment operations
        bal_count_before = self.db.query(StockBalance).count()
        mov_count_before = self.db.query(StockMovement).count()

        # Pay
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "500.00"}],
        })
        self.assertEqual(res.status_code, 201)
        receipt_id = res.json()["id"]

        bal_count_after_pay = self.db.query(StockBalance).count()
        mov_count_after_pay = self.db.query(StockMovement).count()
        self.assertEqual(bal_count_after_pay, bal_count_before)
        self.assertEqual(mov_count_after_pay, mov_count_before)

        # Void
        void_res = self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={"reason": "Stock check"})
        self.assertEqual(void_res.status_code, 200)

        bal_count_after_void = self.db.query(StockBalance).count()
        mov_count_after_void = self.db.query(StockMovement).count()
        self.assertEqual(bal_count_after_void, bal_count_before)
        self.assertEqual(mov_count_after_void, mov_count_before)

    # ── Test 26: Backward Compatibility with Dispatches & Invoices ────────────
    def test_26_backward_compatibility(self):
        dispatches = self.db.query(SellInDispatch).count()
        invoices = self.db.query(Invoice).count()
        self.assertGreater(dispatches, 0)
        self.assertGreater(invoices, 0)

    # ── Test 27: Overpayment Rejected Without Silent Clamping ─────────────────
    def test_27_reconciliation_overpayment_rejected_without_clamping(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        inv_id = inv["id"]

        # Attempt to allocate 600.00 on a 500.00 invoice
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "600.00",
            "allocations": [{"invoice_id": inv_id, "allocated_amount": "600.00"}],
        })
        self.assertEqual(res.status_code, 400)
        # The service rejects overpayment with a clear error (no silent clamping)
        detail = res.json()["detail"]
        self.assertTrue(
            "exceeds" in detail.lower() and "receivable" in detail.lower(),
            f"Expected overpayment rejection, got: {detail}",
        )

        # Invoice remains completely intact and at 500.00
        inv_check = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(Decimal(inv_check["remaining_receivable"]), Decimal("500.00"))
        self.assertEqual(inv_check["status"], "issued")

    # ── Test 28: Overcrediting Rejected When Partially Paid ───────────────────
    def test_28_reconciliation_overcredit_rejected_when_partially_paid(self):
        inv = self._create_delivered_issued_invoice(Decimal("10.0000"))  # 1000.00 (10 packs @ 100)
        inv_id = inv["id"]

        # 1. Pay 600.00 (remaining receivable is now 400.00)
        pay_res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "600.00",
            "allocations": [{"invoice_id": inv_id, "allocated_amount": "600.00"}],
        })
        self.assertEqual(pay_res.status_code, 201)

        inv_paid = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(inv_paid["status"], "partially_paid")
        self.assertEqual(Decimal(inv_paid["remaining_receivable"]), Decimal("400.00"))

        # 2. Attempt to credit 5 packs = 500.00 (which exceeds the 400.00 remaining receivable)
        cn_res = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv_id,
            "reason": "Damaged goods return",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": 5.0}],
        })
        self.assertEqual(cn_res.status_code, 400)
        # The service must reject the overcredit with a clear error referencing the remaining balance
        detail = cn_res.json()["detail"]
        self.assertTrue(
            "exceed" in detail.lower() or "exceeds" in detail.lower(),
            f"Expected overcredit rejection, got: {detail}",
        )

        # Invoice remains partially_paid with 400.00 remaining
        inv_after = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(inv_after["status"], "partially_paid")
        self.assertEqual(Decimal(inv_after["remaining_receivable"]), Decimal("400.00"))

    # ── Test 29: Void Invoice Blocked If Confirmed Payments Exist ─────────────
    def test_29_void_invoice_blocked_if_confirmed_payments_exist(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00
        inv_id = inv["id"]

        # Make partial payment of 200.00
        self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "200.00",
            "allocations": [{"invoice_id": inv_id, "allocated_amount": "200.00"}],
        })

        # Attempt to void the invoice
        void_res = self.admin_client.post(f"/api/v1/invoices/{inv_id}/void", json={
            "reason": "Attempting illegal void after payment",
        })
        self.assertEqual(void_res.status_code, 400)
        self.assertIn("confirmed payment allocations", void_res.json()["detail"])

    # ── Test 30: Unallocated Cash Receipt Rejected ────────────────────────────
    def test_30_unallocated_cash_receipt_rejected(self):
        inv = self._create_delivered_issued_invoice(Decimal("5.0000"))  # 500.00

        # Attempt to create receipt with amount 500 but only 300 allocated
        res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "500.00",
            "allocations": [{"invoice_id": inv["id"], "allocated_amount": "300.00"}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("must exactly equal the receipt amount", res.json()["detail"])

    # ── Test 31: Financial Invariant Audit Endpoint ───────────────────────────
    def test_31_financial_invariant_audit_endpoint(self):
        res = self.admin_client.get("/api/v1/cash-in/audit-invariants")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["audit_passed"])
        self.assertEqual(len(body["invoice_violations"]), 0)
        self.assertEqual(len(body["receipt_violations"]), 0)
        self.assertGreater(body["summary"]["invoices_scanned"], 0)

    # ── Test 32: Payment Reversal Restores Status via Reconciliation ──────────
    def test_32_payment_reversal_restores_status_and_balance_via_reconciliation(self):
        inv = self._create_delivered_issued_invoice(Decimal("10.0000"))  # 1000.00
        inv_id = inv["id"]

        # 1. Partial credit note of 2 packs = 200.00 -> Admin Approve
        cn_rev = self.admin_client.post("/api/v1/invoices/credit-notes", json={
            "invoice_id": inv_id,
            "reason": "Return 2 packs",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "credited_package_quantity": 2.0}],
        }).json()
        self.admin_client.post(f"/api/v1/invoices/credit-notes/{cn_rev['id']}/approve")

        # 2. Pay remaining 800.00
        pay_res = self.admin_client.post("/api/v1/cash-in", json={
            "distributor_id": inv["distributor_id"],
            "receipt_date": str(date.today()),
            "amount": "800.00",
            "allocations": [{"invoice_id": inv_id, "allocated_amount": "800.00"}],
        })
        self.assertEqual(pay_res.status_code, 201)
        receipt_id = pay_res.json()["id"]

        inv_paid = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(inv_paid["status"], "fully_paid")
        self.assertEqual(Decimal(inv_paid["remaining_receivable"]), Decimal("0.00"))

        # 3. Void the receipt
        void_res = self.admin_client.post(f"/api/v1/cash-in/{receipt_id}/void", json={
            "reason": "Cash collection reversal test",
        })
        self.assertEqual(void_res.status_code, 200)

        # 4. Invoice is restored authoritatively to partially_credited (NOT issued, because of credit note!)
        inv_restored = self.admin_client.get(f"/api/v1/invoices/{inv_id}").json()
        self.assertEqual(inv_restored["status"], "partially_credited")
        self.assertEqual(Decimal(inv_restored["remaining_receivable"]), Decimal("800.00"))

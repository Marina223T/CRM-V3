"""
Phase 2F Automated Test Suite: Sell-In Management & Primary Sales Operations

Covers 37 test cases:
1. Create sales order successfully with calculated totals
2. Multi-product order creation with line totals and subtotal
3. Invalid distributor rejection (404)
4. Inactive distributor rejection (400)
5. Destination warehouse not belonging to distributor rejection (400)
6. Invalid product rejection (404)
7. Packaging not belonging to product rejection (400)
8. Non-positive ordered quantity rejection (400)
9. Negative selling price rejection (400)
10. Percentage discount exceeding 100 rejection (400)
11. Fixed discount exceeding subtotal rejection (400)
12. Backend total calculation correctness with discounts
13. Order creation does NOT alter company stock balance
14. Approve order by admin/manager transitions status to 'approved'
15. Order approval does NOT alter company stock balance
16. Rep cannot approve sales order (403)
17. Reject sales order by authorized user with reason
18. Rep cannot reject sales order (403)
19. Cancel pending order with reason
20. Cannot cancel dispatched order directly (400)
21. Physical dispatch from authorized company warehouse deducts StockBalance
22. Dispatch creates immutable StockMovement record in inventory ledger
23. Dispatch from inactive or invalid warehouse rejection (400)
24. Insufficient stock in company warehouse rejection (400)
25. Expired batch dispatch rejection (400)
26. Multi-batch dispatch for single order
27. Atomic rollback when one line fails during multi-line dispatch
28. Partial dispatch transitions order status to 'partially_dispatched'
29. Dispatch quantity cannot exceed remaining ordered quantity (400)
30. Delivery confirmation records delivered intact quantities
31. Delivery confirmation does NOT deduct company stock a second time
32. Shortage and damaged quantities recorded during delivery confirmation
33. Full delivery transitions order status to 'fulfilled'
34. Idempotency protection on order creation
35. Idempotency protection on stock dispatch
36. Rep isolation: Rep can only create orders for themselves (403)
37. Concurrency protection: concurrent dispatches cannot over-allocate stock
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
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.sell_in import SellInDispatch, SellInDispatchLine, SellInOrder, SellInOrderLine
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.territory import Territory
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment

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


class TestPhase2FSellIn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Admin user
        cls.admin = _create_user(cls.db, f"admin_si_{cls.uid}@navigen.com", "admin", "SellIn Admin")

        # 2. Rep user
        cls.rep = _create_user(cls.db, f"rep_si_{cls.uid}@navigen.com", "rep", "SellIn Rep")

        # 3. Another rep user
        cls.other_rep = _create_user(cls.db, f"other_rep_{cls.uid}@navigen.com", "rep", "Other Rep")

        cls.db.flush()

        # 4. Company Warehouse
        cls.company_wh = Warehouse(
            code=f"WH-SI-{cls.uid}",
            name=f"Navigen Main Depot {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.company_wh)

        # 5. Products & Packaging
        cls.product1 = Product(
            code=f"PROD-SI1-{cls.uid}",
            name=f"Navigen Amoxicillin {cls.uid}",
            is_active=True,
        )
        cls.product2 = Product(
            code=f"PROD-SI2-{cls.uid}",
            name=f"Navigen Ibuprofen {cls.uid}",
            is_active=True,
        )
        cls.inactive_product = Product(
            code=f"PROD-INACT-{cls.uid}",
            name=f"Inactive Med {cls.uid}",
            is_active=False,
        )
        cls.db.add_all([cls.product1, cls.product2, cls.inactive_product])
        cls.db.flush()

        cls.pkg1 = ProductPackaging(
            product_id=cls.product1.id,
            package_type="Box of 20",
            base_unit="capsule",
            units_per_pack=20,
            conversion_factor=Decimal("20.0000"),
            is_default=True,
        )
        cls.pkg2 = ProductPackaging(
            product_id=cls.product2.id,
            package_type="Strip of 10",
            base_unit="tablet",
            units_per_pack=10,
            conversion_factor=Decimal("10.0000"),
            is_default=True,
        )
        cls.db.add_all([cls.pkg1, cls.pkg2])
        cls.db.flush()

        # Prices
        cls.price1 = ProductPrice(
            product_id=cls.product1.id,
            price=Decimal("150.00"),
            is_active=True,
        )
        cls.db.add(cls.price1)

        # 6. Batches for product 1
        cls.batch_valid1 = Batch(
            product_id=cls.product1.id,
            batch_number=f"B-VAL1-{cls.uid}",
            expiry_date=date.today() + timedelta(days=365),
            status="active",
        )
        cls.batch_valid2 = Batch(
            product_id=cls.product1.id,
            batch_number=f"B-VAL2-{cls.uid}",
            expiry_date=date.today() + timedelta(days=400),
            status="active",
        )
        cls.batch_expired = Batch(
            product_id=cls.product1.id,
            batch_number=f"B-EXP-{cls.uid}",
            expiry_date=date.today() - timedelta(days=30),
            status="active",
        )
        cls.db.add_all([cls.batch_valid1, cls.batch_valid2, cls.batch_expired])
        cls.db.flush()

        # Seed initial company stock
        cls.stock_bal1 = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product1.id,
            batch_id=cls.batch_valid1.id,
            quantity=Decimal("5000.0000"),  # 5000 capsules = 250 boxes
            reserved_quantity=Decimal("0.0000"),
            base_unit="capsule",
        )
        cls.stock_bal2 = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product1.id,
            batch_id=cls.batch_valid2.id,
            quantity=Decimal("2000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="capsule",
        )
        cls.stock_bal_exp = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product1.id,
            batch_id=cls.batch_expired.id,
            quantity=Decimal("1000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="capsule",
        )
        cls.stock_bal_tot = StockBalance(
            warehouse_id=cls.company_wh.id,
            product_id=cls.product1.id,
            batch_id=None,
            quantity=Decimal("8000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="capsule",
        )
        cls.db.add_all([cls.stock_bal1, cls.stock_bal2, cls.stock_bal_exp, cls.stock_bal_tot])

        # 7. Distributors & Warehouses
        cls.distributor = Distributor(
            code=f"DIST-SI-{cls.uid}",
            name=f"Pharma Distribution Group {cls.uid}",
            is_active=True,
        )
        cls.inactive_distributor = Distributor(
            code=f"DIST-INACT-{cls.uid}",
            name=f"Inactive Stockist {cls.uid}",
            is_active=False,
        )
        cls.db.add_all([cls.distributor, cls.inactive_distributor])
        cls.db.flush()

        cls.dist_wh1 = DistributorWarehouse(
            distributor_id=cls.distributor.id,
            code=f"DWH-1-{cls.uid}",
            name=f"Central Cairo Depot {cls.uid}",
            is_active=True,
        )
        cls.dist_wh2 = DistributorWarehouse(
            distributor_id=cls.distributor.id,
            code=f"DWH-2-{cls.uid}",
            name=f"Alexandria Depot {cls.uid}",
            is_active=True,
        )
        cls.db.add_all([cls.dist_wh1, cls.dist_wh2])
        cls.db.commit()

        # Login clients
        cls.admin_client = TestClient(app)
        res = cls.admin_client.post("/api/v1/auth/login", json={
            "email": cls.admin.email, "password": "Pass123!"
        })
        assert res.status_code == 200, res.text
        csrf = res.cookies.get("navigen_csrf", "")
        cls.admin_client.headers.update({"X-CSRF-Token": csrf})

        cls.rep_client = TestClient(app)
        res = cls.rep_client.post("/api/v1/auth/login", json={
            "email": cls.rep.email, "password": "Pass123!"
        })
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

    # ── Test 1: Create sales order successfully with calculated totals ────────
    def test_01_create_sales_order_success(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "order_date": "2026-11-20",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "packaging_id": str(self.pkg1.id),
                    "ordered_package_quantity": "10.0000",
                    "unit_price": "150.0000",
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        self.assertTrue(data["order_code"].startswith("SO-"))
        self.assertEqual(data["status"], "pending")
        self.assertEqual(float(data["subtotal"]), 1500.0)
        self.assertEqual(float(data["total_amount"]), 1500.0)
        self.assertEqual(len(data["lines"]), 1)
        self.assertEqual(float(data["lines"][0]["ordered_package_quantity"]), 10.0)
        self.assertEqual(float(data["lines"][0]["ordered_quantity"]), 200.0)  # 10 packs * 20 base units

    # ── Test 2: Multi-product order creation ──────────────────────────────────
    def test_02_create_multi_product_order(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "packaging_id": str(self.pkg1.id),
                    "ordered_package_quantity": "5.0000",
                    "unit_price": "100.0000",
                },
                {
                    "product_id": str(self.product2.id),
                    "packaging_id": str(self.pkg2.id),
                    "ordered_package_quantity": "20.0000",
                    "unit_price": "50.0000",
                },
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 201, res.text)
        data = res.json()
        # 5 * 100 = 500, 20 * 50 = 1000 => subtotal 1500
        self.assertEqual(float(data["subtotal"]), 1500.0)
        self.assertEqual(len(data["lines"]), 2)

    # ── Test 3: Invalid distributor rejection (404) ───────────────────────────
    def test_03_invalid_distributor_rejection(self):
        payload = {
            "distributor_id": str(uuid.uuid4()),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 404)
        self.assertIn("Distributor not found", res.json()["detail"])

    # ── Test 4: Inactive distributor rejection (400) ──────────────────────────
    def test_04_inactive_distributor_rejection(self):
        wh = DistributorWarehouse(
            distributor_id=self.inactive_distributor.id,
            code=f"INACT-WH-{uuid.uuid4().hex[:4]}",
            name="Inactive Depot",
            is_active=True,
        )
        self.db.add(wh)
        self.db.commit()

        payload = {
            "distributor_id": str(self.inactive_distributor.id),
            "distributor_warehouse_id": str(wh.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("inactive", res.json()["detail"].lower())

    # ── Test 5: Destination warehouse not belonging to distributor ────────────
    def test_05_warehouse_ownership_mismatch(self):
        other_dist = Distributor(code=f"DIST-OTH-{uuid.uuid4().hex[:4]}", name="Other Dist", is_active=True)
        self.db.add(other_dist)
        self.db.flush()
        other_wh = DistributorWarehouse(distributor_id=other_dist.id, code="WH-O", name="Other WH", is_active=True)
        self.db.add(other_wh)
        self.db.commit()

        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(other_wh.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("belongs to another distributor", res.json()["detail"].lower())

    # ── Test 6: Invalid product rejection (404) ───────────────────────────────
    def test_06_invalid_product_rejection(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(uuid.uuid4()), "ordered_package_quantity": "5.0000"}],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 404)

    # ── Test 7: Packaging mismatch rejection (400) ────────────────────────────
    def test_07_packaging_product_mismatch(self):
        # pkg2 belongs to product2, but we pass product1
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "packaging_id": str(self.pkg2.id),
                    "ordered_package_quantity": "5.0000",
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("Packaging is invalid", res.json()["detail"])

    # ── Test 8: Non-positive quantity rejection (422/400) ──────────────────────
    def test_08_non_positive_quantity_rejection(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "0.0000"}],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 422)

    # ── Test 9: Negative selling price rejection (422/400) ────────────────────
    def test_09_negative_price_rejection(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "ordered_package_quantity": "5.0000",
                    "unit_price": "-10.0000",
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 422)

    # ── Test 10: Percentage discount > 100 rejection (400) ────────────────────
    def test_10_invalid_percentage_discount(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "discount_type": "percentage",
            "discount_value": "150.00",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "ordered_package_quantity": "5.0000",
                    "unit_price": "100.0000",
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("between 0 and 100", res.json()["detail"])

    # ── Test 11: Fixed discount exceeding subtotal rejection (400) ────────────
    def test_11_fixed_discount_exceeds_subtotal(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "discount_type": "fixed",
            "discount_value": "1000.00",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "ordered_package_quantity": "5.0000",
                    "unit_price": "100.0000",  # Subtotal = 500
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceed", res.json()["detail"].lower())

    # ── Test 12: Backend calculation correctness with discount ────────────────
    def test_12_backend_calculation_with_discount(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "discount_type": "percentage",
            "discount_value": "10.00",  # 10%
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "ordered_package_quantity": "10.0000",
                    "unit_price": "200.0000",  # Subtotal = 2000
                }
            ],
        }
        res = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(float(data["subtotal"]), 2000.0)
        self.assertEqual(float(data["discount_amount"]), 200.0)
        self.assertEqual(float(data["total_amount"]), 1800.0)

    # ── Test 13: Order creation does NOT alter company stock balance ──────────
    def test_13_order_creation_never_alters_inventory(self):
        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()

        self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "20.0000"}],
        })

        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()
        self.assertEqual(bal_before, bal_after)

    # ── Test 14: Approve order transitions status to 'approved' ───────────────
    def test_14_approve_order_success(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={"notes": "Approved by GM"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "approved")
        self.assertIsNotNone(data["approved_at"])

    # ── Test 15: Order approval does NOT alter company stock balance ──────────
    def test_15_order_approval_never_alters_inventory(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "10.0000"}],
        }).json()

        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()

        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()
        self.assertEqual(bal_before, bal_after)

    # ── Test 16: Rep cannot approve sales order (403) ─────────────────────────
    def test_16_rep_cannot_approve_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()

        res = self.rep_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})
        self.assertEqual(res.status_code, 403)

    # ── Test 17: Reject sales order with reason ───────────────────────────────
    def test_17_reject_sales_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/reject", json={"reason": "Credit limit exceeded"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "rejected")
        self.assertEqual(data["rejection_reason"], "Credit limit exceeded")

    # ── Test 18: Rep cannot reject sales order (403) ──────────────────────────
    def test_18_rep_cannot_reject_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()

        res = self.rep_client.post(f"/api/v1/sell-in/orders/{order['id']}/reject", json={"reason": "Attempt"})
        self.assertEqual(res.status_code, 403)

    # ── Test 19: Cancel pending order with reason ─────────────────────────────
    def test_19_cancel_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/cancel", json={"reason": "Customer changed mind"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "cancelled")

    # ── Test 20: Cannot cancel dispatched order directly (400) ────────────────
    def test_20_cannot_cancel_dispatched_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "2.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        # Dispatch
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "2.0000",
                }
            ],
        })

        # Try to cancel
        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/cancel", json={"reason": "Late cancel"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("cannot be cancelled", res.json()["detail"].lower())

    # ── Test 21 & 22: Physical dispatch deducts StockBalance & creates StockMovement
    def test_21_22_physical_dispatch_deducts_stock_and_creates_movement(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "packaging_id": str(self.pkg1.id),
                    "ordered_package_quantity": "5.0000",  # 5 packs * 20 = 100 capsules
                }
            ],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 201, res.text)
        disp_data = res.json()
        self.assertTrue(disp_data["dispatch_code"].startswith("DSP-"))

        # Check stock balance deducted exactly by 100
        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()
        self.assertEqual(bal_before - bal_after, Decimal("100.0000"))

        # Check immutable StockMovement record created
        mov = self.db.query(StockMovement).filter(
            StockMovement.reference_number == f"DSP-{disp_data['dispatch_code']}"
        ).first()
        self.assertIsNotNone(mov)
        self.assertEqual(mov.movement_type, "issue")
        self.assertEqual(mov.quantity, Decimal("-100.0000"))
        self.assertEqual(mov.source_warehouse_id, self.company_wh.id)

    # ── Test 23: Dispatch from inactive warehouse rejection (400) ─────────────
    def test_23_dispatch_from_inactive_warehouse(self):
        inact_wh = Warehouse(
            code=f"WH-INACT-{uuid.uuid4().hex[:4]}",
            name="Inactive WH",
            status="inactive",
            is_active=False,
            manager_id=self.admin.id,
        )
        self.db.add(inact_wh)
        self.db.commit()

        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(inact_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("inactive", res.json()["detail"].lower())

    # ── Test 24: Insufficient stock rejection (400) ───────────────────────────
    def test_24_insufficient_stock_rejection(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "50000.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "50000.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("insufficient stock", res.json()["detail"].lower())

    # ── Test 25: Expired batch dispatch rejection (400) ───────────────────────
    def test_25_expired_batch_rejection(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_expired.id),
                    "package_quantity": "5.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("expired", res.json()["detail"].lower())

    # ── Test 26: Multi-batch dispatch for single order ────────────────────────
    def test_26_multi_batch_dispatch(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "10.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "6.0000",
                },
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid2.id),
                    "package_quantity": "4.0000",
                },
            ],
        })
        self.assertEqual(res.status_code, 201)
        self.assertEqual(len(res.json()["lines"]), 2)

    # ── Test 27: Atomic rollback when one line fails during multi-line dispatch
    def test_27_atomic_multi_line_dispatch_rollback(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [
                {"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"},
                {"product_id": str(self.product2.id), "ordered_package_quantity": "5.0000"},
            ],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()

        # Line 1 is valid, but Line 2 has invalid batch
        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                },
                {
                    "order_line_id": order["lines"][1]["id"],
                    "batch_id": str(uuid.uuid4()),  # Invalid!
                    "package_quantity": "5.0000",
                },
            ],
        })
        self.assertEqual(res.status_code, 400)

        # Confirm line 1 stock was NOT deducted (rolled back)
        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()
        self.assertEqual(bal_before, bal_after)

    # ── Test 28: Partial dispatch transitions order status to 'partially_dispatched'
    def test_28_partial_dispatch(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "10.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "4.0000",
                }
            ],
        })

        updated = self.admin_client.get(f"/api/v1/sell-in/orders/{order['id']}").json()
        self.assertEqual(updated["status"], "partially_dispatched")
        self.assertEqual(float(updated["lines"][0]["dispatched_quantity"]), 80.0)  # 4 * 20 base units
        self.assertEqual(float(updated["lines"][0]["remaining_dispatch_quantity"]), 120.0)  # 6 * 20 base units remaining

    # ── Test 29: Dispatch quantity cannot exceed remaining ordered quantity ───
    def test_29_dispatch_exceeding_order_quantity_rejected(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        res = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "10.0000",  # Exceeds 5!
                }
            ],
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("exceeds remaining ordered quantity", res.json()["detail"].lower())

    # ── Test 30: Delivery confirmation records delivered intact quantities ────
    def test_30_delivery_confirmation_success(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        }).json()

        res = self.admin_client.post(f"/api/v1/sell-in/dispatches/{disp['id']}/confirm-delivery", json={
            "notes": "Delivered to warehouse manager",
            "lines": [
                {
                    "dispatch_line_id": disp["lines"][0]["id"],
                    "delivered_quantity": "100.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "delivered")
        self.assertEqual(float(data["lines"][0]["delivered_quantity"]), 100.0)

    # ── Test 31: Delivery confirmation does NOT deduct company stock twice ────
    def test_31_delivery_confirmation_never_deducts_stock(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "2.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "2.0000",
                }
            ],
        }).json()

        self.db.expire_all()
        bal_before = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()

        # Confirm delivery
        self.admin_client.post(f"/api/v1/sell-in/dispatches/{disp['id']}/confirm-delivery", json={
            "lines": [{"dispatch_line_id": disp["lines"][0]["id"], "delivered_quantity": "40.0000"}],
        })

        self.db.expire_all()
        bal_after = self.db.query(StockBalance.quantity).filter(
            StockBalance.warehouse_id == self.company_wh.id,
            StockBalance.product_id == self.product1.id,
            StockBalance.batch_id == self.batch_valid1.id,
        ).scalar()
        self.assertEqual(bal_before, bal_after)

    # ── Test 32: Shortage and damaged quantities recorded during delivery ─────
    def test_32_shortage_and_damaged_delivery(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],  # 100 units
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        }).json()

        # Deliver 80 intact, 10 short, 10 damaged
        res = self.admin_client.post(f"/api/v1/sell-in/dispatches/{disp['id']}/confirm-delivery", json={
            "lines": [
                {
                    "dispatch_line_id": disp["lines"][0]["id"],
                    "delivered_quantity": "80.0000",
                    "shortage_quantity": "10.0000",
                    "damaged_quantity": "10.0000",
                }
            ],
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "partially_delivered")
        self.assertEqual(float(data["lines"][0]["delivered_quantity"]), 80.0)
        self.assertEqual(float(data["lines"][0]["shortage_quantity"]), 10.0)
        self.assertEqual(float(data["lines"][0]["damaged_quantity"]), 10.0)

    # ── Test 33: Full delivery transitions order status to 'fulfilled' ────────
    def test_33_full_delivery_fulfills_order(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],  # 100 units
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        disp = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
            "source_warehouse_id": str(self.company_wh.id),
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        }).json()

        self.admin_client.post(f"/api/v1/sell-in/dispatches/{disp['id']}/confirm-delivery", json={
            "lines": [{"dispatch_line_id": disp["lines"][0]["id"], "delivered_quantity": "100.0000"}],
        })

        order_after = self.admin_client.get(f"/api/v1/sell-in/orders/{order['id']}").json()
        self.assertEqual(order_after["status"], "fulfilled")

    # ── Test 34: Idempotency protection on order creation ─────────────────────
    def test_34_idempotency_order_creation(self):
        key = f"IDEM-ORD-{uuid.uuid4().hex}"
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "idempotency_key": key,
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }
        res1 = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        res2 = self.admin_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(res1.json()["id"], res2.json()["id"])

    # ── Test 35: Idempotency protection on stock dispatch ─────────────────────
    def test_35_idempotency_dispatch(self):
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})

        key = f"IDEM-DSP-{uuid.uuid4().hex}"
        payload = {
            "source_warehouse_id": str(self.company_wh.id),
            "idempotency_key": key,
            "lines": [
                {
                    "order_line_id": order["lines"][0]["id"],
                    "batch_id": str(self.batch_valid1.id),
                    "package_quantity": "5.0000",
                }
            ],
        }
        res1 = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json=payload)
        res2 = self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json=payload)
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(res1.json()["id"], res2.json()["id"])

    # ── Test 36: Rep isolation ────────────────────────────────────────────────
    def test_36_rep_cannot_submit_for_other_rep(self):
        payload = {
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "rep_id": str(self.other_rep.id),  # Attempt to create on behalf of other rep
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "5.0000"}],
        }
        res = self.rep_client.post("/api/v1/sell-in/orders", json=payload)
        self.assertEqual(res.status_code, 403)

    # ── Test 37: Concurrency protection: concurrent dispatches cannot over-allocate
    def test_37_concurrent_dispatch_protection(self):
        """
        Create an order for 10 boxes (200 units).
        Have 4 concurrent threads each attempt to dispatch 6 boxes (120 units).
        Only 1 thread can succeed because 120 + 120 = 240 > 200.
        The remaining 3 threads must be safely rejected (400) by pessimistic row locking.
        """
        order = self.admin_client.post("/api/v1/sell-in/orders", json={
            "distributor_id": str(self.distributor.id),
            "distributor_warehouse_id": str(self.dist_wh1.id),
            "lines": [{"product_id": str(self.product1.id), "ordered_package_quantity": "10.0000"}],
        }).json()
        self.admin_client.post(f"/api/v1/sell-in/orders/{order['id']}/approve", json={})
        line_id = order["lines"][0]["id"]

        results = []
        lock = threading.Lock()
        session_cookies = dict(self.admin_client.cookies)
        session_headers = dict(self.admin_client.headers)

        def attempt_dispatch():
            c = TestClient(app, cookies=session_cookies, headers=session_headers)
            res = c.post(f"/api/v1/sell-in/orders/{order['id']}/dispatch", json={
                "source_warehouse_id": str(self.company_wh.id),
                "lines": [
                    {
                        "order_line_id": line_id,
                        "batch_id": str(self.batch_valid1.id),
                        "package_quantity": "6.0000",
                    }
                ],
            })
            with lock:
                results.append(res.status_code)

        threads = [threading.Thread(target=attempt_dispatch) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = results.count(201)
        failures = results.count(400)
        self.assertEqual(successes, 1, f"Expected exactly 1 success, got {successes}. Results: {results}")
        self.assertEqual(failures, 3, f"Expected 3 failures (400), got {failures}")

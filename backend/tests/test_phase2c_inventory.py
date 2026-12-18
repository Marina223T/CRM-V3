import concurrent.futures
import sys
import threading
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import Batch, StockBalance, StockMovement, WarehouseTransfer
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.services.inventory_service import InventoryService


def _create_user(
    db: Session,
    email: str,
    role: str = "admin",
    full_name: str = "Phase 2C User",
) -> User:
    u = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password("Pass123!"),
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        registration_source="admin_invitation",
        invitation_accepted_at=datetime.now(timezone.utc),
    )
    db.add(u)
    db.flush()
    defaults = UserPermission.get_defaults_for_role(role)
    perms = UserPermission(user_id=u.id, **defaults)
    db.add(perms)
    db.commit()
    db.refresh(u)
    return u


class TestPhase2CWarehouseInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()

        cls.admin_email = f"admin_p2c_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.admin = _create_user(cls.db, cls.admin_email, role="admin", full_name="Phase 2C Admin")

        cls.rep_email = f"rep_p2c_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.rep = _create_user(cls.db, cls.rep_email, role="rep", full_name="Phase 2C Rep")

        # Create category & product
        cls.category = ProductCategory(
            name=f"Cardio P2C {uuid.uuid4().hex[:4]}",
            code=f"CAT-{uuid.uuid4().hex[:4].upper()}",
            is_active=True,
        )
        cls.db.add(cls.category)
        cls.db.flush()

        cls.product = Product(
            name=f"Bevato 20mg {uuid.uuid4().hex[:4]}",
            code=f"PRD-BV-{uuid.uuid4().hex[:4].upper()}",
            category_id=cls.category.id,
            current_price=Decimal("250.00"),
            currency="EGP",
            is_active=True,
        )
        cls.db.add(cls.product)
        cls.db.flush()

        # Add Packaging: Box of 30 tablets
        cls.packaging = ProductPackaging(
            product_id=cls.product.id,
            package_type="Box",
            base_unit="tablet",
            units_per_pack=30,
            conversion_factor=Decimal("30.0000"),
            is_default=True,
        )
        cls.db.add(cls.packaging)

        # Create 2 Warehouses
        cls.wh_main = Warehouse(
            code=f"WH-CAI-{uuid.uuid4().hex[:4].upper()}",
            name=f"Cairo Central Logistics {uuid.uuid4().hex[:4]}",
            area="Cairo",
            governorate="Cairo Governorate",
            capacity_units=50000,
            status="active",
            manager_id=cls.admin.id,
        )
        cls.wh_alex = Warehouse(
            code=f"WH-ALX-{uuid.uuid4().hex[:4].upper()}",
            name=f"Alexandria Hub {uuid.uuid4().hex[:4]}",
            area="Alexandria",
            governorate="Alexandria Governorate",
            capacity_units=30000,
            status="active",
        )
        cls.db.add(cls.wh_main)
        cls.db.add(cls.wh_alex)
        cls.db.commit()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        limiter.reset()
        self.client = TestClient(app)
        self._login_admin()

    def _login_admin(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.admin_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    def _login_rep(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.rep_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    def test_01_warehouse_crud_and_validation(self):
        """Test warehouse creation, duplicate rejection, and details."""
        code = f"WH-TEST-{uuid.uuid4().hex[:4].upper()}"
        res = self.client.post(
            "/api/v1/warehouses",
            json={
                "code": code,
                "name": f"Test Warehouse {uuid.uuid4().hex[:4]}",
                "area": "Giza",
                "capacity_units": 15000,
                "temperature_type": "Dual Zone",
            },
        )
        self.assertEqual(res.status_code, 201)
        wh_id = res.json()["id"]

        # Duplicate code rejection
        res_dup = self.client.post(
            "/api/v1/warehouses",
            json={
                "code": code,
                "name": "Different Name",
            },
        )
        self.assertEqual(res_dup.status_code, 400)

        # Update
        res_upd = self.client.patch(
            f"/api/v1/warehouses/{wh_id}",
            json={"capacity_units": 20000, "status": "near_capacity"},
        )
        self.assertEqual(res_upd.status_code, 200)
        self.assertEqual(res_upd.json()["capacity_units"], 20000)

    def test_02_stock_receipt_with_packaging_conversion_and_batch(self):
        """Receipt converts packages into base unit tablets and updates stock balance."""
        batch_num = f"BAT-{uuid.uuid4().hex[:6].upper()}"
        expiry = (date.today() + timedelta(days=365)).isoformat()

        # Receive 10 boxes (10 * 30 = 300 tablets)
        res = self.client.post(
            "/api/v1/inventory/movements/receipt",
            json={
                "product_id": str(self.product.id),
                "destination_warehouse_id": str(self.wh_main.id),
                "packaging_id": str(self.packaging.id),
                "quantity": 10,
                "batch_number": batch_num,
                "expiry_date": expiry,
                "reason": "Initial Shipment Receipt",
            },
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(Decimal(str(data["package_quantity"])), Decimal("10"))
        self.assertEqual(Decimal(str(data["quantity"])), Decimal("300.0000"))
        self.assertEqual(data["base_unit"], "tablet")

        # Verify stock balance
        bal_res = self.client.get(
            f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_main.id}",
        )
        self.assertEqual(bal_res.status_code, 200)
        items = bal_res.json()["items"]
        self.assertTrue(len(items) > 0)
        batch_item = next(i for i in items if i["batch_number"] == batch_num)
        self.assertEqual(Decimal(str(batch_item["available_quantity"])), Decimal("300"))

    def test_03_stock_issue_and_negative_stock_prevention(self):
        """Issue stock safely and reject requests exceeding available balance."""
        bal_res = self.client.get(
            f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_main.id}",
        )
        batch_item = bal_res.json()["items"][0]
        batch_id = batch_item["batch_id"]

        # Attempt to issue more than available (e.g. 50 boxes = 1500 tablets > 300)
        res_fail = self.client.post(
            "/api/v1/inventory/movements/issue",
            json={
                "product_id": str(self.product.id),
                "source_warehouse_id": str(self.wh_main.id),
                "batch_id": batch_id,
                "packaging_id": str(self.packaging.id),
                "quantity": 50,
                "reason": "Over-issue attempt",
            },
        )
        self.assertEqual(res_fail.status_code, 400)
        self.assertIn("Insufficient available stock", res_fail.json()["detail"])

        # Legitimate issue of 2 boxes (60 tablets)
        res_ok = self.client.post(
            "/api/v1/inventory/movements/issue",
            json={
                "product_id": str(self.product.id),
                "source_warehouse_id": str(self.wh_main.id),
                "batch_id": batch_id,
                "packaging_id": str(self.packaging.id),
                "quantity": 2,
                "reason": "Authorized dispensary distribution",
            },
        )
        self.assertEqual(res_ok.status_code, 201)

    def test_04_warehouse_transfer_atomic_and_distinct_validation(self):
        """Transfer stock from Cairo to Alexandria atomically, rejecting same-warehouse transfer."""
        res_same = self.client.post(
            "/api/v1/inventory/transfers",
            json={
                "source_warehouse_id": str(self.wh_main.id),
                "destination_warehouse_id": str(self.wh_main.id),
                "product_id": str(self.product.id),
                "packaging_id": str(self.packaging.id),
                "quantity": 1,
            },
        )
        self.assertEqual(res_same.status_code, 400)

        # Valid transfer of 2 boxes (60 tablets) to Alexandria
        res_trf = self.client.post(
            "/api/v1/inventory/transfers",
            json={
                "source_warehouse_id": str(self.wh_main.id),
                "destination_warehouse_id": str(self.wh_alex.id),
                "product_id": str(self.product.id),
                "packaging_id": str(self.packaging.id),
                "quantity": 2,
                "reason": "Rebalance regional inventory",
            },
        )
        self.assertEqual(res_trf.status_code, 201)
        self.assertEqual(res_trf.json()["status"], "completed")

        # Verify Alexandria now has stock
        alex_bal = self.client.get(
            f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_alex.id}",
        )
        self.assertEqual(alex_bal.status_code, 200)
        self.assertTrue(len(alex_bal.json()["items"]) > 0)
        self.assertEqual(Decimal(str(alex_bal.json()["items"][0]["available_quantity"])), Decimal("60"))

    def test_05_inventory_adjustment_and_reconciliation(self):
        """Adjust stock balance and verify reconciliation matches ledger."""
        res_adj = self.client.post(
            "/api/v1/inventory/movements/adjustment",
            json={
                "product_id": str(self.product.id),
                "warehouse_id": str(self.wh_alex.id),
                "new_quantity": 50,
                "reason": "Physical cycle count discrepancy adjustment",
            },
        )
        self.assertEqual(res_adj.status_code, 201)

        # Run reconciliation report
        res_rec = self.client.get(
            f"/api/v1/inventory/reconciliation?warehouse_id={self.wh_alex.id}",
        )
        self.assertEqual(res_rec.status_code, 200)
        rep = res_rec.json()
        self.assertEqual(rep["discrepancies_count"], 0)

    def test_06_reversal_of_posted_movement(self):
        """Reverse a movement and ensure original movement is not overwritten."""
        res_iss = self.client.post(
            "/api/v1/inventory/movements/issue",
            json={
                "product_id": str(self.product.id),
                "source_warehouse_id": str(self.wh_alex.id),
                "packaging_id": str(self.packaging.id),
                "quantity": 1,
                "reason": "Mistaken issue to be reversed",
            },
        )
        self.assertEqual(res_iss.status_code, 201)
        movement_id = res_iss.json()["id"]

        res_rev = self.client.post(
            f"/api/v1/inventory/movements/{movement_id}/reverse?reason=Correction+of+operator+mistake",
        )
        self.assertEqual(res_rev.status_code, 200)
        self.assertEqual(res_rev.json()["reversed_movement_id"], movement_id)

    def test_07_concurrency_race_condition_protection(self):
        """
        Concurrency stress test:
        Simulate 6 concurrent threads attempting to issue 20 tablets each
        from a warehouse that only has 30 tablets remaining.
        Exactly one thread must succeed, and the other 5 must receive
        'Insufficient available stock' (400), with stock never turning negative.
        """
        # Step 1: Set stock to exactly 30 tablets (1 box = 30 tablets) via adjustment
        self.client.post(
            "/api/v1/inventory/movements/adjustment",
            json={
                "product_id": str(self.product.id),
                "warehouse_id": str(self.wh_alex.id),
                "new_quantity": 45,
                "reason": "Concurrency Baseline Setup",
            },
        )

        results = []

        def worker_issue():
            thread_client = TestClient(app)
            thread_client.cookies.update(self.client.cookies)
            csrf = self.client.cookies.get("navigen_csrf")
            headers = {"X-CSRF-Token": csrf} if csrf else {}

            # Request 1 box (30 tablets). Since 45 available, only 1 of the threads requesting 30 tablets can succeed!
            r = thread_client.post(
                "/api/v1/inventory/movements/issue",
                json={
                    "product_id": str(self.product.id),
                    "source_warehouse_id": str(self.wh_alex.id),
                    "packaging_id": str(self.packaging.id),
                    "quantity": 1,
                    "reason": "Concurrent race test issue",
                },
                headers=headers,
            )
            return (r.status_code, r.text)

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(worker_issue) for _ in range(6)]
            for f in concurrent.futures.as_completed(futures):
                results.append(f.result())

        statuses = [res[0] for res in results]
        success_count = statuses.count(201)
        failure_count = statuses.count(400)
        self.assertEqual(success_count, 1)
        self.assertEqual(failure_count, 5)

        # Verify final balance is exactly 15 (45 - 30) and never negative
        bal_res = self.client.get(
            f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_alex.id}",
        )
        final_avail = Decimal(str(bal_res.json()["items"][0]["available_quantity"]))
        self.assertEqual(final_avail, Decimal("15"))

    def test_08_stock_count_dropdown_apis_and_rbac(self):
        """Verify Admin sees active products, warehouses, and batch balances; Rep is scoped and cannot adjust."""
        prod_res = self.client.get("/api/v1/products?active_only=true&page_size=100")
        self.assertEqual(prod_res.status_code, 200)
        self.assertTrue(any(p["id"] == str(self.product.id) for p in prod_res.json()["items"]))

        wh_res = self.client.get("/api/v1/warehouses?active_only=true&page_size=100")
        self.assertEqual(wh_res.status_code, 200)
        wh_ids = {w["id"] for w in wh_res.json()["items"]}
        self.assertIn(str(self.wh_main.id), wh_ids)
        self.assertIn(str(self.wh_alex.id), wh_ids)

        bal_res = self.client.get(
            f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_main.id}&page_size=100"
        )
        self.assertEqual(bal_res.status_code, 200)
        batch_items = [b for b in bal_res.json()["items"] if b.get("batch_id")]
        self.assertTrue(len(batch_items) >= 1)
        self.assertGreater(Decimal(str(batch_items[0]["quantity"])), Decimal("0"))

        # Non-admin (rep) cannot see unassigned warehouses or post adjustment
        rep_user = User(
            email=f"sc_rep_{uuid.uuid4().hex[:6]}@navigen.com",
            password_hash=hash_password("RepPass123!"),
            full_name="SC Rep",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add(rep_user)
        self.db.commit()
        self.db.refresh(rep_user)

        from app.api.deps import get_current_user
        app.dependency_overrides[get_current_user] = lambda: rep_user
        try:
            rep_client = TestClient(app)
            rep_wh = rep_client.get("/api/v1/warehouses?active_only=true&page_size=100")
            self.assertEqual(rep_wh.status_code, 200)
            self.assertEqual(rep_wh.json()["items"], [])

            rep_bal = rep_client.get(
                f"/api/v1/inventory/balances?product_id={self.product.id}&warehouse_id={self.wh_alex.id}&page_size=100"
            )
            self.assertEqual(rep_bal.status_code, 403)

            rep_adj = rep_client.post(
                "/api/v1/inventory/movements/adjustment",
                json={
                    "product_id": str(self.product.id),
                    "warehouse_id": str(self.wh_alex.id),
                    "new_quantity": 0,
                    "reason": "Unauthorized rep adjustment",
                },
            )
            self.assertEqual(rep_adj.status_code, 403)
        finally:
            app.dependency_overrides.pop(get_current_user, None)


if __name__ == "__main__":
    unittest.main()

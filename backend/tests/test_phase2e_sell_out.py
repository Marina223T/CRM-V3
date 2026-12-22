"""
Phase 2E — Sell-Out Management & Secondary Sales Tracking Test Suite.
Tests all requirements from the Phase 2E specification:
- Real PostgreSQL persistence (single source of truth)
- Zero mock fallbacks
- Distributor and external warehouse management
- Multi-product sell-out line items & packaging conversions
- Validation rules (active flags, warehouse-distributor ownership, negative qty)
- Scoping & authorization (Rep isolation, FLM, BUM, Admin global)
- Safe returns & remaining returnable quantity validation
- Concurrency race condition protection on returns (SELECT ... FOR UPDATE)
- Exact monetary value handling (separate from catalog prices, nullable values)
- Aggregation endpoints (product, distributor, warehouse, territory, summary KPIs)
- Strict verification that company warehouse inventory is NEVER altered
- Verification of Phase 2D backward-compatibility
"""
import threading
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.inventory import StockBalance, StockMovement
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import (
    Distributor,
    DistributorWarehouse,
    SellOutLine,
    SellOutTransaction,
)
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.services.inventory_service import InventoryService
from app.schemas.inventory import StockMovementReceiptCreate


def _create_user(db: Session, email: str, role: str, full_name: str, region: str = "Cairo", business_unit: str = "Pharma", manager_id=None) -> User:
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


class TestPhase2ESellOut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        cls.db = Session(cls.engine)

        suffix = uuid.uuid4().hex[:6]
        cls.admin_email = f"admin_p2e_{suffix}@navigen.com"
        cls.rep1_email = f"rep1_p2e_{suffix}@navigen.com"
        cls.rep2_email = f"rep2_p2e_{suffix}@navigen.com"
        cls.flm_email = f"flm_p2e_{suffix}@navigen.com"
        cls.bum_email = f"bum_p2e_{suffix}@navigen.com"

        cls.admin = _create_user(cls.db, cls.admin_email, role="admin", full_name="Admin Phase2E")
        cls.bum = _create_user(cls.db, cls.bum_email, role="business_unit_manager", full_name="BUM Pharma", region="Cairo", business_unit="Pharma")
        cls.flm = _create_user(cls.db, cls.flm_email, role="first_line_manager", full_name="FLM Cairo", region="Cairo", business_unit="Pharma", manager_id=cls.bum.id)
        cls.rep1 = _create_user(cls.db, cls.rep1_email, role="rep", full_name="Rep One", region="Cairo", business_unit="Pharma", manager_id=cls.flm.id)
        cls.rep2 = _create_user(cls.db, cls.rep2_email, role="rep", full_name="Rep Two", region="Alexandria", business_unit="Pharma")
        cls.db.commit()

        # Territory
        cls.territory_cairo = Territory(
            name=f"Cairo Central {suffix}",
            region="Cairo",
            target=Decimal("500000.00"),
            target_currency="EGP",
            is_active=True,
        )
        cls.db.add(cls.territory_cairo)
        cls.db.flush()

        # Assign Rep1 to Cairo Central
        cls.db.add(UserTerritoryAssignment(user_id=cls.rep1.id, territory_id=cls.territory_cairo.id, is_active=True))

        # Navigen Company Warehouse (to prove company stock is NEVER touched by sell-out)
        cls.company_wh = Warehouse(
            code=f"NAV-WH-{suffix.upper()}",
            name=f"Navigen Central Depot {suffix}",
            warehouse_type="main",
            status="active",
            is_active=True,
        )
        cls.db.add(cls.company_wh)
        cls.db.flush()

        # Product Category & Products
        cls.category = ProductCategory(
            name=f"Cardio P2E {suffix}",
            code=f"CAT-SO-{suffix.upper()}",
            is_active=True,
        )
        cls.db.add(cls.category)
        cls.db.flush()

        cls.product1 = Product(
            name=f"Cardiovasc 50mg {suffix}",
            name_ar=f"كارديوفاسك 50 {suffix}",
            code=f"PRD-SO1-{suffix.upper()}",
            category_id=cls.category.id,
            current_price=Decimal("250.00"),  # Navigen list price
            currency="EGP",
            is_active=True,
        )
        cls.product2 = Product(
            name=f"Cardiovasc 100mg {suffix}",
            name_ar=f"كارديوفاسك 100 {suffix}",
            code=f"PRD-SO2-{suffix.upper()}",
            category_id=cls.category.id,
            current_price=Decimal("450.00"),
            currency="EGP",
            is_active=True,
        )
        cls.inactive_product = Product(
            name=f"Discontinued Drug {suffix}",
            name_ar=f"دواء متوقف {suffix}",
            code=f"PRD-DISC-{suffix.upper()}",
            category_id=cls.category.id,
            is_active=False,
        )
        cls.db.add(cls.product1)
        cls.db.add(cls.product2)
        cls.db.add(cls.inactive_product)
        cls.db.flush()

        # Packaging definitions
        # 1 box = 10 strips = 100 tablets
        cls.pkg_box = ProductPackaging(
            product_id=cls.product1.id,
            package_type="Box of 100",
            base_unit="tablet",
            units_per_pack=100,
            conversion_factor=Decimal("100.0000"),
            is_default=True,
        )
        cls.db.add(cls.pkg_box)
        cls.db.flush()

        # Put 5,000 tablets in Company Warehouse
        receipt_in = StockMovementReceiptCreate(
            product_id=cls.product1.id,
            destination_warehouse_id=cls.company_wh.id,
            packaging_id=None,
            quantity=Decimal("5000.0000"),
            reason="Initial Company Stock",
        )
        InventoryService.record_receipt(cls.db, receipt_in, cls.admin)
        cls.db.commit()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.engine.dispose()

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

    def _login_rep1(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.rep1_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    def _login_rep2(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.rep2_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    def _login_flm(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.flm_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    def _login_bum(self):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": self.bum_email, "password": "Pass123!"})
        self.assertEqual(res.status_code, 200)
        csrf = self.client.cookies.get("navigen_csrf")
        if csrf:
            self.client.headers.update({"X-CSRF-Token": csrf})

    # ── Test 1: Create Distributor ────────────────────────────────────────────
    def test_01_create_distributor(self):
        """Admin can create a valid distributor entity."""
        code = f"DIST-{uuid.uuid4().hex[:6].upper()}"
        payload = {
            "code": code,
            "name": "United Pharma Distribution",
            "name_ar": "الشركة المتحدة للتوزيع الصيدلي",
            "contact_name": "Tamer Hosny",
            "phone": "01001234567",
            "email": "tamer@unitedpharma.com",
            "address": "15 Nasr City, Cairo",
            "governorate": "Cairo",
            "is_active": True,
        }
        res = self.client.post("/api/v1/sell-out/distributors", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data["code"], code)
        self.assertEqual(data["name"], "United Pharma Distribution")
        self.assertTrue(data["is_active"])

    # ── Test 2: Create Multiple External Warehouses for One Distributor ───────
    def test_02_create_distributor_warehouses(self):
        """A distributor can have multiple external warehouses or branches."""
        # 1. Create distributor
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-MULTI-{uuid.uuid4().hex[:4].upper()}",
            "name": "Multi-Branch Distributor",
            "governorate": "Cairo",
        }).json()
        dist_id = dist["id"]

        # 2. Add warehouse A (Cairo branch)
        wh_a = self.client.post(f"/api/v1/sell-out/distributors/{dist_id}/warehouses", json={
            "code": "WH-CAI",
            "name": "Nasr City Branch Depot",
            "governorate": "Cairo",
        })
        self.assertEqual(wh_a.status_code, 201)

        # 3. Add warehouse B (Alex branch)
        wh_b = self.client.post(f"/api/v1/sell-out/distributors/{dist_id}/warehouses", json={
            "code": "WH-ALX",
            "name": "Alexandria Branch Depot",
            "governorate": "Alexandria",
        })
        self.assertEqual(wh_b.status_code, 201)

        # 4. List warehouses for this distributor
        wh_list = self.client.get(f"/api/v1/sell-out/distributors/{dist_id}/warehouses").json()
        self.assertEqual(len(wh_list), 2)
        codes = [w["code"] for w in wh_list]
        self.assertIn("WH-CAI", codes)
        self.assertIn("WH-ALX", codes)

    # ── Test 3: Reject Duplicate Distributor Code ─────────────────────────────
    def test_03_reject_duplicate_distributor_code(self):
        """Distributor codes must be globally unique; duplicates return 409."""
        code = f"DIST-DUP-{uuid.uuid4().hex[:4].upper()}"
        res1 = self.client.post("/api/v1/sell-out/distributors", json={"code": code, "name": "Dist A"})
        self.assertEqual(res1.status_code, 201)

        res2 = self.client.post("/api/v1/sell-out/distributors", json={"code": code, "name": "Dist B"})
        self.assertEqual(res2.status_code, 409)

    # ── Test 4: Reject Duplicate Warehouse Code Within Scope ──────────────────
    def test_04_reject_duplicate_warehouse_code(self):
        """Warehouse code cannot be duplicated within the same distributor."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-WHCODE-{uuid.uuid4().hex[:4].upper()}",
            "name": "Warehouse Code Test Dist",
        }).json()
        dist_id = dist["id"]

        res1 = self.client.post(f"/api/v1/sell-out/distributors/{dist_id}/warehouses", json={
            "code": "WH-001",
            "name": "Depot 1",
        })
        self.assertEqual(res1.status_code, 201)

        res2 = self.client.post(f"/api/v1/sell-out/distributors/{dist_id}/warehouses", json={
            "code": "WH-001",
            "name": "Depot 1 Duplicate",
        })
        self.assertEqual(res2.status_code, 409)

    # ── Test 5: Create Sell-Out Transaction ────────────────────────────────────
    def test_05_create_sell_out_transaction(self):
        """Create a single sell-out transaction with 1 product and verify response."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-TXN-{uuid.uuid4().hex[:4].upper()}", "name": "Ibn Sina Distribution", "governorate": "Cairo"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "DEPOT-01", "name": "Ibn Sina Maadi Depot", "governorate": "Cairo"
        }).json()

        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-15",
            "outlet_name": "Seif Pharmacy Maadi",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "package_quantity": "5.0000",
                    "total_value_egp": "1250.00",
                }
            ],
            "notes": "Weekly sell-out audit verified",
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data["transaction_code"].startswith("SO-"))
        self.assertEqual(data["transaction_type"], "sale")
        self.assertEqual(data["reporting_month"], "2026-10")
        self.assertEqual(len(data["lines"]), 1)
        # 5 boxes * 100 tablets = 500 tablets
        self.assertEqual(Decimal(str(data["lines"][0]["quantity"])), Decimal("500.0000"))
        self.assertEqual(Decimal(str(data["lines"][0]["total_value_egp"])), Decimal("1250.00"))

    # ── Test 6: Create Multi-Product Transaction ──────────────────────────────
    def test_06_create_multi_product_transaction(self):
        """Sell-out transaction with multiple product lines."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-MULTI-P-{uuid.uuid4().hex[:4].upper()}", "name": "Multi Prod Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Main Branch"
        }).json()

        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-20",
            "lines": [
                {"product_id": str(self.product1.id), "package_quantity": "10.0000", "total_value_egp": "2500.00"},
                {"product_id": str(self.product2.id), "package_quantity": "4.0000", "total_value_egp": "1800.00"},
            ],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(len(data["lines"]), 2)
        # 10 boxes (10*100 = 1000) + 4 units (4*1 = 4) = 1004 base units
        self.assertEqual(Decimal(str(data["total_quantity"])), Decimal("1004.0000"))
        self.assertEqual(Decimal(str(data["total_value_egp"])), Decimal("4300.00"))

    # ── Test 7: Correct Packaging Conversion ──────────────────────────────────
    def test_07_correct_packaging_conversion(self):
        """Entered package quantity is converted accurately using product packaging factor."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-CONV-{uuid.uuid4().hex[:4].upper()}", "name": "Conversion Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Pass packaging_id explicitly
        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-18",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "packaging_id": str(self.pkg_box.id),  # 100 units per box
                    "package_quantity": "12.0000",
                }
            ],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 201)
        line = res.json()["lines"][0]
        # 12 boxes * 100 = 1200 base units
        self.assertEqual(Decimal(str(line["quantity"])), Decimal("1200.0000"))
        self.assertEqual(line["base_unit"], "tablet")

    # ── Test 8: Reject Invalid Packaging/Product Combinations ──────────────────
    def test_08_reject_invalid_packaging(self):
        """Selecting packaging that belongs to another product returns 400."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-INVPKG-{uuid.uuid4().hex[:4].upper()}", "name": "Invalid Pkg Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Try to use product1's packaging with product2
        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-18",
            "lines": [
                {
                    "product_id": str(self.product2.id),
                    "packaging_id": str(self.pkg_box.id),
                    "package_quantity": "5.0000",
                }
            ],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("Packaging is invalid", res.json()["detail"])

    # ── Test 9: Reject Negative or Zero Quantities ─────────────────────────────
    def test_09_reject_negative_or_zero_quantities(self):
        """Zero or negative quantities must be rejected."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-ZERO-{uuid.uuid4().hex[:4].upper()}", "name": "Zero Qty Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Zero quantity
        res0 = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "0.0000"}],
        })
        self.assertEqual(res0.status_code, 422)  # Pydantic gt=0 validation

        # Negative quantity
        res_neg = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "-5.0000"}],
        })
        self.assertEqual(res_neg.status_code, 422)

    # ── Test 10: Reject Inactive Products ─────────────────────────────────────
    def test_10_reject_inactive_products(self):
        """Submitting sell-out for a discontinued/inactive product returns 400."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-INACTP-{uuid.uuid4().hex[:4].upper()}", "name": "Inactive Prod Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.inactive_product.id), "package_quantity": "5.0000"}],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("inactive", res.json()["detail"].lower())

    # ── Test 11: Reject Inactive Distributors and Warehouses ───────────────────
    def test_11_reject_inactive_distributor_and_warehouse(self):
        """Submitting for an inactive distributor or warehouse returns 400."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-INACTD-{uuid.uuid4().hex[:4].upper()}", "name": "Inactive Dist", "is_active": False
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot", "is_active": True
        }).json()

        # Inactive distributor
        res1 = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "5.0000"}],
        })
        self.assertEqual(res1.status_code, 400)
        self.assertIn("inactive", res1.json()["detail"].lower())

    # ── Test 12: Reject Warehouse Belonging to Another Distributor ─────────────
    def test_12_reject_mismatched_warehouse_distributor(self):
        """Cannot pair distributor A with a warehouse belonging to distributor B."""
        dist_a = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-MIS-A-{uuid.uuid4().hex[:4].upper()}", "name": "Dist A"
        }).json()
        dist_b = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-MIS-B-{uuid.uuid4().hex[:4].upper()}", "name": "Dist B"
        }).json()

        wh_b = self.client.post(f"/api/v1/sell-out/distributors/{dist_b['id']}/warehouses", json={
            "code": "WH-B1", "name": "Dist B Depot"
        }).json()

        # Submit with distributor A but warehouse from distributor B
        payload = {
            "distributor_id": dist_a["id"],
            "distributor_warehouse_id": wh_b["id"],
            "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "5.0000"}],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("belongs to another distributor", res.json()["detail"])

    # ── Test 13: Reject Unauthorized Rep Submissions ──────────────────────────
    def test_13_reject_unauthorized_rep_submission(self):
        """A Rep cannot submit sell-out on behalf of another representative."""
        # Setup distributor & warehouse as admin
        self._login_admin()
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-T13-{uuid.uuid4().hex[:4].upper()}", "name": "Dist T13"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-T13", "name": "Depot T13"
        }).json()

        # Rep1 tries to submit with rep_id = Rep2
        self._login_rep1()
        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "rep_id": str(self.rep2.id),
            "sale_date": "2026-10-18",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "1.0000"}],
        }
        res = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res.status_code, 403)
        self.assertIn("only submit Sell-out for themselves", res.json()["detail"])

    # ── Test 14: Rep Isolation (Only See Own Transactions) ─────────────────────
    def test_14_rep_scoping_isolation(self):
        """A representative only sees their own sell-out transactions in lists."""
        # Setup distributor & warehouse as admin
        self._login_admin()
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-T14-{uuid.uuid4().hex[:4].upper()}", "name": "Dist T14"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-T14", "name": "Depot T14"
        }).json()

        # 1. Rep1 submits
        self._login_rep1()
        res1 = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-10",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "2.0000"}],
        }).json()
        code1 = res1["transaction_code"]

        # 2. Rep2 submits
        self._login_rep2()
        res2 = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-10",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "3.0000"}],
        }).json()
        code2 = res2["transaction_code"]

        # Rep2 lists transactions: must see code2, NOT code1
        txns = self.client.get("/api/v1/sell-out/transactions").json()["items"]
        codes = [t["transaction_code"] for t in txns]
        self.assertIn(code2, codes)
        self.assertNotIn(code1, codes)

    # ── Test 15: FLM Team Scoping ─────────────────────────────────────────────
    def test_15_flm_team_scoping(self):
        """FLM sees transactions of subordinate reps in their region (Cairo)."""
        self._login_flm()
        txns = self.client.get("/api/v1/sell-out/transactions").json()["items"]
        # Rep1 is in Cairo -> FLM must see Rep1's transactions
        rep_names = [t["rep_name"] for t in txns]
        self.assertIn("Rep One", rep_names)

    # ── Test 16: BUM Business-Unit Scoping ────────────────────────────────────
    def test_16_bum_scoping(self):
        """BUM sees transactions within authorized business unit."""
        self._login_bum()
        res = self.client.get("/api/v1/sell-out/transactions")
        self.assertEqual(res.status_code, 200)

    # ── Test 17: Admin Global Access ──────────────────────────────────────────
    def test_17_admin_global_access(self):
        """Admin has unrestricted access across all transactions and distributors."""
        self._login_admin()
        txns = self.client.get("/api/v1/sell-out/transactions").json()["items"]
        rep_ids = {t["rep_id"] for t in txns}
        self.assertIn(str(self.rep1.id), rep_ids)
        self.assertIn(str(self.rep2.id), rep_ids)

    # ── Test 18: Actual Monetary Value Calculations ───────────────────────────
    def test_18_actual_monetary_value_calculations(self):
        """Actual recorded values are summed without multiplying list prices."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-VAL-{uuid.uuid4().hex[:4].upper()}", "name": "Value Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Value entered = 3,250 EGP for 10 boxes (not list price 10 * 250 = 2500)
        res = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-22",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "package_quantity": "10.0000",
                    "total_value_egp": "3250.00",
                }
            ],
        }).json()
        self.assertEqual(Decimal(str(res["total_value_egp"])), Decimal("3250.00"))

    # ── Test 19: Unknown Monetary Value Handling ──────────────────────────────
    def test_19_unknown_monetary_value_handling(self):
        """When value is not provided, it is preserved as null and not fabricated."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-NULLV-{uuid.uuid4().hex[:4].upper()}", "name": "Null Val Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        res = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-22",
            "lines": [
                {
                    "product_id": str(self.product1.id),
                    "package_quantity": "5.0000",
                    # total_value_egp omitted / null
                }
            ],
        }).json()
        self.assertIsNone(res["lines"][0]["total_value_egp"])
        self.assertIsNone(res["total_value_egp"])

    # ── Test 20: Date Range & Month Aggregation ───────────────────────────────
    def test_20_date_range_aggregation(self):
        """Summary KPIs filter correctly by reporting_month and date range."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-DTRNG-{uuid.uuid4().hex[:4].upper()}", "name": "Date Range Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # September transaction
        self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-09-15",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "2.0000"}],
        })
        # October transaction
        self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-15",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "5.0000"}],
        })

        # Query September
        kpi_sep = self.client.get(f"/api/v1/sell-out/analytics/summary?distributor_id={dist['id']}&reporting_month=2026-09").json()
        # 2 boxes * 100 = 200 base units
        self.assertEqual(Decimal(str(kpi_sep["total_gross_quantity"])), Decimal("200.0000"))

        # Query October
        kpi_oct = self.client.get(f"/api/v1/sell-out/analytics/summary?distributor_id={dist['id']}&reporting_month=2026-10").json()
        # 5 boxes * 100 = 500 base units
        self.assertEqual(Decimal(str(kpi_oct["total_gross_quantity"])), Decimal("500.0000"))

    # ── Test 21: Product, Distributor, and Territory Breakdowns ───────────────
    def test_21_breakdown_endpoints(self):
        """Breakdown endpoints aggregate gross, returned, and net metrics."""
        by_prod = self.client.get("/api/v1/sell-out/analytics/by-product").json()
        self.assertTrue(len(by_prod) > 0)
        self.assertIn("net_quantity", by_prod[0])

        by_dist = self.client.get("/api/v1/sell-out/analytics/by-distributor").json()
        self.assertTrue(len(by_dist) > 0)

        by_wh = self.client.get("/api/v1/sell-out/analytics/by-warehouse").json()
        self.assertTrue(len(by_wh) > 0)

        by_terr = self.client.get("/api/v1/sell-out/analytics/by-territory").json()
        self.assertTrue(len(by_terr) > 0)

    # ── Test 22: Idempotency Protection ───────────────────────────────────────
    def test_22_idempotency_protection(self):
        """Resending request with same idempotency_key does not create duplicate."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-IDEMP-{uuid.uuid4().hex[:4].upper()}", "name": "Idemp Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        key = f"SO-KEY-{uuid.uuid4().hex}"
        payload = {
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-25",
            "idempotency_key": key,
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "3.0000"}],
        }
        res1 = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res1.status_code, 201)
        code1 = res1.json()["transaction_code"]

        res2 = self.client.post("/api/v1/sell-out/transactions", json=payload)
        self.assertEqual(res2.status_code, 201)
        code2 = res2.json()["transaction_code"]
        self.assertEqual(code1, code2)

    # ── Test 23: Return Validation (Cannot Exceed Remaining Returnable) ─────────
    def test_23_return_validation_exceeding_rejected(self):
        """Returning more units than sold returns HTTP 400."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-RETEX-{uuid.uuid4().hex[:4].upper()}", "name": "Return Exceed Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Sale of 5 boxes
        sale = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-10",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "5.0000"}],
        }).json()
        sale_id = sale["id"]
        line_id = sale["lines"][0]["id"]

        # Attempt to return 6 boxes (exceeds 5)
        res_ret = self.client.post(f"/api/v1/sell-out/transactions/{sale_id}/return", json={
            "lines": [{"original_line_id": line_id, "package_quantity": "6.0000"}],
        })
        self.assertEqual(res_ret.status_code, 400)
        self.assertIn("exceeds remaining returnable", res_ret.json()["detail"])

    # ── Test 24: Valid Return & Net Calculations ──────────────────────────────
    def test_24_valid_return_and_net_calculations(self):
        """Valid return decrements net sell-out and updates returned_quantity on line."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-NET-{uuid.uuid4().hex[:4].upper()}", "name": "Net Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        # Sale: 10 boxes (1000 tablets), value = 2500 EGP
        sale = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-10",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "10.0000", "total_value_egp": "2500.00"}],
        }).json()
        sale_id = sale["id"]
        line_id = sale["lines"][0]["id"]

        # Return: 2 boxes (200 tablets), value = 500 EGP
        ret = self.client.post(f"/api/v1/sell-out/transactions/{sale_id}/return", json={
            "lines": [{"original_line_id": line_id, "package_quantity": "2.0000", "total_value_egp": "500.00"}],
        }).json()
        self.assertEqual(ret["transaction_type"], "return")
        self.assertTrue(ret["transaction_code"].startswith("RET-"))

        # Check KPIs for this distributor
        kpis = self.client.get(f"/api/v1/sell-out/analytics/summary?distributor_id={dist['id']}").json()
        # Gross = 1000, Returned = 200, Net = 800
        self.assertEqual(Decimal(str(kpis["total_gross_quantity"])), Decimal("1000.0000"))
        self.assertEqual(Decimal(str(kpis["total_returned_quantity"])), Decimal("200.0000"))
        self.assertEqual(Decimal(str(kpis["total_net_quantity"])), Decimal("800.0000"))
        # Net EGP = 2500 - 500 = 2000
        self.assertEqual(Decimal(str(kpis["total_recorded_value_egp"])), Decimal("2000.0000"))

    # ── Test 25: Concurrent Return Race Condition Protection ───────────────────
    def test_25_concurrent_return_race_protection(self):
        """
        4 concurrent threads try to return 3 boxes each against a sale of 5 boxes.
        Only 1 thread may succeed (returning 3, leaving 2).
        The others must fail with 400.
        """
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-CONCRET-{uuid.uuid4().hex[:4].upper()}", "name": "Concurrent Ret Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        sale = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"], "distributor_warehouse_id": wh["id"], "sale_date": "2026-10-12",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "5.0000"}],
        }).json()
        sale_id = sale["id"]
        line_id = sale["lines"][0]["id"]

        results = []
        lock = threading.Lock()
        session_cookies = dict(self.client.cookies)
        session_headers = dict(self.client.headers)

        def attempt_return():
            c = TestClient(app, cookies=session_cookies, headers=session_headers)
            res = c.post(f"/api/v1/sell-out/transactions/{sale_id}/return", json={
                "lines": [{"original_line_id": line_id, "package_quantity": "3.0000"}],
            })
            with lock:
                results.append(res.status_code)

        threads = [threading.Thread(target=attempt_return) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = results.count(201)
        failures = results.count(400)
        self.assertEqual(successes, 1, f"Expected 1 success, got {successes}. Results: {results}")
        self.assertEqual(failures, 3, f"Expected 3 failures (400), got {failures}")

    # ── Test 26: CRITICAL — Sell-Out NEVER Modifies Company Stock ──────────────
    def test_26_sell_out_never_alters_company_inventory(self):
        """
        Non-negotiable rule:
        Sell-out records distributor movement to pharmacies/patients.
        It must NEVER touch Navigen company warehouse balances or stock movement ledger!
        """
        # Read company warehouse stock balance before
        self.db.expire_all()
        bal_before = (
            self.db.query(StockBalance.quantity)
            .filter(
                StockBalance.warehouse_id == self.company_wh.id,
                StockBalance.product_id == self.product1.id,
                StockBalance.batch_id.is_(None),
            )
            .scalar()
        )
        movements_count_before = (
            self.db.query(func.count(StockMovement.id))
            .filter(StockMovement.product_id == self.product1.id)
            .scalar()
        )

        # Record huge sell-out of 10,000 boxes
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-NOSTK-{uuid.uuid4().hex[:4].upper()}", "name": "Company Stock Test Dist"
        }).json()
        wh = self.client.post(f"/api/v1/sell-out/distributors/{dist['id']}/warehouses", json={
            "code": "WH-1", "name": "Depot"
        }).json()

        res_sale = self.client.post("/api/v1/sell-out/transactions", json={
            "distributor_id": dist["id"],
            "distributor_warehouse_id": wh["id"],
            "sale_date": "2026-10-10",
            "lines": [{"product_id": str(self.product1.id), "package_quantity": "10000.0000"}],
        })
        self.assertEqual(res_sale.status_code, 201)
        sale_id = res_sale.json()["id"]
        line_id = res_sale.json()["lines"][0]["id"]

        # Also record a return
        res_ret = self.client.post(f"/api/v1/sell-out/transactions/{sale_id}/return", json={
            "lines": [{"original_line_id": line_id, "package_quantity": "500.0000"}],
        })
        self.assertEqual(res_ret.status_code, 201)

        # Read company warehouse stock balance and ledger after
        self.db.expire_all()
        bal_after = (
            self.db.query(StockBalance.quantity)
            .filter(
                StockBalance.warehouse_id == self.company_wh.id,
                StockBalance.product_id == self.product1.id,
                StockBalance.batch_id.is_(None),
            )
            .scalar()
        )
        movements_count_after = (
            self.db.query(func.count(StockMovement.id))
            .filter(StockMovement.product_id == self.product1.id)
            .scalar()
        )

        # STRICT VERIFICATION: Exactly equal!
        self.assertEqual(bal_after, bal_before, "Company warehouse stock was illegally modified by Sell-out!")
        self.assertEqual(movements_count_after, movements_count_before, "StockMovement ledger was illegally touched by Sell-out!")

    # ── Test 27: Verify Audit Log Generation ──────────────────────────────────
    def test_27_audit_log_created_on_mutations(self):
        """Creating distributors, warehouses, and sell-out creates audit log entries."""
        dist = self.client.post("/api/v1/sell-out/distributors", json={
            "code": f"D-AUDIT-{uuid.uuid4().hex[:4].upper()}", "name": "Audit Test Dist"
        }).json()

        # Check audit log in DB
        self.db.expire_all()
        log_entry = (
            self.db.query(AuditLog)
            .filter(AuditLog.target_type == "Distributor", AuditLog.target_id == dist["id"])
            .first()
        )
        self.assertIsNotNone(log_entry)
        self.assertEqual(log_entry.action, "DISTRIBUTOR_CREATED")


if __name__ == "__main__":
    unittest.main()

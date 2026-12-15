"""
Phase 2B — Product Catalog & Pricing Test Suite
Tests Categories, Products, Packaging, Pricing Lifecycle, Permissions, Scoping, and Audit Logs.
"""
import sys
import unittest
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.user import User
from app.models.user_permission import UserPermission


def _make_user(
    db: Session,
    email: str,
    role: str = "rep",
    full_name: str = "Test User",
    can_edit_prices: bool = False,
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
    if can_edit_prices:
        defaults["can_edit_prices"] = True
    perms = UserPermission(user_id=u.id, **defaults)
    db.add(perms)
    db.commit()
    db.refresh(u)
    return u


class TestPhase2BProducts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE product_prices, product_packagings, products, product_categories, "
                    "hcp_hco_affiliations, hcps, hcos, user_territory_assignments, "
                    "territories, specialties, audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE product_prices, product_packagings, products, product_categories, "
                    "hcp_hco_affiliations, hcps, hcos, user_territory_assignments, "
                    "territories, specialties, audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )
        limiter.reset()

    def tearDown(self):
        self.db.close()

    def _login(self, email: str, password: str = "Admin123!"):
        self.client.cookies.clear()
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200, f"Failed login for {email}: {res.text}")
        csrf_cookie = self.client.cookies.get("navigen_csrf")
        if csrf_cookie:
            self.client.headers.update({"X-CSRF-Token": csrf_cookie})

    # ─────────────────────────────────────────────────────────────
    # 1. Product Categories CRUD and Validation
    # ─────────────────────────────────────────────────────────────
    def test_01_category_crud_and_validation(self):
        bootstrap_first_admin("admin_cat@testprod.com", "Admin Cat", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        rep = _make_user(self.db, "rep_cat@testprod.com", role="rep", full_name="Rep Cat")

        # Non-admin cannot create category
        self._login("rep_cat@testprod.com", "Pass123!")
        unauth = self.client.post("/api/v1/products/categories", json={"name": "Cardiovascular", "code": "CARDIO"})
        self.assertEqual(unauth.status_code, 403)

        # Admin creates category
        self._login("admin_cat@testprod.com")
        res = self.client.post(
            "/api/v1/products/categories",
            json={
                "name": "Cardiovascular",
                "name_ar": "أمراض القلب والأوعية الدموية",
                "code": "CARDIO",
                "description": "Heart and vascular medicine formulations",
            },
        )
        self.assertEqual(res.status_code, 201)
        cat_id = res.json()["id"]
        self.assertEqual(res.json()["name"], "Cardiovascular")

        # Duplicate name (case-insensitive) rejected
        dup = self.client.post("/api/v1/products/categories", json={"name": "cardiovascular"})
        self.assertEqual(dup.status_code, 409)

        # Update category
        upd = self.client.put(
            f"/api/v1/products/categories/{cat_id}",
            json={"description": "Updated heart description"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["description"], "Updated heart description")

        # Archive category
        arch = self.client.post(f"/api/v1/products/categories/{cat_id}/archive")
        self.assertEqual(arch.status_code, 200)
        self.assertFalse(arch.json()["is_active"])

        # Audit log verified
        logs = self.db.query(AuditLog).filter(AuditLog.target_id == str(cat_id)).all()
        actions = [l.action for l in logs]
        self.assertIn("category_created", actions)
        self.assertIn("category_updated", actions)
        self.assertIn("category_archived", actions)

    # ─────────────────────────────────────────────────────────────
    # 2. Product Creation, SKU Uniqueness & Validation
    # ─────────────────────────────────────────────────────────────
    def test_02_product_creation_and_sku_uniqueness(self):
        bootstrap_first_admin("admin_prod@testprod.com", "Admin Prod", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_prod@testprod.com")

        # Create category
        cat = self.client.post("/api/v1/products/categories", json={"name": "Vitamin D", "code": "VITD"}).json()

        # Admin creates product with packaging and price
        res = self.client.post(
            "/api/v1/products",
            json={
                "code": "PRD-01",
                "name": "Bevato 20mg",
                "name_ar": "بيفاتو 20 مجم",
                "category_id": cat["id"],
                "generic_name": "Rosuvastatin",
                "dosage_form": "tablet",
                "strength": "20mg",
                "route_of_administration": "Oral",
                "manufacturer": "Navigen Pharma",
                "standard_pack": "30 tablets / box",
                "price": 285.50,
                "package_type": "Box",
                "base_unit": "tablet",
                "units_per_pack": 30,
            },
        )
        self.assertEqual(res.status_code, 201)
        prod = res.json()
        self.assertEqual(prod["code"], "PRD-01")
        self.assertEqual(float(prod["current_price"]), 285.50)
        prod_id = prod["id"]

        # Duplicate SKU (case-insensitive) rejected
        dup_sku = self.client.post(
            "/api/v1/products",
            json={"code": "prd-01", "name": "Another Name", "name_ar": "اسم آخر", "price": 100.00},
        )
        self.assertEqual(dup_sku.status_code, 409)

        # Duplicate active product name rejected
        dup_name = self.client.post(
            "/api/v1/products",
            json={"code": "PRD-99", "name": "bevato 20mg", "name_ar": "بيفاتو مكرر", "price": 100.00},
        )
        self.assertEqual(dup_name.status_code, 409)

        # Detail endpoint returns packagings and price history
        detail = self.client.get(f"/api/v1/products/{prod_id}").json()
        self.assertEqual(len(detail["packagings"]), 1)
        self.assertEqual(detail["packagings"][0]["units_per_pack"], 30)
        self.assertEqual(len(detail["recent_prices"]), 1)
        self.assertEqual(float(detail["recent_prices"][0]["price"]), 285.50)

    # ─────────────────────────────────────────────────────────────
    # 3. Product Pricing Lifecycle, Permissions & History
    # ─────────────────────────────────────────────────────────────
    def test_03_pricing_lifecycle_and_permissions(self):
        bootstrap_first_admin("admin_price@testprod.com", "Admin Price", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        rep = _make_user(self.db, "rep_noprice@testprod.com", role="rep", full_name="Rep No Price", can_edit_prices=False)
        rep_with_perm = _make_user(self.db, "rep_priceok@testprod.com", role="rep", full_name="Rep Price OK", can_edit_prices=True)

        self._login("admin_price@testprod.com")
        prod = self.client.post(
            "/api/v1/products",
            json={"code": "PRD-PRICE", "name": "Naviro D3 50000 IU", "name_ar": "نافيرو دي 3", "price": 150.00},
        ).json()
        prod_id = prod["id"]

        # A. Negative price rejected
        neg = self.client.post(f"/api/v1/products/{prod_id}/price", json={"price": -10.00})
        self.assertEqual(neg.status_code, 422)

        # B. Rep without permission blocked (403)
        self._login("rep_noprice@testprod.com", "Pass123!")
        unauth = self.client.post(f"/api/v1/products/{prod_id}/price", json={"price": 175.00})
        self.assertEqual(unauth.status_code, 403)

        # C. User with can_edit_prices=True succeeds
        self._login("rep_priceok@testprod.com", "Pass123!")
        price_upd = self.client.post(
            f"/api/v1/products/{prod_id}/price",
            json={"price": 175.00, "notes": "Approved Q4 price adjustment"},
        )
        self.assertEqual(price_upd.status_code, 200)
        self.assertEqual(float(price_upd.json()["price"]), 175.00)

        # D. Verify price history has 2 records, newest is active
        hist = self.client.get(f"/api/v1/products/{prod_id}/prices").json()["items"]
        self.assertEqual(len(hist), 2)
        self.assertTrue(hist[0]["is_active"])
        self.assertEqual(float(hist[0]["price"]), 175.00)
        self.assertFalse(hist[1]["is_active"])
        self.assertEqual(float(hist[1]["price"]), 150.00)

        # E. Verify current_price on product is updated
        updated_prod = self.client.get(f"/api/v1/products/{prod_id}").json()
        self.assertEqual(float(updated_prod["current_price"]), 175.00)

    # ─────────────────────────────────────────────────────────────
    # 4. Product Packaging Management & Multi-Pack
    # ─────────────────────────────────────────────────────────────
    def test_04_product_packaging_management(self):
        bootstrap_first_admin("admin_pkg@testprod.com", "Admin Pkg", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_pkg@testprod.com")

        prod = self.client.post(
            "/api/v1/products",
            json={"code": "PRD-PKG", "name": "Packaging Test Medicine", "name_ar": "دواء تعبئة تجريبي", "price": 50.00},
        ).json()
        prod_id = prod["id"]

        # Add single strip packaging
        pkg1 = self.client.post(
            f"/api/v1/products/{prod_id}/packagings",
            json={
                "package_type": "Strip",
                "base_unit": "tablet",
                "units_per_pack": 10,
                "conversion_factor": 10.0,
                "is_default": False,
            },
        )
        self.assertEqual(pkg1.status_code, 201)

        # Add box packaging
        pkg2 = self.client.post(
            f"/api/v1/products/{prod_id}/packagings",
            json={
                "package_type": "Box (3 Strips)",
                "base_unit": "tablet",
                "units_per_pack": 30,
                "conversion_factor": 30.0,
                "is_default": True,
            },
        )
        self.assertEqual(pkg2.status_code, 201)

        # List packagings
        packagings = self.client.get(f"/api/v1/products/{prod_id}/packagings").json()
        self.assertEqual(len(packagings), 2)
        types = [p["package_type"] for p in packagings]
        self.assertIn("Strip", types)
        self.assertIn("Box (3 Strips)", types)

    # ─────────────────────────────────────────────────────────────
    # 5. Product Update and Archival
    # ─────────────────────────────────────────────────────────────
    def test_05_product_update_and_archival(self):
        bootstrap_first_admin("admin_upd@testprod.com", "Admin Upd", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_upd@testprod.com")

        prod = self.client.post(
            "/api/v1/products",
            json={"code": "PRD-UPD", "name": "Original Name", "name_ar": "الاسم الأصلي", "price": 99.00},
        ).json()
        prod_id = prod["id"]

        # Update product formulation
        upd = self.client.put(
            f"/api/v1/products/{prod_id}",
            json={
                "name": "Updated Commercial Name",
                "generic_name": "Active Molecula",
                "strength": "100mg",
                "standard_pack": "20 capsules / box",
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["name"], "Updated Commercial Name")
        self.assertEqual(upd.json()["strength"], "100mg")

        # Archive product
        arch = self.client.post(f"/api/v1/products/{prod_id}/archive")
        self.assertEqual(arch.status_code, 200)
        self.assertFalse(arch.json()["is_active"])

        # Audit log verified
        logs = self.db.query(AuditLog).filter(AuditLog.target_id == str(prod_id)).all()
        actions = [l.action for l in logs]
        self.assertIn("product_created", actions)
        self.assertIn("product_updated", actions)
        self.assertIn("product_archived", actions)

    # ─────────────────────────────────────────────────────────────
    # 6. Product Search, Filtering and Pagination
    # ─────────────────────────────────────────────────────────────
    def test_06_product_search_and_filtering(self):
        bootstrap_first_admin("admin_flt@testprod.com", "Admin Flt", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("admin_flt@testprod.com")

        cat1 = self.client.post("/api/v1/products/categories", json={"name": "Pediatrics"}).json()["id"]
        cat2 = self.client.post("/api/v1/products/categories", json={"name": "Antibiotics"}).json()["id"]

        self.client.post("/api/v1/products", json={"code": "PED-01", "name": "Baby D3 Drops", "name_ar": "نقط بيبي دي 3", "generic_name": "Cholecalciferol", "category_id": cat1, "price": 45.00})
        self.client.post("/api/v1/products", json={"code": "ANT-01", "name": "AmoxiClav 1g", "name_ar": "أموكسيكلاف 1 جم", "generic_name": "Amoxicillin", "category_id": cat2, "price": 95.00})

        # Filter by category
        res_cat = self.client.get(f"/api/v1/products?category_id={cat1}").json()
        self.assertEqual(res_cat["total"], 1)
        self.assertEqual(res_cat["items"][0]["code"], "PED-01")

        # Search by generic name
        res_gen = self.client.get("/api/v1/products?search=Amoxicillin").json()
        self.assertEqual(res_gen["total"], 1)
        self.assertEqual(res_gen["items"][0]["name"], "AmoxiClav 1g")

        # Search by SKU
        res_sku = self.client.get("/api/v1/products?search=PED").json()
        self.assertEqual(res_sku["total"], 1)
        self.assertEqual(res_sku["items"][0]["code"], "PED-01")


if __name__ == "__main__":
    unittest.main()

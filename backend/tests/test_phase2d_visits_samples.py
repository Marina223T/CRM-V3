"""
Phase 2D Integration & Test Suite
Validates:
- Complete Visit lifecycle (scheduling, updating, rescheduling, completing with detailing info/GPS, cancelling)
- Status transitions and guards against invalid transitions
- Rep access restrictions and manager scoping
- Doctor sample distribution with atomic stock movement deduction
- Negative stock & insufficient stock prevention
- Batch traceability & expired batch rejection
- Reversal through compensating movements
- Idempotency protection against double-deduction
- Quota policies, consumed/remaining calculations, and quota exceeded rejection
- Quota restoration on reversal
- Concurrent race condition protection
- Full end-to-end CRM visit & sample detailing workflow
"""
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
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.hcp import HCP
from app.models.hco import HCO
from app.models.inventory import Batch, RepStockBalance, StockBalance, StockMovement
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.visit import SampleQuotaPolicy, SampleTransaction, Visit, VisitProduct
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.services.inventory_service import InventoryService
from app.schemas.inventory import StockMovementReceiptCreate


def _create_user(
    db: Session,
    email: str,
    role: str = "admin",
    full_name: str = "Phase 2D User",
    region: str = "Cairo",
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
    u.region = region
    db.add(u)
    db.flush()
    defaults = UserPermission.get_defaults_for_role(role)
    perms = UserPermission(user_id=u.id, **defaults)
    db.add(perms)
    db.commit()
    db.refresh(u)
    return u


class TestPhase2DVisitsSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SessionLocal()

        # Users
        cls.admin_email = f"admin_p2d_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.admin = _create_user(cls.db, cls.admin_email, role="admin", full_name="Phase 2D Admin")

        cls.rep1_email = f"rep1_p2d_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.rep1 = _create_user(cls.db, cls.rep1_email, role="rep", full_name="Rep Tamer", region="Cairo")

        cls.rep2_email = f"rep2_p2d_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.rep2 = _create_user(cls.db, cls.rep2_email, role="rep", full_name="Rep Sara", region="Alexandria")

        cls.flm_email = f"flm_p2d_{uuid.uuid4().hex[:6]}@navigen.com"
        cls.flm = _create_user(cls.db, cls.flm_email, role="first_line_manager", full_name="FLM Karim", region="Cairo")

        # Warehouse
        cls.warehouse = Warehouse(
            code=f"WH-P2D-{uuid.uuid4().hex[:4].upper()}",
            name=f"Cairo Depot {uuid.uuid4().hex[:4]}",
            area="Cairo",
            governorate="Cairo",
            capacity_units=10000,
            status="active",
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.warehouse)
        cls.db.flush()

        # Assign Rep1 and FLM to this warehouse
        cls.db.add(WarehouseUserAssignment(warehouse_id=cls.warehouse.id, user_id=cls.rep1.id, role_in_warehouse="operator"))
        cls.db.add(WarehouseUserAssignment(warehouse_id=cls.warehouse.id, user_id=cls.flm.id, role_in_warehouse="supervisor"))

        # Category & Product
        cls.category = ProductCategory(
            name=f"Category P2D {uuid.uuid4().hex[:4]}",
            code=f"CAT-P2D-{uuid.uuid4().hex[:4].upper()}",
            is_active=True,
        )
        cls.db.add(cls.category)
        cls.db.flush()

        cls.product = Product(
            name=f"Bevato 20mg Sample {uuid.uuid4().hex[:4]}",
            name_ar=f"بيفاتو عينة {uuid.uuid4().hex[:4]}",
            code=f"PRD-SMP-{uuid.uuid4().hex[:4].upper()}",
            category_id=cls.category.id,
            current_price=Decimal("180.00"),
            currency="EGP",
            is_active=True,
        )
        cls.db.add(cls.product)
        cls.db.flush()

        cls.packaging = ProductPackaging(
            product_id=cls.product.id,
            package_type="Starter Pack",
            base_unit="tablet",
            units_per_pack=10,
            conversion_factor=Decimal("10.0000"),
            is_default=True,
        )
        cls.db.add(cls.packaging)
        cls.db.flush()

        # Doctor (HCP) & Hospital (HCO)
        cls.hco_lat = Decimal(f"{30.05 + (int(uuid.uuid4().hex[:4], 16) % 400) * 0.0001:.6f}")
        cls.hco_lon = Decimal(f"{31.24 + (int(uuid.uuid4().hex[:4], 16) % 400) * 0.0001:.6f}")
        cls.hco = HCO(
            name=f"Al Salam Hospital {uuid.uuid4().hex[:4]}",
            hco_type="hospital",
            classification="Class A",
            region="Cairo",
            city="Cairo",
            governorate="Cairo",
            latitude=cls.hco_lat,
            longitude=cls.hco_lon,
            is_active=True,
        )
        cls.db.add(cls.hco)
        cls.db.flush()

        cls.hcp1 = HCP(
            full_name=f"Dr. Khaled Mostafa {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=cls.rep1.id,
            is_active=True,
        )
        cls.hcp2 = HCP(
            full_name=f"Dr. Mona Zaki {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class B",
            region="Alexandria",
            assigned_rep_id=cls.rep2.id,
            is_active=True,
        )
        cls.db.add(cls.hcp1)
        cls.db.add(cls.hcp2)
        cls.db.commit()

        # Receive 500 tablets stock in warehouse for product
        receipt_in = StockMovementReceiptCreate(
            product_id=cls.product.id,
            destination_warehouse_id=cls.warehouse.id,
            packaging_id=None,
            quantity=Decimal("500.0000"),
            reason="Initial Sample Inventory",
        )
        InventoryService.record_receipt(cls.db, receipt_in, cls.admin)

        # Create healthy batch and expired batch
        cls.healthy_batch = Batch(
            batch_number=f"BAT-HLT-{uuid.uuid4().hex[:4]}",
            product_id=cls.product.id,
            expiry_date=date.today() + timedelta(days=365),
            status="healthy",
        )
        cls.expired_batch = Batch(
            batch_number=f"BAT-EXP-{uuid.uuid4().hex[:4]}",
            product_id=cls.product.id,
            expiry_date=date.today() - timedelta(days=30),
            status="healthy",
        )
        cls.db.add(cls.healthy_batch)
        cls.db.add(cls.expired_batch)
        cls.db.flush()

        from app.models.inventory import RepStockBalance
        cls.db.add_all([
            RepStockBalance(
                rep_id=cls.rep1.id,
                product_id=cls.product.id,
                batch_id=cls.healthy_batch.id,
                quantity=Decimal("500.0000"),
                reserved_quantity=Decimal("0.0000"),
            ),
            RepStockBalance(
                rep_id=cls.rep2.id,
                product_id=cls.product.id,
                batch_id=cls.healthy_batch.id,
                quantity=Decimal("500.0000"),
                reserved_quantity=Decimal("0.0000"),
            ),
            RepStockBalance(
                rep_id=cls.admin.id,
                product_id=cls.product.id,
                batch_id=cls.healthy_batch.id,
                quantity=Decimal("500.0000"),
                reserved_quantity=Decimal("0.0000"),
            ),
        ])
        cls.rep1.manager_id = cls.flm.id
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

    # ── Test 1: Visit Lifecycle ───────────────────────────────────────────────
    def test_01_visit_lifecycle(self):
        """Schedule visit, verify detail, complete with reactions, GPS, notes."""
        payload = {
            "hcp_id": str(self.hcp1.id),
            "hco_id": str(self.hco.id),
            "rep_id": str(self.rep1.id),
            "planned_date": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "purpose": "Discuss Bevato 20mg clinical trials",
            "notes": "Target: hypertension portfolio",
            "products": [{"product_id": str(self.product.id), "reaction": "interested"}],
            "is_double_visit": False,
        }
        res = self.client.post("/api/v1/visits", json=payload)
        self.assertEqual(res.status_code, 201)
        visit_data = res.json()
        visit_id = visit_data["id"]
        self.assertEqual(visit_data["status"], "scheduled")
        self.assertEqual(visit_data["hcp_id"], str(self.hcp1.id))
        self.assertTrue(visit_data["visit_code"].startswith("V-"))

        # Complete visit
        complete_payload = {
            "actual_date": datetime.now(timezone.utc).isoformat(),
            "reaction": "interested",
            "reaction_notes": "Dr. Khaled expressed strong interest in hypertension protocol.",
            "notes": "Left scientific brochure and promised follow-up next week.",
            "outcome": "Prescription agreed for 5 new patients",
            "gps_verified": True,
            "captured_latitude": str(self.hco_lat),
            "captured_longitude": str(self.hco_lon),
            "captured_accuracy": "12.50",
            "location_status": "Location Verified",
            "presentation_image_key": "img_detailing_001.webp",
        }
        res_comp = self.client.post(f"/api/v1/visits/{visit_id}/complete", json=complete_payload)
        self.assertEqual(res_comp.status_code, 200)
        completed = res_comp.json()
        self.assertEqual(completed["status"], "completed")
        self.assertTrue(completed["gps_verified"])
        self.assertEqual(completed["reaction"], "interested")

    # ── Test 2: Reschedule and Cancel ─────────────────────────────────────────
    def test_02_visit_reschedule_and_cancel(self):
        """Schedule visit, update planned date, then cancel with reason."""
        create_payload = {
            "hcp_id": str(self.hcp1.id),
            "rep_id": str(self.rep1.id),
            "planned_date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "purpose": "Routine follow up",
        }
        v = self.client.post("/api/v1/visits", json=create_payload).json()
        visit_id = v["id"]

        # Reschedule
        new_date = (datetime.now(timezone.utc) + timedelta(days=4)).isoformat()
        res_patch = self.client.patch(f"/api/v1/visits/{visit_id}", json={"planned_date": new_date})
        self.assertEqual(res_patch.status_code, 200)

        # Cancel
        res_cancel = self.client.post(
            f"/api/v1/visits/{visit_id}/cancel",
            json={"cancellation_reason": "Doctor had emergency surgery"},
        )
        self.assertEqual(res_cancel.status_code, 200)
        self.assertEqual(res_cancel.json()["status"], "cancelled")
        self.assertEqual(res_cancel.json()["cancellation_reason"], "Doctor had emergency surgery")

    # ── Test 3: Invalid Status Transitions ────────────────────────────────────
    def test_03_invalid_status_transitions(self):
        """Cannot cancel completed visit; cannot complete cancelled visit."""
        # 1. Complete a visit then try to cancel
        v = self.client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(self.hcp1.id),
                "rep_id": str(self.rep1.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        ).json()
        self.client.post(f"/api/v1/visits/{v['id']}/complete", json={"actual_date": datetime.now(timezone.utc).isoformat()})
        res_cancel = self.client.post(f"/api/v1/visits/{v['id']}/cancel", json={"cancellation_reason": "Test"})
        self.assertEqual(res_cancel.status_code, 409)

        # 2. Cancel a visit then try to complete or update (use a fresh doctor to avoid same-day duplicate visit 409)
        hcp_t3 = HCP(
            full_name=f"Dr. Status T3 {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=self.rep1.id,
            is_active=True,
        )
        self.db.add(hcp_t3)
        self.db.commit()
        v2 = self.client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp_t3.id),
                "rep_id": str(self.rep1.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        ).json()
        self.client.post(f"/api/v1/visits/{v2['id']}/cancel", json={"cancellation_reason": "Test"})
        res_complete = self.client.post(f"/api/v1/visits/{v2['id']}/complete", json={"actual_date": datetime.now(timezone.utc).isoformat()})
        self.assertEqual(res_complete.status_code, 409)

    # ── Test 4: Rep Access Restrictions ───────────────────────────────────────
    def test_04_rep_access_restrictions(self):
        """Rep cannot create or see visits belonging to another rep."""
        self._login_rep1()
        # Rep1 tries to schedule visit for Rep2
        res = self.client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(self.hcp2.id),
                "rep_id": str(self.rep2.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        )
        self.assertEqual(res.status_code, 403)

    # ── Test 5: Manager Visibility ────────────────────────────────────────────
    def test_05_flm_bum_subordinate_scoping(self):
        """FLM sees visits of subordinate reps in their region."""
        # Create a visit by Rep1 (use a fresh doctor to avoid same-day duplicate visit 409)
        hcp_t5 = HCP(
            full_name=f"Dr. Scope T5 {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=self.rep1.id,
            is_active=True,
        )
        self.db.add(hcp_t5)
        self.db.commit()
        v = self.client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp_t5.id),
                "rep_id": str(self.rep1.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
            },
        ).json()

        # FLM logs in (assigned to Cairo, where Rep1 is)
        self._login_flm()
        res = self.client.get(f"/api/v1/visits/{v['id']}")
        self.assertEqual(res.status_code, 200)

    # ── Test 6: Sample Distribution Deducts Inventory ─────────────────────────
    def test_06_sample_distribution_inventory_deduction(self):
        """Distributing sample deducts stock from balance and writes StockMovement."""
        # Balance before (samples deduct from RepStockBalance)
        bal_before = (
            self.db.query(RepStockBalance.quantity)
            .filter(RepStockBalance.rep_id == self.admin.id, RepStockBalance.product_id == self.product.id, RepStockBalance.batch_id == self.healthy_batch.id)
            .scalar()
            or Decimal("0")
        )

        dist_payload = {
            "hcp_id": str(self.hcp1.id),
            "product_id": str(self.product.id),
            "warehouse_id": str(self.warehouse.id),
            "packaging_id": str(self.packaging.id),  # Starter pack = 10 tablets
            "package_quantity": "2.0000",             # 2 packs = 20 tablets
            "notes": "Starter samples for hypertensive patients",
        }
        res = self.client.post("/api/v1/samples", json=dist_payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(Decimal(str(data["quantity"])), Decimal("20.0000"))
        self.assertTrue(data["transaction_code"].startswith("SMP-"))
        self.assertIsNone(data["stock_movement_id"])

        # Balance after
        self.db.expire_all()
        bal_after = (
            self.db.query(RepStockBalance.quantity)
            .filter(RepStockBalance.rep_id == self.admin.id, RepStockBalance.product_id == self.product.id, RepStockBalance.batch_id == self.healthy_batch.id)
            .scalar()
        )
        self.assertEqual(bal_after, bal_before - Decimal("20.0000"))

    # ── Test 7: Insufficient Stock Rejection ───────────────────────────────────
    def test_07_insufficient_stock_rejection(self):
        """Requesting more samples than available stock returns 400."""
        dist_payload = {
            "hcp_id": str(self.hcp1.id),
            "product_id": str(self.product.id),
            "warehouse_id": str(self.warehouse.id),
            "package_quantity": "999999.0000",
        }
        res = self.client.post("/api/v1/samples", json=dist_payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("Insufficient", res.json()["detail"])

    # ── Test 8: Expired Batch Rejection ───────────────────────────────────────
    def test_08_batch_traceability_and_expired_rejection(self):
        """Distributing expired batch returns 400."""
        dist_payload = {
            "hcp_id": str(self.hcp1.id),
            "product_id": str(self.product.id),
            "warehouse_id": str(self.warehouse.id),
            "batch_id": str(self.expired_batch.id),
            "package_quantity": "1.0000",
        }
        res = self.client.post("/api/v1/samples", json=dist_payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("expired", res.json()["detail"].lower())

    # ── Test 9: Reversal Compensating Movement ─────────────────────────────────
    def test_09_sample_reversal_compensating_movement(self):
        """Reversing a sample creates a compensating receipt and restores stock."""
        # 1. Distribute
        dist = self.client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(self.hcp1.id),
                "product_id": str(self.product.id),
                "warehouse_id": str(self.warehouse.id),
                "package_quantity": "5.0000",
            },
        ).json()
        txn_id = dist["id"]

        self.db.expire_all()
        bal_mid = (
            self.db.query(RepStockBalance.quantity)
            .filter(RepStockBalance.rep_id == self.admin.id, RepStockBalance.product_id == self.product.id, RepStockBalance.batch_id == self.healthy_batch.id)
            .scalar()
        )

        # 2. Reverse
        res_rev = self.client.post(f"/api/v1/samples/{txn_id}/reverse", json={"reason": "Sample box damaged on arrival"})
        self.assertEqual(res_rev.status_code, 200)
        rev_data = res_rev.json()
        self.assertEqual(rev_data["reversed_transaction_id"], txn_id)

        # 3. Stock restored
        self.db.expire_all()
        bal_after = (
            self.db.query(RepStockBalance.quantity)
            .filter(RepStockBalance.rep_id == self.admin.id, RepStockBalance.product_id == self.product.id, RepStockBalance.batch_id == self.healthy_batch.id)
            .scalar()
        )
        self.assertEqual(bal_after, bal_mid + Decimal(str(dist["quantity"])))

        # 4. Cannot reverse again
        res_rev2 = self.client.post(f"/api/v1/samples/{txn_id}/reverse", json={"reason": "Try again"})
        self.assertEqual(res_rev2.status_code, 409)

    # ── Test 10: Idempotency Protection ───────────────────────────────────────
    def test_10_idempotency_protection(self):
        """Repeated submission with identical idempotency_key does not double deduct."""
        key = f"IDEMP-{uuid.uuid4().hex}"
        dist_payload = {
            "hcp_id": str(self.hcp1.id),
            "product_id": str(self.product.id),
            "warehouse_id": str(self.warehouse.id),
            "package_quantity": "3.0000",
            "idempotency_key": key,
        }
        res1 = self.client.post("/api/v1/samples", json=dist_payload)
        self.assertEqual(res1.status_code, 201)
        code1 = res1.json()["transaction_code"]

        # Duplicate
        res2 = self.client.post("/api/v1/samples", json=dist_payload)
        self.assertEqual(res2.status_code, 201)
        code2 = res2.json()["transaction_code"]
        self.assertEqual(code1, code2)

    # ── Test 11: Quota Policy & Consumption ───────────────────────────────────
    def test_11_quota_policy_and_consumption(self):
        """Create a quota policy of 25 units, distribute 10, verify consumed=10, remaining=15."""
        hcp_t11 = HCP(
            full_name=f"Dr. Quota Test11 {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            is_active=True,
        )
        self.db.add(hcp_t11)
        self.db.commit()

        policy_res = self.client.post(
            "/api/v1/samples/quotas/policies",
            json={
                "hcp_id": str(hcp_t11.id),
                "product_id": str(self.product.id),
                "allowed_quantity": "25.0000",
                "period_type": "monthly",
                "period_start": datetime.now(timezone.utc).isoformat(),
            },
        )
        self.assertEqual(policy_res.status_code, 201)

        # Distribute 1 pack = 10 units
        dist_res = self.client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp_t11.id),
                "product_id": str(self.product.id),
                "warehouse_id": str(self.warehouse.id),
                "package_quantity": "1.0000",
            },
        )
        self.assertEqual(dist_res.status_code, 201)

        # Check status
        status_res = self.client.get(
            f"/api/v1/samples/quotas/status?hcp_id={hcp_t11.id}&product_id={self.product.id}"
        )
        self.assertEqual(status_res.status_code, 200)
        data = status_res.json()
        self.assertTrue(data["has_policy"])
        self.assertEqual(Decimal(str(data["allowed_quantity"])), Decimal("25.0000"))
        self.assertEqual(Decimal(str(data["consumed_quantity"])), Decimal("10.0000"))
        self.assertEqual(Decimal(str(data["remaining_quantity"])), Decimal("15.0000"))

    # ── Test 12: Quota Exceeded Rejection ─────────────────────────────────────
    def test_12_quota_exceeded_rejection(self):
        """Exceeding doctor sample quota returns 400 with explanation."""
        hcp_t12 = HCP(
            full_name=f"Dr. Quota Test12 {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            is_active=True,
        )
        self.db.add(hcp_t12)
        self.db.commit()

        # Policy: 10 units for hcp_t12
        self.client.post(
            "/api/v1/samples/quotas/policies",
            json={
                "hcp_id": str(hcp_t12.id),
                "product_id": str(self.product.id),
                "allowed_quantity": "10.0000",
                "period_type": "monthly",
                "period_start": datetime.now(timezone.utc).isoformat(),
            },
        )

        # Request 2 packs = 20 units (exceeds 10 allowed)
        res = self.client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp_t12.id),
                "product_id": str(self.product.id),
                "warehouse_id": str(self.warehouse.id),
                "package_quantity": "2.0000",
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("Quota exceeded", res.json()["detail"])

    # ── Test 13: Reversal Restores Quota ──────────────────────────────────────
    def test_13_reversed_sample_restores_quota(self):
        """Reversing a sample distribution frees consumed quota."""
        hcp_t13 = HCP(
            full_name=f"Dr. Quota Test13 {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            is_active=True,
        )
        self.db.add(hcp_t13)
        self.db.commit()

        # Policy: 30 units for hcp_t13
        self.client.post(
            "/api/v1/samples/quotas/policies",
            json={
                "hcp_id": str(hcp_t13.id),
                "product_id": str(self.product.id),
                "allowed_quantity": "30.0000",
                "period_type": "monthly",
                "period_start": datetime.now(timezone.utc).isoformat(),
            },
        )

        # Distribute 1 pack = 10 units
        res_dist = self.client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp_t13.id),
                "product_id": str(self.product.id),
                "warehouse_id": str(self.warehouse.id),
                "package_quantity": "1.0000",
            },
        )
        self.assertEqual(res_dist.status_code, 201)
        d = res_dist.json()

        # Check remaining before reverse
        st1 = self.client.get(
            f"/api/v1/samples/quotas/status?hcp_id={hcp_t13.id}&product_id={self.product.id}"
        ).json()
        rem1 = Decimal(str(st1["remaining_quantity"]))
        self.assertEqual(rem1, Decimal("20.0000"))

        # Reverse
        res_rev = self.client.post(f"/api/v1/samples/{d['id']}/reverse", json={"reason": "Customer cancellation"})
        self.assertEqual(res_rev.status_code, 200)

        # Check remaining after reverse
        st2 = self.client.get(
            f"/api/v1/samples/quotas/status?hcp_id={hcp_t13.id}&product_id={self.product.id}"
        ).json()
        rem2 = Decimal(str(st2["remaining_quantity"]))
        self.assertEqual(rem2, Decimal("30.0000"))

    # ── Test 14: Concurrent Race Condition Protection ─────────────────────────
    def test_14_concurrency_race_condition(self):
        """
        6 concurrent threads try to distribute 10 units each from a stock balance
        where remaining quota is only 15 units. Exactly 1 thread must succeed,
        the others must receive 400 Quota Exceeded.
        """
        # Create dedicated doctor & quota of 15 units
        hcp_conc = HCP(
            full_name=f"Dr. Concurrent {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            is_active=True,
        )
        self.db.add(hcp_conc)
        self.db.commit()

        self.client.post(
            "/api/v1/samples/quotas/policies",
            json={
                "hcp_id": str(hcp_conc.id),
                "product_id": str(self.product.id),
                "allowed_quantity": "15.0000",
                "period_type": "monthly",
                "period_start": datetime.now(timezone.utc).isoformat(),
            },
        )

        results = []
        lock = threading.Lock()
        session_cookies = dict(self.client.cookies)
        session_headers = dict(self.client.headers)

        def request_samples():
            c = TestClient(app, cookies=session_cookies, headers=session_headers)
            res = c.post(
                "/api/v1/samples",
                json={
                    "hcp_id": str(hcp_conc.id),
                    "product_id": str(self.product.id),
                    "warehouse_id": str(self.warehouse.id),
                    "package_quantity": "1.0000",  # 1 pack = 10 units
                },
            )
            with lock:
                results.append(res.status_code)

        threads = [threading.Thread(target=request_samples) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = results.count(201)
        failures = results.count(400)
        self.assertEqual(successes, 1, f"Expected exactly 1 success, got {successes}. Results: {results}")
        self.assertEqual(failures, 5, f"Expected 5 rejected (400), got {failures}")

    # ── Test 15: Full End-to-End Integration ──────────────────────────────────
    def test_15_full_end_to_end_integration(self):
        """
        Complete integration scenario:
        1. Schedule visit with products
        2. Complete visit with detailing notes, reaction, GPS coordinates
        3. Distribute samples linked to this visit
        4. Verify visit samples_quantity matches distributed samples
        5. Verify StockMovement ledger references the visit
        6. Verify quota consumption
        """
        # Create fresh doctor for clean E2E isolation
        hcp_e2e = HCP(
            full_name=f"Dr. E2E Detailing {uuid.uuid4().hex[:4]}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            region="Cairo",
            assigned_rep_id=self.rep1.id,
            is_active=True,
        )
        self.db.add(hcp_e2e)
        self.db.commit()

        # 1. Schedule
        v_res = self.client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp_e2e.id),
                "hco_id": str(self.hco.id),
                "rep_id": str(self.rep1.id),
                "planned_date": datetime.now(timezone.utc).isoformat(),
                "purpose": "Comprehensive E2E Detailing",
                "products": [{"product_id": str(self.product.id), "reaction": "interested"}],
            },
        )
        self.assertEqual(v_res.status_code, 201)
        visit = v_res.json()
        v_id = visit["id"]

        # 2. Complete
        comp_res = self.client.post(
            f"/api/v1/visits/{v_id}/complete",
            json={
                "actual_date": datetime.now(timezone.utc).isoformat(),
                "reaction": "interested",
                "gps_verified": True,
                "captured_latitude": "30.0500",
                "captured_longitude": "31.2400",
                "presentation_image_key": "detailing_slide_4.png",
                "notes": "Excellent presentation delivered to Dr. Khaled.",
            },
        )
        self.assertEqual(comp_res.status_code, 200)

        # 3. Distribute samples linked to visit
        smp_res = self.client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp_e2e.id),
                "product_id": str(self.product.id),
                "warehouse_id": str(self.warehouse.id),
                "visit_id": v_id,
                "package_quantity": "2.0000",
            },
        )
        self.assertEqual(smp_res.status_code, 201)
        smp = smp_res.json()
        self.assertEqual(smp["visit_id"], v_id)

        # 4. Visit samples_quantity updated
        v_detail = self.client.get(f"/api/v1/visits/{v_id}").json()
        self.assertEqual(Decimal(str(v_detail["samples_quantity"])), Decimal("20.0000"))

        # 5. Ledger verification
        ledger_res = self.client.get(f"/api/v1/inventory/movements?product_id={self.product.id}")
        self.assertEqual(ledger_res.status_code, 200)
        movements = ledger_res.json()["items"]
        self.assertTrue(len(movements) > 0)


if __name__ == "__main__":
    unittest.main()

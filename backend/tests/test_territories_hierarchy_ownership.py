import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.territory import Territory
from app.models.user import User


class TestTerritoriesHierarchyAndOwnership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert "test" in settings.DATABASE_URL.lower(), "Must run against test DB"
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        limiter.reset()
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(
                text(
                    "TRUNCATE TABLE audit_logs, sessions, user_territory_assignments, "
                    "territories, user_permissions, users CASCADE;"
                )
            )

        self.admin = User(
            id=uuid.uuid4(),
            email="admin_terr@navigen.com",
            full_name="Terr Admin",
            password_hash=hash_password("Password123!"),
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.bum = User(
            id=uuid.uuid4(),
            email="bum_terr@navigen.com",
            full_name="Gharbia BUM",
            password_hash=hash_password("Password123!"),
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.flm = User(
            id=uuid.uuid4(),
            email="flm_terr@navigen.com",
            full_name="Mahalla FLM",
            password_hash=hash_password("Password123!"),
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add_all([self.admin, self.bum, self.flm])
        self.db.flush()

        self.rep1 = User(
            id=uuid.uuid4(),
            email="rep1_terr@navigen.com",
            full_name="Rep Tanta",
            password_hash=hash_password("Password123!"),
            role="rep",
            manager_id=self.bum.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.rep2 = User(
            id=uuid.uuid4(),
            email="rep2_terr@navigen.com",
            full_name="Rep Mahalla",
            password_hash=hash_password("Password123!"),
            role="rep",
            manager_id=self.flm.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        self.db.add_all([self.rep1, self.rep2])
        self.db.commit()

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _login(self, email: str) -> dict:
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
        self.assertEqual(res.status_code, 200, res.text)
        return dict(res.cookies)

    def test_hierarchy_ownership_inheritance_scoping_and_conflict_safety(self):
        admin_cookies = self._login("admin_terr@navigen.com")
        bum_cookies = self._login("bum_terr@navigen.com")
        flm_cookies = self._login("flm_terr@navigen.com")
        rep1_cookies = self._login("rep1_terr@navigen.com")
        rep2_cookies = self._login("rep2_terr@navigen.com")

        # 1. Create Governorate -> Brick
        gov_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Gharbia", "name_ar": "الغربية", "level": "governorate", "primary_manager_id": str(self.bum.id)},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(gov_res.status_code, 201, gov_res.text)
        gov_id = gov_res.json()["id"]

        # Old levels (country, city, district, area) are rejected
        for legacy_lvl in ("country", "city", "district", "area"):
            bad_lvl = self.client.post(
                "/api/v1/crm/territories",
                json={"name": f"Bad {legacy_lvl}", "level": legacy_lvl, "parent_id": gov_id if legacy_lvl != "country" else None},
                cookies=admin_cookies,
                headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
            )
            self.assertEqual(bad_lvl.status_code, 422, f"Expected 422 for {legacy_lvl}, got {bad_lvl.status_code}")

        # Brick without governorate parent rejected
        bad_brick = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Orphan Brick", "level": "brick"},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(bad_brick.status_code, 400)

        tanta_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Tanta", "name_ar": "طنطا", "level": "brick", "parent_id": gov_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(tanta_res.status_code, 201, tanta_res.text)
        tanta_id = tanta_res.json()["id"]
        # Inherits BUM from Gharbia
        self.assertEqual(tanta_res.json()["effective_manager_id"], str(self.bum.id))
        self.assertTrue(tanta_res.json()["is_inherited_manager"])

        # Duplicate under same parent rejected
        dup_tanta = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "tanta", "level": "brick", "parent_id": gov_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(dup_tanta.status_code, 409)

        # Brick under a Brick is refused with a clear message
        brick_under_brick = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Tanta East", "level": "brick", "parent_id": tanta_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(brick_under_brick.status_code, 400)
        self.assertIn("Brick", brick_under_brick.json()["detail"])

        # Circular parent rejected (governorate cannot be placed under brick)
        circ = self.client.put(
            f"/api/v1/crm/territories/{gov_id}",
            json={"parent_id": tanta_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(circ.status_code, 400)

        # 2 & 3. Child brick Mahalla overrides inherited BUM with FLM (same management level)
        mahalla_res = self.client.post(
            "/api/v1/crm/territories",
            json={
                "name": "El Mahalla El Kubra",
                "level": "brick",
                "parent_id": gov_id,
                "primary_manager_id": str(self.flm.id),
            },
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(mahalla_res.status_code, 201, mahalla_res.text)
        mahalla_id = mahalla_res.json()["id"]
        self.assertEqual(mahalla_res.json()["effective_manager_id"], str(self.flm.id))
        self.assertFalse(mahalla_res.json()["is_inherited_manager"])

        # 4. Assign Reps to bricks
        a1 = self.client.post(
            f"/api/v1/crm/territories/{tanta_id}/assign",
            json={"user_id": str(self.rep1.id), "role_in_territory": "assigned_rep"},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(a1.status_code, 200, a1.text)

        a2 = self.client.post(
            f"/api/v1/crm/territories/{mahalla_id}/assign",
            json={"user_id": str(self.rep2.id), "role_in_territory": "assigned_rep"},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(a2.status_code, 200, a2.text)

        # 5. BUM (on Gharbia) inherits down to Tanta brick; FLM (on Mahalla brick) sees only Mahalla brick
        bum_list = self.client.get("/api/v1/crm/territories", cookies=bum_cookies).json()["items"]
        bum_ids = {t["id"] for t in bum_list}
        self.assertIn(gov_id, bum_ids)
        self.assertIn(tanta_id, bum_ids)
        self.assertNotIn(mahalla_id, bum_ids)  # Overridden by FLM!

        flm_list = self.client.get("/api/v1/crm/territories", cookies=flm_cookies).json()["items"]
        flm_ids = {t["id"] for t in flm_list}
        self.assertEqual(flm_ids, {mahalla_id})

        # 6. Rep cannot mutate or access another Rep's restricted territory
        self.assertEqual(
            self.client.post(
                f"/api/v1/crm/territories/{mahalla_id}/assign",
                json={"user_id": str(self.rep1.id)},
                cookies=rep1_cookies,
                headers={"X-CSRF-Token": rep1_cookies.get("navigen_csrf", "")},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get(f"/api/v1/crm/territories/{mahalla_id}", cookies=rep1_cookies).status_code, 403)
        rep2_list = self.client.get("/api/v1/crm/territories", cookies=rep2_cookies).json()["items"]
        self.assertEqual({t["id"] for t in rep2_list}, {mahalla_id})

        # 7. Hierarchy conflict detection & preserving manager_id
        conflict_res = self.client.post(
            f"/api/v1/crm/territories/{mahalla_id}/assign",
            json={"user_id": str(self.rep1.id)},  # rep1 reports to BUM, mahalla owned by FLM
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(conflict_res.status_code, 409)

        # Explicit confirmation succeeds WITHOUT changing rep1.manager_id
        confirm_res = self.client.post(
            f"/api/v1/crm/territories/{mahalla_id}/assign",
            json={"user_id": str(self.rep1.id), "confirm_hierarchy_conflict": True},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.db.expire_all()
        self.assertEqual(self.db.get(User, self.rep1.id).manager_id, self.bum.id)

    def test_db_constraint_and_two_level_migration_reparenting(self):
        from sqlalchemy.exc import IntegrityError
        import importlib
        mig = importlib.import_module("migrations.versions.p6q7r8s9t0u1_territory_levels_governorate_brick")

        # 1. DB check constraint rejects legacy levels
        bad = Territory(name="Bad DB Level", level="city")
        self.db.add(bad)
        with self.assertRaises(IntegrityError):
            self.db.flush()
        self.db.rollback()

        # 2. Verify migration upgrade converts country->governorate, city/district/area->brick, and re-parents nested bricks
        # Temporarily drop constraint, insert legacy multi-level tree, run migration upgrade logic
        self.db.execute(text("ALTER TABLE territories DROP CONSTRAINT chk_territory_level"))
        c_id, g_id, ci_id, d_id, a_id = [uuid.uuid4() for _ in range(5)]
        self.db.execute(
            text(
                "INSERT INTO territories (id, name, level, parent_id, target, target_currency, is_active, created_at, updated_at) VALUES "
                "(:c, 'Egypt', 'country', NULL, 0, 'EGP', true, now(), now()), "
                "(:g, 'Gharbia', 'governorate', :c, 0, 'EGP', true, now(), now()), "
                "(:ci, 'Tanta', 'city', :g, 0, 'EGP', true, now(), now()), "
                "(:d, 'Tanta 1', 'district', :ci, 0, 'EGP', true, now(), now()), "
                "(:a, 'El Bahr St', 'area', :d, 0, 'EGP', true, now(), now())"
            ),
            {"c": c_id, "g": g_id, "ci": ci_id, "d": d_id, "a": a_id},
        )
        self.db.execute(
            text("ALTER TABLE territories ADD CONSTRAINT chk_territory_level CHECK (level IN ('country', 'governorate', 'city', 'district', 'area'))")
        )
        self.db.commit()

        # Run migration upgrade logic via Alembic Op
        from alembic.runtime.migration import MigrationContext
        from alembic.operations import Operations
        with self.engine.begin() as conn:
            ctx = MigrationContext.configure(conn)
            with Operations.context(ctx):
                mig.upgrade()

        self.db.expire_all()
        c = self.db.get(Territory, c_id)
        g = self.db.get(Territory, g_id)
        ci = self.db.get(Territory, ci_id)
        d = self.db.get(Territory, d_id)
        a = self.db.get(Territory, a_id)

        self.assertEqual(c.level, "governorate")
        self.assertEqual(g.level, "governorate")
        self.assertEqual(ci.level, "brick")
        self.assertEqual(d.level, "brick")
        self.assertEqual(a.level, "brick")
        # Nested bricks (district & area) re-parented to their ancestor governorate (Gharbia)
        self.assertEqual(ci.parent_id, g_id)
        self.assertEqual(d.parent_id, g_id)
        self.assertEqual(a.parent_id, g_id)

    def test_orphan_brick_migration_and_strict_parent_rules(self):
        import importlib
        from alembic.runtime.migration import MigrationContext
        from alembic.operations import Operations

        uid = uuid.uuid4().hex[:6]
        admin_cookies = self._login("admin_terr@navigen.com")
        csrf_hdr = {"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")}

        # 1. Brick cannot be created without a parent
        r_no_parent = self.client.post(
            "/api/v1/crm/territories",
            json={"name": f"Orphan Brick {uid}", "level": "brick"},
            cookies=admin_cookies,
            headers=csrf_hdr,
        )
        self.assertEqual(r_no_parent.status_code, 400)

        # 2. Governorate cannot be given a parent
        g1 = self.client.post(
            "/api/v1/crm/territories",
            json={"name": f"Gov A {uid}", "level": "governorate"},
            cookies=admin_cookies,
            headers=csrf_hdr,
        )
        self.assertEqual(g1.status_code, 201, g1.text)
        g1_id = g1.json()["id"]

        r_gov_parent = self.client.post(
            "/api/v1/crm/territories",
            json={"name": f"Gov B {uid}", "level": "governorate", "parent_id": g1_id},
            cookies=admin_cookies,
            headers=csrf_hdr,
        )
        self.assertEqual(r_gov_parent.status_code, 400)

        # 3. Valid brick under governorate succeeds, and cannot be updated to null parent
        b1 = self.client.post(
            "/api/v1/crm/territories",
            json={"name": f"Brick A {uid}", "level": "brick", "parent_id": g1_id},
            cookies=admin_cookies,
            headers=csrf_hdr,
        )
        self.assertEqual(b1.status_code, 201, b1.text)
        b1_id = b1.json()["id"]

        r_clear = self.client.put(
            f"/api/v1/crm/territories/{b1_id}",
            json={"clear_parent": True},
            cookies=admin_cookies,
            headers=csrf_hdr,
        )
        self.assertEqual(r_clear.status_code, 400)

        # 4. Migration q7r8s9t0u1v2 re-parents orphaned brick by region match and leaves unmatched alone (idempotent)
        mig_orphan = importlib.import_module("migrations.versions.q7r8s9t0u1v2_reparent_orphaned_bricks_by_region")
        gov_m_id, brick_match_id, brick_unmatched_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        gov_m_name = f"Dakahlia {uid}"
        self.db.execute(
            text(
                "INSERT INTO territories (id, name, level, parent_id, region, target, target_currency, is_active, created_at, updated_at) VALUES "
                "(:g, :gname, 'governorate', NULL, NULL, 0, 'EGP', true, now(), now()), "
                "(:bm, :bmname, 'brick', NULL, :breg, 0, 'EGP', true, now(), now()), "
                "(:bu, :buname, 'brick', NULL, 'no_such_gov_xyz', 0, 'EGP', true, now(), now())"
            ),
            {
                "g": gov_m_id,
                "gname": gov_m_name,
                "bm": brick_match_id,
                "bmname": f"Mansoura {uid}",
                "breg": f"  {gov_m_name.lower()}  ",
                "bu": brick_unmatched_id,
                "buname": f"Unknown Brick {uid}",
            },
        )
        self.db.commit()

        with self.engine.begin() as conn:
            ctx = MigrationContext.configure(conn)
            with Operations.context(ctx):
                mig_orphan.upgrade()
                mig_orphan.upgrade()  # idempotent

        self.db.expire_all()
        self.assertEqual(self.db.get(Territory, brick_match_id).parent_id, gov_m_id)
        self.assertIsNone(self.db.get(Territory, brick_unmatched_id).parent_id)

    def test_territory_scoped_targets_expand_governorate_to_bricks_without_double_counting(self):
        from datetime import date, datetime, timezone
        from decimal import Decimal
        from app.models.invoice import Invoice, InvoiceLine
        from app.models.product import Product
        from app.models.sell_out import Distributor
        from app.schemas.target import TargetCreate
        from app.services import target_service

        uid = uuid.uuid4().hex[:6]
        gov = Territory(name=f"Target Gov {uid}", level="governorate", parent_id=None, is_active=True)
        self.db.add(gov)
        self.db.flush()
        brick1 = Territory(name=f"Target Brick 1 {uid}", level="brick", parent_id=gov.id, is_active=True)
        brick2 = Territory(name=f"Target Brick 2 {uid}", level="brick", parent_id=gov.id, is_active=True)
        self.db.add_all([brick1, brick2])
        self.db.flush()

        dist_b1 = Distributor(name=f"Dist B1 {uid}", code=f"DB1-{uid}", territory_id=brick1.id, is_active=True)
        dist_gov = Distributor(name=f"Dist Gov {uid}", code=f"DG-{uid}", territory_id=gov.id, is_active=True)
        prod = Product(name=f"Prod T {uid}", code=f"PT-{uid}", current_price=Decimal("20.00"), is_active=True)
        self.db.add_all([dist_b1, dist_gov, prod])
        self.db.flush()

        issue_dt = date(2026, 10, 15)
        p_start = datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc)
        p_end = datetime(2026, 10, 31, 23, 59, 59, tzinfo=timezone.utc)

        def _make_inv(dist_id, qty, total):
            inv = Invoice(
                invoice_number=f"INV-T-{uuid.uuid4().hex[:6]}",
                supplier_id="NAVIGEN_PHARM",
                supplier_name="Navigen Pharm",
                distributor_id=dist_id,
                issue_date=issue_dt,
                currency="EGP",
                status="issued",
                subtotal=total,
                discount_amount=Decimal("0.00"),
                taxable_amount=total,
                tax_amount=Decimal("0.00"),
                total_amount=total,
                credited_amount=Decimal("0.00"),
                remaining_receivable=total,
                created_by_id=self.admin.id,
            )
            self.db.add(inv)
            self.db.flush()
            self.db.add(
                InvoiceLine(
                    invoice_id=inv.id,
                    product_id=prod.id,
                    product_name=prod.name,
                    invoiced_package_quantity=qty,
                    invoiced_quantity=qty,
                    base_unit="unit",
                    unit_price=Decimal("20.00"),
                    line_subtotal=total,
                    line_discount=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    line_total=total,
                    credited_quantity=Decimal("0.0000"),
                    credited_amount=Decimal("0.00"),
                )
            )

        # Invoice on child brick1: 10 units = 200.00; Invoice directly on governorate: 5 units = 100.00
        _make_inv(dist_b1.id, Decimal("10"), Decimal("200.00"))
        _make_inv(dist_gov.id, Decimal("5"), Decimal("100.00"))
        self.db.commit()

        t_gov_val = target_service.create_target(
            self.db,
            TargetCreate(
                name=f"Gov Val {uid}",
                target_type="sales_value",
                scope_type="territory",
                scope_id=str(gov.id),
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("1000"),
            ),
            self.admin,
        )
        t_gov_qty = target_service.create_target(
            self.db,
            TargetCreate(
                name=f"Gov Qty {uid}",
                target_type="sales_quantity",
                scope_type="territory",
                scope_id=str(gov.id),
                product_id=prod.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("50"),
            ),
            self.admin,
        )
        t_b1_qty = target_service.create_target(
            self.db,
            TargetCreate(
                name=f"B1 Qty {uid}",
                target_type="sales_quantity",
                scope_type="territory",
                scope_id=str(brick1.id),
                product_id=prod.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("50"),
            ),
            self.admin,
        )

        ach_gov_val = target_service.get_target_achievement(self.db, uuid.UUID(str(t_gov_val["id"])), self.admin)
        ach_gov_qty = target_service.get_target_achievement(self.db, uuid.UUID(str(t_gov_qty["id"])), self.admin)
        ach_b1_qty = target_service.get_target_achievement(self.db, uuid.UUID(str(t_b1_qty["id"])), self.admin)

        # Governorate target includes child brick1 (200) + direct governorate (100) = 300, no double-counting
        self.assertEqual(Decimal(str(ach_gov_val["achieved_value"])), Decimal("300.00"))
        self.assertEqual(Decimal(str(ach_gov_qty["achieved_value"])), Decimal("15"))
        # Brick-scoped target counts only brick1 (10)
        self.assertEqual(Decimal(str(ach_b1_qty["achieved_value"])), Decimal("10"))

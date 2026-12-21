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

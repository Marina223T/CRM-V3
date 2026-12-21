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

        # 1. Create Governorate -> City -> Smaller Area
        gov_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Gharbia", "name_ar": "الغربية", "level": "governorate", "primary_manager_id": str(self.bum.id)},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(gov_res.status_code, 201, gov_res.text)
        gov_id = gov_res.json()["id"]

        # City without governorate parent rejected
        bad_city = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Orphan City", "level": "city"},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(bad_city.status_code, 400)

        tanta_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Tanta", "name_ar": "طنطا", "level": "city", "parent_id": gov_id},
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
            json={"name": "tanta", "level": "city", "parent_id": gov_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(dup_tanta.status_code, 409)

        # Area under Tanta
        area_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Tanta East", "level": "area", "parent_id": tanta_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(area_res.status_code, 201, area_res.text)
        area_id = area_res.json()["id"]

        # Circular parent rejected
        circ = self.client.put(
            f"/api/v1/crm/territories/{gov_id}",
            json={"parent_id": area_id},
            cookies=admin_cookies,
            headers={"X-CSRF-Token": admin_cookies.get("navigen_csrf", "")},
        )
        self.assertEqual(circ.status_code, 400)

        # 2 & 3. Child city Mahalla overrides inherited BUM with FLM (same management level)
        mahalla_res = self.client.post(
            "/api/v1/crm/territories",
            json={
                "name": "El Mahalla El Kubra",
                "level": "city",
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

        # 4. Assign Reps to city/area
        a1 = self.client.post(
            f"/api/v1/crm/territories/{area_id}/assign",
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

        # 5. BUM and FLM see only their authorized territories
        bum_list = self.client.get("/api/v1/crm/territories", cookies=bum_cookies).json()["items"]
        bum_ids = {t["id"] for t in bum_list}
        self.assertIn(gov_id, bum_ids)
        self.assertIn(tanta_id, bum_ids)
        self.assertIn(area_id, bum_ids)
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

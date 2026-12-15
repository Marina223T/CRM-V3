import unittest
import uuid
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.main import app
from app.models.user import User


class TestCrossOrgReportsAuth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        suffix = uuid.uuid4().hex[:6]
        cls.bum_a = User(id=uuid.uuid4(), email=f"bum_a_{suffix}@navigen.test", full_name=f"BUM A {suffix}", role="business_unit_manager", is_active=True)
        cls.bum_b = User(id=uuid.uuid4(), email=f"bum_b_{suffix}@navigen.test", full_name=f"BUM B {suffix}", role="business_unit_manager", is_active=True)
        cls.flm_a = User(id=uuid.uuid4(), email=f"flm_a_{suffix}@navigen.test", full_name=f"FLM A {suffix}", role="first_line_manager", manager_id=cls.bum_a.id, is_active=True)
        cls.flm_b = User(id=uuid.uuid4(), email=f"flm_b_{suffix}@navigen.test", full_name=f"FLM B {suffix}", role="first_line_manager", manager_id=cls.bum_b.id, is_active=True)
        cls.rep_a = User(id=uuid.uuid4(), email=f"rep_a_{suffix}@navigen.test", full_name=f"Rep A {suffix}", role="rep", manager_id=cls.flm_a.id, is_active=True)
        cls.rep_b = User(id=uuid.uuid4(), email=f"rep_b_{suffix}@navigen.test", full_name=f"Rep B {suffix}", role="rep", manager_id=cls.flm_b.id, is_active=True)
        cls.mkt = User(id=uuid.uuid4(), email=f"mkt_{suffix}@navigen.test", full_name=f"MKT {suffix}", role="marketing_manager", is_active=True)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()

    def test_01_unauthenticated_rejected_on_all_five_endpoints(self):
        app.dependency_overrides.clear()
        for ep in (
            "/api/v1/reports/sales-distribution",
            "/api/v1/reports/visits-medical",
            "/api/v1/reports/targets-performance",
            "/api/v1/reports/financial",
            "/api/v1/reports/inventory",
        ):
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 401, f"Expected 401 for {ep}, got {r.status_code}")

    def test_02_bum_a_cannot_expand_scope_to_rep_b(self):
        app.dependency_overrides[get_current_user] = lambda: self.bum_a
        try:
            for ep in (
                f"/api/v1/reports/sales-distribution?rep_id={self.rep_b.id}",
                f"/api/v1/reports/visits-medical?rep_id={self.rep_b.id}",
                f"/api/v1/reports/targets-performance?rep_id={self.rep_b.id}",
            ):
                r = self.client.get(ep)
                self.assertEqual(r.status_code, 200)
                body = r.json()
                for item in body.get("items", []):
                    self.assertNotEqual(item.get("rep_name"), self.rep_b.full_name)
                for rep_row in body.get("by_rep", []):
                    self.assertNotEqual(rep_row.get("rep_id"), str(self.rep_b.id))

            self.assertEqual(self.client.get("/api/v1/reports/financial").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/reports/inventory").status_code, 200)
        finally:
            app.dependency_overrides.clear()

    def test_03_flm_a_cannot_expand_scope_to_rep_b(self):
        app.dependency_overrides[get_current_user] = lambda: self.flm_a
        try:
            for ep in (
                f"/api/v1/reports/sales-distribution?rep_id={self.rep_b.id}",
                f"/api/v1/reports/visits-medical?rep_id={self.rep_b.id}",
                f"/api/v1/reports/targets-performance?rep_id={self.rep_b.id}",
            ):
                r = self.client.get(ep)
                self.assertEqual(r.status_code, 200)
                body = r.json()
                for item in body.get("items", []):
                    self.assertNotEqual(item.get("rep_name"), self.rep_b.full_name)
                for rep_row in body.get("by_rep", []):
                    self.assertNotEqual(rep_row.get("rep_id"), str(self.rep_b.id))
        finally:
            app.dependency_overrides.clear()

    def test_04_marketing_manager_rejected_on_financial_report(self):
        app.dependency_overrides[get_current_user] = lambda: self.mkt
        try:
            r = self.client.get("/api/v1/reports/financial")
            self.assertEqual(r.status_code, 403)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()

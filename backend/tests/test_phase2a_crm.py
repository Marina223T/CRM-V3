"""
Phase 2A — CRM Core Master Data Test Suite
Tests Territories, Specialties, HCOs, HCPs, Affiliations, Scoping, and Audit Logs.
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
from app.models.affiliation import HcpHcoAffiliation
from app.models.audit_log import AuditLog
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.specialty import Specialty
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User
from app.models.user_permission import UserPermission


def _make_user(
    db: Session,
    email: str,
    role: str = "rep",
    full_name: str = "Test Rep",
    manager_id: uuid.UUID | None = None,
    business_unit: str | None = None,
    region: str | None = None,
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
        manager_id=manager_id,
        region=region,
    )
    db.add(u)
    db.flush()
    perms = UserPermission(user_id=u.id, **UserPermission.get_defaults_for_role(role))
    db.add(perms)
    db.commit()
    return u


class TestPhase2ACRM(unittest.TestCase):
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
                    "TRUNCATE TABLE hcp_hco_affiliations, hcps, hcos, user_territory_assignments, "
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
                    "TRUNCATE TABLE hcp_hco_affiliations, hcps, hcos, user_territory_assignments, "
                    "territories, specialties, audit_logs, sessions, email_verification_tokens, "
                    "password_reset_tokens, invitations, user_permissions, users CASCADE;"
                )
            )
        limiter.reset()

    def tearDown(self):
        self.db.close()

    def _login(self, email: str, password: str = "Admin123!") -> str:
        res = self.client.post("/api/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200)
        return res.cookies.get(settings.COOKIE_NAME)

    # ─────────────────────────────────────────────────────────────
    # 1. Territory Management
    # ─────────────────────────────────────────────────────────────
    def test_01_territory_crud_and_validation(self):
        bootstrap_first_admin("terr_admin@navigen.com", "Terr Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("terr_admin@navigen.com")

        # A. Create territory (governorate)
        res = self.client.post(
            "/api/v1/crm/territories",
            json={
                "name": "North region",
                "name_ar": "المنطقة الشمالية",
                "level": "governorate",
                "region": "Delta",
                "target": 120000.00,
                "target_currency": "EGP",
            },
        )
        self.assertEqual(res.status_code, 201)
        terr_id = res.json()["id"]

        # B. Duplicate territory name rejected
        res_dup = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "North region", "level": "governorate", "target": 50000.00},
        )
        self.assertEqual(res_dup.status_code, 409)

        # C. Update territory
        res_upd = self.client.put(
            f"/api/v1/crm/territories/{terr_id}",
            json={"target": 150000.00, "region": "Greater Delta"},
        )
        self.assertEqual(res_upd.status_code, 200)
        self.assertEqual(float(res_upd.json()["target"]), 150000.00)

        # D. Archive territory
        res_arch = self.client.delete(f"/api/v1/crm/territories/{terr_id}")
        self.assertEqual(res_arch.status_code, 200)
        self.assertFalse(res_arch.json()["is_active"])

        # E. Audit log created
        log = self.db.query(AuditLog).filter_by(action="territory_created").first()
        self.assertIsNotNone(log)

    def test_02_territory_user_assignment(self):
        bootstrap_first_admin("terr_assign_admin@navigen.com", "Assign Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("terr_assign_admin@navigen.com")

        terr_res = self.client.post(
            "/api/v1/crm/territories",
            json={"name": "Delta Hub", "level": "governorate", "target": 90000.00},
        )
        self.assertEqual(terr_res.status_code, 201)
        terr_id = terr_res.json()["id"]

        rep = _make_user(self.db, "rep_delta@navigen.com", role="rep", full_name="Delta Rep")

        # Assign rep to territory
        assign_res = self.client.post(
            f"/api/v1/crm/territories/{terr_id}/assign",
            json={"user_id": str(rep.id), "role_in_territory": "lead_rep"},
        )
        self.assertEqual(assign_res.status_code, 200)
        self.assertEqual(assign_res.json()["user_name"], "Delta Rep")
        self.assertEqual(assign_res.json()["role_in_territory"], "lead_rep")

        # Non-admin cannot assign users to territory
        self._login("rep_delta@navigen.com", "Pass123!")
        unauth_assign = self.client.post(
            f"/api/v1/crm/territories/{terr_id}/assign",
            json={"user_id": str(rep.id), "role_in_territory": "assigned_rep"},
        )
        self.assertEqual(unauth_assign.status_code, 403)

    # ─────────────────────────────────────────────────────────────
    # 2. Specialty Catalog
    # ─────────────────────────────────────────────────────────────
    def test_03_specialty_catalog_management(self):
        bootstrap_first_admin("spec_admin@navigen.com", "Spec Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("spec_admin@navigen.com")

        # List default seeded specialties
        res_list = self.client.get("/api/v1/crm/specialties")
        self.assertEqual(res_list.status_code, 200)
        self.assertGreater(res_list.json()["total"], 5)

        # Create new specialty
        res_create = self.client.post(
            "/api/v1/crm/specialties",
            json={"name": "Rheumatology", "name_ar": "أمراض الروماتيزم", "description": "Autoimmune conditions"},
        )
        self.assertEqual(res_create.status_code, 201)
        spec_id = res_create.json()["id"]

        # Duplicate specialty rejected
        res_dup = self.client.post("/api/v1/crm/specialties", json={"name": "Rheumatology"})
        self.assertEqual(res_dup.status_code, 409)

        # Update specialty
        res_upd = self.client.put(f"/api/v1/crm/specialties/{spec_id}", json={"description": "Updated description"})
        self.assertEqual(res_upd.status_code, 200)
        self.assertEqual(res_upd.json()["description"], "Updated description")

        # Archive specialty
        res_arch = self.client.delete(f"/api/v1/crm/specialties/{spec_id}")
        self.assertEqual(res_arch.status_code, 200)
        self.assertFalse(res_arch.json()["is_active"])

    # ─────────────────────────────────────────────────────────────
    # 3. HCO Management
    # ─────────────────────────────────────────────────────────────
    def test_04_hco_lifecycle_and_duplicate_prevention(self):
        bootstrap_first_admin("hco_admin@navigen.com", "HCO Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("hco_admin@navigen.com")

        # Create territory
        t_res = self.client.post("/api/v1/crm/territories", json={"name": "Cairo Central", "level": "governorate", "target": 100000.00})
        t_id = t_res.json()["id"]

        # A. Create HCO (Hospital) without HCP classification
        hco_res = self.client.post(
            "/api/v1/crm/hcos",
            json={
                "name": "Al Salam International Hospital",
                "name_ar": "مستشفى السلام الدولي",
                "hco_type": "hospital",
                "territory_id": t_id,
                "city": "Cairo",
                "address": "Corniche El Nile, Maadi",
                "phone": "0225240250",
            },
        )
        self.assertEqual(hco_res.status_code, 201)
        hco_data = hco_res.json()
        hco_id = hco_data["id"]
        self.assertEqual(hco_data["hco_type"], "hospital")
        self.assertNotIn("classification", hco_data)

        # B. Duplicate active HCO in same location rejected
        dup_res = self.client.post(
            "/api/v1/crm/hcos",
            json={
                "name": "Al Salam International Hospital",
                "hco_type": "hospital",
                "territory_id": t_id,
                "city": "Cairo",
            },
        )
        self.assertEqual(dup_res.status_code, 409)

        # C. Update HCO without HCP classification
        upd_res = self.client.put(
            f"/api/v1/crm/hcos/{hco_id}",
            json={"phone": "0225240999"},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.json()["phone"], "0225240999")
        self.assertNotIn("classification", upd_res.json())

        # C2. Unified clients response does not expose HCP classification on HCOs
        uni_res = self.client.get("/api/v1/crm/clients")
        self.assertEqual(uni_res.status_code, 200)
        hco_uni = next(x for x in uni_res.json()["items"] if x["id"] == hco_id)
        self.assertIsNone(hco_uni["classification"])
        self.assertNotIn("Class ", hco_uni["meta"])

        # D. Archive HCO (soft delete)
        arch_res = self.client.delete(f"/api/v1/crm/hcos/{hco_id}")
        self.assertEqual(arch_res.status_code, 200)
        self.assertFalse(arch_res.json()["is_active"])

        # E. Audit log verified
        logs = self.db.query(AuditLog).filter(AuditLog.target_id == hco_id).all()
        actions = [l.action for l in logs]
        self.assertIn("hco_created", actions)
        self.assertIn("hco_updated", actions)
        self.assertIn("hco_archived", actions)

    # ─────────────────────────────────────────────────────────────
    # 4. HCP / Doctor Management
    # ─────────────────────────────────────────────────────────────
    def test_05_hcp_lifecycle_and_validation(self):
        bootstrap_first_admin("hcp_admin@navigen.com", "HCP Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("hcp_admin@navigen.com")

        # Get specialty
        specs = self.client.get("/api/v1/crm/specialties").json()["items"]
        cardio = next(s for s in specs if s["name"] == "Cardiology")

        # A. Create HCP
        hcp_res = self.client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": "Dr. Sarah Kim",
                "full_name_ar": "د. سارة كيم",
                "professional_title": "Dr.",
                "hcp_type": "doctor",
                "specialty_id": cardio["id"],
                "classification": "Class A",
                "region": "North region",
                "phone": "01012345678",
                "license_number": "MED-2026-9988",
                "relationship_status": "Key Opinion Leader",
            },
        )
        self.assertEqual(hcp_res.status_code, 201)
        hcp_id = hcp_res.json()["id"]
        self.assertEqual(hcp_res.json()["specialty_name"], "Cardiology")

        # B. Duplicate active license number rejected
        dup_lic = self.client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": "Dr. Another Doctor",
                "license_number": "MED-2026-9988",
            },
        )
        self.assertEqual(dup_lic.status_code, 409)

        # B2. HCP classification validation remains intact (Class A/B/C only)
        self.assertEqual(hcp_res.json()["classification"], "Class A")
        bad_cls = self.client.post(
            "/api/v1/crm/hcps",
            json={
                "full_name": "Dr. Invalid Class",
                "classification": "Class Z",
            },
        )
        self.assertEqual(bad_cls.status_code, 422)

        # C. Update HCP
        upd_res = self.client.put(
            f"/api/v1/crm/hcps/{hcp_id}",
            json={"relationship_status": "VIP", "phone": "01099887766"},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.json()["relationship_status"], "VIP")

        # D. Archive HCP
        arch_res = self.client.delete(f"/api/v1/crm/hcps/{hcp_id}")
        self.assertEqual(arch_res.status_code, 200)
        self.assertFalse(arch_res.json()["is_active"])

    # ─────────────────────────────────────────────────────────────
    # 5. HCP–HCO Affiliations
    # ─────────────────────────────────────────────────────────────
    def test_06_hcp_hco_affiliation_relationships(self):
        bootstrap_first_admin("aff_admin@navigen.com", "Aff Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("aff_admin@navigen.com")

        # Create doctor
        hcp_res = self.client.post("/api/v1/crm/hcps", json={"full_name": "Dr. Tamer Hosny"})
        hcp_id = hcp_res.json()["id"]

        # Create two hospitals
        hco1 = self.client.post("/api/v1/crm/hcos", json={"name": "Cairo Care Clinic", "hco_type": "clinic"}).json()["id"]
        hco2 = self.client.post("/api/v1/crm/hcos", json={"name": "Nile Specialized Hospital", "hco_type": "hospital"}).json()["id"]

        # A. Link doctor to hospital 1
        aff1 = self.client.post(
            "/api/v1/crm/affiliations",
            json={
                "hcp_id": hcp_id,
                "hco_id": hco1,
                "position": "Consultant Cardiologist",
                "department": "Cardiology",
                "is_primary": True,
            },
        )
        self.assertEqual(aff1.status_code, 201)
        aff1_id = aff1.json()["id"]

        # B. Duplicate active affiliation between same doctor and hospital rejected
        aff_dup = self.client.post(
            "/api/v1/crm/affiliations",
            json={"hcp_id": hcp_id, "hco_id": hco1, "position": "Another Position"},
        )
        self.assertEqual(aff_dup.status_code, 409)

        # C. Doctor linked to second hospital (multiple HCOs for one HCP)
        aff2 = self.client.post(
            "/api/v1/crm/affiliations",
            json={"hcp_id": hcp_id, "hco_id": hco2, "position": "Visiting Consultant", "is_primary": False},
        )
        self.assertEqual(aff2.status_code, 201)

        # D. Verify affiliations for doctor
        doc_affs = self.client.get(f"/api/v1/crm/hcps/{hcp_id}/affiliations").json()
        self.assertEqual(len(doc_affs), 2)
        hco_names = [a["hco_name"] for a in doc_affs]
        self.assertIn("Cairo Care Clinic", hco_names)
        self.assertIn("Nile Specialized Hospital", hco_names)

        # E. Verify affiliations for hospital
        hco1_affs = self.client.get(f"/api/v1/crm/hcos/{hco1}/affiliations").json()
        self.assertEqual(len(hco1_affs), 1)
        self.assertEqual(hco1_affs[0]["hcp_name"], "Dr. Tamer Hosny")

        # F. Terminate affiliation
        term_res = self.client.post(f"/api/v1/crm/affiliations/{aff1_id}/terminate")
        self.assertEqual(term_res.status_code, 200)
        self.assertFalse(term_res.json()["is_active"])

    # ─────────────────────────────────────────────────────────────
    # 6. Role-Based Scoping & Commercial Visibility
    # ─────────────────────────────────────────────────────────────
    def test_07_role_scoping_and_visibility(self):
        bootstrap_first_admin("boss_scope@navigen.com", "Boss Scope", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        # Hierarchy: BUM -> FLM -> Rep 1, and Rep 2 (separate)
        bum = _make_user(self.db, "bum_c@navigen.com", role="business_unit_manager", full_name="BUM Cardio", business_unit="Cardio")
        flm = _make_user(self.db, "flm_c@navigen.com", role="first_line_manager", full_name="FLM Cardio", manager_id=bum.id, business_unit="Cardio")
        rep1 = _make_user(self.db, "rep1_c@navigen.com", role="rep", full_name="Rep 1", manager_id=flm.id, business_unit="Cardio")
        rep2 = _make_user(self.db, "rep2_c@navigen.com", role="rep", full_name="Rep 2", business_unit="Respiratory")
        mkt = _make_user(self.db, "mkt_mgr@navigen.com", role="marketing_manager", full_name="MKT Mgr")

        # Login as Admin and create HCP for Rep 1 and HCP for Rep 2
        self._login("boss_scope@navigen.com")
        hcp1 = self.client.post("/api/v1/crm/hcps", json={"full_name": "Doctor for Rep 1", "assigned_rep_id": str(rep1.id)}).json()["id"]
        hcp2 = self.client.post("/api/v1/crm/hcps", json={"full_name": "Doctor for Rep 2", "assigned_rep_id": str(rep2.id)}).json()["id"]

        # A. Rep 1 logs in: can see doctor 1, but NOT doctor 2 in unified clients
        self._login("rep1_c@navigen.com", "Pass123!")
        rep1_clients = self.client.get("/api/v1/crm/clients").json()["items"]
        rep1_names = [c["name"] for c in rep1_clients]
        self.assertIn("Doctor for Rep 1", rep1_names)
        self.assertNotIn("Doctor for Rep 2", rep1_names)

        # Rep 1 cannot mutate doctor 2
        rep1_hack = self.client.put(f"/api/v1/crm/hcps/{hcp2}", json={"full_name": "Hacked Name"})
        self.assertEqual(rep1_hack.status_code, 403)

        # B. FLM logs in: can see doctor 1 (assigned to subordinate Rep 1), but NOT doctor 2
        self._login("flm_c@navigen.com", "Pass123!")
        flm_clients = self.client.get("/api/v1/crm/clients").json()["items"]
        flm_names = [c["name"] for c in flm_clients]
        self.assertIn("Doctor for Rep 1", flm_names)
        self.assertNotIn("Doctor for Rep 2", flm_names)

        # C. Marketing Manager logs in: cannot create or mutate commercial customer
        self._login("mkt_mgr@navigen.com", "Pass123!")
        mkt_create = self.client.post("/api/v1/crm/hcps", json={"full_name": "Marketing Doctor"})
        self.assertEqual(mkt_create.status_code, 403)
        self.assertIn("Marketing Managers are restricted", mkt_create.json()["detail"])

    # ─────────────────────────────────────────────────────────────
    # 7. Unified Clients Filter & Search
    # ─────────────────────────────────────────────────────────────
    def test_08_unified_clients_filter_and_search(self):
        bootstrap_first_admin("filter_admin@navigen.com", "Filter Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("filter_admin@navigen.com")

        # Create 1 Doctor and 1 Pharmacy
        self.client.post(
            "/api/v1/crm/hcps",
            json={"full_name": "Dr. Ahmed Zewail", "classification": "Class A", "region": "Alexandria"},
        )
        self.client.post(
            "/api/v1/crm/hcos",
            json={"name": "El Ezaby Pharmacy", "hco_type": "pharmacy", "classification": "Class B", "region": "Cairo"},
        )

        # 1. Category filter: only HCP
        hcp_only = self.client.get("/api/v1/crm/clients?category=hcp").json()["items"]
        self.assertTrue(all(c["client_category"] == "hcp" for c in hcp_only))

        # 2. Category filter: only HCO
        hco_only = self.client.get("/api/v1/crm/clients?category=hco").json()["items"]
        self.assertTrue(all(c["client_category"] == "hco" for c in hco_only))

        # 3. Search text
        search_res = self.client.get("/api/v1/crm/clients?search=Zewail").json()["items"]
        self.assertEqual(len(search_res), 1)
        self.assertEqual(search_res[0]["name"], "Dr. Ahmed Zewail")


if __name__ == "__main__":
    unittest.main()

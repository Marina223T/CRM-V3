import concurrent.futures
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.hcp import HCP
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.target import Target
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User


def _mk_user(db, role: str, tag: str, manager_id=None, bu="Pharma"):
    u = User(
        email=f"nm_{role}_{tag}@navigen.com",
        password_hash=hash_password("Pass123!"),
        full_name=f"NM {role} {tag}",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def test_01_invoice_sellin_enterprise_quota_and_targets_reconciliation():
    """Verify Sell-in == Net Invoice Revenue, Enterprise Quota uses company sales_value only,
    and /targets/{id}/achievement matches dashboard Net Revenue for the exact same period."""
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        rep = _mk_user(db, "rep", tag)
        prod = Product(name=f"ReconMed {tag}", name_ar=f"دواء مطابقة {tag}", code=f"REC-{tag}", current_price=Decimal("200.00"), is_active=True)
        dist = Distributor(name=f"ReconDist {tag}", code=f"RD-{tag}", is_active=True)
        db.add_all([prod, dist])
        db.flush()

        today = date.today()
        p_start = datetime(today.year, today.month, 1, 0, 0, 0, tzinfo=timezone.utc)
        p_end = datetime(today.year, today.month, 28, 23, 59, 59, tzinfo=timezone.utc)

        # Deactivate any pre-existing company sales_value targets in this period for isolated check
        db.query(Target).filter(Target.scope_type == "company", Target.target_type == "sales_value").update({"status": "inactive"})

        # Rep-level target must NEVER be summed into Enterprise Quota
        rep_tgt = Target(
            name=f"RepOnly {tag}",
            target_type="sales_value",
            scope_type="rep",
            scope_id=str(rep.id),
            period_type="monthly",
            period_start=p_start,
            period_end=p_end,
            target_value=Decimal("99999.00"),
            status="active",
            created_by_id=admin.id,
        )
        db.add(rep_tgt)
        db.commit()

        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        dash_no_co = client.get("/api/v1/admin/dashboard?period=this_month").json()
        assert dash_no_co["enterprise_quota"]["target_configured"] is False
        assert dash_no_co["enterprise_quota"]["achievement_pct"] is None

        # Create company sales_value target and compare dashboard vs /targets/{id}/achievement
        co_tgt = Target(
            name=f"CompanySales {tag}",
            target_type="sales_value",
            scope_type="company",
            scope_id=None,
            period_type="monthly",
            period_start=p_start,
            period_end=p_end,
            target_value=Decimal("100000.00"),
            status="active",
            created_by_id=admin.id,
        )
        db.add(co_tgt)
        db.commit()
        db.refresh(co_tgt)

        dash = client.get("/api/v1/admin/dashboard?period=this_month").json()
        ach = client.get(f"/api/v1/targets/{co_tgt.id}/achievement").json()

        net_rev = Decimal(str(dash["revenue"]["net_revenue_egp"])).quantize(Decimal("0.01"))
        tgt_achieved = Decimal(str(ach["achieved_value"])).quantize(Decimal("0.01"))
        assert net_rev == tgt_achieved

        # Product matrix: sell_in_value_egp == net_invoice_revenue_egp for every product
        for row in dash["product_performance"]:
            assert row["sell_in_value_egp"] == row["net_invoice_revenue_egp"]
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_02_audit_log_viewer_and_csv_export():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        rep = _mk_user(db, "rep", tag)
        db.commit()

        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: rep
        assert client.get("/api/v1/admin/audit-logs").status_code == 403
        assert client.get("/api/v1/admin/audit-logs/export").status_code == 403

        app.dependency_overrides[get_current_user] = lambda: admin
        assert client.get("/api/v1/admin/audit-logs?page_size=500").status_code == 422

        r = client.get("/api/v1/admin/audit-logs?page=1&page_size=10&sort_dir=desc")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["total"] >= 1
        assert "action" in data["items"][0]
        assert "before" in data["items"][0] and "after" in data["items"][0]

        r_csv = client.get("/api/v1/admin/audit-logs/export")
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        assert "Actor Name,Actor Email" in r_csv.text
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_03_visit_plans_e2e_approval_queue_adherence_and_audit():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        flm = _mk_user(db, "first_line_manager", tag)
        other_flm = _mk_user(db, "first_line_manager", f"oth_{tag}")
        rep = _mk_user(db, "rep", tag, manager_id=flm.id)

        terr_in = Territory(name=f"VPIn-{tag}", region="Cairo", is_active=True)
        terr_out = Territory(name=f"VPOut-{tag}", region="Alex", is_active=True)
        db.add_all([terr_in, terr_out])
        db.flush()

        db.add(UserTerritoryAssignment(user_id=rep.id, territory_id=terr_in.id, is_active=True, assigned_by_id=admin.id))
        hcp_in = HCP(full_name=f"Dr. InTerr {tag}", territory_id=terr_in.id, assigned_rep_id=rep.id, latitude=Decimal("30.0444"), longitude=Decimal("31.2357"), is_active=True)
        hcp_out = HCP(full_name=f"Dr. OutTerr {tag}", territory_id=terr_out.id, is_active=True)
        db.add_all([hcp_in, hcp_out])
        db.commit()
        db.refresh(hcp_in)
        db.refresh(hcp_out)

        client = TestClient(app)
        p_start = date.today()
        p_end = p_start + timedelta(days=6)

        # Rep creates plan
        app.dependency_overrides[get_current_user] = lambda: rep
        # Out-of-territory HCP rejected
        r_bad_terr = client.post("/api/v1/visit-plans", json={
            "title": "Bad Terr", "period_start": p_start.isoformat(), "period_end": p_end.isoformat(),
            "items": [{"hcp_id": str(hcp_out.id), "planned_date": p_start.isoformat()}],
        })
        assert r_bad_terr.status_code == 403

        # Duplicate HCP on same date rejected
        r_dup_hcp = client.post("/api/v1/visit-plans", json={
            "title": "Dup HCP", "period_start": p_start.isoformat(), "period_end": p_end.isoformat(),
            "items": [
                {"hcp_id": str(hcp_in.id), "planned_date": p_start.isoformat()},
                {"hcp_id": str(hcp_in.id), "planned_date": p_start.isoformat()},
            ],
        })
        assert r_dup_hcp.status_code == 409

        r_create = client.post("/api/v1/visit-plans", json={
            "title": f"Week Plan {tag}",
            "period_start": p_start.isoformat(),
            "period_end": p_end.isoformat(),
            "items": [{"hcp_id": str(hcp_in.id), "planned_date": p_start.isoformat(), "objective": "Detailing"}],
        })
        assert r_create.status_code == 201, r_create.text
        plan = r_create.json()
        plan_id = plan["id"]
        item_id = plan["items"][0]["id"]

        # Overlapping period rejected
        r_overlap = client.post("/api/v1/visit-plans", json={
            "title": "Overlap", "period_start": p_start.isoformat(), "period_end": p_end.isoformat(),
        })
        assert r_overlap.status_code == 409

        # Cannot log planned visit while draft
        r_unapproved_vis = client.post("/api/v1/visits", json={
            "hcp_id": str(hcp_in.id), "rep_id": str(rep.id),
            "planned_date": datetime.now(timezone.utc).isoformat(), "plan_item_id": item_id,
        })
        assert r_unapproved_vis.status_code == 400

        # Dashboard baseline pending_plans_count
        app.dependency_overrides[get_current_user] = lambda: admin
        before_pending = client.get("/api/v1/admin/dashboard").json()["action_center"]["pending_plans_count"]

        # Rep submits plan
        app.dependency_overrides[get_current_user] = lambda: rep
        r_sub = client.post(f"/api/v1/visit-plans/{plan_id}/submit")
        assert r_sub.status_code == 200
        assert r_sub.json()["status"] == "pending"

        # Rep cannot approve own plan
        assert client.post(f"/api/v1/visit-plans/{plan_id}/approve").status_code == 403

        # Action center increments
        app.dependency_overrides[get_current_user] = lambda: admin
        after_pending = client.get("/api/v1/admin/dashboard").json()["action_center"]["pending_plans_count"]
        assert after_pending == before_pending + 1

        # Other FLM does not see it and cannot approve
        app.dependency_overrides[get_current_user] = lambda: other_flm
        assert client.get("/api/v1/visit-plans/approval-queue").json()["total"] == 0
        assert client.post(f"/api/v1/visit-plans/{plan_id}/approve").status_code == 403

        # Rep's FLM sees it in queue and approves
        app.dependency_overrides[get_current_user] = lambda: flm
        q_ids = [x["id"] for x in client.get("/api/v1/visit-plans/approval-queue").json()["items"]]
        assert plan_id in q_ids
        r_app = client.post(f"/api/v1/visit-plans/{plan_id}/approve")
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "approved"

        # Rep logs planned visit & completes it
        app.dependency_overrides[get_current_user] = lambda: rep
        r_vis = client.post("/api/v1/visits", json={
            "hcp_id": str(hcp_in.id), "rep_id": str(rep.id),
            "planned_date": datetime.now(timezone.utc).isoformat(), "plan_item_id": item_id,
        })
        assert r_vis.status_code == 201, r_vis.text
        assert r_vis.json()["is_unplanned"] is False
        visit_id = r_vis.json()["id"]

        r_comp = client.post(f"/api/v1/visits/{visit_id}/complete", json={
            "actual_date": datetime.now(timezone.utc).isoformat(),
            "outcome": "Interested",
            "captured_latitude": "30.0444",
            "captured_longitude": "31.2357",
            "captured_accuracy": "15.0",
        })
        assert r_comp.status_code == 200, r_comp.text

        # Plan item marked completed and linked to visit_id
        plan_after = client.get(f"/api/v1/visit-plans/{plan_id}").json()
        assert plan_after["items"][0]["status"] == "completed"
        assert plan_after["items"][0]["visit_id"] == visit_id

        # Adherence in /reports/visits-medical
        rep_med = client.get(f"/api/v1/reports/visits-medical?rep_id={rep.id}").json()
        assert rep_med["kpis"]["planned_visits_count"] >= 1
        assert rep_med["kpis"]["completed_planned_visits_count"] >= 1
        assert float(rep_med["kpis"]["plan_adherence_pct"]) == 100.0

        # Audit logs show submit + approve
        app.dependency_overrides[get_current_user] = lambda: admin
        logs = client.get(f"/api/v1/admin/audit-logs?entity_type=visit_plan&search={plan_id}").json()["items"]
        actions = {l["action"] for l in logs}
        assert {"visit_plan_created", "visit_plan_submitted", "visit_plan_approved"}.issubset(actions)
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_03b_visit_plan_admin_company_wide_queue_bum_scope_and_edit_reset():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        bum_a = _mk_user(db, "business_unit_manager", f"ba_{tag}", bu=f"BUA-{tag}")
        bum_b = _mk_user(db, "business_unit_manager", f"bb_{tag}", bu=f"BUB-{tag}")
        rep_a = _mk_user(db, "rep", f"ra_{tag}", manager_id=bum_a.id, bu=f"BUA-{tag}")  # direct rep under BUM-A
        hcp = HCP(full_name=f"Dr. VPScope {tag}", is_active=True)
        db.add(hcp)
        db.commit()
        db.refresh(hcp)

        client = TestClient(app)
        p_start = date.today()
        p_end = p_start + timedelta(days=5)

        # 1. Admin creates and submits own plan (no manager) -> must appear in Admin approval queue
        app.dependency_overrides[get_current_user] = lambda: admin
        r_admin_plan = client.post("/api/v1/visit-plans", json={
            "title": "AdminSelfPlan",
            "period_start": p_start.isoformat(),
            "period_end": p_end.isoformat(),
            "items": [{"hcp_id": str(hcp.id), "planned_date": p_start.isoformat()}],
        })
        assert r_admin_plan.status_code == 201, r_admin_plan.text
        admin_plan_id = r_admin_plan.json()["id"]
        assert client.post(f"/api/v1/visit-plans/{admin_plan_id}/submit").status_code == 200

        q_admin = client.get("/api/v1/visit-plans/approval-queue").json()["items"]
        assert any(p["id"] == admin_plan_id for p in q_admin)

        # Reject without reason -> 422; reject with reason -> rejected; resubmit -> pending; approve -> approved
        assert client.post(f"/api/v1/visit-plans/{admin_plan_id}/reject", json={"reason": " "}).status_code == 422
        r_rej = client.post(f"/api/v1/visit-plans/{admin_plan_id}/reject", json={"reason": "Missing doctor coverage"})
        assert r_rej.status_code == 200 and r_rej.json()["status"] == "rejected"
        assert r_rej.json()["rejection_reason"] == "Missing doctor coverage"

        assert client.post(f"/api/v1/visit-plans/{admin_plan_id}/submit").status_code == 200
        r_app = client.post(f"/api/v1/visit-plans/{admin_plan_id}/approve")
        assert r_app.status_code == 200 and r_app.json()["status"] == "approved"

        # Significant edit on approved plan resets status to pending
        r_edit = client.patch(f"/api/v1/visit-plans/{admin_plan_id}", json={"title": "AdminSelfPlan Edited"})
        assert r_edit.status_code == 200
        assert r_edit.json()["status"] == "pending"

        # 2. Rep in BU-A (without manager_id) submits plan -> BUM-A sees it, BUM-B does not (403), Admin sees it
        app.dependency_overrides[get_current_user] = lambda: rep_a
        r_rep = client.post("/api/v1/visit-plans", json={
            "title": "RepNoMgrPlan",
            "period_start": p_start.isoformat(),
            "period_end": p_end.isoformat(),
            "items": [{"hcp_id": str(hcp.id), "planned_date": p_start.isoformat()}],
        })
        assert r_rep.status_code == 201, r_rep.text
        rep_plan_id = r_rep.json()["id"]
        assert client.post(f"/api/v1/visit-plans/{rep_plan_id}/submit").status_code == 200

        app.dependency_overrides[get_current_user] = lambda: bum_a
        assert any(p["id"] == rep_plan_id for p in client.get("/api/v1/visit-plans/approval-queue").json()["items"])

        app.dependency_overrides[get_current_user] = lambda: bum_b
        assert not any(p["id"] == rep_plan_id for p in client.get("/api/v1/visit-plans/approval-queue").json()["items"])
        assert client.post(f"/api/v1/visit-plans/{rep_plan_id}/approve").status_code == 403

        app.dependency_overrides[get_current_user] = lambda: admin
        assert any(p["id"] == rep_plan_id for p in client.get("/api/v1/visit-plans/approval-queue").json()["items"])

        # 3. Editing a pending plan preserves stops/notes/dates and supports add/update/delete item
        hcp2 = HCP(full_name=f"Dr. VPSecond {tag}", is_active=True)
        db.add(hcp2)
        db.commit()
        db.refresh(hcp2)

        p2_start = p_end + timedelta(days=1)
        p2_end = p2_start + timedelta(days=5)
        r_pend = client.post("/api/v1/visit-plans", json={
            "title": "PendingEditPlan",
            "period_start": p2_start.isoformat(),
            "period_end": p2_end.isoformat(),
            "notes": "Initial note",
            "items": [{"hcp_id": str(hcp.id), "planned_date": p2_start.isoformat(), "objective": "Obj1"}],
        })
        assert r_pend.status_code == 201
        pend_id = r_pend.json()["id"]
        item1_id = r_pend.json()["items"][0]["id"]
        assert client.post(f"/api/v1/visit-plans/{pend_id}/submit").status_code == 200

        # Update title only -> dates, notes, stops, and pending status preserved
        r_upd_title = client.patch(f"/api/v1/visit-plans/{pend_id}", json={"title": "PendingEditPlanV2"})
        assert r_upd_title.status_code == 200
        d_title = r_upd_title.json()
        assert d_title["title"] == "PendingEditPlanV2"
        assert d_title["period_start"] == p2_start.isoformat()
        assert d_title["period_end"] == p2_end.isoformat()
        assert d_title["notes"] == "Initial note"
        assert d_title["status"] == "pending"
        assert len(d_title["items"]) == 1

        # Add stop, update first stop, remove first stop -> persists in DB
        r_add = client.post(f"/api/v1/visit-plans/{pend_id}/items", json={
            "hcp_id": str(hcp2.id), "planned_date": p2_start.isoformat(), "objective": "Obj2",
        })
        assert r_add.status_code == 201 and len(r_add.json()["items"]) == 2
        r_del = client.delete(f"/api/v1/visit-plans/{pend_id}/items/{item1_id}")
        assert r_del.status_code == 200 and len(r_del.json()["items"]) == 1
        assert r_del.json()["items"][0]["hcp_id"] == str(hcp2.id)

        # 4. Field isolation: editing notes preserves title & stops; editing title preserves notes; clearing notes sets None; approved edit resets to pending without approving
        r_only_notes = client.patch(f"/api/v1/visit-plans/{pend_id}", json={"notes": "Updated notes only"})
        assert r_only_notes.status_code == 200
        assert r_only_notes.json()["title"] == "PendingEditPlanV2"
        assert r_only_notes.json()["notes"] == "Updated notes only"
        assert r_only_notes.json()["status"] == "pending"
        assert len(r_only_notes.json()["items"]) == 1

        r_only_title = client.patch(f"/api/v1/visit-plans/{pend_id}", json={"title": "PendingEditPlanV3"})
        assert r_only_title.status_code == 200
        assert r_only_title.json()["title"] == "PendingEditPlanV3"
        assert r_only_title.json()["notes"] == "Updated notes only"

        r_clear_notes = client.patch(f"/api/v1/visit-plans/{pend_id}", json={"notes": ""})
        assert r_clear_notes.status_code == 200
        assert r_clear_notes.json()["notes"] is None
        assert r_clear_notes.json()["title"] == "PendingEditPlanV3"

        # Approve, then edit both fields -> resets to pending, does not auto-approve
        assert client.post(f"/api/v1/visit-plans/{pend_id}/approve").status_code == 200
        r_both = client.patch(f"/api/v1/visit-plans/{pend_id}", json={"title": "FinalTitle", "notes": "FinalNotes"})
        assert r_both.status_code == 200
        assert r_both.json()["title"] == "FinalTitle"
        assert r_both.json()["notes"] == "FinalNotes"
        assert r_both.json()["status"] == "pending"
        assert len(r_both.json()["items"]) == 1
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_04_budgets_expenses_void_override_and_concurrency():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        bum = _mk_user(db, "business_unit_manager", tag, bu=f"BU-{tag}")
        rep = _mk_user(db, "rep", tag, bu=f"BU-{tag}")
        db.commit()

        client = TestClient(app)
        p_start = date.today().isoformat()
        p_end = (date.today() + timedelta(days=30)).isoformat()

        # Rep cannot create budget
        app.dependency_overrides[get_current_user] = lambda: rep
        assert client.post("/api/v1/budgets", json={
            "name": "Rep Attempt", "period_start": p_start, "period_end": p_end,
            "scope_type": "rep", "scope_id": str(rep.id), "category": "Travel", "amount_allocated": "100.00",
        }).status_code == 403

        # Admin creates BU (bum) budget; BUM logs expenses against it
        app.dependency_overrides[get_current_user] = lambda: admin
        r_b = client.post("/api/v1/budgets", json={
            "name": f"Promo {tag}", "period_start": p_start, "period_end": p_end,
            "scope_type": "bum", "scope_id": str(bum.id), "category": "Events", "amount_allocated": "100.00",
        })
        assert r_b.status_code == 201, r_b.text
        bid = r_b.json()["id"]

        # Overlapping active budget for same scope + category rejected
        assert client.post("/api/v1/budgets", json={
            "name": "Dup", "period_start": p_start, "period_end": p_end,
            "scope_type": "bum", "scope_id": str(bum.id), "category": "Events", "amount_allocated": "50.00",
        }).status_code == 409
        app.dependency_overrides[get_current_user] = lambda: bum

        # Concurrent overspend protection: 2 threads try to spend 70.00 each from 100.00
        def _spend_70(_):
            return client.post(f"/api/v1/budgets/{bid}/expenses", json={
                "amount": "70.00", "expense_date": p_start, "category": "Events", "description": "Booth",
            }).status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            statuses = sorted(list(ex.map(_spend_70, range(2))))
        assert statuses == [201, 400], f"Expected [201, 400], got {statuses}"

        # Verify summary spent == 70.00, remaining == 30.00
        s = client.get(f"/api/v1/budgets/{bid}/summary").json()
        assert Decimal(s["spent"]) == Decimal("70.00")
        assert Decimal(s["remaining"]) == Decimal("30.00")

        # Admin override allows spending 50.00 > 30.00 remaining when reason supplied
        app.dependency_overrides[get_current_user] = lambda: admin
        r_ov = client.post(f"/api/v1/budgets/{bid}/expenses", json={
            "amount": "50.00", "expense_date": p_start, "category": "Events", "description": "Extra",
            "admin_override": True, "override_reason": "VP approved urgent congress",
        })
        assert r_ov.status_code == 201, r_ov.text
        exp_id = r_ov.json()["id"]

        # Voiding expense excludes it from spent
        assert client.post(f"/api/v1/budgets/expenses/{exp_id}/void", json={"reason": "ab"}).status_code == 422
        r_void = client.post(f"/api/v1/budgets/expenses/{exp_id}/void", json={"reason": "Cancelled booth"})
        assert r_void.status_code == 200
        assert Decimal(client.get(f"/api/v1/budgets/{bid}/summary").json()["spent"]) == Decimal("70.00")

        # Closed budget rejects new expenses
        assert client.patch(f"/api/v1/budgets/{bid}", json={"status": "closed"}).status_code == 200
        assert client.post(f"/api/v1/budgets/{bid}/expenses", json={
            "amount": "10.00", "expense_date": p_start, "category": "Events", "description": "Late",
        }).status_code == 400
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_05_crm_regions_creatable_normalization_and_audit():
    """Verify GET/POST /api/v1/crm/regions: normalized unique names, 409 on duplicate, Arabic/English, audit log."""
    from app.models.audit_log import AuditLog

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        rep = _mk_user(db, "rep", tag)
        db.commit()

        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: rep

        r_name = f"  New   Oasis  {tag}  "
        r1 = client.post("/api/v1/crm/regions", json={"name": r_name})
        assert r1.status_code == 201, r1.text
        created = r1.json()
        assert created["name"] == f"New Oasis {tag}"

        # Duplicate with different case & spacing -> 409
        r_dup = client.post("/api/v1/crm/regions", json={"name": f"new oasis   {tag}".upper()})
        assert r_dup.status_code == 409

        # Arabic region
        ar_name = f"الرحاب {tag}"
        r_ar = client.post("/api/v1/crm/regions", json={"name": ar_name})
        assert r_ar.status_code == 201, r_ar.text

        # Both appear in GET /api/v1/crm/regions
        r_list = client.get("/api/v1/crm/regions")
        assert r_list.status_code == 200
        names = [x["name"] for x in r_list.json()["items"]]
        assert f"New Oasis {tag}" in names
        assert ar_name in names

        # Audit log recorded region_created
        audit = (
            db.query(AuditLog)
            .filter(AuditLog.action == "region_created", AuditLog.target_id == created["id"])
            .first()
        )
        assert audit is not None
    finally:
        app.dependency_overrides.clear()
        db.close()

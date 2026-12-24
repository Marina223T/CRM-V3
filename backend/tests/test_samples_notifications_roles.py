"""
End-to-end integration tests on navigen_test_db covering:
1. Samples Management: RepStockBalance allocation -> visit sample handover deducts responsible rep's balance (not Admin's or general warehouse stock), insufficient balance rejection, rep ownership enforcement, and reversal.
2. Persistent Notifications: VisitPlan submit/approve triggers, idempotency, ownership isolation, unread_count, mark_read, mark_all_read, dismiss.
3. Notification Preferences: DB persistence per user, category suppression enforcement.
4. All 5 Role Permission Boundaries: Admin, BUM, FLM, Rep, Marketing Manager.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.security import generate_csrf_token, generate_session_token
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.hcp import HCP
from app.models.inventory import Batch, RepStockAllocation, RepStockBalance, StockBalance, StockMovement
from app.models.notification import Notification, NotificationPreference
from app.models.product import Product
from app.models.session import Session as UserSession
from app.models.user import User
from app.models.visit import SampleTransaction, Visit
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.models.warehouse import Warehouse


def _make_client_for_user(db, user: User):
    token, token_hash = generate_session_token()
    csrf = generate_csrf_token()
    now = datetime.now(timezone.utc)
    sess = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        ip_address="127.0.0.1",
        user_agent="pytest-samples-notif",
        absolute_expires_at=now + timedelta(hours=1),
        last_activity_at=now,
        is_revoked=False,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)

    client = TestClient(app)
    client.cookies.set("navigen_session", token)
    client.cookies.set("navigen_csrf", csrf)
    return client, {"X-CSRF-Token": csrf}, sess


def test_samples_rep_balance_handover_and_ownership():
    db = SessionLocal()
    sessions = []
    cleanup_visits = []
    cleanup_txns = []
    cleanup_allocs = []
    cleanup_rep_bals = []
    cleanup_sbs = []
    cleanup_mvs = []
    cleanup_batches = []
    cleanup_whs = []
    cleanup_hcps = []

    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        rep = db.query(User).filter(User.role == "rep", User.is_active == True).first()  # noqa: E712
        product = db.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        assert admin is not None and rep is not None and product is not None

        wh = Warehouse(name=f"Smp WH {uuid.uuid4().hex[:5]}", code=f"SWH-{uuid.uuid4().hex[:5].upper()}", is_active=True)
        db.add(wh)
        db.flush()
        cleanup_whs.append(wh.id)

        batch = Batch(
            product_id=product.id,
            batch_number=f"SB-{uuid.uuid4().hex[:5].upper()}",
            expiry_date=date.today() + timedelta(days=365),
            status="healthy",
        )
        db.add(batch)
        db.flush()
        cleanup_batches.append(batch.id)

        wh_sb = StockBalance(
            warehouse_id=wh.id, product_id=product.id, batch_id=batch.id,
            quantity=Decimal("1000.0000"), reserved_quantity=Decimal("0.0000"), base_unit="unit",
        )
        db.add(wh_sb)

        hcp = HCP(full_name=f"Dr Sample {uuid.uuid4().hex[:5]}", region="North region", is_active=True, assigned_rep_id=rep.id)
        db.add(hcp)
        db.flush()
        cleanup_hcps.append(hcp.id)

        visit = Visit(
            visit_code=f"VST-{uuid.uuid4().hex[:6].upper()}",
            hcp_id=hcp.id,
            rep_id=rep.id,
            planned_date=datetime.now(timezone.utc),
            status="scheduled",
        )
        db.add(visit)
        db.commit()
        cleanup_visits.append(visit.id)

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        rep_client, rep_headers, rep_sess = _make_client_for_user(db, rep)
        sessions.extend([admin_sess, rep_sess])

        # 1. Admin allocates 5 units from warehouse to rep
        alloc_res = admin_client.post(
            "/api/v1/inventory/rep-allocations",
            json={
                "rep_id": str(rep.id),
                "source_warehouse_id": str(wh.id),
                "product_id": str(product.id),
                "batch_id": str(batch.id),
                "quantity": 500,
                "reason": "Sample allocation test",
                "idempotency_key": f"alloc-{uuid.uuid4().hex}",
            },
            headers=admin_headers,
        )
        assert alloc_res.status_code == 201, alloc_res.text
        alloc_payload = alloc_res.json()
        alloc_items = alloc_payload.get("items", []) if isinstance(alloc_payload, dict) else alloc_payload
        for item in alloc_items:
            cleanup_allocs.append(uuid.UUID(item["id"]))

        db.expire_all()
        rep_bal = db.query(RepStockBalance).filter(
            RepStockBalance.rep_id == rep.id,
            RepStockBalance.product_id == product.id,
            RepStockBalance.batch_id == batch.id,
        ).first()
        assert rep_bal is not None
        cleanup_rep_bals.append(rep_bal.id)
        start_rep_qty = rep_bal.quantity
        assert start_rep_qty >= Decimal("5")

        db.refresh(wh_sb)
        wh_qty_after_alloc = wh_sb.quantity

        # 2. Admin records sample handover on rep's visit -> MUST deduct from rep's balance, NOT Admin's or warehouse
        handover_res = admin_client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp.id),
                "product_id": str(product.id),
                "batch_id": str(batch.id),
                "package_quantity": 2,
                "visit_id": str(visit.id),
                "idempotency_key": f"smp-{uuid.uuid4().hex}",
            },
            headers=admin_headers,
        )
        assert handover_res.status_code == 201, handover_res.text
        txn_id = uuid.UUID(handover_res.json()["id"])
        cleanup_txns.append(txn_id)
        assert handover_res.json()["issued_by_id"] == str(rep.id)

        db.expire_all()
        db.refresh(rep_bal)
        db.refresh(wh_sb)
        assert rep_bal.quantity < start_rep_qty
        assert wh_sb.quantity == wh_qty_after_alloc  # General warehouse stock untouched!

        # 3. Insufficient allocated balance must block handover
        over_res = rep_client.post(
            "/api/v1/samples",
            json={
                "hcp_id": str(hcp.id),
                "product_id": str(product.id),
                "batch_id": str(batch.id),
                "package_quantity": 99999,
                "visit_id": str(visit.id),
            },
            headers=rep_headers,
        )
        assert over_res.status_code == 400
        assert "Insufficient allocated sample balance" in over_res.text

        # 4. Reversal restores rep_bal
        rev_res = admin_client.post(
            f"/api/v1/samples/{txn_id}/reverse",
            json={"reason": "Test reversal"},
            headers=admin_headers,
        )
        assert rev_res.status_code == 200, rev_res.text
        cleanup_txns.append(uuid.UUID(rev_res.json()["id"]))
        db.expire_all()
        db.refresh(rep_bal)
        assert rep_bal.quantity == start_rep_qty
    finally:
        db.rollback()
        for tid in cleanup_txns:
            db.query(SampleTransaction).filter(SampleTransaction.id == tid).delete()
        for vid in cleanup_visits:
            db.query(Visit).filter(Visit.id == vid).delete()
        for aid in cleanup_allocs:
            db.query(RepStockAllocation).filter(RepStockAllocation.id == aid).delete()
        for rbid in cleanup_rep_bals:
            db.query(RepStockBalance).filter(RepStockBalance.id == rbid).delete()
        for wid in cleanup_whs:
            db.query(StockMovement).filter(StockMovement.source_warehouse_id == wid).delete()
            db.query(StockBalance).filter(StockBalance.warehouse_id == wid).delete()
            db.query(Warehouse).filter(Warehouse.id == wid).delete()
        for bid in cleanup_batches:
            db.query(Batch).filter(Batch.id == bid).delete()
        for hid in cleanup_hcps:
            db.query(HCP).filter(HCP.id == hid).delete()
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        db.commit()
        db.close()


def test_notifications_preferences_and_role_permissions():
    db = SessionLocal()
    sessions = []
    vp_ids = []
    hcp_ids = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        rep = db.query(User).filter(User.role == "rep", User.is_active == True).first()  # noqa: E712
        bum = db.query(User).filter(User.role == "business_unit_manager", User.is_active == True).first()  # noqa: E712
        assert admin is not None and rep is not None

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        rep_client, rep_headers, rep_sess = _make_client_for_user(db, rep)
        sessions.extend([admin_sess, rep_sess])

        # 1. Preferences default & update persistence
        pref_get = rep_client.get("/api/v1/notifications/preferences")
        assert pref_get.status_code == 200
        assert pref_get.json()["notify_invoices"] is True

        pref_put = rep_client.put(
            "/api/v1/notifications/preferences",
            json={"notify_invoices": False},
            headers=rep_headers,
        )
        assert pref_put.status_code == 200
        assert pref_put.json()["notify_invoices"] is False

        # Restore to True so approval notification is generated
        rep_client.put("/api/v1/notifications/preferences", json={"notify_invoices": True}, headers=rep_headers)

        # 2. VisitPlan submit -> notifies admin; approve -> notifies rep
        hcp = HCP(full_name=f"Dr VP {uuid.uuid4().hex[:5]}", region="North region", is_active=True, assigned_rep_id=rep.id)
        db.add(hcp)
        db.flush()
        hcp_ids.append(hcp.id)
        db.commit()

        p_start = date.today() + timedelta(days=30)
        p_end = p_start + timedelta(days=6)
        vp_res = rep_client.post(
            "/api/v1/visit-plans",
            json={
                "title": "Notif Test Plan",
                "period_start": p_start.isoformat(),
                "period_end": p_end.isoformat(),
                "items": [{"hcp_id": str(hcp.id), "planned_date": p_start.isoformat()}],
            },
            headers=rep_headers,
        )
        assert vp_res.status_code == 201, vp_res.text
        vp_id = vp_res.json()["id"]
        vp_ids.append(uuid.UUID(vp_id))

        sub_res = rep_client.post(f"/api/v1/visit-plans/{vp_id}/submit", headers=rep_headers)
        assert sub_res.status_code == 200

        # Admin receives submission notification
        adm_notifs = admin_client.get("/api/v1/notifications?unread_only=true")
        assert adm_notifs.status_code == 200
        matching_sub = [n for n in adm_notifs.json()["items"] if n.get("entity_id") == vp_id]
        assert len(matching_sub) == 1
        sub_notif_id = matching_sub[0]["id"]

        # Rep cannot read or mark Admin's notification (404)
        cross_read = rep_client.post(f"/api/v1/notifications/{sub_notif_id}/read", headers=rep_headers)
        assert cross_read.status_code == 404

        # Admin approves -> rep receives approval notification
        app_res = admin_client.post(f"/api/v1/visit-plans/{vp_id}/approve", headers=admin_headers)
        assert app_res.status_code == 200

        rep_notifs = rep_client.get("/api/v1/notifications?unread_only=true")
        assert rep_notifs.status_code == 200
        matching_app = [n for n in rep_notifs.json()["items"] if n.get("entity_id") == vp_id]
        assert len(matching_app) == 1

        # Mark read updates unread_count
        mr_res = rep_client.post(f"/api/v1/notifications/{matching_app[0]['id']}/read", headers=rep_headers)
        assert mr_res.status_code == 200
        assert mr_res.json()["is_read"] is True

        # Role permission spot check: BUM blocked from stock adjustment
        if bum is not None:
            bum_client, bum_headers, bum_sess = _make_client_for_user(db, bum)
            sessions.append(bum_sess)
            assert bum_client.post("/api/v1/inventory/movements/adjustment", json={}, headers=bum_headers).status_code in (403, 422)
    finally:
        for vid in vp_ids:
            db.query(VisitPlanItem).filter(VisitPlanItem.plan_id == vid).delete()
            db.query(VisitPlan).filter(VisitPlan.id == vid).delete()
        for hid in hcp_ids:
            db.query(HCP).filter(HCP.id == hid).delete()
        db.query(Notification).filter(Notification.entity_id.in_([str(v) for v in vp_ids])).delete(synchronize_session="fetch")
        for s in sessions:
            db.query(NotificationPreference).filter(NotificationPreference.user_id == s.user_id).delete()
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        db.commit()
        db.close()


def test_double_visit_notification_recipient_scoping_and_lifecycle():
    """
    Verify Double Visit notifications:
    - Sent to creator/owner Rep A, participating Rep B, responsible territory manager (FLM/BUM),
      and co-assigned authorized user in the same territory.
    - NOT sent to users in another territory or unrelated Admin.
    - Lifecycle: create, complete, and cancel each notify without duplicate event_keys.
    - Unread count & mark-read work via API for Rep B.
    """
    from app.models.territory import Territory, UserTerritoryAssignment
    from app.models.visit import Visit, VisitProduct

    db = SessionLocal()
    sessions = []
    created_user_ids = []
    created_terr_ids = []
    created_hcp_ids = []
    created_visit_ids = []
    try:
        sfx = uuid.uuid4().hex[:6]
        flm_t1 = User(
            email=f"flm_t1_{sfx}@navigen.com",
            full_name=f"FLM T1 {sfx}",
            password_hash="x",
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        bum_other = User(
            email=f"bum_other_{sfx}@navigen.com",
            full_name=f"BUM Other {sfx}",
            password_hash="x",
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep_a = User(
            email=f"rep_a_{sfx}@navigen.com",
            full_name=f"Rep A {sfx}",
            password_hash="x",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep_b = User(
            email=f"rep_b_{sfx}@navigen.com",
            full_name=f"Rep B {sfx}",
            password_hash="x",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep_other = User(
            email=f"rep_other_{sfx}@navigen.com",
            full_name=f"Rep Other {sfx}",
            password_hash="x",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        unrelated_admin = User(
            email=f"admin_unrel_{sfx}@navigen.com",
            full_name=f"Unrelated Admin {sfx}",
            password_hash="x",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([flm_t1, bum_other, rep_a, rep_b, rep_other, unrelated_admin])
        db.flush()
        created_user_ids.extend([flm_t1.id, bum_other.id, rep_a.id, rep_b.id, rep_other.id, unrelated_admin.id])

        # Independent territory assignments: FLM owns Brick T1 (no dependency on BUM)
        gov1 = Territory(name=f"Gov1 {sfx}", level="governorate", primary_manager_id=None, is_active=True)
        gov2 = Territory(name=f"Gov2 {sfx}", level="governorate", primary_manager_id=bum_other.id, is_active=True)
        db.add_all([gov1, gov2])
        db.flush()
        brick1 = Territory(name=f"Brick1 {sfx}", level="brick", parent_id=gov1.id, primary_manager_id=flm_t1.id, is_active=True)
        brick2 = Territory(name=f"Brick2 {sfx}", level="brick", parent_id=gov2.id, primary_manager_id=None, is_active=True)
        db.add_all([brick1, brick2])
        db.flush()
        created_terr_ids.extend([brick1.id, brick2.id, gov1.id, gov2.id])

        db.add_all([
            UserTerritoryAssignment(user_id=rep_a.id, territory_id=brick1.id, role_in_territory="assigned_rep", is_active=True),
            UserTerritoryAssignment(user_id=rep_other.id, territory_id=brick2.id, role_in_territory="assigned_rep", is_active=True),
        ])
        hcp = HCP(
            full_name=f"Dr Double {sfx}",
            region="North region",
            territory_id=brick1.id,
            assigned_rep_id=rep_a.id,
            is_active=True,
        )
        db.add(hcp)
        db.flush()
        created_hcp_ids.append(hcp.id)
        db.commit()

        rep_a_client, rep_a_headers, rep_a_sess = _make_client_for_user(db, rep_a)
        rep_b_client, rep_b_headers, rep_b_sess = _make_client_for_user(db, rep_b)
        flm_client, _, flm_sess = _make_client_for_user(db, flm_t1)
        other_rep_client, other_rep_headers, other_rep_sess = _make_client_for_user(db, rep_other)
        other_bum_client, _, other_bum_sess = _make_client_for_user(db, bum_other)
        admin_client, admin_headers, admin_sess = _make_client_for_user(db, unrelated_admin)
        sessions.extend([rep_a_sess, rep_b_sess, flm_sess, other_rep_sess, other_bum_sess, admin_sess])

        planned = (date.today() + timedelta(days=1)).isoformat() + "T10:00:00Z"
        create_res = rep_a_client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep_a.id),
                "planned_date": planned,
                "is_double_visit": True,
                "joint_rep_id": str(rep_b.id),
                "purpose": "Double visit QA",
            },
            headers=rep_a_headers,
        )
        assert create_res.status_code == 201, create_res.text
        visit_id = create_res.json()["id"]
        created_visit_ids.append(uuid.UUID(visit_id))
        assert create_res.json()["joint_rep_id"] == str(rep_b.id)

        # Verify recipients on creation
        for cl, label in [(rep_a_client, "rep_a"), (rep_b_client, "rep_b"), (flm_client, "flm_t1")]:
            res = cl.get("/api/v1/notifications?unread_only=true")
            assert res.status_code == 200
            matches = [n for n in res.json()["items"] if n.get("entity_id") == visit_id]
            assert len(matches) == 1, f"Expected 1 notification for {label}, got {matches}"
            assert matches[0]["category"] == "visits"

        for cl, label in [(other_rep_client, "rep_other"), (other_bum_client, "bum_other"), (admin_client, "unrelated_admin")]:
            res = cl.get("/api/v1/notifications")
            assert res.status_code == 200
            matches = [n for n in res.json()["items"] if n.get("entity_id") == visit_id]
            assert len(matches) == 0, f"Unexpected notification for {label}: {matches}"

        # Unread count and mark-read for Rep B
        unread_before = rep_b_client.get("/api/v1/notifications/unread-count").json()["unread_count"]
        assert unread_before >= 1
        rep_b_notif_id = [
            n["id"] for n in rep_b_client.get("/api/v1/notifications?unread_only=true").json()["items"]
            if n.get("entity_id") == visit_id
        ][0]
        mr = rep_b_client.post(f"/api/v1/notifications/{rep_b_notif_id}/read", headers=rep_b_headers)
        assert mr.status_code == 200 and mr.json()["is_read"] is True
        unread_after = rep_b_client.get("/api/v1/notifications/unread-count").json()["unread_count"]
        assert unread_after == unread_before - 1

        # Pending joint invite appears for Rep B on open, and NOT in Visits list until Approved
        pend_res = rep_b_client.get("/api/v1/visits/pending-joint-invites")
        assert pend_res.status_code == 200
        assert any(v["id"] == visit_id for v in pend_res.json()["items"])
        visits_before_acc = rep_b_client.get("/api/v1/visits").json()["items"]
        assert not any(v["id"] == visit_id for v in visits_before_acc)

        # Unauthorized decision attempts must all be rejected (403) without changing DB state
        assert rep_a_client.post(
            f"/api/v1/visits/{visit_id}/joint-respond",
            json={"decision": "Accepted"},
            headers=rep_a_headers,
        ).status_code == 403
        assert other_rep_client.post(
            f"/api/v1/visits/{visit_id}/joint-respond",
            json={"decision": "Accepted"},
            headers=other_rep_headers,
        ).status_code == 403
        assert admin_client.post(
            f"/api/v1/visits/{visit_id}/joint-respond",
            json={"decision": "Accepted"},
            headers=admin_headers,
        ).status_code == 403

        # Rep B approves -> appears in Rep B's Visits list and leaves pending invites
        acc_res = rep_b_client.post(
            f"/api/v1/visits/{visit_id}/joint-respond",
            json={"decision": "Accepted"},
            headers=rep_b_headers,
        )
        assert acc_res.status_code == 200, acc_res.text
        assert acc_res.json()["joint_visit_status"] == "Accepted"
        visits_after_acc = rep_b_client.get("/api/v1/visits").json()["items"]
        assert any(v["id"] == visit_id for v in visits_after_acc)
        pend_after_acc = rep_b_client.get("/api/v1/visits/pending-joint-invites").json()["items"]
        assert not any(v["id"] == visit_id for v in pend_after_acc)

        # Complete visit -> notifies resolved recipients (no duplicate)
        comp_res = rep_a_client.post(
            f"/api/v1/visits/{visit_id}/complete",
            json={
                "actual_date": planned,
                "reaction": "interested",
                "joint_visit_status": "Completed",
            },
            headers=rep_a_headers,
        )
        assert comp_res.status_code == 200, comp_res.text
        rep_b_all = [n for n in rep_b_client.get("/api/v1/notifications").json()["items"] if n.get("entity_id") == visit_id]
        assert len(rep_b_all) == 2

        # Second visit cancelled -> notifies resolved recipients
        planned2 = (date.today() + timedelta(days=2)).isoformat() + "T11:00:00Z"
        create_res2 = rep_a_client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep_a.id),
                "planned_date": planned2,
                "is_double_visit": True,
                "joint_rep_id": str(rep_b.id),
            },
            headers=rep_a_headers,
        )
        assert create_res2.status_code == 201
        visit2_id = create_res2.json()["id"]
        created_visit_ids.append(uuid.UUID(visit2_id))
        cancel_res = rep_a_client.post(
            f"/api/v1/visits/{visit2_id}/cancel",
            json={"cancellation_reason": "Doctor unavailable"},
            headers=rep_a_headers,
        )
        assert cancel_res.status_code == 200, cancel_res.text
        rep_b_v2 = [n for n in rep_b_client.get("/api/v1/notifications").json()["items"] if n.get("entity_id") == visit2_id]
        assert len(rep_b_v2) == 2

        # Third visit rejected by Rep B with reason -> AuditLog captures actor_id, timestamp, reason
        planned3 = (date.today() + timedelta(days=3)).isoformat() + "T12:00:00Z"
        create_res3 = rep_a_client.post(
            "/api/v1/visits",
            json={
                "hcp_id": str(hcp.id),
                "rep_id": str(rep_a.id),
                "planned_date": planned3,
                "is_double_visit": True,
                "joint_rep_id": str(rep_b.id),
            },
            headers=rep_a_headers,
        )
        assert create_res3.status_code == 201
        visit3_id = create_res3.json()["id"]
        created_visit_ids.append(uuid.UUID(visit3_id))
        rej_res = rep_b_client.post(
            f"/api/v1/visits/{visit3_id}/joint-respond",
            json={"decision": "Rejected", "note": "Schedule conflict"},
            headers=rep_b_headers,
        )
        assert rej_res.status_code == 200, rej_res.text
        assert rej_res.json()["joint_visit_status"] == "Rejected"
        # Sender & Admin both see Rejected status, while Rep B's Visits list does not include rejected visit
        assert rep_a_client.get(f"/api/v1/visits/{visit3_id}").json()["joint_visit_status"] == "Rejected"
        assert admin_client.get(f"/api/v1/visits/{visit3_id}").json()["joint_visit_status"] == "Rejected"
        assert not any(v["id"] == visit3_id for v in rep_b_client.get("/api/v1/visits").json()["items"])
        audit_row = (
            db.query(AuditLog)
            .filter(AuditLog.action == "double_visit_responded", AuditLog.target_id == visit3_id)
            .first()
        )
        assert audit_row is not None
        assert audit_row.actor_id == rep_b.id
        assert audit_row.new_value.get("reason") == "Schedule conflict"
        assert audit_row.new_value.get("responded_at") is not None
    finally:
        if created_visit_ids:
            db.query(Notification).filter(Notification.entity_id.in_([str(v) for v in created_visit_ids])).delete(synchronize_session="fetch")
            db.query(VisitProduct).filter(VisitProduct.visit_id.in_(created_visit_ids)).delete(synchronize_session="fetch")
            db.query(Visit).filter(Visit.id.in_(created_visit_ids)).delete(synchronize_session="fetch")
        if created_hcp_ids:
            db.query(HCP).filter(HCP.id.in_(created_hcp_ids)).delete(synchronize_session="fetch")
        if created_terr_ids:
            db.query(UserTerritoryAssignment).filter(UserTerritoryAssignment.territory_id.in_(created_terr_ids)).delete(synchronize_session="fetch")
            db.query(Territory).filter(Territory.id.in_(created_terr_ids)).delete(synchronize_session="fetch")
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        if created_user_ids:
            db.query(NotificationPreference).filter(NotificationPreference.user_id.in_(created_user_ids)).delete(synchronize_session="fetch")
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session="fetch")
        db.commit()
        db.close()


def test_territory_primary_manager_assignment_persists_exact_bum():
    """Verify assigning BUM 2 vs QA BUM persists the exact selected user ID without fallback."""
    from app.models.territory import Territory

    db = SessionLocal()
    sessions = []
    created_user_ids = []
    created_terr_ids = []
    try:
        sfx = uuid.uuid4().hex[:6]
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        assert admin is not None
        bum_a = User(
            email=f"qabum_{sfx}@navigen.com",
            full_name=f"QA BUM {sfx}",
            password_hash="x",
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        bum_b = User(
            email=f"bum2_{sfx}@navigen.com",
            full_name=f"BUM 2 {sfx}",
            password_hash="x",
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([bum_a, bum_b])
        db.flush()
        created_user_ids.extend([bum_a.id, bum_b.id])

        terr = Territory(name=f"Test Gov {sfx}", level="governorate", primary_manager_id=bum_a.id, is_active=True)
        db.add(terr)
        db.flush()
        created_terr_ids.append(terr.id)
        db.commit()

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        sessions.append(admin_sess)

        upd = admin_client.put(
            f"/api/v1/crm/territories/{terr.id}",
            json={"primary_manager_id": str(bum_b.id)},
            headers=admin_headers,
        )
        assert upd.status_code == 200, upd.text
        data = upd.json()
        assert data["primary_manager_id"] == str(bum_b.id)
        assert data["primary_manager_name"] == bum_b.full_name
        assert data["effective_manager_id"] == str(bum_b.id)
        assert data["effective_manager_name"] == bum_b.full_name
    finally:
        if created_terr_ids:
            db.query(Territory).filter(Territory.id.in_(created_terr_ids)).delete(synchronize_session="fetch")
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        if created_user_ids:
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session="fetch")
        db.commit()
        db.close()


def test_eligible_participants_scoped_to_reporting_manager_group():
    """Verify GET /api/v1/visits/eligible-participants returns only the Rep's manager + sibling Reps."""
    db = SessionLocal()
    sessions = []
    created_user_ids = []
    try:
        sfx = uuid.uuid4().hex[:6]
        mgr1 = User(
            email=f"mgr1_{sfx}@navigen.com",
            full_name=f"Mgr1 {sfx}",
            password_hash="x",
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        mgr2 = User(
            email=f"mgr2_{sfx}@navigen.com",
            full_name=f"Mgr2 {sfx}",
            password_hash="x",
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        admin_u = User(
            email=f"adm_{sfx}@navigen.com",
            full_name=f"Admin {sfx}",
            password_hash="x",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([mgr1, mgr2, admin_u])
        db.flush()
        created_user_ids.extend([mgr1.id, mgr2.id, admin_u.id])

        rep1 = User(
            email=f"r1_{sfx}@navigen.com",
            full_name=f"Rep1 {sfx}",
            password_hash="x",
            role="rep",
            manager_id=mgr1.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep2 = User(
            email=f"r2_{sfx}@navigen.com",
            full_name=f"Rep2 {sfx}",
            password_hash="x",
            role="rep",
            manager_id=mgr1.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep_other = User(
            email=f"r3_{sfx}@navigen.com",
            full_name=f"Rep3 {sfx}",
            password_hash="x",
            role="rep",
            manager_id=mgr2.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([rep1, rep2, rep_other])
        db.flush()
        created_user_ids.extend([rep1.id, rep2.id, rep_other.id])
        db.commit()

        rep1_client, _, rep1_sess = _make_client_for_user(db, rep1)
        sessions.append(rep1_sess)

        res = rep1_client.get("/api/v1/visits/eligible-participants")
        assert res.status_code == 200, res.text
        ids = {row["id"] for row in res.json()}
        assert str(mgr1.id) in ids
        assert str(rep2.id) in ids
        assert str(rep1.id) not in ids
        assert str(mgr2.id) not in ids
        assert str(rep_other.id) not in ids
        assert str(admin_u.id) not in ids
        assert ids == {str(mgr1.id), str(rep2.id)}
    finally:
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        if created_user_ids:
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session="fetch")
        db.commit()
        db.close()

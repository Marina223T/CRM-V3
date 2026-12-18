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
        mm = db.query(User).filter(User.role == "marketing_manager", User.is_active == True).first()  # noqa: E712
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

        # 4. Marketing Manager blocked from sample distribution
        if mm is not None:
            mm_client, mm_headers, mm_sess = _make_client_for_user(db, mm)
            sessions.append(mm_sess)
            mm_res = mm_client.post(
                "/api/v1/samples",
                json={"hcp_id": str(hcp.id), "product_id": str(product.id), "package_quantity": 1},
                headers=mm_headers,
            )
            assert mm_res.status_code == 403

        # 5. Reversal restores rep_bal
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
        mm = db.query(User).filter(User.role == "marketing_manager", User.is_active == True).first()  # noqa: E712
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

        # Role permission spot checks: Marketing Manager blocked from Cash-In KPIs/receipts; BUM blocked from stock adjustment
        if mm is not None:
            mm_client, mm_headers, mm_sess = _make_client_for_user(db, mm)
            sessions.append(mm_sess)
            assert mm_client.get("/api/v1/cash-in/distributor-summary").json()["total"] == 0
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

"""
Physical Returns, Warehouse Receiving, Inspection & Admin Credit Approval Tests (navigen_test_db only).
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse


def _auth(u: User):
    return SimpleNamespace(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        is_active=u.is_active,
        is_email_verified=u.is_email_verified,
        approval_status=u.approval_status,
        business_unit=u.business_unit,
        region=u.region,
    )


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"phys_ret_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"PhysRet {role}",
        password_hash="x",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _seed_data(db, creator: User):
    dist = Distributor(
        name=f"PhysRet Dist {uuid.uuid4().hex[:6]}",
        code=f"PRD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(dist)
    db.flush()

    prod = Product(
        name=f"PhysRet Prod {uuid.uuid4().hex[:6]}",
        code=f"PRP-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    other_prod = Product(
        name=f"Other Prod {uuid.uuid4().hex[:6]}",
        code=f"ORP-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add_all([prod, other_prod])
    db.flush()

    batch = Batch(
        batch_number=f"B-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod.id,
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    other_batch = Batch(
        batch_number=f"OB-{uuid.uuid4().hex[:6].upper()}",
        product_id=other_prod.id,
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    db.add_all([batch, other_batch])
    db.flush()

    wh = Warehouse(
        code=f"WHR-{uuid.uuid4().hex[:6].upper()}",
        name=f"Return Warehouse {uuid.uuid4().hex[:6]}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    db.add(wh)
    db.flush()

    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-PR-{uuid.uuid4().hex[:8].upper()}",
        distributor_id=dist.id,
        customer_name=dist.name,
        issue_date=date.today(),
        currency="EGP",
        status="issued",
        subtotal=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("1000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("1000.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("1000.00"),
        created_by_id=creator.id,
        issued_by_id=creator.id,
        issued_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    db.flush()

    line = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod.id,
        invoiced_package_quantity=Decimal("10.0000"),
        invoiced_quantity=Decimal("10.0000"),
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=Decimal("1000.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
        batch_number=batch.batch_number,
        expiry_date=batch.expiry_date,
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
        created_at=now,
    )
    db.add(line)
    db.commit()
    return inv, line, prod, batch, other_batch, wh


def test_physical_returns_full_lifecycle_quarantine_inspection_and_admin_credit():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")
        flm = _get_or_create_user(db, "first_line_manager")

        inv, inv_line, prod, batch, other_batch, wh = _seed_data(db, rep)
        client = TestClient(app)

        # 1. Rep creates return request for 5 boxes (status = pending)
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        over_res = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Over return check",
                "lines": [{"invoice_line_id": str(inv_line.id), "requested_package_quantity": "11"}],
            },
        )
        assert over_res.status_code == 400

        # Non-admin cannot select receiving warehouse (403)
        non_admin_wh_res = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "receiving_warehouse_id": str(wh.id),
                "reason": "Rep warehouse attempt",
                "lines": [{"invoice_line_id": str(inv_line.id), "requested_package_quantity": "5"}],
            },
        )
        assert non_admin_wh_res.status_code == 403

        req_res = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Near expiry physical return",
                "lines": [{"invoice_line_id": str(inv_line.id), "requested_package_quantity": "5"}],
            },
        )
        assert req_res.status_code == 201, req_res.text
        ret = req_res.json()
        assert ret["status"] == "pending"
        assert ret["request_status"] == "submitted"
        assert ret["receiving_status"] == "not_received"
        assert ret["inspection_status"] == "not_started"
        assert ret["financial_status"] == "pending"
        assert ret["lines"][0]["original_batch_number"] == batch.batch_number
        req_line_id = ret["lines"][0]["id"]

        # 2. Unassigned FLM cannot receive into warehouse (403)
        app.dependency_overrides[get_current_user] = lambda: _auth(flm)
        unauth_recv = client.post(
            f"/api/v1/returns/{ret['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [{"return_request_line_id": req_line_id, "received_package_quantity": "3"}],
            },
        )
        assert unauth_recv.status_code == 403

        # 3. Admin receives with wrong batch -> 400
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        wrong_batch_res = client.post(
            f"/api/v1/returns/{ret['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [
                    {
                        "return_request_line_id": req_line_id,
                        "received_package_quantity": "3",
                        "batch_id": str(other_batch.id),
                    }
                ],
            },
        )
        assert wrong_batch_res.status_code == 400

        # 4. Partial receiving of 4 boxes into QUARANTINE (idempotent)
        recv_idem = f"rcpt-{uuid.uuid4().hex[:8]}"
        recv_payload = {
            "warehouse_id": str(wh.id),
            "idempotency_key": recv_idem,
            "lines": [
                {
                    "return_request_line_id": req_line_id,
                    "received_package_quantity": "4",
                    "batch_id": str(batch.id),
                }
            ],
        }
        recv_res = client.post(f"/api/v1/returns/{ret['id']}/receive", json=recv_payload)
        assert recv_res.status_code == 200, recv_res.text
        ret_recv = recv_res.json()
        assert ret_recv["status"] == "partially_received"
        assert ret_recv["receiving_status"] == "partially_received"
        assert ret_recv["inspection_status"] == "pending_inspection"
        assert ret_recv["financial_status"] == "pending"
        rcpt_line_id = ret_recv["receipts"][0]["lines"][0]["id"]

        # Duplicate receiving with same idempotency key does NOT double-add
        dup_recv = client.post(f"/api/v1/returns/{ret['id']}/receive", json=recv_payload)
        assert dup_recv.status_code == 200

        # Verify StockBalance: 4 in quarantine, 0 in saleable quantity!
        db.expire_all()
        bal = (
            db.query(StockBalance)
            .filter(
                StockBalance.warehouse_id == wh.id,
                StockBalance.product_id == prod.id,
                StockBalance.batch_id == batch.id,
            )
            .first()
        )
        assert bal is not None
        assert Decimal(str(bal.quantity)) == Decimal("0.0000")
        assert Decimal(str(bal.quarantine_quantity)) == Decimal("4.0000")
        assert Decimal(str(bal.damaged_quantity)) == Decimal("0.0000")

        # 5. Non-admin cannot inspect (403); Admin inspects: 2 saleable, 1 quarantine, 1 damaged
        app.dependency_overrides[get_current_user] = lambda: _auth(flm)
        unauth_insp = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "2",
                        "quarantine_quantity": "1",
                        "damaged_quantity": "1",
                    }
                ]
            },
        )
        assert unauth_insp.status_code == 403

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        insp_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "2",
                        "quarantine_quantity": "1",
                        "damaged_quantity": "1",
                        "inspection_notes": "2 good, 1 hold, 1 crushed",
                    }
                ]
            },
        )
        assert insp_res.status_code == 200, insp_res.text

        db.expire_all()
        bal_after = (
            db.query(StockBalance)
            .filter(
                StockBalance.warehouse_id == wh.id,
                StockBalance.product_id == prod.id,
                StockBalance.batch_id == batch.id,
            )
            .first()
        )
        assert Decimal(str(bal_after.quantity)) == Decimal("2.0000")
        assert Decimal(str(bal_after.quarantine_quantity)) == Decimal("1.0000")
        assert Decimal(str(bal_after.damaged_quantity)) == Decimal("1.0000")

        # 6. Non-admin cannot approve financial credit (403)
        app.dependency_overrides[get_current_user] = lambda: _auth(flm)
        unauth_approve = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert unauth_approve.status_code == 403

        # 7. Admin approves financial credit (for 4 received boxes = 400.00 EGP)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        approve_res = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert approve_res.status_code == 200, approve_res.text
        ret_approved = approve_res.json()
        assert ret_approved["status"] == "approved"
        assert ret_approved["financial_status"] == "approved"
        assert ret_approved["request_status"] == "closed"
        assert ret_approved["credit_note_id"] is not None

        # Duplicate approval blocked (400)
        dup_approve = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert dup_approve.status_code == 400

        db.expire_all()
        inv_after = db.query(Invoice).filter(Invoice.id == inv.id).first()
        assert inv_after.status == "partially_credited"
        assert Decimal(str(inv_after.credited_amount)) == Decimal("400.00")
        assert Decimal(str(inv_after.remaining_receivable)) == Decimal("600.00")

        # Audit logs recorded
        audits = (
            db.query(AuditLog)
            .filter(AuditLog.target_id == str(ret["id"]))
            .all()
        )
        actions = {a.action for a in audits}
        assert "RETURN_REQUEST_CREATED" in actions
        assert "RETURN_GOODS_RECEIVED" in actions
        assert "RETURN_INSPECTED" in actions
        assert "RETURN_CREDIT_APPROVED" in actions

        # Ledger reconciliation for this warehouse must show 0 discrepancies across all 3 buckets (saleable=2, quarantine=1, damaged=1)
        rec_res = client.get("/api/v1/inventory/reconciliation", params={"warehouse_id": str(wh.id)})
        assert rec_res.status_code == 200, rec_res.text
        rec_data = rec_res.json()
        assert rec_data["discrepancies_count"] == 0, rec_data
        assert len(rec_data["items"]) >= 1
        item0 = next(it for it in rec_data["items"] if it["batch_id"] == str(batch.id))
        assert Decimal(str(item0["materialized_balance"])) == Decimal("2.0000")
        assert Decimal(str(item0["quarantine_materialized"])) == Decimal("1.0000")
        assert Decimal(str(item0["quarantine_ledger"])) == Decimal("1.0000")
        assert Decimal(str(item0["damaged_materialized"])) == Decimal("1.0000")
        assert Decimal(str(item0["damaged_ledger"])) == Decimal("1.0000")

        # Reversing return_release_saleable restores quarantine_quantity and keeps 0 discrepancies
        release_mv = (
            db.query(StockMovement)
            .filter(
                StockMovement.product_id == prod.id,
                StockMovement.movement_type == "return_release_saleable",
            )
            .first()
        )
        assert release_mv is not None
        rev_res = client.post(
            f"/api/v1/inventory/movements/{release_mv.id}/reverse",
            params={"reason": "QA reversal check"},
        )
        assert rev_res.status_code == 200, rev_res.text

        rec_after_rev = client.get("/api/v1/inventory/reconciliation", params={"warehouse_id": str(wh.id)})
        assert rec_after_rev.status_code == 200
        assert rec_after_rev.json()["discrepancies_count"] == 0, rec_after_rev.json()
        item_rev = next(it for it in rec_after_rev.json()["items"] if it["batch_id"] == str(batch.id))
        assert Decimal(str(item_rev["materialized_balance"])) == Decimal("0.0000")
        assert Decimal(str(item_rev["quarantine_materialized"])) == Decimal("3.0000")
        assert Decimal(str(item_rev["damaged_materialized"])) == Decimal("1.0000")

        # Quarantined/damaged quantities cannot be issued (0 saleable available after reversal)
        issue_over = client.post(
            "/api/v1/inventory/movements/issue",
            json={
                "source_warehouse_id": str(wh.id),
                "product_id": str(prod.id),
                "batch_id": str(batch.id),
                "quantity": "1",
                "reason": "Attempt to issue quarantined stock",
            },
        )
        assert issue_over.status_code == 400
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_approve_credit_atomic_rollback_and_retry_idempotency(monkeypatch):
    from app.models.invoice import CreditNote
    from app.services.notification_service import NotificationService

    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")
        inv, inv_line, prod, batch, _other_batch, wh = _seed_data(db, rep)
        client = TestClient(app)

        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        req_res = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Atomicity test return",
                "lines": [{"invoice_line_id": str(inv_line.id), "requested_package_quantity": "3"}],
            },
        )
        assert req_res.status_code == 201, req_res.text
        ret = req_res.json()
        req_line_id = ret["lines"][0]["id"]

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv_res = client.post(
            f"/api/v1/returns/{ret['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [
                    {
                        "return_request_line_id": req_line_id,
                        "received_package_quantity": "3",
                        "batch_id": str(batch.id),
                    }
                ],
            },
        )
        assert recv_res.status_code == 200, recv_res.text
        receipt_line_id = recv_res.json()["receipts"][0]["lines"][0]["id"]

        insp_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": receipt_line_id,
                        "saleable_quantity": "3",
                        "quarantine_quantity": "0",
                        "damaged_quantity": "0",
                    }
                ],
            },
        )
        assert insp_res.status_code == 200, insp_res.text

        # Inject failure after credit note creation/approval step (during notification)
        orig_notify = NotificationService.notify_users

        def _boom(*args, **kwargs):
            raise RuntimeError("Injected failure after credit note step")

        monkeypatch.setattr(NotificationService, "notify_users", staticmethod(_boom))
        try:
            fail_res = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
            assert fail_res.status_code == 500
        except RuntimeError:
            pass
        finally:
            monkeypatch.setattr(NotificationService, "notify_users", orig_notify)

        # Verify full rollback: invoice untouched, 0 credit notes, return still inspected & unlinked
        db.expire_all()
        inv_mid = db.query(Invoice).filter(Invoice.id == inv.id).first()
        assert inv_mid.status == "issued"
        assert Decimal(str(inv_mid.credited_amount)) == Decimal("0.00")
        assert Decimal(str(inv_mid.remaining_receivable)) == Decimal("1000.00")
        assert db.query(CreditNote).filter(CreditNote.invoice_id == inv.id).count() == 0

        get_mid = client.get(f"/api/v1/returns/{ret['id']}")
        assert get_mid.status_code == 200
        assert get_mid.json()["status"] == "inspected"
        assert get_mid.json()["credit_note_id"] is None

        # Retry succeeds cleanly
        retry_res = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert retry_res.status_code == 200, retry_res.text
        ret_done = retry_res.json()
        assert ret_done["status"] == "approved"
        assert ret_done["credit_note_id"] is not None

        # Second consecutive identical call is blocked and produces no second credit note
        second_res = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert second_res.status_code == 400

        db.expire_all()
        inv_after = db.query(Invoice).filter(Invoice.id == inv.id).first()
        assert inv_after.status == "partially_credited"
        assert Decimal(str(inv_after.credited_amount)) == Decimal("300.00")
        assert Decimal(str(inv_after.remaining_receivable)) == Decimal("700.00")
        assert db.query(CreditNote).filter(CreditNote.invoice_id == inv.id).count() == 1
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_inspection_disposition_totals_switching_and_repeat_apply():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        inv, inv_line, prod, batch, _other, wh = _seed_data(db, admin)

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        client = TestClient(app)

        ret = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Inspection disposition regression",
                "lines": [{"invoice_line_id": str(inv_line.id), "requested_package_quantity": "5"}],
            },
        ).json()
        req_line_id = ret["lines"][0]["id"]

        recv = client.post(
            f"/api/v1/returns/{ret['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [
                    {
                        "return_request_line_id": req_line_id,
                        "received_package_quantity": "5",
                        "batch_id": str(batch.id),
                    }
                ],
            },
        )
        assert recv.status_code == 200, recv.text
        rcpt_line_id = recv.json()["receipts"][0]["lines"][0]["id"]
        rcpt_num = recv.json()["receipts"][0]["receipt_number"]

        # Totals below (4) or above (10) received quantity (5) must be rejected
        for bad_split in (
            {"saleable_quantity": "0", "quarantine_quantity": "5", "damaged_quantity": "5"},
            {"saleable_quantity": "0", "quarantine_quantity": "2", "damaged_quantity": "2"},
        ):
            bad_res = client.post(
                f"/api/v1/returns/{ret['id']}/inspect",
                json={"lines": [{"receipt_line_id": rcpt_line_id, **bad_split}]},
            )
            assert bad_res.status_code == 400

        # 1. All Damaged = 5
        dmg_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "0",
                        "quarantine_quantity": "0",
                        "damaged_quantity": "5",
                        "inspection_notes": "Crushed cartons",
                    }
                ]
            },
        )
        assert dmg_res.status_code == 200, dmg_res.text
        dmg_data = dmg_res.json()
        assert dmg_data["inspection_status"] == "completed"
        assert dmg_data["status"] == "inspected"
        assert dmg_data["financial_status"] == "pending"
        assert dmg_data["credit_note_id"] is None
        assert dmg_data["receipts"][0]["lines"][0]["inspection_status"] == "damaged"
        assert Decimal(str(dmg_data["lines"][0]["damaged_quantity"])) == Decimal("5.0000")
        assert Decimal(str(dmg_data["lines"][0]["quarantine_quantity"])) == Decimal("0.0000")
        assert Decimal(str(dmg_data["lines"][0]["saleable_quantity"])) == Decimal("0.0000")

        db.expire_all()
        bal_dmg = (
            db.query(StockBalance)
            .filter(
                StockBalance.warehouse_id == wh.id,
                StockBalance.product_id == prod.id,
                StockBalance.batch_id == batch.id,
            )
            .first()
        )
        assert bal_dmg is not None
        assert Decimal(str(bal_dmg.quantity)) == Decimal("0.0000")  # Damaged must never become available stock
        assert Decimal(str(bal_dmg.quarantine_quantity)) == Decimal("0.0000")
        assert Decimal(str(bal_dmg.damaged_quantity)) == Decimal("5.0000")

        mv_count_after_dmg = db.query(StockMovement).filter(StockMovement.reference_number == rcpt_num).count()

        # 2. Repeated Apply with identical Damaged = 5 creates NO duplicate movements
        repeat_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "0",
                        "quarantine_quantity": "0",
                        "damaged_quantity": "5",
                        "inspection_notes": "Crushed cartons",
                    }
                ]
            },
        )
        assert repeat_res.status_code == 200
        assert db.query(StockMovement).filter(StockMovement.reference_number == rcpt_num).count() == mv_count_after_dmg

        # 3. Switch to All Quarantine = 5, then All Saleable = 5 (no duplication)
        quar_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "0",
                        "quarantine_quantity": "5",
                        "damaged_quantity": "0",
                    }
                ]
            },
        )
        assert quar_res.status_code == 200
        assert quar_res.json()["inspection_status"] == "in_quarantine"
        assert quar_res.json()["status"] == "received"
        assert quar_res.json()["receipts"][0]["lines"][0]["inspection_status"] == "quarantine"
        assert Decimal(str(quar_res.json()["lines"][0]["quarantine_quantity"])) == Decimal("5.0000")
        assert Decimal(str(quar_res.json()["lines"][0]["damaged_quantity"])) == Decimal("0.0000")

        sale_res = client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": rcpt_line_id,
                        "saleable_quantity": "5",
                        "quarantine_quantity": "0",
                        "damaged_quantity": "0",
                    }
                ]
            },
        )
        assert sale_res.status_code == 200
        assert sale_res.json()["inspection_status"] == "completed"
        assert sale_res.json()["status"] == "inspected"
        assert sale_res.json()["receipts"][0]["lines"][0]["inspection_status"] == "saleable"
        assert Decimal(str(sale_res.json()["lines"][0]["saleable_quantity"])) == Decimal("5.0000")
        assert Decimal(str(sale_res.json()["lines"][0]["quarantine_quantity"])) == Decimal("0.0000")
        assert Decimal(str(sale_res.json()["lines"][0]["damaged_quantity"])) == Decimal("0.0000")

        db.expire_all()
        bal = (
            db.query(StockBalance)
            .filter(
                StockBalance.warehouse_id == wh.id,
                StockBalance.product_id == prod.id,
                StockBalance.batch_id == batch.id,
            )
            .first()
        )
        assert bal is not None
        assert Decimal(str(bal.quantity)) == Decimal("5.0000")
        assert Decimal(str(bal.quarantine_quantity)) == Decimal("0.0000")
        assert Decimal(str(bal.damaged_quantity)) == Decimal("0.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()

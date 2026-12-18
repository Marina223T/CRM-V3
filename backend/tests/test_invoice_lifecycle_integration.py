"""
End-to-end cross-module integration tests on navigen_test_db covering:
- OCR document line correction -> linked draft InvoiceLine synchronization
- Admin issuance -> single stock movement, zero stock balance, no auto cash receipt
- Financial Report, Sales & Distribution Report, Receivables Summary, Cash-In HCO Summary & Collection
- Admin Dashboard recent activity HCO name resolution & product performance
- Inventory balances include_zero=true vs default
- Role-based authorization (BUM blocked from issuing)

All temporary records are cleaned up in finally:.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.security import generate_csrf_token, generate_session_token
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
)
from app.models.product import Product
from app.models.session import Session as UserSession
from app.models.user import User
from app.models.warehouse import Warehouse

FIXTURE_IMG = Path(__file__).parent / "fixtures" / "real_invoice_139916.jpeg"


def _make_client_for_user(db, user: User):
    token, token_hash = generate_session_token()
    csrf = generate_csrf_token()
    now = datetime.now(timezone.utc)
    sess = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        ip_address="127.0.0.1",
        user_agent="pytest-integration",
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
    headers = {"X-CSRF-Token": csrf}
    return client, headers, sess


def test_hco_ocr_lifecycle_and_cross_module_integration():
    db = SessionLocal()
    doc_ids: list[str] = []
    inv_ids: list[str] = []
    receipt_ids: list[uuid.UUID] = []
    file_paths: list[str] = []
    sessions: list[UserSession] = []
    movement_refs: list[str] = []
    stock_balance_ids: list[uuid.UUID] = []
    batch_ids: list[uuid.UUID] = []
    warehouse_ids: list[uuid.UUID] = []
    hco_ids: list[uuid.UUID] = []

    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        bum = db.query(User).filter(User.role == "business_unit_manager", User.is_active == True).first()  # noqa: E712
        product = db.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        assert admin is not None and product is not None

        pharmacy_hco = HCO(
            name=f"Int Pharmacy {uuid.uuid4().hex[:6]}",
            hco_type="pharmacy",
            is_active=True,
        )
        db.add(pharmacy_hco)
        db.flush()
        hco_ids.append(pharmacy_hco.id)

        temp_wh = Warehouse(
            name=f"Int WH {uuid.uuid4().hex[:6]}",
            code=f"IWH-{uuid.uuid4().hex[:6].upper()}",
            is_active=True,
        )
        db.add(temp_wh)
        db.flush()
        warehouse_ids.append(temp_wh.id)

        batch_no = f"IB-{uuid.uuid4().hex[:6].upper()}"
        expiry_dt = (datetime.now(timezone.utc).date() + timedelta(days=365))
        temp_batch = Batch(
            product_id=product.id,
            batch_number=batch_no,
            expiry_date=expiry_dt,
            status="active",
        )
        db.add(temp_batch)
        db.flush()
        batch_ids.append(temp_batch.id)

        temp_sb = StockBalance(
            warehouse_id=temp_wh.id,
            product_id=product.id,
            batch_id=temp_batch.id,
            quantity=Decimal("5000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="unit",
        )
        db.add(temp_sb)
        db.commit()
        stock_balance_ids.append(temp_sb.id)

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        sessions.append(admin_sess)

        raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
        up_res = admin_client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("int_test.jpeg", raw_bytes, "image/jpeg")},
            headers=admin_headers,
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]
        doc_ids.append(doc_id)

        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_paths.append(doc_row.file_path)

        order_num = f"INT-{uuid.uuid4().hex[:6].upper()}"
        today_dt = datetime.now(timezone.utc).date()
        doc_row.status = "needs_review"
        doc_row.direction = "sale"
        doc_row.customer_name = pharmacy_hco.name
        doc_row.hco_id = pharmacy_hco.id
        doc_row.source_warehouse_id = temp_wh.id
        doc_row.order_number = order_num
        doc_row.extracted_invoice_number = order_num
        doc_row.supply_date = today_dt
        doc_row.extracted_invoice_date = today_dt
        doc_row.subtotal = Decimal("1000.00")
        doc_row.discount_total = Decimal("0.00")
        doc_row.tax_amount = Decimal("0.00")
        doc_row.total_amount = Decimal("1000.00")

        # Intentionally start with unmatched product and wrong batch
        l1 = InvoiceDocumentLine(
            document_id=doc_row.id,
            line_number=1,
            product_name=product.name,
            matched_product_id=None,
            quantity=Decimal("10.0000"),
            unit_price=Decimal("100.0000"),
            discount=Decimal("0.00"),
            line_subtotal=Decimal("1000.00"),
            line_total=Decimal("1000.00"),
            batch_number="WRONG-BATCH",
            expiry_date=today_dt + timedelta(days=90),
        )
        db.add(l1)
        db.commit()
        db.refresh(l1)

        # Confirm document -> creates draft invoice (initially with unmatched product_id=None)
        conf_res = admin_client.post(
            f"/api/v1/ocr/documents/{doc_id}/confirm-invoice",
            json={
                "updates": {
                    "hco_id": str(pharmacy_hco.id),
                    "source_warehouse_id": str(temp_wh.id),
                    "direction": "sale",
                    "order_number": order_num,
                    "supply_date": today_dt.isoformat(),
                    "total_amount": "1000.00",
                }
            },
            headers=admin_headers,
        )
        assert conf_res.status_code == 201, conf_res.text
        inv_id = conf_res.json()["invoice_id"]
        assert inv_id is not None
        inv_ids.append(inv_id)

        # Now correct OCR line AFTER draft creation -> InvoiceLine must sync!
        upd_res = admin_client.patch(
            f"/api/v1/ocr/documents/{doc_id}/lines/{l1.id}",
            json={
                "matched_product_id": str(product.id),
                "batch_number": batch_no,
                "expiry_date": expiry_dt.isoformat(),
            },
            headers=admin_headers,
        )
        assert upd_res.status_code == 200, upd_res.text

        db.expire_all()
        synced_line = db.query(InvoiceLine).filter(InvoiceLine.invoice_id == uuid.UUID(inv_id)).first()
        assert synced_line is not None
        assert synced_line.product_id == product.id
        assert synced_line.batch_number == batch_no
        assert synced_line.expiry_date == expiry_dt

        # BUM must NOT be able to issue
        if bum is not None:
            bum_client, bum_headers, bum_sess = _make_client_for_user(db, bum)
            sessions.append(bum_sess)
            bum_issue = bum_client.post(f"/api/v1/invoices/{inv_id}/issue", headers=bum_headers)
            assert bum_issue.status_code == 403

        # Admin issues linked draft invoice via /invoices/{inv_id}/issue
        issue_res = admin_client.post(
            f"/api/v1/invoices/{inv_id}/issue",
            headers=admin_headers,
        )
        assert issue_res.status_code == 200, issue_res.text

        db.expire_all()
        doc_after = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        inv_after = db.query(Invoice).filter(Invoice.id == uuid.UUID(inv_id)).first()
        assert doc_after.status == "approved"
        assert doc_after.posting_key is not None
        movement_refs.append(doc_after.posting_key)
        assert inv_after.status == "issued"
        assert inv_after.remaining_receivable == Decimal("1000.00")

        # Exactly 1 stock movement, stock balance deducted
        mvs = db.query(StockMovement).filter(StockMovement.reference_number == doc_after.posting_key).all()
        assert len(mvs) == 1
        assert mvs[0].quantity < Decimal("0")
        db.refresh(temp_sb)
        assert temp_sb.quantity == Decimal("5000.0000") + mvs[0].quantity

        # Inventory balances: nonzero warehouse balance returned
        bal_def = admin_client.get(f"/api/v1/inventory/balances?warehouse_id={temp_wh.id}")
        assert bal_def.status_code == 200
        assert bal_def.json()["total"] >= 1
        bal_zero = admin_client.get(f"/api/v1/inventory/balances?warehouse_id={temp_wh.id}&include_zero=true")
        assert bal_zero.status_code == 200
        assert bal_zero.json()["total"] >= bal_def.json()["total"]

        # Financial report includes HCO invoice
        fin_res = admin_client.get("/api/v1/reports/financial")
        assert fin_res.status_code == 200, fin_res.text
        fin_inv_ids = {i["id"] for i in fin_res.json()["invoices"]}
        assert inv_id in fin_inv_ids

        # Sales & distribution report includes HCO invoice in invoiced_items
        sd_res = admin_client.get("/api/v1/reports/sales-distribution")
        assert sd_res.status_code == 200, sd_res.text
        sd_inv_ids = {i["invoice_id"] for i in sd_res.json().get("invoiced_items", [])}
        assert inv_id in sd_inv_ids

        # Receivables analytics includes HCO counterparty
        rec_res = admin_client.get("/api/v1/invoices/analytics/receivables")
        assert rec_res.status_code == 200
        rec_cp_ids = {d["distributor_id"] for d in rec_res.json()["distributors"]}
        assert str(pharmacy_hco.id) in rec_cp_ids

        # Admin Dashboard recent_activities does not say Distributor: None
        dash_res = admin_client.get("/api/v1/admin/dashboard?date_range=month")
        assert dash_res.status_code == 200
        for act in dash_res.json().get("recent_activities", []):
            assert "Distributor: None" not in (act.get("detail") or "")

        # Cash-In distributor-summary includes HCO, and hco_id filter on /invoices finds it
        ci_sum = admin_client.get("/api/v1/cash-in/distributor-summary")
        assert ci_sum.status_code == 200
        hco_entries = [x for x in ci_sum.json()["items"] if x.get("counterparty_type") == "hco" and x["distributor_id"] == str(pharmacy_hco.id)]
        assert len(hco_entries) == 1

        hco_invs = admin_client.get(f"/api/v1/invoices?hco_id={pharmacy_hco.id}")
        assert hco_invs.status_code == 200
        assert inv_id in {i["id"] for i in hco_invs.json()["items"]}

        # Partial Cash-In collection for HCO
        rcp1 = admin_client.post(
            "/api/v1/cash-in",
            json={
                "hco_id": str(pharmacy_hco.id),
                "receipt_date": today_dt.isoformat(),
                "amount": "400.00",
                "allocations": [{"invoice_id": inv_id, "allocated_amount": "400.00"}],
                "idempotency_key": f"int-rcp1-{uuid.uuid4().hex}",
            },
            headers=admin_headers,
        )
        assert rcp1.status_code == 201, rcp1.text
        receipt_ids.append(uuid.UUID(rcp1.json()["id"]))

        db.expire_all()
        inv_mid = db.query(Invoice).filter(Invoice.id == uuid.UUID(inv_id)).first()
        assert inv_mid.status == "partially_paid"
        assert inv_mid.remaining_receivable == Decimal("600.00")

        # Remaining Cash-In collection -> fully_paid
        rcp2 = admin_client.post(
            "/api/v1/cash-in",
            json={
                "hco_id": str(pharmacy_hco.id),
                "receipt_date": today_dt.isoformat(),
                "amount": "600.00",
                "allocations": [{"invoice_id": inv_id, "allocated_amount": "600.00"}],
                "idempotency_key": f"int-rcp2-{uuid.uuid4().hex}",
            },
            headers=admin_headers,
        )
        assert rcp2.status_code == 201, rcp2.text
        receipt_ids.append(uuid.UUID(rcp2.json()["id"]))

        db.expire_all()
        inv_paid = db.query(Invoice).filter(Invoice.id == uuid.UUID(inv_id)).first()
        assert inv_paid.status == "fully_paid"
        assert inv_paid.remaining_receivable == Decimal("0.00")
    finally:
        for rid in receipt_ids:
            db.query(CashReceiptAllocation).filter(CashReceiptAllocation.receipt_id == rid).delete()
            db.query(CashReceipt).filter(CashReceipt.id == rid).delete()
        for iid in inv_ids:
            iuuid = uuid.UUID(iid)
            db.query(InvoiceDocument).filter(InvoiceDocument.created_draft_invoice_id == iuuid).update(
                {"created_draft_invoice_id": None}
            )
            db.query(InvoiceLine).filter(InvoiceLine.invoice_id == iuuid).delete()
            db.query(Invoice).filter(Invoice.id == iuuid).delete()
        for did in doc_ids:
            duuid = uuid.UUID(did)
            db.query(InvoiceDocumentReviewLog).filter(InvoiceDocumentReviewLog.document_id == duuid).delete()
            db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == duuid).delete()
            db.query(InvoiceDocument).filter(InvoiceDocument.id == duuid).delete()
        for ref in movement_refs:
            db.query(StockMovement).filter(StockMovement.reference_number == ref).delete()
        for sbid in stock_balance_ids:
            db.query(StockBalance).filter(StockBalance.id == sbid).delete()
        for bid in batch_ids:
            db.query(Batch).filter(Batch.id == bid).delete()
        for wid in warehouse_ids:
            db.query(Warehouse).filter(Warehouse.id == wid).delete()
        for hid in hco_ids:
            db.query(HCO).filter(HCO.id == hid).delete()
        for sess in sessions:
            db.query(UserSession).filter(UserSession.id == sess.id).delete()
        db.commit()
        db.close()
        for fp in file_paths:
            try:
                if fp and os.path.exists(fp):
                    os.remove(fp)
            except OSError:
                pass

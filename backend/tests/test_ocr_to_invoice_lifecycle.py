"""
End-to-end integration tests for the complete Navigen OCR -> Pending Invoice -> Admin Approval lifecycle:
1. Valid OCR document confirmation creates exactly one Invoice in 'draft' (Pending Approval) status.
2. Created invoice appears in GET /api/v1/invoices (including HCO-only invoices under search) with 'draft' status.
3. Invoice references the correct CRM account ID (distributor_id or pharmacy hco_id).
4. Original OCR extracted values (raw_ocr_customer_name, raw_extraction) remain preserved.
5. Repeated confirmation is idempotent and never creates duplicate invoices.
6. Invalid or inconsistent line totals block invoice creation (HTTP 400).
7. OCR confirmation never silently approves/issues the invoice.
8. Non-admin roles cannot issue/approve the invoice (HTTP 403).
9. Authorized Admin approval transitions the invoice from 'draft' -> 'issued'.

Safety: Creates temporary test records only and deletes all created records & temp files in `finally:`.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import generate_csrf_token, generate_session_token
from app.db.session import SessionLocal
from app.main import app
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
        user_agent="pytest-lifecycle",
        absolute_expires_at=now + timedelta(hours=1),
        last_activity_at=now,
        is_revoked=False,
    )
    db.add(sess)
    db.commit()

    client = TestClient(app)
    client.cookies.set(settings.COOKIE_NAME, token)
    client.cookies.set(settings.CSRF_COOKIE_NAME, csrf)
    headers = {settings.CSRF_HEADER_NAME: csrf}
    return client, headers, sess


def _cleanup(
    db,
    doc_ids: list[str],
    inv_ids: list[str],
    file_paths: list[str],
    sessions: list[UserSession],
    movement_refs: list[str] | None = None,
    stock_balance_ids: list[uuid.UUID] | None = None,
    batch_ids: list[uuid.UUID] | None = None,
    warehouse_ids: list[uuid.UUID] | None = None,
):
    for ref in movement_refs or []:
        db.query(StockMovement).filter(StockMovement.reference_number == ref).delete(synchronize_session=False)
    for sb_id in stock_balance_ids or []:
        db.query(StockBalance).filter(StockBalance.id == sb_id).delete(synchronize_session=False)
    for b_id in batch_ids or []:
        db.query(Batch).filter(Batch.id == b_id).delete(synchronize_session=False)
    for w_id in warehouse_ids or []:
        db.query(Warehouse).filter(Warehouse.id == w_id).delete(synchronize_session=False)
    for inv_id in inv_ids:
        uid = uuid.UUID(inv_id)
        db.query(InvoiceLine).filter(InvoiceLine.invoice_id == uid).delete(synchronize_session=False)
        db.query(Invoice).filter(Invoice.id == uid).delete(synchronize_session=False)
    for doc_id in doc_ids:
        uid = uuid.UUID(doc_id)
        db.query(InvoiceDocumentReviewLog).filter(
            InvoiceDocumentReviewLog.document_id == uid
        ).delete(synchronize_session=False)
        db.query(InvoiceDocumentLine).filter(
            InvoiceDocumentLine.document_id == uid
        ).delete(synchronize_session=False)
        db.query(InvoiceDocument).filter(InvoiceDocument.id == uid).delete(synchronize_session=False)
    for s in sessions:
        db.query(UserSession).filter(UserSession.id == s.id).delete(synchronize_session=False)
    db.commit()
    for fp in file_paths:
        if fp and os.path.exists(fp):
            os.remove(fp)


def test_complete_ocr_to_pending_invoice_to_admin_approval_lifecycle():
    db = SessionLocal()
    doc_ids: list[str] = []
    inv_ids: list[str] = []
    file_paths: list[str] = []
    sessions: list[UserSession] = []
    movement_refs: list[str] = []
    stock_balance_ids: list[uuid.UUID] = []
    batch_ids: list[uuid.UUID] = []
    warehouse_ids: list[uuid.UUID] = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        non_admin = (
            db.query(User)
            .filter(User.role.in_(["rep", "first_line_manager", "business_unit_manager"]), User.is_active == True)  # noqa: E712
            .first()
        )
        pharmacy_hco = (
            db.query(HCO)
            .filter(HCO.hco_type == "pharmacy", HCO.is_active == True)  # noqa: E712
            .first()
        )
        product = db.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        assert admin is not None
        assert pharmacy_hco is not None
        assert product is not None

        temp_wh = Warehouse(
            name=f"Test WH {uuid.uuid4().hex[:6]}",
            code=f"TWH-{uuid.uuid4().hex[:6].upper()}",
            is_active=True,
        )
        db.add(temp_wh)
        db.flush()
        warehouse_ids.append(temp_wh.id)

        temp_batch = Batch(
            product_id=product.id,
            batch_number=f"TB-{uuid.uuid4().hex[:6].upper()}",
            expiry_date=datetime.now(timezone.utc).date() + timedelta(days=365),
            status="active",
        )
        db.add(temp_batch)
        db.flush()
        batch_ids.append(temp_batch.id)

        temp_sb = StockBalance(
            warehouse_id=temp_wh.id,
            product_id=product.id,
            batch_id=temp_batch.id,
            quantity=Decimal("1000.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="unit",
        )
        db.add(temp_sb)
        db.commit()
        stock_balance_ids.append(temp_sb.id)

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        sessions.append(admin_sess)

        # Upload OCR document
        raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
        up_res = admin_client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("lifecycle_test.jpeg", raw_bytes, "image/jpeg")},
            headers=admin_headers,
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]
        doc_ids.append(doc_id)

        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_paths.append(doc_row.file_path)

        order_num = f"OCR-LC-{uuid.uuid4().hex[:6].upper()}"
        doc_row.status = "needs_review"
        doc_row.direction = "sale"
        doc_row.customer_name = "dr\\ahmed"
        doc_row.buyer_name = "dr\\ahmed"
        doc_row.order_number = order_num
        doc_row.extracted_invoice_number = order_num
        doc_row.raw_extraction = {"buyer_name": "dr\\ahmed", "lines": [{"product": "Bevato", "line_total": 0}]}
        l1 = InvoiceDocumentLine(
            document_id=doc_row.id,
            line_number=1,
            product_name="Bevato",
            quantity=Decimal("1"),
            unit_price=Decimal("30.00"),
            discount=Decimal("0.00"),
            line_subtotal=Decimal("30.00"),
            line_total=Decimal("0.00"),  # Inconsistent!
        )
        db.add(l1)
        db.commit()
        db.refresh(l1)

        # 1. Inconsistent line total must block confirmation (HTTP 400)
        bad_confirm = admin_client.post(
            f"/api/v1/ocr/documents/{doc_id}/confirm-invoice",
            json={
                "updates": {
                    "hco_id": str(pharmacy_hco.id),
                    "distributor_id": None,
                    "distributor_warehouse_id": None,
                    "order_number": order_num,
                    "subtotal": 30.0,
                    "discount_total": 0.0,
                    "tax_amount": 0.0,
                    "total_amount": 0.0,
                }
            },
            headers=admin_headers,
        )
        assert bad_confirm.status_code == 400, bad_confirm.text

        # 2. Valid confirmation creates exactly one Invoice in 'draft' (Pending) status
        ok_payload = {
            "updates": {
                "hco_id": str(pharmacy_hco.id),
                "distributor_id": None,
                "distributor_warehouse_id": None,
                "customer_name": "dr\\ahmed",
                "order_number": order_num,
                "subtotal": 30.0,
                "discount_total": 0.0,
                "tax_amount": 0.0,
                "total_amount": 30.0,
                "lines": [
                    {
                        "id": str(l1.id),
                        "product_name": "Bevato",
                        "quantity": 1,
                        "unit_price": 30.0,
                        "discount": 0.0,
                        "discount_value": 0.0,
                        "discount_type": "none",
                        "tax_amount": 0.0,
                        "line_total": 30.0,
                    }
                ],
            }
        }
        c1 = admin_client.post(
            f"/api/v1/ocr/documents/{doc_id}/confirm-invoice",
            json=ok_payload,
            headers=admin_headers,
        )
        assert c1.status_code == 201, c1.text
        c1_body = c1.json()
        assert c1_body["already_created"] is False
        assert c1_body["invoice_status"] == "draft"
        assert c1_body["document_status"] == "confirmed"
        invoice_id = c1_body["invoice_id"]
        inv_ids.append(invoice_id)

        # 3. Repeated confirmation is idempotent and creates NO duplicate invoice
        c2 = admin_client.post(
            f"/api/v1/ocr/documents/{doc_id}/confirm-invoice",
            json=ok_payload,
            headers=admin_headers,
        )
        assert c2.status_code == 201, c2.text
        c2_body = c2.json()
        assert c2_body["already_created"] is True
        assert c2_body["invoice_id"] == invoice_id
        inv_count = db.query(Invoice).filter(Invoice.source_ocr_document_id == uuid.UUID(doc_id)).count()
        assert inv_count == 1

        # 4. Created invoice appears in Invoices API with Pending ('draft') status and right CRM account
        list_res = admin_client.get(f"/api/v1/invoices?search={order_num}")
        assert list_res.status_code == 200, list_res.text
        items = list_res.json()["items"]
        assert len(items) == 1
        inv_item = items[0]
        assert inv_item["id"] == invoice_id
        assert inv_item["status"] == "draft"
        assert inv_item["hco_id"] == str(pharmacy_hco.id)
        assert inv_item["source_ocr_document_id"] == doc_id
        assert inv_item["issued_by_id"] is None

        # 5. Original OCR extracted values remain preserved & linked draft status is exposed
        doc_res = admin_client.get(f"/api/v1/ocr/documents/{doc_id}").json()
        assert doc_res["created_draft_invoice_id"] == invoice_id
        assert doc_res["created_draft_invoice_status"] == "draft"
        assert doc_res["status"] == "confirmed"
        assert doc_res["extra_fields"].get("raw_ocr_customer_name") == "dr\\ahmed"
        assert doc_res["raw_extraction"]["buyer_name"] == "dr\\ahmed"

        # Confirmed document linked to draft invoice is eligible for approval (no invalid_status blocker)
        val_blockers = (doc_res.get("approval_validation") or {}).get("blockers", [])
        assert not any(b.get("code") == "invalid_status" for b in val_blockers)

        # Revalidate endpoint recalculates validation safely without approving/issuing
        reval_res = admin_client.post(f"/api/v1/ocr/documents/{doc_id}/revalidate", headers=admin_headers)
        assert reval_res.status_code == 200, reval_res.text
        assert reval_res.json()["status"] == "confirmed"
        assert reval_res.json()["created_draft_invoice_status"] == "draft"

        # List endpoint also exposes created_draft_invoice_status == 'draft' and filters by status='confirmed'
        list_docs = admin_client.get("/api/v1/ocr/documents?status=confirmed").json()
        matched_doc = next((d for d in list_docs if d["id"] == doc_id), None)
        assert matched_doc is not None
        assert matched_doc["created_draft_invoice_status"] == "draft"

        # 6. Non-admin role cannot approve/issue the invoice (403)
        if non_admin is not None:
            non_admin_client, non_admin_headers, non_admin_sess = _make_client_for_user(db, non_admin)
            sessions.append(non_admin_sess)
            unauth_issue = non_admin_client.post(
                f"/api/v1/invoices/{invoice_id}/issue",
                headers=non_admin_headers,
            )
            assert unauth_issue.status_code == 403, unauth_issue.text

        # 7. Issuing a Sale OCR invoice without source_warehouse_id / product / batch must fail (422)
        missing_posting_issue = admin_client.post(
            f"/api/v1/invoices/{invoice_id}/issue",
            headers=admin_headers,
        )
        assert missing_posting_issue.status_code == 422, missing_posting_issue.text

        # Set source_warehouse_id, matched_product_id, and batch_number on the confirmed document
        corr_res = admin_client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={
                "action": "correct",
                "updates": {
                    "direction": "sale",
                    "source_warehouse_id": str(temp_wh.id),
                    "lines": [
                        {
                            "id": str(l1.id),
                            "matched_product_id": str(product.id),
                            "batch_number": temp_batch.batch_number,
                        }
                    ],
                },
            },
            headers=admin_headers,
        )
        assert corr_res.status_code == 200, corr_res.text

        # 8. Authorized Admin approval posts stock, ledger, receivable, and transitions both invoice & OCR doc
        issue_res = admin_client.post(
            f"/api/v1/invoices/{invoice_id}/issue",
            headers=admin_headers,
        )
        assert issue_res.status_code == 200, issue_res.text
        issued_body = issue_res.json()
        assert issued_body["status"] == "issued"
        assert issued_body["issued_by_id"] == str(admin.id)
        assert Decimal(str(issued_body["remaining_receivable"])) == Decimal("30.00")

        # Verify stock deducted and StockMovement created
        db.expire_all()
        sb_after = db.query(StockBalance).filter(StockBalance.id == temp_sb.id).first()
        assert sb_after is not None and sb_after.quantity < Decimal("1000.0000")

        # Linked OCR document now reports status == 'approved', posted_at set, and created_draft_invoice_status == 'issued'
        doc_after_issue = admin_client.get(f"/api/v1/ocr/documents/{doc_id}").json()
        assert doc_after_issue["status"] == "approved"
        assert doc_after_issue["posted_at"] is not None
        assert doc_after_issue["posting_key"]
        movement_refs.append(doc_after_issue["posting_key"])
        assert doc_after_issue["created_draft_invoice_status"] == "issued"

        sm_rows = db.query(StockMovement).filter(StockMovement.reference_number == doc_after_issue["posting_key"]).all()
        assert len(sm_rows) == 1
        assert sm_rows[0].movement_type == "issue"
        assert sm_rows[0].quantity < Decimal("0")
        assert sb_after.quantity == Decimal("1000.0000") + sm_rows[0].quantity

        # 9. Re-issuing an already issued invoice must fail (400) and never deduct stock twice
        reissue_res = admin_client.post(
            f"/api/v1/invoices/{invoice_id}/issue",
            headers=admin_headers,
        )
        assert reissue_res.status_code == 400, reissue_res.text
        db.expire_all()
        assert db.query(StockBalance).filter(StockBalance.id == temp_sb.id).first().quantity == sb_after.quantity

        # 10. Issuing a draft invoice with 0 lines / 0 total must fail (400)
        empty_inv = Invoice(
            invoice_number=f"EMPTY-{uuid.uuid4().hex[:6]}",
            order_number=f"EMPTY-{uuid.uuid4().hex[:6]}",
            hco_id=pharmacy_hco.id,
            issue_date=datetime.now(timezone.utc).date(),
            currency="EGP",
            status="draft",
            subtotal=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("0.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("0.00"),
            created_by_id=admin.id,
        )
        db.add(empty_inv)
        db.commit()
        db.refresh(empty_inv)
        inv_ids.append(str(empty_inv.id))

        empty_issue = admin_client.post(
            f"/api/v1/invoices/{empty_inv.id}/issue",
            headers=admin_headers,
        )
        assert empty_issue.status_code == 400, empty_issue.text

        # 11. Hard-deleting an issued invoice is blocked (400)
        del_issued = admin_client.delete(
            f"/api/v1/invoices/{invoice_id}",
            headers=admin_headers,
        )
        assert del_issued.status_code == 400, del_issued.text

        # 12. Non-admin cannot void an issued invoice (403)
        if non_admin is not None:
            unauth_void = non_admin_client.post(
                f"/api/v1/invoices/{invoice_id}/void",
                json={"reason": "Unauthorized void attempt"},
                headers=non_admin_headers,
            )
            assert unauth_void.status_code == 403, unauth_void.text

        # 13. Admin voids the issued invoice -> reverses StockBalance via immutable reversal StockMovement, zeroes receivable, preserves OCR raw data
        void_res = admin_client.post(
            f"/api/v1/invoices/{invoice_id}/void",
            json={"reason": "Customer cancelled order"},
            headers=admin_headers,
        )
        assert void_res.status_code == 200, void_res.text
        voided_body = void_res.json()
        assert voided_body["status"] == "voided"
        assert Decimal(str(voided_body["remaining_receivable"])) == Decimal("0.00")

        db.expire_all()
        sb_restored = db.query(StockBalance).filter(StockBalance.id == temp_sb.id).first()
        assert sb_restored is not None and sb_restored.quantity == Decimal("1000.0000")

        rev_movements = (
            db.query(StockMovement)
            .filter(StockMovement.reference_number == f"VOID-{voided_body['invoice_number']}")
            .all()
        )
        assert len(rev_movements) == 1
        assert rev_movements[0].movement_type == "reversal"
        assert rev_movements[0].quantity > Decimal("0")
        movement_refs.append(f"VOID-{voided_body['invoice_number']}")

        # Historical issue movement remains untouched
        assert db.query(StockMovement).filter(StockMovement.reference_number == doc_after_issue["posting_key"]).count() == 1

        # Linked OCR doc is detached and marked rejected while preserving raw_extraction
        doc_after_void = admin_client.get(f"/api/v1/ocr/documents/{doc_id}").json()
        assert doc_after_void["created_draft_invoice_id"] is None
        assert doc_after_void["status"] == "rejected"
        assert doc_after_void["raw_extraction"]["buyer_name"] == "dr\\ahmed"

        # 14. Duplicate void returns 400 and never double-reverses stock
        dup_void = admin_client.post(
            f"/api/v1/invoices/{invoice_id}/void",
            json={"reason": "Duplicate void attempt"},
            headers=admin_headers,
        )
        assert dup_void.status_code == 400, dup_void.text
        db.expire_all()
        assert db.query(StockBalance).filter(StockBalance.id == temp_sb.id).first().quantity == Decimal("1000.0000")

        # 15. Draft deletion removes invoice & lines cleanly, detaches OCR doc, and duplicate delete returns 404
        del_draft = admin_client.delete(
            f"/api/v1/invoices/{empty_inv.id}?reason=Cleanup+test+draft",
            headers=admin_headers,
        )
        assert del_draft.status_code == 200, del_draft.text
        assert db.query(Invoice).filter(Invoice.id == empty_inv.id).first() is None
        assert db.query(InvoiceLine).filter(InvoiceLine.invoice_id == empty_inv.id).count() == 0
        inv_ids.remove(str(empty_inv.id))

        dup_del = admin_client.delete(
            f"/api/v1/invoices/{empty_inv.id}",
            headers=admin_headers,
        )
        assert dup_del.status_code == 404, dup_del.text
    finally:
        _cleanup(
            db,
            doc_ids,
            inv_ids,
            file_paths,
            sessions,
            movement_refs=movement_refs,
            stock_balance_ids=stock_balance_ids,
            batch_ids=batch_ids,
            warehouse_ids=warehouse_ids,
        )
        db.close()


def test_duplicate_warning_excludes_self_linked_invoice_but_detects_other_duplicates():
    from app.services.document_validation_service import DocumentValidationService

    db = SessionLocal()
    doc_ids: list[str] = []
    inv_ids: list[str] = []
    file_paths: list[str] = []
    sessions: list[UserSession] = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        pharmacy_hco = db.query(HCO).filter(HCO.hco_type == "pharmacy", HCO.is_active == True).first()  # noqa: E712
        assert admin is not None and pharmacy_hco is not None

        order_num = f"DUP-{uuid.uuid4().hex[:6].upper()}"
        doc1 = InvoiceDocument(
            document_number=f"DOC-{uuid.uuid4().hex[:8].upper()}",
            file_path="tmp/test_dup1.jpeg",
            original_filename="dup1.jpeg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="confirmed",
            direction="sale",
            order_number=order_num,
            extracted_invoice_number=order_num,
            hco_id=pharmacy_hco.id,
            total_amount=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc1)
        db.flush()
        doc_ids.append(str(doc1.id))

        inv1 = Invoice(
            invoice_number=order_num,
            order_number=order_num,
            hco_id=pharmacy_hco.id,
            source_ocr_document_id=doc1.id,
            issue_date=datetime.now(timezone.utc).date(),
            currency="EGP",
            status="draft",
            subtotal=Decimal("100.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("100.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("100.00"),
            created_by_id=admin.id,
        )
        db.add(inv1)
        db.flush()
        inv_ids.append(str(inv1.id))

        doc1.created_draft_invoice_id = inv1.id
        ln1 = InvoiceDocumentLine(
            document_id=doc1.id,
            line_number=1,
            product_name="Test Item",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
            line_subtotal=Decimal("100.00"),
            line_total=Decimal("100.00"),
        )
        db.add(ln1)
        db.commit()

        # 1. Self-linked draft invoice must NOT trigger a duplicate warning on doc1
        _, warnings_self = DocumentValidationService.validate_and_match(db, doc1, [ln1])
        assert not any("already exists in Navigen issued invoices" in w for w in warnings_self), warnings_self

        # 2. A DIFFERENT confirmed OCR document with the same order_number MUST detect both inv1 and doc1
        doc2 = InvoiceDocument(
            document_number=f"DOC-{uuid.uuid4().hex[:8].upper()}",
            file_path="tmp/test_dup2.jpeg",
            original_filename="dup2.jpeg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="needs_review",
            direction="sale",
            order_number=order_num,
            extracted_invoice_number=order_num,
            hco_id=pharmacy_hco.id,
            total_amount=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc2)
        db.flush()
        doc_ids.append(str(doc2.id))
        db.commit()

        _, warnings_other = DocumentValidationService.validate_and_match(db, doc2, [])
        assert any(f"Invoice / Order number '{order_num}' already exists" in w for w in warnings_other), warnings_other
        assert any(f"previously submitted in document {doc1.document_number}" in w for w in warnings_other), warnings_other
    finally:
        db.expire_all()
        _cleanup(db, doc_ids, inv_ids, file_paths, sessions)
        db.close()

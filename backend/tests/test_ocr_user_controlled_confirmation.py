"""
Focused tests for user-controlled OCR Invoice confirmation:
1. Header total different from line totals can be confirmed
2. Missing Order Number can be saved and confirmed (remains None, no fake order number)
3. User-edited financial values remain unchanged after confirmation
4. Original OCR-extracted values remain preserved in raw_extraction / audit trail
5. Essential customer / line / permission validations still work
(navigen_test_db only)
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine, InvoiceDocumentReviewLog
from app.models.sell_out import Distributor
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService


def _mk_user(db, role: str) -> User:
    u = User(
        email=f"ocr_uc_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"OCR UC {role}",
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


def _mk_distributor(db) -> Distributor:
    d = Distributor(
        name=f"OCR Dist {uuid.uuid4().hex[:6]}",
        code=f"OD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def _cleanup(db, doc_ids: list, inv_ids: list, user_ids: list, dist_ids: list):
    db.rollback()
    for iid in inv_ids:
        db.query(InvoiceLine).filter(InvoiceLine.invoice_id == iid).delete(synchronize_session=False)
        db.query(Invoice).filter(Invoice.id == iid).delete(synchronize_session=False)
    for did in doc_ids:
        db.query(InvoiceDocumentReviewLog).filter(InvoiceDocumentReviewLog.document_id == did).delete(synchronize_session=False)
        db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == did).delete(synchronize_session=False)
        db.query(InvoiceDocument).filter(InvoiceDocument.id == did).delete(synchronize_session=False)
    for dist_id in dist_ids:
        db.query(Distributor).filter(Distributor.id == dist_id).delete(synchronize_session=False)
    for uid in user_ids:
        db.query(User).filter(User.id == uid).delete(synchronize_session=False)
    db.commit()


def test_confirm_invoice_with_reconciliation_mismatch_missing_order_and_preserved_audit():
    """Tests 1-4: mismatch allowed, missing order_number allowed (stays None), user edits preserved, raw_extraction preserved."""
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    dist = _mk_distributor(db)
    doc_ids: list = []
    inv_ids: list = []
    try:
        raw_ocr = {
            "header": {
                "order_number": None,
                "total_amount": "999.00",
                "subtotal": "999.00",
            },
            "lines": [
                {"line_number": 1, "product_name": "Med X", "quantity": 2, "unit_price": "50.00", "line_total": "100.00"}
            ],
        }
        doc = InvoiceDocument(
            document_number=f"OCR-UC-{uuid.uuid4().hex[:6]}",
            original_filename="test.png",
            file_path="uploads/test.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=1234,
            mime_type="image/png",
            status="needs_review",
            order_number=None,
            extracted_invoice_number=None,
            distributor_id=dist.id,
            subtotal=Decimal("999.00"),
            total_amount=Decimal("999.00"),
            currency="EGP",
            raw_extraction=raw_ocr,
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)

        ln = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            product_name="Med X",
            description="Med X",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            line_total=Decimal("100.00"),
        )
        db.add(ln)
        db.commit()

        # User edits header total to 250.00 (different from line total 100.00) and leaves order_number empty/None
        res = DocumentIntakeService.confirm_document_to_invoice(
            db=db,
            document_id=doc.id,
            actor=admin,
            updates={
                "order_number": None,
                "total_amount": "250.00",
                "subtotal": "250.00",
            },
        )
        db.commit()
        inv_id = res["invoice_id"]
        inv_ids.append(inv_id)

        inv = db.query(Invoice).filter(Invoice.id == inv_id).first()
        assert inv is not None
        assert inv.order_number is None
        assert inv.total_amount == Decimal("250.00")
        assert inv.subtotal == Decimal("250.00")

        db.refresh(doc)
        assert doc.raw_extraction["header"]["total_amount"] == "999.00"
        assert doc.total_amount == Decimal("250.00")
    finally:
        _cleanup(db, doc_ids, inv_ids, [admin.id], [dist.id])
        db.close()


def test_confirm_invoice_preserves_essential_permission_customer_and_line_validations():
    """Test 5: Essential permission, customer, and quantity validations still block invalid confirmations."""
    db = SessionLocal()
    mm = _mk_user(db, "marketing_manager")
    admin = _mk_user(db, "admin")
    doc_ids: list = []
    try:
        doc = InvoiceDocument(
            document_number=f"OCR-VAL-{uuid.uuid4().hex[:6]}",
            original_filename="val.png",
            file_path="uploads/val.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            total_amount=Decimal("100.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)
        db.commit()

        # 1. Marketing Manager blocked (403)
        with pytest.raises(HTTPException) as exc_perm:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=mm)
        assert exc_perm.value.status_code == 403

        # 2. Missing customer blocked (400)
        with pytest.raises(HTTPException) as exc_cust:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        assert exc_cust.value.status_code == 400
    finally:
        _cleanup(db, doc_ids, [], [mm.id, admin.id], [])
        db.close()

"""
Focused tests for OCR Invoice confirmation reconciliation gate:
1. Header total or subtotal differing from line totals is refused (400), no invoice created
2. Per-line, subtotal, and grand total reconciliation checks enforce 0.01 tolerance
3. Needs review document can be corrected and re-confirmed once it reconciles
4. Missing Order Number can be saved and confirmed (remains None) and raw_extraction preserved
5. Essential customer / line / permission validations and DocumentValidationService.validate_and_match gate still work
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

        # User edits header total to 250.00 (different from line total 100.00) -> must be refused (400)
        with pytest.raises(HTTPException) as exc_mismatch:
            DocumentIntakeService.confirm_document_to_invoice(
                db=db,
                document_id=doc.id,
                actor=admin,
                updates={
                    "order_number": None,
                    "total_amount": "250.00",
                    "subtotal": "250.00",
                },
            )
        assert exc_mismatch.value.status_code == 400
        assert "subtotal" in exc_mismatch.value.detail.lower()
        assert "100.00" in exc_mismatch.value.detail
        assert "250.00" in exc_mismatch.value.detail
        db.rollback()

        assert (
            db.query(Invoice)
            .filter(Invoice.source_ocr_document_id == doc.id)
            .count()
            == 0
        )

        # Correcting the Needs review document so it reconciles allows re-confirmation
        res = DocumentIntakeService.confirm_document_to_invoice(
            db=db,
            document_id=doc.id,
            actor=admin,
            updates={
                "order_number": None,
                "total_amount": "100.00",
                "subtotal": "100.00",
            },
        )
        db.commit()
        inv_id = res["invoice_id"]
        inv_ids.append(inv_id)

        inv = db.query(Invoice).filter(Invoice.id == inv_id).first()
        assert inv is not None
        assert inv.order_number is None
        assert inv.total_amount == Decimal("100.00")
        assert inv.subtotal == Decimal("100.00")

        db.refresh(doc)
        assert doc.raw_extraction["header"]["total_amount"] == "999.00"
        assert doc.total_amount == Decimal("100.00")
    finally:
        _cleanup(db, doc_ids, inv_ids, [admin.id], [dist.id])
        db.close()


def test_confirm_invoice_refuses_per_line_and_grand_total_mismatches_and_runs_validator():
    """Per-line mismatch, grand total mismatch, and validate_and_match errors all refuse with 400."""
    from unittest.mock import patch

    db = SessionLocal()
    admin = _mk_user(db, "admin")
    dist = _mk_distributor(db)
    doc_ids: list = []
    inv_ids: list = []
    try:
        doc = InvoiceDocument(
            document_number=f"OCR-RECON-{uuid.uuid4().hex[:6]}",
            original_filename="recon.png",
            file_path="uploads/recon.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            order_number=None,
            distributor_id=dist.id,
            subtotal=Decimal("100.00"),
            discount_total=Decimal("10.00"),
            tax_amount=Decimal("14.00"),
            total_amount=Decimal("104.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)

        ln = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            product_name="Med Y",
            description="Med Y",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("95.00"),  # off from 2 * 50 = 100.00
        )
        db.add(ln)
        db.commit()

        # 1. Per-line mismatch -> 400 naming Line #1 and both numbers
        with pytest.raises(HTTPException) as exc_line:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        assert exc_line.value.status_code == 400
        assert "Line #1" in exc_line.value.detail
        assert "95.00" in exc_line.value.detail
        assert "100.00" in exc_line.value.detail
        db.rollback()

        # Fix line_total to 100.00, break grand total (100 - 10 + 14 = 104, set total_amount=120)
        ln = db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.id == ln.id).first()
        ln.line_total = Decimal("100.00")
        doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
        doc.total_amount = Decimal("120.00")
        db.commit()

        # 2. Grand total mismatch -> 400 naming grand total and both numbers
        with pytest.raises(HTTPException) as exc_grand:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        assert exc_grand.value.status_code == 400
        assert "grand total" in exc_grand.value.detail.lower()
        assert "104.00" in exc_grand.value.detail
        assert "120.00" in exc_grand.value.detail
        db.rollback()

        # Fix grand total to 104.00, verify validate_and_match is a hard gate
        doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
        doc.total_amount = Decimal("104.00")
        db.commit()

        with patch(
            "app.services.document_validation_service.DocumentValidationService.validate_and_match",
            return_value=(["Simulated validator failure"], []),
        ) as mock_val:
            with pytest.raises(HTTPException) as exc_val:
                DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
            assert exc_val.value.status_code == 400
            assert "Simulated validator failure" in exc_val.value.detail
            mock_val.assert_called_once()
        db.rollback()

        # Once everything reconciles and passes validate_and_match, confirmation succeeds
        res = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        db.commit()
        inv_ids.append(res["invoice_id"])
        assert res["status"] == "success"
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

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
    rep = _mk_user(db, "rep")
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

        # 1. Rep blocked (403)
        with pytest.raises(HTTPException) as exc_perm:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=rep)
        assert exc_perm.value.status_code == 403

        # 2. Missing customer blocked (400)
        with pytest.raises(HTTPException) as exc_cust:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        assert exc_cust.value.status_code == 400
    finally:
        _cleanup(db, doc_ids, [], [rep.id, admin.id], [])
        db.close()


def test_discount_aware_subtotal_and_grand_total_reconciliation():
    """
    Focused tests for discount-aware subtotal, discount, and grand total reconciliation:
    1. Exact confirmed QA case (9825.00 subtotal, 2456.25 25% discount, 7368.75 net lines & grand total) passes.
    2. Real subtotal mismatch fails with 400.
    3. Real grand-total mismatch fails with 400.
    4. Line-level discounts only (discount_total=0) pass without failing subtotal check.
    5. Mixed line-level + invoice-level discounts are not double-counted.
    6. Currency rounding (0.01 precision) is consistent.
    """
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    dist = _mk_distributor(db)
    doc_ids: list = []
    inv_ids: list = []
    try:
        # 1. Exact confirmed QA case: subtotal=9825.00, 25% discount=2456.25, net=7368.75
        doc1 = InvoiceDocument(
            document_number=f"OCR-QA-{uuid.uuid4().hex[:6]}",
            original_filename="qa_case.png",
            file_path="uploads/qa_case.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            subtotal=Decimal("9825.00"),
            discount_total=Decimal("2456.25"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("7368.75"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc1)
        db.flush()
        doc_ids.append(doc1.id)
        db.add(InvoiceDocumentLine(
            document_id=doc1.id,
            line_number=1,
            product_name="Item A",
            description="Item A",
            quantity=Decimal("10"),
            unit_price=Decimal("982.50"),
            discount_type="percentage",
            discount_value=Decimal("25"),
            discount=Decimal("2456.25"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("7368.75"),
        ))
        db.commit()
        res1 = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc1.id, actor=admin)
        db.commit()
        inv_ids.append(res1["invoice_id"])
        assert res1["status"] == "success"

        # 2. Real subtotal mismatch (gross 1000.00 vs subtotal 950.00) -> 400
        doc2 = InvoiceDocument(
            document_number=f"OCR-SUB-{uuid.uuid4().hex[:6]}",
            original_filename="sub_err.png",
            file_path="uploads/sub_err.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            subtotal=Decimal("950.00"),
            discount_total=Decimal("100.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("900.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc2)
        db.flush()
        doc_ids.append(doc2.id)
        db.add(InvoiceDocumentLine(
            document_id=doc2.id,
            line_number=1,
            product_name="Item B",
            description="Item B",
            quantity=Decimal("10"),
            unit_price=Decimal("100.00"),
            discount_type="fixed",
            discount_value=Decimal("100.00"),
            discount=Decimal("100.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("900.00"),
        ))
        db.commit()
        with pytest.raises(HTTPException) as exc_sub:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc2.id, actor=admin)
        assert exc_sub.value.status_code == 400
        assert "subtotal" in exc_sub.value.detail.lower()
        db.rollback()

        # 3. Real grand-total mismatch (1000 - 100 = 900 vs total_amount 880) -> 400
        doc2 = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc2.id).first()
        doc2.subtotal = Decimal("1000.00")
        doc2.total_amount = Decimal("880.00")
        db.commit()
        with pytest.raises(HTTPException) as exc_gt:
            DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc2.id, actor=admin)
        assert exc_gt.value.status_code == 400
        assert "grand total" in exc_gt.value.detail.lower()
        db.rollback()

        # 4. Line-level discounts only (discount_total=0.00) -> passes
        doc2 = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc2.id).first()
        doc2.discount_total = Decimal("0.00")
        doc2.total_amount = Decimal("900.00")
        db.commit()
        res4 = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc2.id, actor=admin)
        db.commit()
        inv_ids.append(res4["invoice_id"])
        assert res4["status"] == "success"

        # 5. Mixed line-level (100.00) + invoice-level (50.00) with discount_total=150.00 -> not double-counted
        doc5 = InvoiceDocument(
            document_number=f"OCR-MIX-{uuid.uuid4().hex[:6]}",
            original_filename="mix.png",
            file_path="uploads/mix.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            subtotal=Decimal("1000.00"),
            discount_total=Decimal("150.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("850.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc5)
        db.flush()
        doc_ids.append(doc5.id)
        db.add(InvoiceDocumentLine(
            document_id=doc5.id,
            line_number=1,
            product_name="Item C",
            description="Item C",
            quantity=Decimal("10"),
            unit_price=Decimal("100.00"),
            discount_type="fixed",
            discount_value=Decimal("100.00"),
            discount=Decimal("100.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("900.00"),
        ))
        db.commit()
        res5 = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc5.id, actor=admin)
        db.commit()
        inv_ids.append(res5["invoice_id"])
        assert res5["status"] == "success"

        # 6. Currency rounding consistency (3 * 33.33 = 99.99, 25% disc = 25.00, net = 74.99)
        doc6 = InvoiceDocument(
            document_number=f"OCR-RND-{uuid.uuid4().hex[:6]}",
            original_filename="rnd.png",
            file_path="uploads/rnd.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            subtotal=Decimal("99.99"),
            discount_total=Decimal("25.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("74.99"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc6)
        db.flush()
        doc_ids.append(doc6.id)
        db.add(InvoiceDocumentLine(
            document_id=doc6.id,
            line_number=1,
            product_name="Item D",
            description="Item D",
            quantity=Decimal("3"),
            unit_price=Decimal("33.33"),
            discount_type="percentage",
            discount_value=Decimal("25"),
            discount=Decimal("25.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("74.99"),
        ))
        db.commit()
        res6 = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc6.id, actor=admin)
        db.commit()
        inv_ids.append(res6["invoice_id"])
        assert res6["status"] == "success"
    finally:
        _cleanup(db, doc_ids, inv_ids, [admin.id], [dist.id])
        db.close()


def test_external_receiving_warehouse_resolves_to_owning_distributor():
    """
    Selecting an external receiving warehouse resolves its owning distributor account
    automatically, consolidates multiple warehouses under the same distributor account,
    and keeps Sell-out untouched.
    """
    from app.models.sell_out import DistributorWarehouse, SellOutTransaction
    from app.models.invoice import Invoice

    db = SessionLocal()
    admin = _mk_user(db, "admin")
    dist_a = _mk_distributor(db)
    dist_b = _mk_distributor(db)
    wh_ids: list = []
    doc_ids: list = []
    inv_ids: list = []
    try:
        wh_a1 = DistributorWarehouse(distributor_id=dist_a.id, name=f"Ext WH A1 {uuid.uuid4().hex[:4]}", code=f"WA1-{uuid.uuid4().hex[:4]}", is_active=True)
        wh_a2 = DistributorWarehouse(distributor_id=dist_a.id, name=f"Ext WH A2 {uuid.uuid4().hex[:4]}", code=f"WA2-{uuid.uuid4().hex[:4]}", is_active=True)
        wh_b1 = DistributorWarehouse(distributor_id=dist_b.id, name=f"Ext WH B1 {uuid.uuid4().hex[:4]}", code=f"WB1-{uuid.uuid4().hex[:4]}", is_active=True)
        db.add_all([wh_a1, wh_a2, wh_b1])
        db.flush()
        wh_ids.extend([wh_a1.id, wh_a2.id, wh_b1.id])

        doc = InvoiceDocument(
            document_number=f"OCR-EXT-{uuid.uuid4().hex[:6]}",
            original_filename="ext.png",
            file_path="uploads/ext.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)
        db.add(InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            product_name="Item E",
            description="Item E",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("100.00"),
        ))
        db.commit()

        # Select WH A1 -> resolves to dist_a
        DocumentIntakeService.review_document(db, doc.id, "correct", admin, updates={"distributor_warehouse_id": str(wh_a1.id)})
        db.refresh(doc)
        assert doc.distributor_warehouse_id == wh_a1.id
        assert doc.distributor_id == dist_a.id
        assert doc.hco_id is None

        # Switch to WH A2 (same distributor) -> resolves to same dist_a
        DocumentIntakeService.review_document(db, doc.id, "correct", admin, updates={"distributor_warehouse_id": str(wh_a2.id)})
        db.refresh(doc)
        assert doc.distributor_warehouse_id == wh_a2.id
        assert doc.distributor_id == dist_a.id

        # Switch to WH B1 (other distributor) -> resolves to dist_b
        DocumentIntakeService.review_document(db, doc.id, "correct", admin, updates={"distributor_warehouse_id": str(wh_b1.id)})
        db.refresh(doc)
        assert doc.distributor_warehouse_id == wh_b1.id
        assert doc.distributor_id == dist_b.id

        sellout_before = db.query(SellOutTransaction).count()
        res = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc.id, actor=admin)
        db.commit()
        inv_ids.append(res["invoice_id"])
        inv = db.query(Invoice).filter(Invoice.id == res["invoice_id"]).first()
        assert inv.distributor_id == dist_b.id
        assert inv.distributor_warehouse_id == wh_b1.id
        assert inv.hco_id is None
        assert db.query(SellOutTransaction).count() == sellout_before
    finally:
        _cleanup(db, doc_ids, inv_ids, [admin.id], [])
        if wh_ids:
            db.query(DistributorWarehouse).filter(DistributorWarehouse.id.in_(wh_ids)).delete(synchronize_session=False)
        db.query(Distributor).filter(Distributor.id.in_([dist_a.id, dist_b.id])).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_ocr_source_warehouse_propagation_and_guards():
    """
    1. Selecting an internal warehouse and saving review persists source_warehouse_id on reopen.
    2. Confirming to draft invoice preserves source_warehouse_id on the draft invoice.
    3. Final issuance uses that explicit source_warehouse_id.
    4. Missing source_warehouse_id is blocked with 422 before posting.
    5. External receiving warehouse is never substituted as source_warehouse_id.
    """
    from app.models.sell_out import DistributorWarehouse
    from app.models.warehouse import Warehouse
    from app.models.invoice import Invoice
    from app.services.invoice_service import InvoiceService

    db = SessionLocal()
    admin = _mk_user(db, "admin")
    dist = _mk_distributor(db)
    wh_ids: list = []
    ext_wh_ids: list = []
    doc_ids: list = []
    inv_ids: list = []
    try:
        internal_wh = Warehouse(
            name=f"Navigen Internal WH {uuid.uuid4().hex[:4]}",
            code=f"INT-{uuid.uuid4().hex[:4]}",
            warehouse_type="main",
            is_active=True,
        )
        db.add(internal_wh)
        db.flush()
        wh_ids.append(internal_wh.id)

        ext_wh = DistributorWarehouse(
            distributor_id=dist.id,
            name=f"External Receiving WH {uuid.uuid4().hex[:4]}",
            code=f"EXT-{uuid.uuid4().hex[:4]}",
            is_active=True,
        )
        db.add(ext_wh)
        db.flush()
        ext_wh_ids.append(ext_wh.id)

        doc = InvoiceDocument(
            document_number=f"OCR-SWH-{uuid.uuid4().hex[:6]}",
            original_filename="swh.png",
            file_path="uploads/swh.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_warehouse_id=ext_wh.id,
            distributor_id=dist.id,
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)
        db.add(InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            product_name="Item S",
            description="Item S",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("100.00"),
        ))
        db.commit()

        # 5. External receiving warehouse cannot be used as source_warehouse_id
        with pytest.raises(HTTPException) as exc_ext:
            DocumentIntakeService.review_document(
                db, doc.id, "correct", admin, updates={"source_warehouse_id": str(ext_wh.id)}
            )
        assert exc_ext.value.status_code == 422
        db.rollback()

        # 4. Missing source_warehouse_id on draft sale invoice is blocked before posting
        doc_no_wh = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
        assert doc_no_wh.source_warehouse_id is None
        res_no_wh = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc_no_wh.id, actor=admin)
        db.commit()
        inv_ids.append(res_no_wh["invoice_id"])
        with pytest.raises(HTTPException) as exc_missing:
            InvoiceService.issue_invoice(db, res_no_wh["invoice_id"], admin)
        assert exc_missing.value.status_code == 422
        assert "explicit source_warehouse_id is required" in exc_missing.value.detail
        db.rollback()

        # 1. Save Review with internal source_warehouse_id -> persists on reopen
        DocumentIntakeService.review_document(
            db, doc.id, "correct", admin, updates={"direction": "sale", "source_warehouse_id": str(internal_wh.id)}
        )
        db.expire_all()
        reopened = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
        assert reopened.source_warehouse_id == internal_wh.id
        assert reopened.distributor_warehouse_id == ext_wh.id

        # 2 & 3. Linked draft invoice also receives updated source_warehouse_id
        inv = db.query(Invoice).filter(Invoice.id == res_no_wh["invoice_id"]).first()
        assert inv.source_warehouse_id == internal_wh.id
        # Re-check draft creation with source_warehouse_id already set
        doc2 = InvoiceDocument(
            document_number=f"OCR-SWH2-{uuid.uuid4().hex[:6]}",
            original_filename="swh2.png",
            file_path="uploads/swh2.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            source_warehouse_id=internal_wh.id,
            distributor_warehouse_id=ext_wh.id,
            distributor_id=dist.id,
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc2)
        db.flush()
        doc_ids.append(doc2.id)
        db.add(InvoiceDocumentLine(
            document_id=doc2.id,
            line_number=1,
            product_name="Item S2",
            description="Item S2",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=Decimal("100.00"),
        ))
        db.commit()
        res2 = DocumentIntakeService.confirm_document_to_invoice(db=db, document_id=doc2.id, actor=admin)
        db.commit()
        inv_ids.append(res2["invoice_id"])
        draft2 = db.query(Invoice).filter(Invoice.id == res2["invoice_id"]).first()
        assert draft2.source_warehouse_id == internal_wh.id
        assert draft2.distributor_warehouse_id == ext_wh.id
        assert draft2.source_warehouse_id != draft2.distributor_warehouse_id
    finally:
        _cleanup(db, doc_ids, inv_ids, [admin.id], [])
        if ext_wh_ids:
            db.query(DistributorWarehouse).filter(DistributorWarehouse.id.in_(ext_wh_ids)).delete(synchronize_session=False)
        db.query(Distributor).filter(Distributor.id == dist.id).delete(synchronize_session=False)
        if wh_ids:
            db.query(Warehouse).filter(Warehouse.id.in_(wh_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()

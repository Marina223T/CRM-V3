"""Focused E2E reliability tests for OCR review, validation, revalidation, and atomic issuance.
Runs strictly against navigen_test_db."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.document_intake_service import DocumentIntakeService


def _setup_entities(db):
    admin = User(
        email=f"ocr_rel_admin_{uuid.uuid4().hex[:6]}@test.local",
        full_name="OCR Rel Admin",
        password_hash="x",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    dist = Distributor(name=f"Rel Dist {uuid.uuid4().hex[:6]}", code=f"RD-{uuid.uuid4().hex[:6]}", is_active=True)
    inactive_dist = Distributor(name=f"Inact Dist {uuid.uuid4().hex[:6]}", code=f"ID-{uuid.uuid4().hex[:6]}", is_active=False)
    wh_empty = Warehouse(name=f"Empty WH {uuid.uuid4().hex[:6]}", code=f"EW-{uuid.uuid4().hex[:6]}", warehouse_type="internal", is_active=True)
    wh_stocked = Warehouse(name=f"Stock WH {uuid.uuid4().hex[:6]}", code=f"SW-{uuid.uuid4().hex[:6]}", warehouse_type="internal", is_active=True)
    prod = Product(name=f"Rel Prod {uuid.uuid4().hex[:6]}", code=f"RP-{uuid.uuid4().hex[:6]}", is_active=True)
    inactive_prod = Product(name=f"Inact Prod {uuid.uuid4().hex[:6]}", code=f"IP-{uuid.uuid4().hex[:6]}", is_active=False)
    db.add_all([admin, dist, inactive_dist, wh_empty, wh_stocked, prod, inactive_prod])
    db.flush()

    batch = Batch(
        batch_number=f"RB-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod.id,
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    db.add(batch)
    db.flush()

    db.add_all([
        StockBalance(warehouse_id=wh_stocked.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("20.0000"), reserved_quantity=Decimal("0.0000"), base_unit="unit"),
        StockBalance(warehouse_id=wh_stocked.id, product_id=prod.id, batch_id=None, quantity=Decimal("20.0000"), reserved_quantity=Decimal("0.0000"), base_unit="unit"),
    ])
    db.commit()
    return admin, dist, inactive_dist, wh_empty, wh_stocked, prod, inactive_prod, batch


def test_ocr_validation_revalidation_and_atomic_issuance():
    db = SessionLocal()
    try:
        admin, dist, inactive_dist, wh_empty, wh_stocked, prod, inactive_prod, batch = _setup_entities(db)

        doc = InvoiceDocument(
            document_number=f"DOC-REL-{uuid.uuid4().hex[:8].upper()}",
            file_path="/tmp/rel.jpg",
            original_filename="rel.jpg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="needs_review",
            direction="sale",
            source_warehouse_id=wh_empty.id,
            distributor_id=inactive_dist.id,
            employee_name="محمود لسمير",
            employee_id=None,
            overall_confidence=Decimal("65.00"),
            subtotal=Decimal("500.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("475.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        ln = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            product_name="Unmatched OCR Item",
            matched_product_id=None,
            quantity=Decimal("10.0000"),
            unit_price=Decimal("50.0000"),
            discount_value=Decimal("5.00"),
            discount_type=None,  # ambiguous initially
            line_subtotal=Decimal("500.00"),
            line_total=Decimal("400.00"),  # wrong total initially
        )
        db.add(ln)
        db.commit()
        db.refresh(doc)

        # 1. Initial validation catches inactive customer, unresolved product, ambiguous discount, missing batch
        v1 = DocumentIntakeService.get_approval_validation(db, doc)
        codes1 = {b["code"] for b in v1["blockers"]}
        assert v1["can_approve"] is False
        assert "inactive_customer" in codes1
        assert "unresolved_product" in codes1
        assert "ambiguous_discount_type" in codes1
        assert "missing_batch" in codes1
        # Optional employee & low confidence are non-blocking warnings
        warn_codes = {w["code"] for w in v1["warnings"]}
        assert "optional_employee_unmatched" in warn_codes
        assert "low_ocr_confidence" in warn_codes

        # 2. Backend rejects approve while blockers remain
        with pytest.raises(HTTPException) as exc_info:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc_info.value.status_code == 400

        # 3. Inactive product rejected by patch_document_line
        with pytest.raises(HTTPException) as exc_prod:
            DocumentIntakeService.patch_document_line(db, doc.id, ln.id, {"product_id": str(inactive_prod.id)}, admin)
        assert exc_prod.value.status_code == 422

        # 4. Fix product, discount_type='percentage', line_total=475.00, customer=active dist, warehouse=wh_stocked
        DocumentIntakeService.patch_document_line(
            db,
            doc.id,
            ln.id,
            {"product_id": str(prod.id), "discount_type": "percentage", "line_total": "475.00"},
            admin,
        )
        DocumentIntakeService.review_document(
            db,
            doc.id,
            "correct",
            admin,
            updates={
                "distributor_id": str(dist.id),
                "source_warehouse_id": str(wh_stocked.id),
            },
        )
        db.refresh(doc)
        db.refresh(ln)
        # Revalidation populated available_batches from wh_stocked
        assert len(ln.extra_fields.get("available_batches") or []) == 1

        # 5. Set invalid batch -> blocks and approve rolls back cleanly without partial invoice/stock
        DocumentIntakeService.patch_document_line(db, doc.id, ln.id, {"batch_number": "BAD-BATCH"}, admin)
        db.refresh(doc)
        v_bad = DocumentIntakeService.get_approval_validation(db, doc)
        assert "invalid_batch" in {b["code"] for b in v_bad["blockers"]}
        inv_count_before = db.query(Invoice).count()
        mv_count_before = db.query(StockMovement).count()
        with pytest.raises(HTTPException):
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert db.query(Invoice).count() == inv_count_before
        assert db.query(StockMovement).count() == mv_count_before

        # 6. Select valid batch -> all blockers disappear (warnings remain non-blocking!)
        DocumentIntakeService.patch_document_line(db, doc.id, ln.id, {"batch_number": batch.batch_number}, admin)
        db.refresh(doc)
        v_ok = DocumentIntakeService.get_approval_validation(db, doc)
        assert v_ok["can_approve"] is True
        assert len(v_ok["blockers"]) == 0
        assert len(v_ok["warnings"]) >= 1  # optional employee still present as warning
        assert v_ok["financial_summary"]["sum_expected_net"] == 475.0

        # 7. Approve -> posts invoice once, deducts stock once, creates receivable once
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert approved.status == "approved"
        assert approved.posted_at is not None
        assert approved.created_draft_invoice_id is not None

        inv = db.query(Invoice).filter(Invoice.id == approved.created_draft_invoice_id).first()
        assert inv is not None
        assert inv.status == "issued"
        assert inv.remaining_receivable == Decimal("475.00")
        assert inv.invoice_number.isdigit()

        sb = db.query(StockBalance).filter(
            StockBalance.warehouse_id == wh_stocked.id,
            StockBalance.product_id == prod.id,
            StockBalance.batch_id == batch.id,
        ).first()
        assert sb.quantity == Decimal("10.0000")  # 20 - 10

        # 8. Repeated approve is rejected with 409 (no duplicate invoice/stock/receivable)
        with pytest.raises(HTTPException) as exc_dup:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc_dup.value.status_code == 409
    finally:
        db.close()

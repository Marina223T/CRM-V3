from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.db.session import SessionLocal
from app.models.inventory import Batch, StockBalance
from app.models.warehouse import Warehouse
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService
from app.services.invoice_ocr.table_understanding import (
    TableCell,
    _norm_digits,
    _check_and_reconcile_row,
    ExtractedTableRow,
)
from app.services.ocr_engine import generate_numeric_candidates


def test_norm_digits_and_multitoken_stray_recovery():
    assert _norm_digits("٥٠٫٢٥") == "50.25"
    assert _norm_digits("۱۲۳۴") == "1234"

    cands = [val for _, val in generate_numeric_candidates("50 1955")]
    assert Decimal("50.00") in cands
    assert Decimal("1955.00") in cands

    # Multi-token qty cell ["50", "1955"] with price=360, discount=30%, total=12600 -> keeps 50
    row = ExtractedTableRow(
        row_index=0,
        y_min=478.0,
        y_max=552.0,
        cells={
            "item": [TableCell("بيفاتو اقراص", "بيفاتو اقراص", [850, 485, 1300, 520], 1, 95.0, 0, "item", "اسم الصنف")],
            "qty": [
                TableCell("50", "50", [631, 489, 671, 517], 1, 99.88, 0, "qty", "الكمية"),
                TableCell("١٩٥٥", "1955", [733, 493, 919, 552], 1, 66.77, 0, "qty", "الكمية"),
            ],
            "public_price": [TableCell("360", "360", [458, 487, 517, 521], 1, 99.5, 0, "public_price", "جمهور")],
            "discount": [TableCell("30", "30", [350, 487, 388, 515], 1, 99.8, 0, "discount", "الخصم")],
            "total": [TableCell("12600", "12600", [165, 489, 256, 521], 1, 96.9, 0, "total", "الاجمالى")],
        },
    )
    active_bounds = [
        ("total", 0.0, 298.0, "الاجمالى"),
        ("discount", 298.0, 433.5, "الخصم"),
        ("public_price", 433.5, 577.0, "جمهور"),
        ("qty", 577.0, 850.5, "الكمية"),
        ("item", 850.5, 1332.0, "اسم الصنف"),
    ]
    _check_and_reconcile_row(row, active_bounds)
    assert row.joined_text("qty") == "50"
    assert "qty" not in row.cell_warnings
    assert "qty_stray_dropped" in row.cell_warnings


def test_ambiguous_product_match_and_fefo_batch_validation():
    db = SessionLocal()
    created_products = []
    created_whs = []
    created_batches = []
    created_docs = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()
        assert admin is not None

        uid = uuid.uuid4().hex[:6].upper()
        p1 = Product(
            code=f"AMB-A-{uid}",
            name=f"Ambiguous Med {uid} Alpha",
            name_ar=f"دواء متشابه {uid} ألفا",
            is_active=True,
        )
        p2 = Product(
            code=f"AMB-B-{uid}",
            name=f"Ambiguous Med {uid} Betta",
            name_ar=f"دواء متشابه {uid} بيتا",
            is_active=True,
        )
        db.add_all([p1, p2])
        db.flush()
        created_products.extend([p1.id, p2.id])

        wh = Warehouse(code=f"WH-OCR-{uid}", name=f"OCR Batch WH {uid}", is_active=True)
        db.add(wh)
        db.flush()
        created_whs.append(wh.id)

        b_expired = Batch(
            product_id=p1.id,
            batch_number=f"EXP-{uid}",
            expiry_date=date.today() - timedelta(days=10),
            status="healthy",
        )
        b_later = Batch(
            product_id=p1.id,
            batch_number=f"LATER-{uid}",
            expiry_date=date.today() + timedelta(days=365),
            status="healthy",
        )
        b_fefo = Batch(
            product_id=p1.id,
            batch_number=f"FEFO-{uid}",
            expiry_date=date.today() + timedelta(days=60),
            status="healthy",
        )
        db.add_all([b_expired, b_later, b_fefo])
        db.flush()
        created_batches.extend([b_expired.id, b_later.id, b_fefo.id])

        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=p1.id, batch_id=b_expired.id, quantity=Decimal("100"), reserved_quantity=Decimal("0"), base_unit="box"),
            StockBalance(warehouse_id=wh.id, product_id=p1.id, batch_id=b_later.id, quantity=Decimal("40"), reserved_quantity=Decimal("0"), base_unit="box"),
            StockBalance(warehouse_id=wh.id, product_id=p1.id, batch_id=b_fefo.id, quantity=Decimal("25"), reserved_quantity=Decimal("0"), base_unit="box"),
        ])

        doc = InvoiceDocument(
            document_number=f"DOC-TST-{uid}",
            file_path="/tmp/test.jpg",
            original_filename="test.jpg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="needs_review",
            direction="sale",
            source_warehouse_id=wh.id,
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        created_docs.append(doc.id)

        # Line 1: ambiguous product name -> must NOT guess matched_product_id
        ln1 = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description=f"Ambiguous Med {uid}",
            product_name=f"Ambiguous Med {uid}",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
            line_total=Decimal("1000"),
        )
        # Line 2: matched product p1, no batch printed -> must NOT invent batch, must attach FEFO-ordered available_batches
        ln2 = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=2,
            description=p1.name,
            product_name=p1.name,
            matched_product_id=p1.id,
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
            line_total=Decimal("1000"),
            is_manually_corrected=True,
        )
        db.add_all([ln1, ln2])
        db.commit()

        DocumentValidationService._match_products(db, [ln1, ln2], document=doc)
        assert ln1.matched_product_id is None
        assert (ln1.extra_fields or {}).get("suggested_product_match", {}).get("reason") == "ambiguous_multiple_matches"

        DocumentValidationService._validate_and_suggest_batches(db, [ln1, ln2], document=doc)
        assert ln2.batch_number is None  # never invented
        avail = (ln2.extra_fields or {}).get("available_batches") or []
        assert [b["batch_number"] for b in avail] == [f"FEFO-{uid}", f"LATER-{uid}"]
        assert avail[0]["is_fefo_recommended"] is True
        assert "batch_expiry" in ((ln2.extra_fields or {}).get("cell_warnings") or {})
        assert (ln2.extra_fields or {}).get("batch_validation_state") == "missing_batch"

        # Line 3: stale numeric warning cleared on revalidation when persisted numbers reconcile,
        # while raw_numeric_strings is preserved and empty warehouse stock reports no_available_stock
        wh_empty = Warehouse(code=f"WH-EMP-{uid}", name=f"Empty WH {uid}", is_active=True)
        db.add(wh_empty)
        db.flush()
        created_whs.append(wh_empty.id)

        doc2 = InvoiceDocument(
            document_number=f"DOC-REVAL-{uid}",
            file_path="/tmp/test2.jpg",
            original_filename="test2.jpg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="confirmed",
            direction="sale",
            source_warehouse_id=wh_empty.id,
            subtotal=Decimal("18000.00"),
            discount_total=Decimal("5400.00"),
            total_amount=Decimal("12600.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc2)
        db.flush()
        created_docs.append(doc2.id)

        ln3 = InvoiceDocumentLine(
            document_id=doc2.id,
            line_number=1,
            description=p1.name,
            product_name=p1.name,
            matched_product_id=p1.id,
            quantity=Decimal("50.0000"),
            unit_price=Decimal("360.0000"),
            discount=Decimal("5400.00"),
            discount_type="percentage",
            discount_value=Decimal("30.00"),
            discount_percent=Decimal("30.00"),
            line_subtotal=Decimal("18000.00"),
            line_total=Decimal("12600.00"),
            is_manually_corrected=True,
            extra_fields={
                "raw_numeric_strings": {"quantity": "50 1955", "unit_price": "360", "discount": "30", "line_total": "12600"},
                "cell_warnings": {"qty": "Type mismatch in qty: '0 1955'"},
            },
        )
        db.add(ln3)
        db.commit()

        DocumentValidationService.validate_and_match(db, doc2, [ln3])
        ex3 = ln3.extra_fields or {}
        assert (ex3.get("raw_numeric_strings") or {}).get("quantity") == "50 1955"
        assert "qty" not in (ex3.get("cell_warnings") or {})
        assert ex3.get("available_batches") == []
        assert ex3.get("batch_validation_state") == "no_available_stock"
        assert "No available stock" in (ex3.get("cell_warnings") or {}).get("batch_expiry", "")

        # Verify approval_validation distinguishes no_available_stock vs missing_batch (when batches exist)
        db.commit()
        db.refresh(doc2)
        av_empty = DocumentIntakeService.get_approval_validation(db, doc2)
        assert av_empty["can_approve"] is False
        assert any(b["code"] == "no_available_stock" for b in av_empty["blockers"])

        av_with_batches = DocumentIntakeService.get_approval_validation(db, doc)
        assert av_with_batches["can_approve"] is False
        assert any(
            b["code"] == "missing_batch" and "Select a valid batch" in b["reason"]
            for b in av_with_batches["blockers"]
        )
    finally:
        db.rollback()
        for did in created_docs:
            db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == did).delete()
            db.query(InvoiceDocument).filter(InvoiceDocument.id == did).delete()
        for wid in created_whs:
            db.query(StockBalance).filter(StockBalance.warehouse_id == wid).delete()
            db.query(Warehouse).filter(Warehouse.id == wid).delete()
        for bid in created_batches:
            db.query(Batch).filter(Batch.id == bid).delete()
        for pid in created_products:
            db.query(Product).filter(Product.id == pid).delete()
        db.commit()
        db.close()

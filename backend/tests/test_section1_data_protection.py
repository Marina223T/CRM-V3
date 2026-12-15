"""
Section 1 Checklist — Data Protection & Gate Verification Tests.
Tests:
1. The gate: exact cent equality between sum(line_total) and total_amount required for approval.
2. Line completeness: missing quantity, unit_price, or line_total routes to review and blocks approval.
3. Unknown layouts: < 3 recognised column roles in header band -> unfamiliar_layout, needs_review, no column guessing.
4. Store raw extraction: blocks (text, label, bbox), engine_name, engine_version, preprocessing persisted on InvoiceDocument.
5. Label inferred values: previous_account_balance_derived -> 'derived', date year completion -> 'inferred' in API field_sources.
6. Reference invoice gate check: Navigen 7368.75 (DOC-20261214-ECDBCC01 image) -> blocked from approval, routed to needs_review.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.sell_out import Distributor
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_ocr.table_understanding import extract_table_rows
from app.services.ocr_engine import (
    ExtractedInvoiceData,
    ExtractedLineItem,
    OCREngine,
    OCRToken,
)


def _get_or_create_admin(db) -> User:
    u = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).first()
    if u:
        return u
    u = User(
        email=f"sec1_admin_{uuid.uuid4().hex[:6]}@test.local",
        full_name="Section1 Admin",
        password_hash="x",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _get_or_create_distributor(db) -> Distributor:
    d = db.query(Distributor).filter(Distributor.is_active.is_(True)).first()
    if d:
        return d
    d = Distributor(
        name=f"Sec1 Dist {uuid.uuid4().hex[:6]}",
        code=f"S1-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def _make_doc(
    db,
    admin: User,
    dist: Distributor,
    *,
    total_amount: Decimal,
    lines_spec: list[dict],
    extra_fields: dict | None = None,
    supply_date: date | None = date(2026, 11, 15),
    previous_account_balance: Decimal | None = None,
    subtotal: Decimal | None = None,
    discount_total: Decimal | None = None,
    tax_amount: Decimal | None = None,
    direction: str | None = "purchase",
) -> InvoiceDocument:
    doc = InvoiceDocument(
        document_number=f"DOC-S1-{uuid.uuid4().hex[:6]}",
        file_path="/tmp/sec1_test.png",
        original_filename="sec1_test.png",
        file_size_bytes=123,
        file_hash=uuid.uuid4().hex,
        mime_type="image/png",
        source="website",
        status="needs_review",
        direction=direction,
        order_number=f"ORD-{uuid.uuid4().hex[:6]}",
        supplier_id="NAVIGEN_PHARM",
        supplier_name="Navigen Pharm",
        supply_date=supply_date,
        distributor_id=dist.id,
        previous_account_balance=previous_account_balance,
        subtotal=subtotal,
        discount_total=discount_total,
        tax_amount=tax_amount,
        total_amount=total_amount,
        extra_fields=extra_fields or {},
        submitted_by_id=admin.id,
    )
    db.add(doc)
    db.flush()
    for idx, spec in enumerate(lines_spec, start=1):
        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=idx,
                description=spec.get("description", f"Item {idx}"),
                product_name=spec.get("description", f"Item {idx}"),
                quantity=spec.get("quantity"),
                unit_price=spec.get("unit_price"),
                line_total=spec.get("line_total"),
                expiry_date=spec.get("expiry_date"),
                extra_fields=spec.get("extra_fields") or {},
            )
        )
    db.commit()
    db.refresh(doc)
    return doc


def test_01_gate_blocks_one_cent_difference_and_allows_exact_match():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        dist = _get_or_create_distributor(db)

        # Off by 0.01 -> MUST be blocked with grand total equation failure
        doc_off = _make_doc(
            db,
            admin,
            dist,
            total_amount=Decimal("100.01"),
            lines_spec=[
                {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")}
            ],
        )
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc_off.id, "approve", admin)
        assert exc.value.status_code == 400
        assert "grand total equation failed" in exc.value.detail
        assert "off by 0.01" in exc.value.detail

        # Subtotal mismatch -> MUST be blocked with subtotal equation failure
        doc_sub_off = _make_doc(
            db,
            admin,
            dist,
            subtotal=Decimal("99.99"),
            total_amount=Decimal("100.00"),
            lines_spec=[
                {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")}
            ],
        )
        with pytest.raises(HTTPException) as exc_sub:
            DocumentIntakeService.review_document(db, doc_sub_off.id, "approve", admin)
        assert exc_sub.value.status_code == 400
        assert "subtotal equation failed" in exc_sub.value.detail
        assert "off by 0.01" in exc_sub.value.detail

        # Shape 1: lines equal grand total with no tax or discount (missing treated as zero)
        doc_shape1 = _make_doc(
            db,
            admin,
            dist,
            total_amount=Decimal("100.00"),
            lines_spec=[
                {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")}
            ],
        )
        approved1 = DocumentIntakeService.review_document(db, doc_shape1.id, "approve", admin)
        assert approved1.status == "approved"

        # Shape 2: lines plus tax equal grand total (discount missing -> zero)
        doc_shape2 = _make_doc(
            db,
            admin,
            dist,
            subtotal=Decimal("100.00"),
            tax_amount=Decimal("14.00"),
            total_amount=Decimal("114.00"),
            lines_spec=[
                {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")}
            ],
        )
        approved2 = DocumentIntakeService.review_document(db, doc_shape2.id, "approve", admin)
        assert approved2.status == "approved"

        # Shape 3: lines minus discount plus tax equal grand total (220.00 - 15.00 + 28.70 = 233.70)
        doc_shape3 = _make_doc(
            db,
            admin,
            dist,
            subtotal=Decimal("220.00"),
            discount_total=Decimal("15.00"),
            tax_amount=Decimal("28.70"),
            total_amount=Decimal("233.70"),
            lines_spec=[
                {"quantity": Decimal("2"), "unit_price": Decimal("60.00"), "line_total": Decimal("120.00")},
                {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")},
            ],
        )
        approved3 = DocumentIntakeService.review_document(db, doc_shape3.id, "approve", admin)
        assert approved3.status == "approved"
    finally:
        db.close()


def test_02_line_completeness_blocks_approval_and_routes_to_review():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        dist = _get_or_create_distributor(db)

        for missing_field in ("quantity", "unit_price", "line_total"):
            spec = {"quantity": Decimal("2"), "unit_price": Decimal("50.00"), "line_total": Decimal("100.00")}
            spec[missing_field] = None
            doc = _make_doc(db, admin, dist, total_amount=Decimal("100.00"), lines_spec=[spec])
            with pytest.raises(HTTPException) as exc:
                DocumentIntakeService.review_document(db, doc.id, "approve", admin)
            assert exc.value.status_code == 400
            assert "incomplete quantity, price, or total" in exc.value.detail
    finally:
        db.close()


def test_03_unknown_layout_fewer_than_three_roles_routes_to_review_without_guessing():
    def _tok(text: str, x0: float, x1: float, y0: float, y1: float) -> OCRToken:
        return OCRToken(text=text, x_min=x0, x_max=x1, y_min=y0, y_max=y1, y_mid=(y0 + y1) / 2.0, conf=95.0, page=1)

    # Header band with only 2 recognised roles (الصنف + الكمية) and unrecognised headers
    tokens = [
        _tok("الصنف", 700, 900, 100, 130),
        _tok("الكمية", 500, 600, 100, 130),
        _tok("X1", 350, 420, 100, 130),
        _tok("X2", 150, 250, 100, 130),
        _tok("دواء ألف", 700, 900, 160, 190),
        _tok("10", 520, 580, 160, 190),
        _tok("50.00", 350, 420, 160, 190),
        _tok("500.00", 150, 250, 160, 190),
    ]
    tu = extract_table_rows(tokens)
    assert tu.unfamiliar_layout is True
    assert tu.rows == []
    assert any("unfamiliar layout" in w for w in tu.warnings)

    flags: dict = {}
    items = OCREngine._parse_table_from_tokens(tokens, base_ocr_conf=90.0, out_flags=flags)
    assert items == []
    assert flags.get("unfamiliar_layout") is True

    parsed = OCREngine._parse_invoice_text(
        "رقم الطلب: 99881\nالاجمالي: 500.00\nالصنف الكمية\nدواء ألف 10 50.00 500.00",
        token_confidences=[95.0] * len(tokens),
        tokens=tokens,
    )
    assert parsed.extra_fields.get("unfamiliar_layout") is True
    assert parsed.extra_fields.get("needs_review") is True
    assert parsed.lines == []


def test_04_raw_extraction_persisted_on_upload_and_detail_api():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        stub = ExtractedInvoiceData(
            raw_text="Sample raw text",
            order_number=f"RAW-{uuid.uuid4().hex[:6]}",
            total_amount=Decimal("100.00"),
            lines=[
                ExtractedLineItem(
                    line_number=1,
                    description="Test Item",
                    quantity=Decimal("2"),
                    unit_price=Decimal("50.00"),
                    line_total=Decimal("100.00"),
                    confidence=Decimal("95.00"),
                )
            ],
            overall_confidence=Decimal("95.00"),
            engine_used="paddle_worker",
            raw_extraction={
                "engine_name": "paddle_worker",
                "engine_version": "paddleocr-2.9.1",
                "preprocessing": {"max_side": 2000, "skew_angle": 0.0, "is_pdf": False},
                "page_count": 1,
                "raw_text": "Sample raw text",
                "blocks": [
                    {"text": "Test Item", "label": "cell:item", "bbox": [10.0, 20.0, 100.0, 40.0], "page": 1, "confidence": 95.0}
                ],
            },
        )
        png_bytes = b"\x89PNG\r\n\x1a\n" + uuid.uuid4().bytes
        with patch.object(OCREngine, "extract_document", return_value=stub):
            r = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("raw_test.png", png_bytes, "image/png")},
            )
        assert r.status_code == 201, r.text
        doc_id = r.json()["id"]

        r_detail = client.get(f"/api/v1/ocr/documents/{doc_id}")
        assert r_detail.status_code == 200
        raw_ext = r_detail.json()["raw_extraction"]
        assert raw_ext["engine_name"] == "paddle_worker"
        assert raw_ext["engine_version"] == "paddleocr-2.9.1"
        assert raw_ext["preprocessing"]["max_side"] == 2000
        assert len(raw_ext["blocks"]) == 1
        assert raw_ext["blocks"][0]["text"] == "Test Item"
        assert raw_ext["blocks"][0]["label"] == "cell:item"
        assert raw_ext["blocks"][0]["bbox"] == [10.0, 20.0, 100.0, 40.0]
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_05_derived_balance_and_inferred_year_labeled_in_api():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        dist = _get_or_create_distributor(db)
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        doc = _make_doc(
            db,
            admin,
            dist,
            total_amount=Decimal("100.00"),
            previous_account_balance=Decimal("500.00"),
            supply_date=date(2026, 11, 8),
            extra_fields={
                "previous_account_balance_derived": True,
                "supply_date_year_inferred": True,
                "invoice_date_year_inferred": True,
            },
            lines_spec=[
                {
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                    "expiry_date": date(2027, 8, 1),
                    "extra_fields": {"expiry_date_year_inferred": True},
                }
            ],
        )

        r = client.get(f"/api/v1/ocr/documents/{doc.id}")
        assert r.status_code == 200
        data = r.json()
        assert data["field_sources"]["previous_account_balance"] == "derived"
        assert data["field_sources"]["supply_date"] == "inferred"
        assert data["lines"][0]["field_sources"]["expiry_date"] == "inferred"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_06_navigen_7368_75_gate_matches_human_reviewer():
    db = SessionLocal()
    try:
        doc = db.query(InvoiceDocument).filter_by(document_number="DOC-20261214-ECDBCC01").first()
        if doc is None:
            pytest.skip("DOC-20261214-ECDBCC01 not present in DB")
        admin = _get_or_create_admin(db)
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc.value.status_code == 400
    finally:
        db.close()


def test_07_discounted_line_with_printed_subtotal_reconciles_and_approves():
    """EC99046D shape: 40 x 360 = 14400 subtotal, 25% discount = 3600, tax 0, grand total 10800."""
    from app.services.document_validation_service import DocumentValidationService

    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        doc = InvoiceDocument(
            id=uuid.uuid4(),
            document_number=f"DOC-DISC-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/disc.png",
            original_filename="disc.png",
            file_size_bytes=120,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            source="website",
            direction="purchase",
            status="needs_review",
            currency="EGP",
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("3600.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("10800.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        line = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description="بيفاتو 30 قرص",
            quantity=Decimal("40"),
            unit_price=Decimal("360.00"),
            discount_type="percentage",
            discount_value=Decimal("25.00"),
            discount=Decimal("3600.00"),
            line_subtotal=Decimal("14400.00"),
            line_total=Decimal("10800.00"),
        )
        db.add(line)
        db.commit()
        db.refresh(doc)

        _, warnings = DocumentValidationService.validate_and_match(db, doc, [line])
        assert not any("discrepancy" in w.lower() for w in warnings), warnings

        approved = DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=admin)
        assert approved.status == "approved"
    finally:
        db.close()


def test_08_corrections_recompute_and_clear_stale_validation():
    """C3C02A3E shape: saving total_amount & order_number clears stale missing errors/warnings; approve reports exact missing field."""
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        dist = _get_or_create_distributor(db)
        doc = InvoiceDocument(
            id=uuid.uuid4(),
            document_number=f"DOC-STALE-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/stale.png",
            original_filename="stale.png",
            file_size_bytes=120,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            source="website",
            direction=None,
            status="needs_review",
            currency="EGP",
            order_number=None,
            total_amount=None,
            validation_errors=["Grand total amount is missing."],
            validation_warnings=[
                "grand total not found",
                "Order number (رقم الطلب) was not detected.",
            ],
            extra_fields={"low_confidence_critical_fields": ["total_amount", "order_number"]},
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        line = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description="بيفاتو 3 قرص",
            quantity=Decimal("30"),
            unit_price=Decimal("360.00"),
            discount_type="percentage",
            discount_value=Decimal("25.00"),
            discount=Decimal("2700.00"),
            line_subtotal=Decimal("10800.00"),
            line_total=Decimal("8100.00"),
            batch_number=None,
            expiry_date=None,
        )
        db.add(line)
        db.commit()
        db.refresh(doc)

        updated = DocumentIntakeService.review_document(
            db,
            doc.id,
            action="correct",
            reviewer=admin,
            updates={"total_amount": "8100.00", "order_number": "14294", "distributor_id": str(dist.id)},
        )
        assert "Grand total amount is missing." not in (updated.validation_errors or [])
        assert not any("grand total not found" in w.lower() for w in (updated.validation_warnings or []))
        assert not any("order number" in w.lower() and "not detected" in w.lower() for w in (updated.validation_warnings or []))

        with pytest.raises(HTTPException) as exc_dir:
            DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=admin)
        assert exc_dir.value.status_code == 400
        assert "direction" in exc_dir.value.detail.lower()
    finally:
        db.close()


def test_09_engine_version_uses_installed_package_metadata():
    """Section 1.4: engine_version must come from importlib.metadata.version, not copy engine_name."""
    import importlib.metadata
    from app.services.ocr_engine import _engine_version

    easy_ver = _engine_version("easyocr")
    assert easy_ver == importlib.metadata.version("easyocr")
    assert easy_ver != "easyocr"

    pdf_ver = _engine_version("pymupdf")
    assert pdf_ver == importlib.metadata.version("pymupdf")
    assert pdf_ver != "pymupdf"

    raw_ext = OCREngine._build_raw_extraction(
        tokens=[],
        parsed=ExtractedInvoiceData(raw_text="test"),
        engine_name="easyocr",
        engine_version=easy_ver,
        preprocessing={},
        raw_text="test",
        page_count=1,
    )
    assert raw_ext["engine_name"] == "easyocr"
    assert raw_ext["engine_version"] == importlib.metadata.version("easyocr")
    assert raw_ext["engine_version"] != raw_ext["engine_name"]


def test_10_implausible_header_total_discarded_for_self_consistent_lines():
    """50 x 360 with 30% discount (= 12600.00) and misread header total 100.00 discards 100.00, flags it, and approves at 12600.00."""
    from app.services.ocr_engine import OCRToken

    tokens = [
        OCRToken("الاجمالي", 50, 120, 100, 120, 110, 95.0, 1),
        OCRToken("الخصم", 140, 200, 100, 120, 110, 95.0, 1),
        OCRToken("السعر", 220, 280, 100, 120, 110, 95.0, 1),
        OCRToken("الكمية", 300, 360, 100, 120, 110, 95.0, 1),
        OCRToken("الصنف", 380, 500, 100, 120, 110, 95.0, 1),
        OCRToken("12600.00", 50, 120, 140, 160, 150, 95.0, 1),
        OCRToken("30%", 140, 200, 140, 160, 150, 95.0, 1),
        OCRToken("360.00", 220, 280, 140, 160, 150, 95.0, 1),
        OCRToken("50", 300, 360, 140, 160, 150, 95.0, 1),
        OCRToken("بيفاتو 30 قرص", 380, 500, 140, 160, 150, 95.0, 1),
    ]
    raw_text = (
        "الاجمالي الخصم السعر الكمية الصنف\n"
        "12600.00 30% 360.00 50 بيفاتو 30 قرص\n"
        "اجمالي الفاتورة 100.00\n"
    )
    parsed = OCREngine._parse_invoice_text(raw_text, [95.0] * len(tokens), tokens=tokens)
    assert parsed.total_amount == Decimal("12600.00")
    flag = parsed.extra_fields.get("implausible_header_total_flag")
    assert flag is not None
    assert flag["header_total"] == "100.00"
    assert flag["computed_total"] == "12600.00"
    assert parsed.extra_fields.get("needs_review") is True

    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        dist = _get_or_create_distributor(db)
        doc = InvoiceDocument(
            id=uuid.uuid4(),
            document_number=f"DOC-IMP-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/imp.png",
            original_filename="imp.png",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            source="website",
            direction="purchase",
            status="needs_review",
            currency="EGP",
            discount_total=Decimal("5400.00"),
            tax_amount=Decimal("0.00"),
            total_amount=parsed.total_amount,
            extra_fields=parsed.extra_fields,
            distributor_id=dist.id,
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        ln = parsed.lines[0]
        db.add(InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description=ln.description,
            quantity=ln.quantity,
            unit_price=ln.unit_price,
            discount_type=ln.discount_type,
            discount_value=ln.discount_value,
            discount=ln.discount,
            line_subtotal=ln.line_subtotal,
            line_total=ln.line_total,
        ))
        db.commit()
        approved = DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=admin)
        assert approved.status == "approved"
    finally:
        db.close()

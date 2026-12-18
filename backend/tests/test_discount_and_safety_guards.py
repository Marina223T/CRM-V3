"""
Tests for:
1. Discount cell sanitization ('-', '—', '–', '?', '؟', '|') across engine, validator, and API schema
2. Silent-wrong path closures: unused non-zero header tax (e.g. 5.55 with total=10800), format validators (location 0-34-3), critical confidence gate
3. Low-resolution warning & Telegram compressed-photo resend tip
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.user import User
from app.schemas.ocr_document import InvoiceDocumentLineUpdate
from app.services.invoice_validator import apply_validation
from app.services.ocr_engine import (
    ExtractedInvoiceData,
    ExtractedLineItem,
    OCREngine,
    clean_discount_cell,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("25", "25"),
        ("-25", "25"),
        ("25-", "25"),
        ("؟25", "25"),
        ("25?", "25"),
        ("--", None),
        ("?", None),
        ("", None),
        ("٢٥", "25"),
        ("25%", "25%"),
        ("-25٪", "25%"),
    ],
)
def test_engine_clean_discount_cell(raw, expected):
    cleaned, _ = clean_discount_cell(raw)
    assert cleaned == expected


def test_api_schema_sanitizes_string_discount_and_rejects_negative_numeric():
    u1 = InvoiceDocumentLineUpdate(discount="-25", discount_value="25?")
    assert u1.discount == Decimal("25")
    assert u1.discount_value == Decimal("25")

    u2 = InvoiceDocumentLineUpdate(discount="--", discount_value="?")
    assert u2.discount is None
    assert u2.discount_value is None

    with pytest.raises(ValidationError):
        InvoiceDocumentLineUpdate(discount=-25)

    with pytest.raises(ValidationError):
        InvoiceDocumentLineUpdate(discount_value=Decimal("-5.00"))


def test_validator_catches_unused_nonzero_tax_and_bad_location():
    ln = NS(
        line_number=1,
        quantity=Decimal("40"),
        unit_price=Decimal("360"),
        line_total=Decimal("10800"),
        discount=Decimal("25"),
        tax_amount=Decimal("0"),
        line_subtotal=Decimal("14400"),
        location="0-34-3",
        batch_number="2602",
        confidence=Decimal("90"),
        extra_fields={},
        expiry_date=None,
    )
    inv = NS(
        lines=[ln],
        total_amount=Decimal("10800.00"),
        subtotal=None,
        discount_total=None,
        tax_amount=Decimal("5.55"),
        additional_charges=None,
        field_confidences={"total_amount": 92.0},
        overall_confidence=Decimal("88"),
        extra_fields={},
    )
    res = apply_validation(inv)
    assert any("tax_amount (5.55)" in e for e in res.validation_errors)
    assert any("location '0-34-3'" in w for w in res.validation_warnings)
    assert res.extra_fields["needs_review"] is True


def test_validator_discount_reconciles_after_strip():
    cleaned, _ = clean_discount_cell("-25")
    ln = NS(
        line_number=1,
        quantity=Decimal("40"),
        unit_price=Decimal("360"),
        line_total=Decimal("10800"),
        discount=Decimal(cleaned),
        tax_amount=Decimal("0"),
        line_subtotal=Decimal("14400"),
        location="D-34-3",
        batch_number="2602",
        confidence=Decimal("92"),
        extra_fields={},
        expiry_date=None,
    )
    inv = NS(
        lines=[ln],
        total_amount=Decimal("10800.00"),
        subtotal=None,
        discount_total=None,
        tax_amount=Decimal("0.00"),
        additional_charges=None,
        field_confidences={"total_amount": 92.0},
        overall_confidence=Decimal("90"),
        extra_fields={},
    )
    res = apply_validation(inv)
    assert res.validation_errors == []
    assert ln.extra_fields["discount_interpreted_as"] == "percent"
    assert res.extra_fields["needs_review"] is False


def test_api_correct_rejects_negative_numeric_with_422_and_sanitizes_string():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        if not user:
            uid = uuid.uuid4().hex[:8]
            user = User(
                email=f"disc_{uid}@navigen.com",
                password_hash=hash_password("TestPass123!"),
                full_name="Disc Admin",
                role="admin",
                is_active=True,
                is_email_verified=True,
                approval_status="approved",
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        stub = apply_validation(
            ExtractedInvoiceData(
                raw_text="Invoice D-1",
                order_number=f"D-{uuid.uuid4().hex[:6]}",
                total_amount=Decimal("100.00"),
                field_confidences={"total_amount": 92.0},
                overall_confidence=Decimal("90"),
                engine_used="easyocr",
                lines=[
                    ExtractedLineItem(
                        line_number=1,
                        description="Item A",
                        quantity=Decimal("2"),
                        unit_price=Decimal("50.00"),
                        line_subtotal=Decimal("100.00"),
                        line_total=Decimal("100.00"),
                        confidence=Decimal("90"),
                    )
                ],
            )
        )
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100 + uuid.uuid4().bytes
        with patch.object(OCREngine, "extract_document", return_value=stub):
            r = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("disc.png", png, "image/png")},
            )
        assert r.status_code == 201
        doc_id = r.json()["id"]
        line_id = client.get(f"/api/v1/ocr/documents/{doc_id}").json()["lines"][0]["id"]

        r_neg = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "correct", "updates": {"lines": [{"id": line_id, "discount": -25}]}},
        )
        assert r_neg.status_code == 422

        r_str = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "correct", "updates": {"lines": [{"id": line_id, "discount_value": "-25?"}]}},
        )
        assert r_str.status_code == 200
        assert Decimal(str(r_str.json()["lines"][0]["discount_value"])) == Decimal("25")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        db.close()


def test_lookalike_pharma_products_never_autocorrect():
    from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
    from app.models.product import Product
    from app.services.document_validation_service import DocumentValidationService

    uid = uuid.uuid4().hex[:8]
    db = SessionLocal()
    try:
        p30 = Product(name=f"Bifato {uid} 30 قرص", code=f"SKU30-{uid}", current_price=Decimal("360.00"), is_active=True)
        p60 = Product(name=f"Bifato {uid} 60 قرص", code=f"SKU60-{uid}", current_price=Decimal("680.00"), is_active=True)
        p500 = Product(name=f"Amoxil {uid} 500mg", code=f"SKU500-{uid}", current_price=Decimal("50.00"), is_active=True)
        p1000 = Product(name=f"Amoxil {uid} 1000mg", code=f"SKU1000-{uid}", current_price=Decimal("90.00"), is_active=True)
        db.add_all([p30, p60, p500, p1000])
        db.flush()

        doc = InvoiceDocument(
            document_number=f"DOC-LOOK-{uid}",
            original_filename="lookalike.jpg",
            mime_type="image/jpeg",
            file_size_bytes=100,
            file_path="tmp/lookalike.jpg",
            file_hash=f"hash-{uid}",
            source="website",
            status="needs_review",
            supplier_name="شركة نافيجين",
            total_amount=Decimal("360.00"),
            extra_fields={},
        )

        ln_exact = InvoiceDocumentLine(
            line_number=1,
            description=f"Bifato {uid} ٣٠ قرص",
            product_name=f"Bifato {uid} ٣٠ قرص",
            quantity=Decimal("1"),
            unit_price=Decimal("360.00"),
            line_total=Decimal("360.00"),
            extra_fields={},
        )
        ln_diff_strength = InvoiceDocumentLine(
            line_number=2,
            description=f"Amoxil {uid} 250mg",
            product_name=f"Amoxil {uid} 250mg",
            quantity=Decimal("1"),
            unit_price=Decimal("50.00"),
            line_total=Decimal("50.00"),
            extra_fields={},
        )

        DocumentValidationService._match_products(db, [ln_exact, ln_diff_strength], document=doc)

        assert ln_exact.matched_product_id == p30.id
        assert ln_diff_strength.matched_product_id is None
        assert (ln_diff_strength.extra_fields or {}).get("suggested_product_match") is not None
        assert (doc.extra_fields or {}).get("needs_review") is True
    finally:
        db.rollback()
        db.close()


def _make_disc_line(qty: str, price: str, disc: str, total: str, disc_pct: str | None = None):
    return NS(
        line_number=1,
        quantity=Decimal(qty),
        unit_price=Decimal(price),
        line_total=Decimal(total),
        discount=Decimal(disc),
        discount_percent=Decimal(disc_pct) if disc_pct is not None else None,
        discount_value=Decimal(disc_pct) if disc_pct is not None else Decimal(disc),
        discount_type="percentage" if disc_pct is not None else ("fixed" if Decimal(disc) > 0 else "none"),
        tax_amount=Decimal("0"),
        line_subtotal=(Decimal(qty) * Decimal(price)).quantize(Decimal("0.01")),
        location="D-34-3",
        batch_number="2602",
        confidence=Decimal("95"),
        extra_fields={},
        expiry_date=None,
    )


def test_discount_reconciliation_matrix_and_28731_case():
    # 1. Exact 28731 / DOC-20261218-B720D77D case: 40 * 360 = 14400, 25% = 3600 on line AND 3600 in header discount_total, net = 10800
    res_28731 = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "3600", "10800", disc_pct="25")],
            total_amount=Decimal("10800.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("3600.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert res_28731.validation_errors == [], res_28731.validation_errors

    # 2. Line discount only (header discount_total = None/0)
    res_line_only = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "3600", "10800", disc_pct="25")],
            total_amount=Decimal("10800.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert res_line_only.validation_errors == []

    # 3. Header discount only (line discount = 0, line_total = 14400, header discount_total = 3600, grand total = 10800)
    res_header_only = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "0", "14400")],
            total_amount=Decimal("10800.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("3600.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert res_header_only.validation_errors == []

    # 4. Both line discount (2000) and extra header discount (1600) -> combined header discount_total=3600, net=10800, no double counting
    res_both = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "2000", "12400")],
            total_amount=Decimal("10800.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("3600.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert res_both.validation_errors == []

    # 5. Zero discount
    res_zero = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "0", "14400")],
            total_amount=Decimal("14400.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert res_zero.validation_errors == []

    # 6. Incorrect grand total or mismatched unused header discount MUST still fail
    res_bad_total = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "3600", "10800", disc_pct="25")],
            total_amount=Decimal("9999.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("3600.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert len(res_bad_total.validation_errors) >= 1

    res_mismatched_hdr = apply_validation(
        NS(
            lines=[_make_disc_line("40", "360", "3600", "10800", disc_pct="25")],
            total_amount=Decimal("10800.00"),
            subtotal=Decimal("14400.00"),
            discount_total=Decimal("500.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=None,
            field_confidences={"total_amount": 95.0},
            overall_confidence=Decimal("95"),
            extra_fields={},
        )
    )
    assert any("discount_total (500.00)" in e for e in res_mismatched_hdr.validation_errors)

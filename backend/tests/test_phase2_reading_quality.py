from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_validator import apply_validation
from app.services.ocr_patches import pad_detection_box


def test_pad_detection_box_numeric_vs_text_and_clamping():
    # Text box: 12% of height (20 -> 2.4 -> ~2px)
    x0, x1, y0, y1 = pad_detection_box(10, 50, 20, 40, 200, 100, is_numeric_or_code=False, pad_ratio=0.12)
    assert (x0, x1, y0, y1) == (8, 52, 18, 42)

    # Numeric/code box: 25% horizontal, 15% vertical, clamped to [0, w] x [0, h]
    nx0, nx1, ny0, ny1 = pad_detection_box(2, 199, 1, 21, 200, 100, is_numeric_or_code=True, pad_ratio=0.12)
    assert nx0 == 0 and nx1 == 200 and ny0 == 0 and ny1 == 24


def test_validate_file_accepts_jfif_jpe_and_magic_bytes():
    jpeg_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    mime1, name1 = DocumentIntakeService.validate_file(jpeg_bytes, "scan.jfif", "application/octet-stream")
    assert mime1 == "image/jpeg" and name1 == "scan.jfif"

    mime2, name2 = DocumentIntakeService.validate_file(jpeg_bytes, "photo.jpe", "image/jpeg")
    assert mime2 == "image/jpeg" and name2 == "photo.jpe"

    with pytest.raises(HTTPException) as exc:
        DocumentIntakeService.validate_file(b"NOT_A_JPEG_BYTES", "fake.jpg", "image/jpeg")
    assert exc.value.status_code == 400


def test_graded_low_resolution_confidence_caps():
    def _mk(tier: str):
        ln = SimpleNamespace(
            line_number=1,
            quantity=Decimal("10"),
            unit_price=Decimal("20.00"),
            line_total=Decimal("200.00"),
            discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_subtotal=Decimal("200.00"),
            confidence=Decimal("95.00"),
            extra_fields={},
            expiry_date=None,
            batch_number=None,
            location=None,
        )
        return SimpleNamespace(
            lines=[ln],
            total_amount=Decimal("200.00"),
            subtotal=None,
            discount_total=None,
            tax_amount=None,
            additional_charges=None,
            order_number="12345",
            invoice_number="12345",
            field_confidences={"order_number": 95.0, "total_amount": 95.0},
            overall_confidence=Decimal("95.00"),
            extra_fields={"low_resolution": True, "low_resolution_tier": tier, "barcode_value": "12345"},
            validation_errors=[],
            validation_warnings=[],
        )

    mod = apply_validation(_mk("moderate"))
    assert float(mod.overall_confidence) == 82.0
    assert mod.extra_fields["needs_review"] is False  # all independent checks agree

    sev = apply_validation(_mk("severe"))
    assert float(sev.overall_confidence) == 75.0


def test_phase2_defaults():
    assert Settings.model_fields["OCR_ENGINE"].default == "local"
    assert Settings.model_fields["OCR_REREAD_FLAGGED"].default is True

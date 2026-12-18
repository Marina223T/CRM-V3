"""
Unit tests for 3x LANCZOS + grayscale + Otsu cell-level reread and fragment candidates:
1. Cell that fails at 1x and passes at 3x (only failed line is retried, capped at 1 retry/cell)
2. Cell that stays unreadable remains None and flagged
3. Fragment cell ('80 226.', '1031 .40') resolves through candidate forms
4. Reread never accepts a non-reconciling value
"""

from __future__ import annotations

from decimal import Decimal
import numpy as np

from app.services.invoice_validator import apply_validation
from app.services.ocr_engine import (
    ExtractedInvoiceData,
    ExtractedLineItem,
    OCREngine,
    generate_numeric_candidates,
    preprocess_cell_crop_3x_otsu,
)


def _make_invoice(qty=None, price=Decimal("100.00"), disc=Decimal("0.00"), total=Decimal("500.00")):
    ln = ExtractedLineItem(
        line_number=1,
        description="Test Item",
        product_name="Test Item",
        quantity=qty,
        unit_price=price,
        discount=disc,
        discount_value=disc,
        discount_type="none",
        line_total=total,
        confidence=Decimal("70.0"),
        extra_fields={
            "cell_assignments": {
                "qty": [{"text": "", "bbox": [10.0, 10.0, 40.0, 30.0]}],
                "unit_price": [{"text": "100.00", "bbox": [50.0, 10.0, 90.0, 30.0]}],
                "total": [{"text": "500.00", "bbox": [100.0, 10.0, 150.0, 30.0]}],
            }
        },
    )
    inv = ExtractedInvoiceData(
        raw_text="Test",
        total_amount=total,
        lines=[ln],
        extra_fields={},
    )
    apply_validation(inv)
    return inv


def test_cell_fails_at_1x_and_passes_at_3x():
    inv = _make_invoice(qty=None, price=Decimal("100.00"), total=Decimal("500.00"))
    assert inv.extra_fields["totals_reconciled"] is False

    img = np.full((60, 200, 3), 255, dtype=np.uint8)
    calls = []

    def fake_rec(png_bytes: bytes, w: int, h: int):
        calls.append((w, h))
        assert w > 60 and h > 40  # confirms 3x upscale
        # Only return '5' for the first crop (qty)
        return ("5", 0.99) if len(calls) == 1 else ("", 0.0)

    changed = OCREngine._reread_failed_line_cells(inv, img, recogniser_fn=fake_rec)
    apply_validation(inv)

    assert changed is True
    assert inv.lines[0].quantity == Decimal("5")
    assert inv.extra_fields["totals_reconciled"] is True
    assert len(inv.extra_fields["cell_reread_3x"]["recovered"]) == 1


def test_unreadable_cell_remains_none_and_flagged():
    inv = _make_invoice(qty=None, price=Decimal("100.00"), total=Decimal("500.00"))
    img = np.full((60, 200, 3), 255, dtype=np.uint8)

    def fake_rec(_png: bytes, _w: int, _h: int):
        return ("", 0.0)

    changed = OCREngine._reread_failed_line_cells(inv, img, recogniser_fn=fake_rec)
    apply_validation(inv)

    assert changed is False
    assert inv.lines[0].quantity is None
    assert inv.extra_fields["totals_reconciled"] is False
    assert inv.extra_fields["needs_review"] is True
    assert len(inv.validation_errors) >= 1


def test_fragment_cell_resolves_through_candidate_forms():
    vals1 = [v for _, v in generate_numeric_candidates("1031 .40")]
    assert Decimal("1031.40") in vals1

    c2 = dict(generate_numeric_candidates("80 226."))
    assert c2["decimal_merged_rtl"] == Decimal("226.80")
    assert c2["space_stripped"] == Decimal("80226")

    c3 = dict(generate_numeric_candidates("1 2"))
    assert c3["space_stripped"] == Decimal("12")


def test_reread_never_accepts_non_reconciling_value():
    inv = _make_invoice(qty=None, price=Decimal("100.00"), total=Decimal("500.00"))
    img = np.full((60, 200, 3), 255, dtype=np.uint8)

    def fake_rec(_png: bytes, _w: int, _h: int):
        return ("0.30", 0.95)  # 0.30 * 100 = 30 != 500

    changed = OCREngine._reread_failed_line_cells(inv, img, recogniser_fn=fake_rec)
    apply_validation(inv)

    assert changed is False
    assert inv.lines[0].quantity is None
    assert inv.extra_fields["totals_reconciled"] is False
    assert len(inv.extra_fields["cell_reread_3x"]["recovered"]) == 0
    assert len(inv.extra_fields["cell_reread_3x"]["unrecovered"]) == 1

"""
Tests for:
1. Self-proving VAT-inclusive line totals (accepted iff rate = header_tax / header_subtotal fits every line; rejected if inconsistent)
2. Header total never taken from inside the line-item table region
3. Split decimal tokens inside the same cell ('1031' + '.40' -> '1031.40') merged before parsing
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from app.services.invoice_ocr.table_understanding import ExtractedTableRow, TableCell
from app.services.invoice_validator import apply_validation
from app.services.ocr_engine import OCREngine


def _ns_line(n, qty, price, disc, total):
    return SimpleNamespace(
        line_number=n,
        quantity=Decimal(str(qty)),
        unit_price=Decimal(str(price)),
        discount=Decimal(str(disc)),
        discount_percent=None,
        discount_value=Decimal(str(disc)),
        discount_type="fixed" if Decimal(str(disc)) > 0 else "none",
        tax_amount=None,
        line_subtotal=Decimal(str(qty)) * Decimal(str(price)),
        line_total=Decimal(str(total)),
        location=None,
        batch_number=None,
        expiry_date=None,
        confidence=Decimal("95"),
        extra_fields={},
    )


def test_vat_inclusive_lines_accepted_when_consistent_with_header_rate():
    inv = SimpleNamespace(
        lines=[
            _ns_line(1, 10, 75, 50, "798.00"),   # (750 - 50) * 1.14 = 798.00
            _ns_line(2, 40, 12.5, 0, "570.00"),  # 500 * 1.14 = 570.00
            _ns_line(3, 24, 18, 12, "478.80"),   # (432 - 12) * 1.14 = 478.80
        ],
        subtotal=Decimal("1620.00"),
        tax_amount=Decimal("226.80"),  # 226.80 / 1620.00 = 0.14
        discount_total=None,
        additional_charges=None,
        total_amount=Decimal("1846.80"),
        field_confidences={"total_amount": 95.0},
        overall_confidence=Decimal("95.0"),
        extra_fields={},
    )
    res = apply_validation(inv)
    assert res.extra_fields.get("totals_reconciled") is True
    assert res.extra_fields.get("vat_inclusive_lines") is True
    assert res.extra_fields.get("vat_rate") == "14.00%"
    assert res.validation_errors == []


def test_vat_inclusive_lines_rejected_when_rate_inconsistent():
    inv = SimpleNamespace(
        lines=[
            _ns_line(1, 10, 75, 50, "798.00"),   # 14% VAT
            _ns_line(2, 40, 12.5, 0, "600.00"),  # 20% (inconsistent!)
        ],
        subtotal=Decimal("1200.00"),
        tax_amount=Decimal("168.00"),  # 14%
        discount_total=None,
        additional_charges=None,
        total_amount=Decimal("1398.00"),
        field_confidences={"total_amount": 95.0},
        overall_confidence=Decimal("95.0"),
        extra_fields={},
    )
    res = apply_validation(inv)
    assert res.extra_fields.get("totals_reconciled") is False
    assert not res.extra_fields.get("vat_inclusive_lines")
    assert len(res.validation_errors) >= 1


def test_header_total_never_taken_from_line_item_region():
    raw_text = (
        "صيدلية النور\n"
        "البيان العدد السعر القيمة\n"
        "الاجمالي 478.80\n"
        "الصافي المستحق 1,846.80\n"
    )
    parsed = OCREngine._parse_invoice_text(raw_text)
    assert parsed.total_amount == Decimal("1846.80")


def test_split_decimal_tokens_in_same_cell_merged_before_parsing():
    row = ExtractedTableRow(
        row_index=1,
        y_min=100,
        y_max=120,
        cells={
            "total": [
                TableCell("1031", "1031", [100, 100, 140, 120], 1, 99.0, 1, "total"),
                TableCell(".40", ".40", [142, 100, 170, 120], 1, 96.0, 1, "total"),
            ]
        },
    )
    assert row.joined_text("total") == "1031.40"

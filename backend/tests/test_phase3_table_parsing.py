from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.invoice_ocr.table_understanding import (
    extract_table_rows,
    parse_compound_quantity,
)
from app.services.ocr_engine import OCREngine, OCRToken


def _tok(text: str, x0: float, x1: float, y0: float, y1: float, conf: float = 95.0) -> OCRToken:
    return OCRToken(
        text=text,
        x_min=x0,
        x_max=x1,
        y_min=y0,
        y_max=y1,
        y_mid=(y0 + y1) / 2.0,
        conf=conf,
        page=1,
    )


def test_compound_quantity_1_plus_15():
    paid, bonus = parse_compound_quantity("1+15")
    assert paid == Decimal("1")
    assert bonus == Decimal("15")


def test_parse_date_safe_mm_yyyy():
    assert OCREngine._parse_date_safe("08/2027") == date(2027, 8, 1)
    assert OCREngine._parse_date_safe("11-2027") == date(2027, 11, 1)


def test_public_price_basis_by_arithmetic_and_unread_discount_none():
    tokens = [
        _tok("الصنف", 700, 950, 100, 130),
        _tok("الكمية", 550, 650, 100, 130),
        _tok("سعر الجمهور", 400, 520, 100, 130),
        _tok("الخصم", 260, 360, 100, 130),
        _tok("الاجمالي", 100, 220, 100, 130),
        _tok("باراسيتامول", 700, 950, 160, 190),
        _tok("10", 580, 620, 160, 190),
        _tok("50.00", 420, 500, 160, 190),
        _tok("500.00", 120, 200, 160, 190),
    ]
    items = OCREngine._parse_table_from_tokens(tokens)
    assert len(items) == 1
    assert items[0].unit_price == Decimal("50.00")
    assert items[0].discount is None
    assert (items[0].extra_fields or {}).get("price_basis") == "public_price"


def test_company_column_does_not_leak_to_location():
    tokens = [
        _tok("الصنف", 750, 950, 100, 130),
        _tok("الشركة", 580, 700, 100, 130),
        _tok("الموقع", 450, 550, 100, 130),
        _tok("الكمية", 330, 420, 100, 130),
        _tok("السعر", 200, 300, 100, 130),
        _tok("الاجمالي", 50, 170, 100, 130),
        _tok("دواء تجريبي", 750, 950, 160, 190),
        _tok("شركة فارما", 580, 700, 160, 190),
        _tok("5", 350, 400, 160, 190),
        _tok("100.00", 210, 290, 160, 190),
        _tok("500.00", 60, 160, 160, 190),
    ]
    items = OCREngine._parse_table_from_tokens(tokens)
    assert len(items) == 1
    assert items[0].location is None


def test_split_decimal_merge_only_when_reconciles_better():
    # 12 * 95.50 * 0.90 = 1031.40 -> "1031 40" merges to 1031.40
    tokens_merge = [
        _tok("Item", 50, 250, 100, 130),
        _tok("Qty", 280, 350, 100, 130),
        _tok("Price", 380, 470, 100, 130),
        _tok("Disc", 500, 580, 100, 130),
        _tok("Total", 610, 750, 100, 130),
        _tok("Calcivet", 50, 250, 160, 190),
        _tok("12", 290, 340, 160, 190),
        _tok("95.50", 390, 460, 160, 190),
        _tok("10", 510, 560, 160, 190),
        _tok("1031", 620, 670, 160, 190),
        _tok("40", 685, 725, 160, 190),
    ]
    items_m = OCREngine._parse_table_from_tokens(tokens_merge)
    assert len(items_m) == 1
    assert items_m[0].line_total == Decimal("1031.40")

    # 10 * 360 * 0.75 = 2700 -> "2700 25" keeps 2700 (does NOT merge into 2700.25)
    tokens_nomerge = [
        _tok("Item", 50, 250, 100, 130),
        _tok("Qty", 280, 350, 100, 130),
        _tok("Price", 380, 470, 100, 130),
        _tok("Disc", 500, 580, 100, 130),
        _tok("Total", 610, 750, 100, 130),
        _tok("TestItem", 50, 250, 160, 190),
        _tok("10", 290, 340, 160, 190),
        _tok("360.00", 390, 460, 160, 190),
        _tok("25", 510, 560, 160, 190),
        _tok("2700", 620, 670, 160, 190),
        _tok("25", 685, 725, 160, 190),
    ]
    items_nm = OCREngine._parse_table_from_tokens(tokens_nomerge)
    assert len(items_nm) == 1
    assert items_nm[0].line_total == Decimal("2700")


def test_combined_batch_expiry_no_false_type_mismatch():
    tokens = [
        _tok("الصنف", 750, 950, 100, 130),
        _tok("التشغيلة والصلاحية", 520, 720, 100, 130),
        _tok("الكمية", 400, 490, 100, 130),
        _tok("السعر", 260, 370, 100, 130),
        _tok("الاجمالي", 80, 220, 100, 130),
        _tok("اوميجا فيت", 750, 950, 160, 190),
        _tok("2611", 630, 690, 160, 190),
        _tok("01/05/2028", 530, 620, 160, 190),
        _tok("25", 420, 470, 160, 190),
        _tok("180.00", 270, 360, 160, 190),
        _tok("4500.00", 90, 210, 160, 190),
    ]
    tu = extract_table_rows(tokens)
    assert len(tu.rows) == 1
    assert "batch_expiry" not in tu.rows[0].cell_warnings
    assert tu.rows[0].needs_review is False

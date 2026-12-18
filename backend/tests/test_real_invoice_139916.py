"""
Regression suite for Bedaya Pharm invoice 139916 (7-point class-of-bug fixture):
1. Phantom lines excluded (exactly 1 line item, no footer/phone/supplier/name lines)
2. Quantity domain bound (888888 -> left empty & flagged, summary refused, never 128,888,760)
3. Bare numeric discount disambiguation (25 -> 25% of 725 = 181.25, net 543.75)
4. Dates & invoice number under التاريخ / رقم الفاتورة (04/11/2026 & 139916, no missing order_number warning)
5. Customer name stripped of digits/time/clerk noise -> شركه نافيجين
6. Location format Z21T / ثZ21 accepted without ^[A-Z]-\\d{1,3}-\\d{1,3}$ failure
7. Sign and balance handling (-9923.35 + 543.75 == -9379.60; never folded into invoice total)
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.services.invoice_validator import MAX_LINE_QUANTITY, apply_validation, check_balances
from app.services.ocr_engine import OCREngine, OCRToken

FIXTURES = Path(__file__).parent / "fixtures"
GT = json.loads((FIXTURES / "real_invoice_139916.json").read_text(encoding="utf-8"))
TOK_DATA = json.loads((FIXTURES / "real_tokens" / "139916_paddle_tokens.json").read_text(encoding="utf-8"))


def test_139916_noisy_paddle_tokens_no_phantom_lines_and_clean_header():
    toks = [OCRToken(**t) for t in TOK_DATA["tokens"]]
    parsed = OCREngine._parse_invoice_text(TOK_DATA["raw_text"], [t.conf for t in toks], toks)
    apply_validation(parsed)

    # 1. Exactly 1 line (no phantom footer/phone/supplier lines)
    assert len(parsed.lines) == 1
    assert parsed.lines[0].quantity != Decimal("888888")

    # 4. Invoice number 139916 detected as order_number
    assert parsed.order_number == GT["order_number"]
    assert parsed.invoice_number == GT["invoice_number"]
    assert parsed.extra_fields.get("order_number_source") == "invoice_number_as_order_number"

    # 5. Customer name stripped of 139916, كتابه, ص, 9.51:21, الكاتب
    assert parsed.customer_name == GT["customer_name"]

    # 6. Location ثZ21 / Z21T does not trigger ^[A-Z]-\d{1,3}-\d{1,3}$ failure
    assert not any("^[A-Z]-\\d{1,3}-\\d{1,3}$" in w for w in (parsed.validation_warnings or []))


def test_139916_quantity_out_of_range_blocks_128888760_and_refuses_summary():
    # Simulate a token set where 888888 sits inside the qty column
    toks = [
        OCRToken("الاجمالى", 72, 160, 674, 713, 694, 92.0, 1),
        OCRToken("الخصم", 165, 231, 668, 711, 690, 93.0, 1),
        OCRToken("السعر", 232, 298, 668, 711, 690, 93.0, 1),
        OCRToken("الكميه", 407, 459, 681, 706, 694, 88.0, 1),
        OCRToken("الصنف", 700, 768, 679, 713, 696, 88.0, 1),
        OCRToken("الموقع", 999, 1051, 685, 710, 698, 99.0, 1),
        OCRToken("543.75", 92, 179, 712, 751, 732, 90.0, 1),
        OCRToken("25", 175, 215, 725, 750, 738, 90.0, 1),
        OCRToken("145", 246, 287, 725, 750, 738, 90.0, 1),
        OCRToken("888888", 410, 455, 725, 750, 738, 90.0, 1),
        OCRToken("تريبسيزيم اقراص باكو 25", 651, 769, 729, 767, 748, 88.0, 1),
        OCRToken("Z21T", 995, 1059, 735, 758, 746, 90.0, 1),
    ]
    raw_text = "الفاتورة 543.75\nالسابق -9923.35\nاجمالى الحساب -9379.6"
    parsed = OCREngine._parse_invoice_text(raw_text, [90.0] * len(toks), toks)
    apply_validation(parsed)

    assert len(parsed.lines) == 1
    ln = parsed.lines[0]
    assert ln.quantity is None
    assert ln.line_subtotal is None
    assert ln.extra_fields.get("quantity_out_of_range") is True
    assert ln.extra_fields.get("raw_quantity") == "888888"
    assert MAX_LINE_QUANTITY == Decimal("100000")
    assert parsed.extra_fields.get("totals_reconciled") is False
    assert any("out of domain bounds" in e for e in parsed.validation_errors)
    assert any("summary totals refused" in e for e in parsed.validation_errors)


def test_139916_full_printed_fixture_reconciles_100_percent():
    # Clean printed tokens from Bedaya Pharm invoice 139916
    toks = [
        OCRToken("التاريخ", 240, 314, 521, 562, 542, 95.0, 1),
        OCRToken("04/11/2026", 66, 215, 518, 559, 538, 95.0, 1),
        OCRToken("رقم الفاتورة", 1010, 1110, 531, 567, 549, 95.0, 1),
        OCRToken("139916", 866, 997, 531, 567, 549, 95.0, 1),
        OCRToken("العميل", 1013, 1082, 560, 588, 574, 99.0, 1),
        OCRToken("شركه نافيجين", 830, 993, 562, 601, 581, 96.0, 1),
        OCRToken("الاجمالى", 72, 160, 674, 713, 694, 95.0, 1),
        OCRToken("الخصم", 165, 225, 668, 711, 690, 95.0, 1),
        OCRToken("السعر", 232, 298, 668, 711, 690, 95.0, 1),
        OCRToken("الكميه", 407, 459, 681, 706, 694, 95.0, 1),
        OCRToken("الصنف", 700, 768, 679, 713, 696, 95.0, 1),
        OCRToken("الموقع", 999, 1051, 685, 710, 698, 99.0, 1),
        OCRToken("543.75", 92, 179, 712, 751, 732, 95.0, 1),
        OCRToken("25", 175, 215, 725, 750, 738, 95.0, 1),
        OCRToken("145", 246, 287, 725, 750, 738, 95.0, 1),
        OCRToken("5", 415, 450, 725, 750, 738, 95.0, 1),
        OCRToken("تريبسيزيم اقراص باكو 25", 651, 769, 729, 767, 748, 95.0, 1),
        OCRToken("Z21T", 995, 1059, 735, 758, 746, 95.0, 1),
    ]
    raw_text = (
        "بدايه فارم لتجارة الادوية\n"
        "التاريخ 04/11/2026\n"
        "رقم الفاتورة 139916\n"
        "العميل شركه 139916 نافيجين كتابه ص 9.51:21 الكاتب\n"
        "الموقع الصنف الكميه السعر الخصم الاجمالى\n"
        "Z21T تريبسيزيم اقراص باكو 25 5 145 25 543.75\n"
        "الفاتورة 543.75 عدد الاصناف 1\n"
        "السابق -9923.35 الجمهور 725 للشكاوى 01090836139 اجمالى الحساب -9379.6\n"
        "شركه نافيجين\n"
        "مورد مورد\n"
    )
    parsed = OCREngine._parse_invoice_text(raw_text, [95.0] * len(toks), toks)
    apply_validation(parsed)

    assert len(parsed.lines) == 1
    ln = parsed.lines[0]
    assert ln.quantity == Decimal("5")
    assert ln.unit_price == Decimal("145.00")
    assert ln.discount_type == "percentage"
    assert ln.discount_percent == Decimal("25")
    assert ln.discount == Decimal("181.25")
    assert ln.line_subtotal == Decimal("725.00")
    assert ln.line_total == Decimal("543.75")
    assert ln.location == "Z21T"

    assert parsed.order_number == "139916"
    assert parsed.invoice_number == "139916"
    assert parsed.supply_date == date(2026, 11, 4)
    assert parsed.customer_name == "شركه نافيجين"
    assert parsed.total_amount == Decimal("543.75")
    assert parsed.previous_account_balance == Decimal("-9923.35")
    assert parsed.current_account_balance == Decimal("-9379.60")
    assert parsed.extra_fields.get("totals_reconciled") is True
    assert parsed.extra_fields.get("balance_reconciled") is True
    assert parsed.validation_errors == []

    bal = check_balances(SimpleNamespace(
        previous_account_balance=parsed.previous_account_balance,
        current_account_balance=parsed.current_account_balance,
        total_amount=parsed.total_amount,
    ))
    assert bal["ok"] is True

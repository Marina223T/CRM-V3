"""Regression tests for order_number & whatsapp extraction on DOC-20261214-6CC03C73 and DOC-20261214-15B5FABC."""

from app.services.ocr_engine import OCREngine, OCRToken


def _tok(text: str, bbox: list[float], conf: float = 90.0) -> OCRToken:
    x1, y1, x2, y2 = bbox
    return OCRToken(
        text=text,
        x_min=x1,
        x_max=x2,
        y_min=y1,
        y_max=y2,
        y_mid=(y1 + y2) / 2.0,
        conf=conf,
        page=1,
    )


def test_6cc03c73_rejects_low_confidence_order_number_and_normalizes_whatsapp():
    """DOC-20261214-6CC03C73: '1494' at 66.85 conf is rejected (null + review flag); ':واتس 1221895965' -> '01221895965'."""
    tokens = [
        _tok("الاندلس", [351.0, 107.0, 465.0, 160.0], 92.95),
        _tok("مخزن", [469.0, 119.0, 554.0, 159.0], 99.82),
        _tok("شراء", [860.0, 114.0, 990.0, 180.0], 98.75),
        _tok("طلب", [994.0, 114.0, 1100.0, 187.0], 96.52),
        _tok("1494", [1392.0, 187.0, 1496.0, 225.0], 66.85),
        _tok(" :الطنب", [1750.0, 184.0, 1862.0, 231.0], 84.93),
        _tok("رقم", [1858.0, 184.0, 1912.0, 233.0], 96.79),
        _tok(":الفاتورة", [679.0, 218.0, 810.0, 265.0], 89.22),
        _tok("تاريخ", [817.0, 220.0, 898.0, 271.0], 93.42),
        _tok("3855", [1554.0, 252.0, 1648.0, 290.0], 88.7),
        _tok(" :اتوريد", [1700.0, 252.0, 1827.0, 299.0], 76.6),
        _tok("شركة", [1827.0, 246.0, 1915.0, 303.0], 98.98),
        _tok("1221895965", [383.0, 335.0, 644.0, 382.0], 86.32),
        _tok(" :واتس", [773.0, 346.0, 885.0, 392.0], 77.97),
    ]
    raw_text = (
        "طلب شراء مخزن الاندلس\n"
        "رقم  :الطنب 1494\n"
        "شركة  :اتوريد 3855 نافيجين  فارتح(تحصل يوم ٢١ تاريخ :الفاتورة\n"
        ":الموظف محمود الزفتاوى\n"
        "تاريخ التوريد 08/11/2026  :واتس 1221895965\n"
    )
    parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=[88.0], tokens=tokens)
    assert parsed.order_number is None
    assert parsed.extra_fields.get("needs_review") is True
    flag = parsed.extra_fields.get("order_number_review_flag")
    assert flag is not None
    assert flag["rejected_text"] == "1494"
    assert flag["confidence"] == 66.85
    assert parsed.whatsapp == "01221895965"


def test_15b5fabc_rejects_truncated_order_number_and_keeps_whatsapp_empty():
    """DOC-20261214-15B5FABC: '1' at 58.02 conf is rejected (null + review flag); time '516:03' never fills whatsapp."""
    tokens = [
        _tok("16:19م", [64.0, 410.0, 172.0, 444.0], 67.2),
        _tok("الخليل", [744.0, 431.0, 828.0, 478.0], 99.65),
        _tok("مخزن", [829.0, 440.0, 910.0, 479.0], 91.1),
        _tok("رقم فاتتة المشتريات", [490.0, 554.0, 660.0, 583.0], 91.22),
        _tok("1", [744.0, 560.0, 807.0, 583.0], 58.02),
        _tok("طلب شاء رقم", [912.0, 554.0, 1028.0, 588.0], 93.17),
        _tok("4091", [569.0, 592.0, 616.0, 615.0], 80.08),
        _tok("شركة نافيجينفارم", [740.0, 593.0, 855.0, 623.0], 85.3),
        _tok("516:03", [600.0, 631.0, 687.0, 654.0], 86.68),
        _tok("26/10/202", [821.0, 635.0, 914.0, 656.0], 83.85),
        _tok("التاريخ", [983.0, 630.0, 1043.0, 665.0], 97.4),
    ]
    raw_text = (
        "مخزن الخليل\n"
        "طلب شاء رقم 1 رقم فاتتة المشتريات\n"
        "الاسم شركة نافيجينفارم 4091 الكاتب ثوز ضبد الرحصرن\n"
        "516:03 26/10/202 التاريخ\n"
    )
    parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=[84.0], tokens=tokens)
    assert parsed.order_number is None
    assert parsed.extra_fields.get("needs_review") is True
    flag = parsed.extra_fields.get("order_number_review_flag")
    assert flag is not None
    assert flag["rejected_text"] == "1"
    assert flag["confidence"] == 58.02
    assert parsed.whatsapp is None


def test_reordered_order_number_labels_and_text_fallback():
    """'طلب شراء رقم 19729', 'رقم الطلب 1494', and 'رقم الفاتورة 8821' all extract order_number."""
    p1 = OCREngine._parse_invoice_text(
        "مخزن الخليل\nطلب شراء رقم 19729\nواتس 05:16:03 م\n",
        token_confidences=[90.0],
        tokens=[
            _tok("19729", [720.0, 555.0, 810.0, 585.0]),
            _tok("طلب شراء رقم", [910.0, 554.0, 1030.0, 588.0]),
            _tok("05:16:03", [600.0, 631.0, 687.0, 654.0]),
            _tok("واتس", [700.0, 631.0, 760.0, 654.0]),
        ],
    )
    assert p1.order_number == "19729"
    assert p1.whatsapp is None

    p2 = OCREngine._parse_invoice_text("رقم الفاتورة: 8821\n", token_confidences=[90.0])
    assert p2.order_number == "8821"


def test_consensus_disagreement_clears_money_fields_and_blocks_approve(monkeypatch):
    """When primary & secondary consensus disagree on any money field, clear it to None and flag both candidates."""
    from decimal import Decimal
    import numpy as np
    from app.services import ocr_patches

    raw_text = (
        "اجمالى الفاتورة 200\n"
        "ضريبة 25.00\n"
        "الحساب السابق 500.00\n"
        "الحساب الحالي 700.00\n"
    )
    tokens = [
        _tok("اجمالى الفاتورة", [647.0, 814.0, 764.0, 848.0], 91.58),
        _tok("200", [484.0, 825.0, 525.0, 842.0], 81.28),
        _tok("ضريبة", [647.0, 860.0, 764.0, 888.0], 90.0),
        _tok("الحساب السابق", [647.0, 900.0, 764.0, 928.0], 90.0),
        _tok("الحساب الحالي", [647.0, 940.0, 764.0, 968.0], 90.0),
    ]
    parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=[88.0], tokens=tokens)
    parsed.total_amount = Decimal("200.00")
    parsed.tax_amount = Decimal("25.00")
    parsed.previous_account_balance = Decimal("500.00")
    parsed.current_account_balance = Decimal("700.00")
    parsed.field_confidences["total_amount"] = 81.28
    parsed.field_confidences["tax_amount"] = 84.0
    parsed.field_confidences["previous_account_balance"] = 86.0
    parsed.field_confidences["current_account_balance"] = 85.0
    parsed.extra_fields["totals_reconciled"] = False
    parsed.extra_fields["balance_reconciled"] = False
    parsed.extra_fields["low_confidence_critical_fields"] = ["tax_amount"]

    monkeypatch.setattr(OCREngine, "_get_easyocr_reader", classmethod(lambda cls: object()))
    monkeypatch.setattr(
        ocr_patches,
        "batched_recognize_crops",
        lambda reader, crops, cv2_mod, allowlist=None, scale=3: {
            "total_amount": ("2700.00", 0.91),
            "tax_amount": ("35.00", 0.88),
            "previous_account_balance": ("600.00", 0.87),
            "current_account_balance": ("950.00", 0.89),
        } if allowlist and "0123456789" in allowlist else {},
    )

    rgb = np.zeros((1000, 1000, 3), dtype=np.uint8)
    OCREngine._apply_targeted_rereads(parsed, rgb, tokens)

    assert parsed.total_amount is None
    assert parsed.tax_amount is None
    assert parsed.previous_account_balance is None
    assert parsed.current_account_balance is None
    assert parsed.extra_fields.get("needs_review") is True
    assert parsed.extra_fields.get("consensus_disagreed") is True

    flags = parsed.extra_fields.get("money_disagreement_flags") or {}
    assert set(flags.keys()) == {
        "total_amount",
        "tax_amount",
        "previous_account_balance",
        "current_account_balance",
    }
    assert flags["total_amount"]["primary"] == "200.00"
    assert flags["total_amount"]["primary_confidence"] == 81.28
    assert flags["total_amount"]["secondary"] == "2700.00"
    assert flags["total_amount"]["secondary_confidence"] == 91.0
    assert flags["tax_amount"]["primary"] == "25.00"
    assert flags["tax_amount"]["secondary"] == "35.00"
    assert flags["previous_account_balance"]["primary"] == "500.00"
    assert flags["previous_account_balance"]["secondary"] == "600.00"
    assert flags["current_account_balance"]["primary"] == "700.00"
    assert flags["current_account_balance"]["secondary"] == "950.00"


def test_type_error_inside_balance_check_surfaces(monkeypatch):
    """A TypeError inside check_balances during _apply_targeted_rereads must surface, not be swallowed."""
    from decimal import Decimal
    import numpy as np
    import pytest
    from app.services import invoice_validator, ocr_patches

    tokens = [_tok("الحساب السابق", [647.0, 900.0, 764.0, 928.0], 90.0)]
    parsed = OCREngine._parse_invoice_text("الحساب السابق 500.00\n", token_confidences=[88.0], tokens=tokens)
    parsed.previous_account_balance = Decimal("500.00")
    parsed.extra_fields["balance_reconciled"] = False

    monkeypatch.setattr(OCREngine, "_get_easyocr_reader", classmethod(lambda cls: object()))
    monkeypatch.setattr(
        ocr_patches,
        "batched_recognize_crops",
        lambda reader, crops, cv2_mod, allowlist=None, scale=3: {
            "previous_account_balance": ("600.00", 0.87),
        } if allowlist and "0123456789" in allowlist else {},
    )

    def _boom(*args, **kwargs):
        raise TypeError("check_balances() intentional test TypeError")

    monkeypatch.setattr(invoice_validator, "check_balances", _boom)

    rgb = np.zeros((1000, 1000, 3), dtype=np.uint8)
    with pytest.raises(TypeError, match="check_balances\\(\\) intentional test TypeError"):
        OCREngine._apply_targeted_rereads(parsed, rgb, tokens)

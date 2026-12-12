from decimal import Decimal as D
from types import SimpleNamespace as NS

from app.services.invoice_validator import apply_validation, check_line, totals_reconcile


def line(n, q, p, tot, disc="0", tax="0", conf=90):
    return NS(
        line_number=n, quantity=D(q), unit_price=D(p), line_total=D(tot),
        discount=D(disc), tax_amount=D(tax), line_subtotal=D(q) * D(p),
        confidence=D(conf), extra_fields={}, expiry_date=None,
    )


def inv(lines, total, **kw):
    base = dict(
        lines=lines, total_amount=D(total), subtotal=None, discount_total=None,
        tax_amount=None, additional_charges=None, field_confidences={"total_amount": 90.0},
        overall_confidence=D("85"), extra_fields={},
    )
    base.update(kw)
    return NS(**base)


def test_good_invoice_reconciles():
    d = apply_validation(inv([line(1, "2", "50.00", "100.00"), line(2, "1", "30.00", "27.00", disc="3")], "127.00"))
    assert d.validation_errors == []
    assert d.extra_fields["totals_reconciled"] is True
    assert d.extra_fields["needs_review"] is False


def test_wrong_digit_in_line_total_is_caught():
    # OCR read 100.00 as 160.00 -> line math fails AND grand total fails
    d = apply_validation(inv([line(1, "2", "50.00", "160.00"), line(2, "1", "30.00", "30.00")], "130.00"))
    assert any("line 1" in e for e in d.validation_errors)
    assert d.extra_fields["needs_review"] is True
    assert float(d.overall_confidence) <= 69.0


def test_header_tax_and_discount_recipe():
    lines = [line(1, "10", "10.00", "100.00")]
    d = inv(lines, "109.00", tax_amount=D("14.00"), discount_total=D("5.00"))
    r = totals_reconcile(d)
    assert r["ok"] and r["recipe"] == "sum_lines +tax -discount"


def test_missing_fields_row_flagged():
    l = line(1, "1", "1", "1")
    l.extra_fields = {"missing_fields": ["unit_price"]}
    assert check_line(l)


# ───────── real invoice 28731 (Navigen -> Grand): discount is a PERCENT ─────────
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "real_invoice_28731.json"


def _real_invoice(total="10800.00", line_total="10800", cur="46773.75"):
    gt = json.loads(FIXTURE.read_text(encoding="utf-8"))
    h, l = gt["header"], gt["lines"][0]
    ln = NS(
        line_number=1, quantity=D(l["quantity"]), unit_price=D(l["unit_price"]),
        line_total=D(line_total), discount=D(l["discount_percent"]), tax_amount=D("0"),
        line_subtotal=D("14400"), confidence=D("92"), extra_fields={}, expiry_date=None,
    )
    return inv(
        [ln], total, tax_amount=D(h["tax_amount"]),
        previous_account_balance=D(h["previous_account_balance"]),
        current_account_balance=D(cur),
    )


def test_real_invoice_percent_discount_reconciles():
    d = apply_validation(_real_invoice())
    assert d.validation_errors == []
    assert d.extra_fields["totals_reconciled"] is True
    assert d.extra_fields["balance_reconciled"] is True
    assert d.lines[0].extra_fields["discount_interpreted_as"] == "percent"
    assert d.extra_fields["needs_review"] is False


def test_real_invoice_misread_total_is_flagged():
    # 10800 misread as 10300 on both the line and the grand total
    d = apply_validation(_real_invoice(total="10300.00", line_total="10300"))
    assert d.validation_errors
    assert d.extra_fields["needs_review"] is True


def test_real_invoice_comma_decimal_misparse_raises_balance_warning():
    # '٣٥٩٧٣,٧٥' wrongly parsed as 3597375 (comma treated as thousands separator)
    inv_ = _real_invoice()
    inv_.previous_account_balance = D("3597375")
    d = apply_validation(inv_)
    assert any("balances inconsistent" in w for w in d.validation_warnings)
    assert d.extra_fields["balance_reconciled"] is False

"""Focused unit tests for OCR discount parsing, financial reconciliation, structured validation,
duplicate grouping, optional employee warnings, and Sale vs Purchase warehouse rules."""

from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.schemas.ocr_document import InvoiceDocumentLineUpdate
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService


def _make_line(
    line_number: int,
    qty: Decimal,
    unit_price: Decimal,
    discount_value: Decimal | None,
    discount_type: str | None,
    line_total: Decimal | None,
    *,
    discount: Decimal | None = None,
    tax_amount: Decimal | None = None,
    matched_product_id: uuid.UUID | None = None,
    batch_number: str | None = None,
    extra_fields: dict | None = None,
):
    return SimpleNamespace(
        id=uuid.uuid4(),
        line_number=line_number,
        product_name=f"Product {line_number}",
        description=f"Product {line_number}",
        quantity=qty,
        unit_price=unit_price,
        discount=discount,
        discount_value=discount_value,
        discount_type=discount_type,
        discount_percent=discount_value if discount_type == "percentage" else None,
        tax_amount=tax_amount,
        line_total=line_total,
        matched_product_id=matched_product_id or uuid.uuid4(),
        batch_number=batch_number,
        extra_fields=extra_fields or {},
    )


def _make_doc(
    *,
    direction: str = "sale",
    source_warehouse_id: uuid.UUID | None = None,
    distributor_id: uuid.UUID | None = None,
    distributor_warehouse_id: uuid.UUID | None = None,
    hco_id: uuid.UUID | None = None,
    subtotal: Decimal | None = Decimal("1620.00"),
    discount_total: Decimal | None = None,
    tax_amount: Decimal | None = Decimal("226.80"),
    total_amount: Decimal | None = Decimal("1846.80"),
    employee_name: str | None = "محمود لسمير",
    employee_id: uuid.UUID | None = None,
    validation_errors: list[str] | None = None,
    lines: list | None = None,
):
    return SimpleNamespace(
        id=uuid.uuid4(),
        document_number="DOC-TEST-001",
        status="needs_review",
        posted_at=None,
        direction=direction,
        order_number=None,
        extracted_invoice_number=None,
        supply_date=None,
        extracted_invoice_date=None,
        file_hash="hash-test-001",
        currency="EGP",
        previous_account_balance=None,
        current_account_balance=None,
        source_warehouse_id=source_warehouse_id,
        distributor_id=distributor_id,
        distributor_warehouse_id=distributor_warehouse_id,
        hco_id=hco_id,
        subtotal=subtotal,
        discount_total=discount_total,
        tax_amount=tax_amount,
        additional_charges=None,
        total_amount=total_amount,
        employee_name=employee_name,
        employee_id=employee_id,
        overall_confidence=Decimal("69.00"),
        extra_fields={"vat_inclusive_lines": True},
        validation_errors=validation_errors or [],
        lines=lines or [],
        created_draft_invoice_id=None,
    )


def _mock_db():
    from app.models.ocr_document import InvoiceDocument as OcrDocModel
    db = MagicMock()
    def _query_side_effect(model):
        q = MagicMock()
        if model is OcrDocModel:
            q.filter.return_value.first.return_value = None
        else:
            q.filter.return_value.first.return_value = SimpleNamespace(
                is_active=True,
                hco_type="pharmacy",
            )
        return q
    db.query.side_effect = _query_side_effect
    return db


def test_percentage_discount_parsing_and_calculation():
    # Pydantic accepts explicit percentage string and sets discount_type='percentage'
    upd = InvoiceDocumentLineUpdate(discount_value="5.00%")
    assert upd.discount_type == "percentage"
    assert upd.discount_value == Decimal("5.00")

    line = _make_line(
        2,
        Decimal("40"),
        Decimal("12.50"),
        Decimal("5.00"),
        "percentage",
        Decimal("475.00"),
        discount=Decimal("5.00"),  # intentionally stale monetary value must be ignored when discount_type='percentage'
    )
    calc = DocumentValidationService.compute_line_financials(line)
    assert calc["gross"] == Decimal("500.00")
    assert calc["discount_amount"] == Decimal("25.00")
    assert calc["expected_net"] == Decimal("475.00")
    assert calc["expected_total"] == Decimal("475.00")
    assert calc["difference"] == Decimal("0.00")


def test_fixed_egp_discount_parsing_and_calculation():
    line1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("700.00"))
    line3 = _make_line(3, Decimal("24"), Decimal("18.00"), Decimal("12.00"), "fixed", Decimal("420.00"))

    c1 = DocumentValidationService.compute_line_financials(line1)
    c3 = DocumentValidationService.compute_line_financials(line3)
    assert c1["gross"] == Decimal("750.00")
    assert c1["discount_amount"] == Decimal("50.00")
    assert c1["expected_total"] == Decimal("700.00")
    assert c1["difference"] == Decimal("0.00")

    assert c3["gross"] == Decimal("432.00")
    assert c3["discount_amount"] == Decimal("12.00")
    assert c3["expected_total"] == Decimal("420.00")
    assert c3["difference"] == Decimal("0.00")


def test_invalid_and_ambiguous_discount_type_handling():
    # Reject percentage string when discount_type is 'fixed'
    with pytest.raises(ValidationError):
        InvoiceDocumentLineUpdate(discount_value="5%", discount_type="fixed")

    # Reject unknown discount_type
    with pytest.raises(ValidationError):
        InvoiceDocumentLineUpdate(discount_value="5", discount_type="unknown_type")

    # Reject percentage > 100
    with pytest.raises(ValidationError):
        InvoiceDocumentLineUpdate(discount_value="120", discount_type="percentage")

    # Ambiguous discount_type=None with discount_value=5 must not guess and must block approval
    ambig_line = _make_line(1, Decimal("40"), Decimal("12.50"), Decimal("5.00"), None, Decimal("475.00"))
    calc = DocumentValidationService.compute_line_financials(ambig_line)
    assert calc["discount_ambiguous"] is True
    assert calc["discount_amount"] is None

    doc = _make_doc(
        source_warehouse_id=uuid.uuid4(),
        distributor_id=uuid.uuid4(),
        lines=[ambig_line],
    )
    res = DocumentIntakeService.get_approval_validation(_mock_db(), doc)
    codes = [b["code"] for b in res["blockers"]]
    assert "ambiguous_discount_type" in codes
    assert res["can_approve"] is False


def test_financial_reconciliation_and_stale_discount_warning_cleared():
    l1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("798.00"))
    l2 = _make_line(
        2,
        Decimal("40"),
        Decimal("12.50"),
        Decimal("5.00"),
        "percentage",
        Decimal("570.00"),
        extra_fields={"cell_warnings": {"discount": "Type mismatch in discount: '.005'"}},
    )
    l3 = _make_line(3, Decimal("24"), Decimal("18.00"), Decimal("12.00"), "fixed", Decimal("478.80"))

    doc = _make_doc(lines=[l1, l2, l3])
    fin = DocumentValidationService.compute_document_financials(doc, [l1, l2, l3])
    assert fin["sum_gross"] == Decimal("1682.00")
    assert fin["sum_line_discounts"] == Decimal("87.00")
    assert fin["sum_expected_net"] == Decimal("1595.00")
    assert fin["expected_grand_from_lines"] == Decimal("1821.80")

    # validate_and_match clears stale discount cell_warning when persisted discount_type/value are valid
    DocumentValidationService._match_products = MagicMock()
    DocumentValidationService._validate_and_suggest_batches = MagicMock()
    DocumentValidationService._match_customer_account = MagicMock()
    DocumentValidationService._match_supplier_account = MagicMock()
    DocumentValidationService._match_employee = MagicMock()
    DocumentValidationService.validate_and_match(_mock_db(), doc, [l1, l2, l3])
    assert "discount" not in (l2.extra_fields.get("cell_warnings") or {})


def test_duplicate_validation_grouping_and_optional_employee_warning():
    l1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("798.00"), batch_number="B1")
    doc = _make_doc(
        source_warehouse_id=uuid.uuid4(),
        distributor_id=uuid.uuid4(),
        employee_name="محمود لسمير",
        employee_id=None,
        validation_errors=["line 1: qty*price = 750.00, discount = 50.00, tax = 0.00; none gives line_total = 798.00"],
        lines=[l1],
    )
    res = DocumentIntakeService.get_approval_validation(_mock_db(), doc)
    blocker_codes = [b["code"] for b in res["blockers"]]
    # Structured line_total_mismatch is present, legacy duplicate 'validation_error' for line 1 is suppressed
    assert "line_total_mismatch" in blocker_codes
    assert "validation_error" not in blocker_codes

    # Optional employee 'محمود لسمير' is a non-blocking warning, never a blocker
    warning_codes = [w["code"] for w in res["warnings"]]
    assert "optional_employee_unmatched" in warning_codes
    assert all(b["field"] != "employee" for b in res["blockers"])


def test_sale_vs_purchase_customer_and_warehouse_validation():
    l_ok = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("700.00"))

    # Sale without source_warehouse_id or customer -> both block
    sale_doc = _make_doc(
        direction="sale",
        source_warehouse_id=None,
        distributor_id=None,
        subtotal=Decimal("750.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("700.00"),
        lines=[l_ok],
    )
    sale_doc.extra_fields = {}
    sale_res = DocumentIntakeService.get_approval_validation(_mock_db(), sale_doc)
    sale_codes = [b["code"] for b in sale_res["blockers"]]
    assert "missing_warehouse" in sale_codes
    assert "unresolved_customer" in sale_codes
    assert "missing_batch" in sale_codes

    # Purchase without source_warehouse_id or batch -> does NOT require source_warehouse_id or sale batch
    purchase_doc = _make_doc(
        direction="purchase",
        source_warehouse_id=None,
        distributor_id=uuid.uuid4(),
        subtotal=Decimal("750.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("700.00"),
        employee_name=None,
        lines=[l_ok],
    )
    purchase_doc.extra_fields = {}
    purchase_res = DocumentIntakeService.get_approval_validation(_mock_db(), purchase_doc)
    purchase_codes = [b["code"] for b in purchase_res["blockers"]]
    assert "missing_warehouse" not in purchase_codes
    assert "missing_batch" not in purchase_codes
    assert purchase_res["can_approve"] is True


def test_vat_inclusive_lines_and_discounts_before_vat_no_double_tax():
    # Discounts applied before 14% VAT; line_total is VAT-inclusive and line.tax_amount is populated
    l1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("798.00"), tax_amount=Decimal("98.00"), batch_number="B1")
    l2 = _make_line(2, Decimal("40"), Decimal("12.50"), Decimal("0.00"), "fixed", Decimal("570.00"), tax_amount=Decimal("70.00"), batch_number="B2")
    l3 = _make_line(3, Decimal("24"), Decimal("18.00"), Decimal("12.00"), "fixed", Decimal("478.80"), tax_amount=Decimal("58.80"), batch_number="B3")

    doc = _make_doc(
        source_warehouse_id=uuid.uuid4(),
        distributor_id=uuid.uuid4(),
        subtotal=Decimal("1682.00"),
        tax_amount=Decimal("226.80"),
        total_amount=Decimal("1846.80"),
        employee_name=None,
        lines=[l1, l2, l3],
    )
    fin = DocumentValidationService.compute_document_financials(doc, [l1, l2, l3])
    assert fin["sum_gross"] == Decimal("1682.00")
    assert fin["sum_line_discounts"] == Decimal("62.00")
    assert fin["sum_expected_net"] == Decimal("1620.00")
    assert fin["sum_line_tax"] == Decimal("226.80")
    # Never applies VAT twice when both line taxes and header tax are 226.80
    assert fin["expected_grand_from_lines"] == Decimal("1846.80")

    res = DocumentIntakeService.get_approval_validation(_mock_db(), doc)
    assert res["can_approve"] is True


def test_vat_exclusive_lines_with_header_tax():
    # Line totals are pre-VAT net; VAT is added once at header level
    l1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("700.00"), tax_amount=None, batch_number="B1")
    l2 = _make_line(2, Decimal("40"), Decimal("12.50"), Decimal("5.00"), "percentage", Decimal("475.00"), tax_amount=None, batch_number="B2")
    l3 = _make_line(3, Decimal("24"), Decimal("18.00"), Decimal("12.00"), "fixed", Decimal("420.00"), tax_amount=None, batch_number="B3")

    doc = _make_doc(
        source_warehouse_id=uuid.uuid4(),
        distributor_id=uuid.uuid4(),
        subtotal=Decimal("1682.00"),
        tax_amount=Decimal("223.30"),  # 14% of 1595.00
        total_amount=Decimal("1818.30"),
        employee_name=None,
        lines=[l1, l2, l3],
    )
    doc.extra_fields = {"vat_inclusive_lines": False}
    fin = DocumentValidationService.compute_document_financials(doc, [l1, l2, l3])
    assert fin["sum_expected_net"] == Decimal("1595.00")
    assert fin["expected_grand_from_lines"] == Decimal("1818.30")

    res = DocumentIntakeService.get_approval_validation(_mock_db(), doc)
    assert res["can_approve"] is True


def test_mixed_vat_rates_and_header_vs_summed_line_tax_mismatch():
    # Line 1: 14% VAT (98.00); Line 2: 0% VAT exempt (0.00); Line 3: 5% VAT (21.00) -> sum = 119.00
    l1 = _make_line(1, Decimal("10"), Decimal("75.00"), Decimal("50.00"), "fixed", Decimal("798.00"), tax_amount=Decimal("98.00"), batch_number="B1")
    l2 = _make_line(2, Decimal("40"), Decimal("12.50"), Decimal("5.00"), "percentage", Decimal("475.00"), tax_amount=Decimal("0.00"), batch_number="B2")
    l3 = _make_line(3, Decimal("24"), Decimal("18.00"), Decimal("12.00"), "fixed", Decimal("441.00"), tax_amount=Decimal("21.00"), batch_number="B3")

    doc = _make_doc(
        source_warehouse_id=uuid.uuid4(),
        distributor_id=uuid.uuid4(),
        subtotal=Decimal("1682.00"),
        tax_amount=Decimal("119.00"),
        total_amount=Decimal("1714.00"),
        employee_name=None,
        lines=[l1, l2, l3],
    )
    fin = DocumentValidationService.compute_document_financials(doc, [l1, l2, l3])
    assert fin["sum_line_tax"] == Decimal("119.00")
    assert fin["expected_grand_from_lines"] == Decimal("1714.00")
    assert DocumentIntakeService.get_approval_validation(_mock_db(), doc)["can_approve"] is True

    # Now introduce a header tax mismatch (150.00 vs 119.00) -> must block
    doc.tax_amount = Decimal("150.00")
    bad_res = DocumentIntakeService.get_approval_validation(_mock_db(), doc)
    assert "tax_mismatch" in [b["code"] for b in bad_res["blockers"]]
    assert bad_res["can_approve"] is False


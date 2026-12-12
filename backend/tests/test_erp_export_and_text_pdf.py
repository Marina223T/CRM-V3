"""Tests for Task 6: selectable-text PDF never invokes OCR, plus CSV/XLSX ERP import."""

from __future__ import annotations

import io
import zipfile
from decimal import Decimal
from unittest.mock import patch
from xml.sax.saxutils import escape

import pymupdf as fitz

from app.services.document_intake_service import DocumentIntakeService
from app.services.ocr_engine import OCREngine


def test_text_layer_pdf_28731_layout_never_runs_ocr():
    """
    Generate a selectable-text PDF matching the 28731 invoice layout and assert
    that OCREngine.extract_document uses PyMuPDF and NEVER invokes EasyOCR/PaddleOCR.
    """
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    text_lines = [
        "فاتورة شراء",
        "Invoice No: 28731",
        "Supplier Code: 7782",
        "Supplier: شركة نافيجين",
        "Customer: مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية",
        "Date: 08/11/2026",
        "Item | Qty | Price | Discount | Total | Batch | Expiry",
        "بيفاتو مكمل غذائي 30 قرص | 40 | 360.00 | 25% | 10800.00 | 2602 | 01/09/2028",
        "Tax: 0.00",
        "Grand Total: 10800.00 EGP",
        "Previous Balance: 35973.75",
        "Current Balance: 46773.75",
    ]
    font_path = r"C:\Windows\Fonts\arial.ttf"
    y = 60
    for ln in text_lines:
        page.insert_text((40, y), ln, fontsize=11, fontname="arial", fontfile=font_path)
        y += 22
    pdf_bytes = doc.tobytes()
    doc.close()

    from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter

    with (
        patch.object(OCREngine, "_run_easyocr", side_effect=AssertionError("EasyOCR must not run on text PDF")),
        patch.object(PaddleWorkerAdapter, "run_ocr", side_effect=AssertionError("PaddleOCR must not run on text PDF")),
    ):
        res = OCREngine.extract_document(
            pdf_bytes, mime_type="application/pdf", filename="erp_28731.pdf", bypass_cache=True
        )

    assert res.engine_used == "pymupdf"
    assert res.order_number == "28731" or res.invoice_number == "28731"
    assert res.total_amount == Decimal("10800.00")


def test_csv_erp_import_maps_and_reconciles():
    csv_content = (
        "invoice_number,supplier_name,supplier_code,buyer_name,invoice_date,total_amount,tax_amount,"
        "previous_account_balance,current_account_balance,description,quantity,unit_price,discount_percent,line_total,batch_number,expiry_date,location\n"
        "28731,شركة نافيجين,7782,مخزن جراند,2026-11-08,10800.00,0.00,35973.75,46773.75,بيفاتو 30 قرص,40,360,25,10800.00,2602,2028-09-01,D-34-3\n"
    ).encode("utf-8")

    mime, _ = DocumentIntakeService.validate_file(csv_content, "erp_28731.csv", "text/csv")
    assert mime == "text/csv"

    res = OCREngine.extract_document(csv_content, mime_type=mime, filename="erp_28731.csv", bypass_cache=True)
    assert res.engine_used == "structured_csv"
    assert res.invoice_number == "28731"
    assert res.total_amount == Decimal("10800.00")
    assert res.extra_fields["totals_reconciled"] is True
    assert res.extra_fields["needs_review"] is False
    assert len(res.lines) == 1
    assert res.lines[0].discount_percent == Decimal("25.00")
    assert res.lines[0].batch_number == "2602"


def _build_minimal_xlsx(rows: list[list[str]]) -> bytes:
    buf = io.BytesIO()
    row_xml = []
    for r_idx, r in enumerate(rows, start=1):
        cells = []
        for c_idx, val in enumerate(r):
            col = chr(ord("A") + c_idx)
            cells.append(f'<c r="{col}{r_idx}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>')
        row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml)}</sheetData>'
        "</worksheet>"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
    return buf.getvalue()


def test_xlsx_erp_import_maps_and_reconciles():
    xlsx_bytes = _build_minimal_xlsx([
        [
            "invoice_number", "supplier_name", "supplier_code", "buyer_name", "invoice_date",
            "total_amount", "tax_amount", "description", "quantity", "unit_price", "discount_percent", "line_total",
        ],
        [
            "14294", "نافيجين فارم", "3855", "مخزن الاندلس", "2026-11-08",
            "8100.00", "0.00", "بيفاتو 30 قرص", "30", "360", "25", "8100",
        ],
    ])

    mime, _ = DocumentIntakeService.validate_file(
        xlsx_bytes, "erp_14294.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    res = OCREngine.extract_document(xlsx_bytes, mime_type=mime, filename="erp_14294.xlsx", bypass_cache=True)
    assert res.engine_used == "structured_xlsx"
    assert res.invoice_number == "14294"
    assert res.total_amount == Decimal("8100.00")
    assert res.extra_fields["totals_reconciled"] is True
    assert res.extra_fields["needs_review"] is False

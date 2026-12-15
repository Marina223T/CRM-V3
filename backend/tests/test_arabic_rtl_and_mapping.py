"""
Phase 2K — Regression Tests for Arabic RTL Invoice Parsing & Distinct E2E Extraction

Covers:
1. Arabic RTL header extraction (order number, supply date, order total)
2. Arabic RTL single-line extraction with 3 decimals, '^' merged tokens, Arabic-Indic numerals
3. Multiple Arabic RTL line items extracted independently
4. Three+ decimal precision preservation
5. Unparseable table rows preserved (never invented) and flagged for human review
6. End-to-end API upload on navigen_test_db with TWO distinct sanitized invoice images
   proving independent persisted results and zero financial side effects.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pymupdf
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.inventory import StockMovement
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService
from app.services.ocr_engine import OCREngine, OCRToken, clean_amount_str


def _render_html_to_png(html: str, dpi: int = 190) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_htmlbox(pymupdf.Rect(36, 36, 559, 806), html)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
    png = pix.tobytes("png")
    doc.close()
    return png


RTL_SUPPLY_ORDER_TEXT = """
طلب شراء مخزن النور
14294  رقم الطلب
08/11/2026  تاريخ التوريد
الاجمالى  خصم  السعر  الصلاحية  الكمية  الصنف
8100.000 25.000^360.000  30  بيفاتو ٣٠ قرص
اجمالى اصناف
8100  الطلب اجمالى
"""

RTL_MULTI_ITEM_TEXT = """
20642  رقم الطلب
26/10/2026  تاريخ التوريد
الاجمالي  خصم  السعر  الكمية  الصنف
2700.000  25.000  360.000  10  دواء أ ١٠ اقراص
1155.000  30.000  165.000  10  دواء ب ١٠ كبسولات
اجمالي الطلب  3855.000
"""

RTL_UNPARSEABLE_ROW_TEXT = """
الاجمالي  خصم  السعر  الكمية  الصنف
8100.000  25.000  360.000  30  دواء صالح
صف غير واضح بدون ارقام كافية
اجمالي الطلب  8100.000
"""

SANITIZED_ARABIC_HTML = """
<div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 13px; color: #111;">
  <h2>طلب شراء</h2>
  <p><b>رقم الفاتورة:</b> FAT-RTL-5501</p>
  <p><b>تاريخ الفاتورة:</b> 2026-11-08</p>
  <p><b>المورد:</b> شركة الأفق للأدوية</p>
  <p><b>العميل:</b> صيدلية الشفاء</p>
  <hr/>
  <table style="width:100%; border-collapse:collapse; text-align:right;" cellpadding="6">
    <tr>
      <th>الصنف</th>
      <th>الكمية</th>
      <th>السعر</th>
      <th>الإجمالي</th>
    </tr>
    <tr>
      <td>بنادول إكسترا 500</td>
      <td>30</td>
      <td>360.00</td>
      <td>10800.00</td>
    </tr>
  </table>
  <hr/>
  <p><b>الإجمالي:</b> 10800.00</p>
</div>
"""

SANITIZED_ENGLISH_HTML = """
<div style="font-family: Arial, sans-serif; font-size: 12px; color: #111;">
  <h2>COMMERCIAL INVOICE</h2>
  <p><b>Invoice Number:</b> INV-ENG-9920</p>
  <p><b>Invoice Date:</b> 2026-12-03</p>
  <p><b>Due Date:</b> 2027-01-03</p>
  <p><b>Seller:</b> Nile Med Distribution</p>
  <p><b>Buyer:</b> Delta Care Clinic</p>
  <hr/>
  <table style="width:100%; border-collapse:collapse; text-align:left;" cellpadding="8">
    <tr>
      <th style="width:40%;">Description</th>
      <th style="width:15%;">Quantity</th>
      <th style="width:20%;">Unit Price</th>
      <th style="width:25%;">Line Total</th>
    </tr>
    <tr>
      <td>Amoxicillin 500mg</td>
      <td>12</td>
      <td>25.00</td>
      <td>300.00</td>
    </tr>
    <tr>
      <td>Ibuprofen 400mg</td>
      <td>8</td>
      <td>15.00</td>
      <td>120.00</td>
    </tr>
  </table>
  <hr/>
  <p><b>Subtotal:</b> 420.00 EGP</p>
  <p><b>Grand Total:</b> 420.00 EGP</p>
</div>
"""


class TestArabicRTLAndMapping:
    def test_01_three_decimal_preservation(self):
        assert clean_amount_str("360.000") == Decimal("360.00")
        assert clean_amount_str("12.345") == Decimal("12.345")
        assert clean_amount_str("٨١٠٠٫٠٠٠") == Decimal("8100.00")

    def test_02_arabic_rtl_header_and_merged_caret_line_parsing(self):
        parsed = OCREngine._parse_invoice_text(RTL_SUPPLY_ORDER_TEXT)
        assert parsed.purchase_order_ref == "14294"
        assert parsed.invoice_date == date(2026, 11, 8)
        assert parsed.total_amount == Decimal("8100.00")
        assert parsed.raw_text == RTL_SUPPLY_ORDER_TEXT
        assert len(parsed.lines) == 1

        line = parsed.lines[0]
        assert "بيفاتو" in line.description
        assert line.quantity == Decimal("30")
        assert line.unit_price == Decimal("360.00")
        assert line.discount_percent == Decimal("25.00")
        assert line.discount == Decimal("2700.00")
        assert line.line_total == Decimal("8100.00")

    def test_03_multiple_arabic_rtl_lines_extracted_independently(self):
        parsed = OCREngine._parse_invoice_text(RTL_MULTI_ITEM_TEXT)
        assert parsed.purchase_order_ref == "20642"
        assert parsed.invoice_date == date(2026, 10, 26)
        assert parsed.total_amount == Decimal("3855.00")
        assert len(parsed.lines) == 2

        l1, l2 = parsed.lines
        assert l1.quantity == Decimal("10")
        assert l1.unit_price == Decimal("360.00")
        assert l1.discount_percent == Decimal("25.00")
        assert l1.line_total == Decimal("2700.00")

        assert l2.quantity == Decimal("10")
        assert l2.unit_price == Decimal("165.00")
        assert l2.discount_percent == Decimal("30.00")
        assert l2.line_total == Decimal("1155.00")

    def test_04_unparseable_table_row_preserved_and_flagged(self):
        parsed = OCREngine._parse_invoice_text(RTL_UNPARSEABLE_ROW_TEXT)
        assert len(parsed.lines) == 2
        bad = parsed.lines[1]
        assert "صف غير واضح" in bad.description
        assert bad.quantity is None
        assert bad.unit_price is None
        assert bad.line_total is None
        assert bad.confidence <= Decimal("40.00")

        db = SessionLocal()
        try:
            doc_stub = InvoiceDocument(
                id=uuid.uuid4(),
                document_number="DOC-RTL-FLAG",
                file_path="/tmp/rtl.png",
                original_filename="rtl.png",
                file_size_bytes=100,
                file_hash=uuid.uuid4().hex,
                mime_type="image/png",
                currency="EGP",
                total_amount=parsed.total_amount,
                submitted_by_id=uuid.uuid4(),
            )
            line_models = [
                InvoiceDocumentLine(
                    line_number=it.line_number,
                    description=it.description,
                    quantity=it.quantity,
                    unit_price=it.unit_price,
                    discount=it.discount,
                    line_total=it.line_total,
                )
                for it in parsed.lines
            ]
            _, warnings = DocumentValidationService.validate_and_match(db, doc_stub, line_models)
            assert any("Incomplete numeric fields" in w for w in warnings)
        finally:
            db.close()

    def test_05_two_distinct_uploads_produce_independent_api_results(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
            if not user:
                uid = uuid.uuid4().hex[:8]
                user = User(
                    email=f"ocr_rtl_{uid}@navigen.com",
                    password_hash=hash_password("TestPass123!"),
                    full_name="OCR RTL Admin",
                    role="admin",
                    is_active=True,
                    is_email_verified=True,
                    approval_status="approved",
                )
                db.add(user)
                db.commit()
                db.refresh(user)

            inv_before = db.query(Invoice).count()
            cr_before = db.query(CashReceipt).count()
            mov_before = db.query(StockMovement).count()

            import io
            from PIL import Image, PngImagePlugin

            def _tag_png(raw_png: bytes) -> bytes:
                im = Image.open(io.BytesIO(raw_png))
                info = PngImagePlugin.PngInfo()
                info.add_text("run_id", uuid.uuid4().hex)
                out = io.BytesIO()
                im.save(out, format="PNG", pnginfo=info)
                return out.getvalue()

            png_ar = _tag_png(_render_html_to_png(SANITIZED_ARABIC_HTML, dpi=190))
            png_en = _tag_png(_render_html_to_png(SANITIZED_ENGLISH_HTML, dpi=190))

            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            r_ar = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("sanitized_arabic.png", png_ar, "image/png")},
            )
            assert r_ar.status_code == 201, r_ar.text
            id_ar = r_ar.json()["id"]

            r_en = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("sanitized_english.png", png_en, "image/png")},
            )
            assert r_en.status_code == 201, r_en.text
            id_en = r_en.json()["id"]

            assert id_ar != id_en

            d_ar = client.get(f"/api/v1/ocr/documents/{id_ar}").json()
            d_en = client.get(f"/api/v1/ocr/documents/{id_en}").json()

            # Completely independent extracted results
            assert d_ar["extracted_invoice_number"] != d_en["extracted_invoice_number"]
            assert d_ar["extracted_invoice_date"] == "2026-11-08"
            assert d_en["extracted_invoice_date"] == "2026-12-03"
            assert d_ar["supplier_name"] == "Navigen Pharm"
            assert d_en["supplier_name"] == "Navigen Pharm"
            assert d_ar["extra_fields"].get("detected_seller_name") != d_en["extra_fields"].get("detected_seller_name")
            assert Decimal(str(d_ar["total_amount"])) == Decimal("10800.00")
            assert Decimal(str(d_en["total_amount"])) == Decimal("420.00")
            assert len(d_ar["lines"]) >= 1
            assert len(d_en["lines"]) == 2
            assert d_ar["raw_text"] != d_en["raw_text"]

            # Never approve or create financial records
            assert db.query(Invoice).count() == inv_before
            assert db.query(CashReceipt).count() == cr_before
            assert db.query(StockMovement).count() == mov_before
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_06_coordinate_based_arabic_po_and_merged_caret_row_extraction(self):
        """
        Regression test matching the real Arabic Purchase Order failure pattern:
        - PO reference ('14294') separated from invoice_number (remains None)
        - Noisy EasyOCR Arabic supplier label ('ئىركة الترربد') -> extracts supplier
        - Buyer warehouse header ('مخزن الاندلس') -> extracts buyer without confusing employee
        - Table coordinate tokens split merged '25.000^ 360.000' into discount (25%) and price (360.000)
        - Preserves 3-decimal representations and reconciles 30 * 360 * (1 - 0.25) = 8100.000
        """
        tokens = [
            OCRToken("مخزن الاندلس", 250.0, 407.0, 92.0, 132.0, 112.0, 93.0),
            OCRToken("طلب شراء", 628.0, 820.0, 81.0, 143.0, 112.0, 47.0),
            OCRToken("14294", 1029.0, 1115.0, 129.0, 165.0, 147.0, 100.0),
            OCRToken("رقم الطلب", 1318.0, 1428.0, 122.0, 161.0, 141.5, 94.0),
            OCRToken("تاربخ الفاتورة", 509.0, 667.0, 165.0, 208.0, 186.5, 58.0),
            OCRToken("3855 شركة الدواء ( تحصيل يوم 21", 862.0, 1223.0, 180.0, 220.0, 200.0, 72.0),
            OCRToken("ئىركة الترربد", 1285.0, 1429.0, 170.0, 212.0, 191.0, 84.0),
            OCRToken("08/11/2026", 963.0, 1113.0, 229.0, 265.0, 247.0, 88.0),
            OCRToken("تاريخ التوريد", 1288.0, 1429.0, 222.0, 264.0, 243.0, 43.0),
            # Table header row
            OCRToken("الاجمالى", 86.0, 187.0, 326.0, 368.0, 347.0, 98.0),
            OCRToken("خمم", 252.0, 317.0, 325.0, 365.0, 345.0, 54.0),
            OCRToken("السر", 366.0, 436.0, 324.0, 361.0, 343.0, 74.0),
            OCRToken("الشغبلةاالصلاحبة", 516.0, 713.0, 316.0, 357.0, 336.5, 26.0),
            OCRToken("الكمبة", 775.0, 848.0, 313.0, 351.0, 332.0, 88.0),
            OCRToken("الصنف", 1179.0, 1258.0, 309.0, 340.0, 324.5, 57.0),
            # Table data row with merged '25.000^ 360.000' box spanning Discount and Price columns
            OCRToken("8100.000", 76.0, 207.0, 378.0, 408.0, 393.0, 100.0),
            OCRToken("25.000^ 360.000", 237.0, 458.0, 371.0, 408.0, 389.5, 44.0),
            OCRToken("30", 796.0, 835.0, 373.0, 402.0, 387.5, 99.0),
            OCRToken("20 قرص", 1063.0, 1154.0, 352.0, 392.0, 372.0, 30.0),
            OCRToken("دواء تجريبي", 1166.0, 1225.0, 359.0, 388.0, 373.5, 65.0),
            # Footer
            OCRToken("8100", 863.0, 937.0, 519.0, 552.0, 535.5, 100.0),
            OCRToken("اجمالى الطلب", 1207.0, 1357.0, 507.0, 555.0, 531.0, 85.0),
        ]
        raw_text = "\n".join([
            "مخزن الاندلس  طلب شراء",
            "14294  رقم الطلب",
            "تاربخ الفاتورة  3855 شركة الدواء ( تحصيل يوم 21  ئىركة الترربد",
            "08/11/2026  تاريخ التوريد",
            "الاجمالى  خمم  السر  الشغبلةاالصلاحبة  الكمبة  الصنف",
            "8100.000  25.000^ 360.000  30  دواء تجريبي 20 قرص",
            "8100  اجمالى الطلب",
        ])

        parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=[75.0], tokens=tokens)
        assert parsed.invoice_number is None
        assert parsed.purchase_order_ref == "14294"
        assert parsed.extra_fields.get("document_type") == "purchase_order"
        assert parsed.seller_name is not None and "شركة الدواء" in parsed.seller_name
        assert parsed.buyer_name == "مخزن الاندلس"
        assert parsed.invoice_date == date(2026, 11, 8)
        assert parsed.total_amount == Decimal("8100.00")
        assert len(parsed.lines) == 1
        line = parsed.lines[0]
        assert line.quantity == Decimal("30")
        assert line.unit_price == Decimal("360.000")
        assert line.discount_percent == Decimal("25.000")
        assert line.discount == Decimal("2700.00")
        assert line.line_subtotal == Decimal("10800.00")
        assert line.line_total == Decimal("8100.000")
        assert line.extra_fields.get("raw_numeric_strings", {}).get("unit_price") == "360.000"

    def test_07_header_total_not_confused_with_table_column_header(self):
        """
        Ensures table column header 'الاجمالي' does not steal total_amount from 'Total amount due: 21727.5'
        and 'مطلوب من السيد:' extracts buyer without picking up address/employee.
        """
        raw_text = "\n".join([
            "Sanitized Pharma Co.",
            "مطلوب من السيد: صيدلية الشفاء النموذجية",
            "العنوان : شارع المثال",
            "الموظف : احمد علي",
            "الاجمالى  الخصم  السعر  الكميه  اسم الصنف",
            "18900  30%  360  75+5  صنف أ",
            "2827.5  35%  145  30  صنف ب",
            "Total amount due : 21727.5",
        ])
        parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=[80.0])
        assert parsed.total_amount == Decimal("21727.50")
        assert parsed.buyer_name is not None and "صيدلية الشفاء" in parsed.buyer_name
        assert parsed.seller_name is not None and "Sanitized Pharma" in parsed.seller_name

    def test_08_cannot_approve_with_incomplete_lines_or_missing_total(self):
        """
        Financial safety: never convert missing line values to 0 and never approve while
        required financial fields or incomplete line items remain unresolved.
        """
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
            assert user is not None

            doc = InvoiceDocument(
                id=uuid.uuid4(),
                document_number=f"DOC-INC-{uuid.uuid4().hex[:6]}",
                file_path="/tmp/inc.png",
                original_filename="inc.png",
                file_size_bytes=120,
                file_hash=uuid.uuid4().hex,
                mime_type="image/png",
                source="website",
                direction="purchase",
                status="needs_review",
                currency="EGP",
                total_amount=Decimal("8100.00"),
                submitted_by_id=user.id,
            )
            db.add(doc)
            db.flush()
            inc_line = InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                description="Unrecognized row text",
                quantity=None,
                unit_price=None,
                discount=None,
                line_total=None,
                extra_fields={"missing_fields": ["quantity", "unit_price", "line_total"]},
            )
            db.add(inc_line)
            db.commit()
            db.refresh(doc)

            try:
                DocumentIntakeService.review_document(
                    db=db,
                    document_id=doc.id,
                    action="approve",
                    reviewer=user,
                )
                assert False, "Expected HTTPException when approving incomplete line items"
            except HTTPException as exc:
                assert exc.status_code == 400
                assert "incomplete" in exc.detail.lower()
        finally:
            db.close()

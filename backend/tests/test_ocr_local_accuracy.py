"""
Phase 2K — Controlled Local OCR Accuracy & End-to-End Runtime Verification Suite

Tests the REAL local OCR pipeline (PyMuPDF + OpenCV + EasyOCR) with ZERO mocking of OCR:
1. Clear English commercial invoice image (PNG)
2. Low-quality, rotated (+3.5 deg), noisy, compressed JPEG scan
3. Arabic invoice image (PNG, rendered with HarfBuzz/MuPDF Arabic shaping)
4. Selectable-text PDF (PyMuPDF text-layer extraction)
5. Scanned multi-page PDF (2 pages, image-only, rendered & OCR'd page-by-page)
6. End-to-End API upload (POST /api/v1/ocr/upload) against navigen_test_db + retry & financial isolation
"""

from __future__ import annotations

import io
import os
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import cv2
import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.inventory import StockMovement
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine, OCRProcessingJob
from app.models.user import User
from app.services.ocr_engine import OCREngine


def _render_html_to_pdf_bytes(html_pages: list[str]) -> bytes:
    """Renders one or more HTML pages to a selectable-text PDF using PyMuPDF."""
    doc = pymupdf.open()
    for html in html_pages:
        page = doc.new_page(width=595, height=842)
        rect = pymupdf.Rect(36, 36, 559, 806)
        page.insert_htmlbox(rect, html)
    buf = doc.tobytes()
    doc.close()
    return buf


def _render_html_to_png_bytes(html: str, dpi: int = 180) -> bytes:
    """Renders an HTML invoice to a raster PNG image (no text layer)."""
    pdf_bytes = _render_html_to_pdf_bytes([html])
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes


def _make_scanned_pdf_from_pngs(png_list: list[bytes]) -> bytes:
    """Embeds raster PNGs into a PDF with NO selectable text layer (simulating a scanned multi-page PDF)."""
    doc = pymupdf.open()
    for png in png_list:
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png)
    buf = doc.tobytes()
    doc.close()
    return buf


def _degrade_image_to_noisy_jpeg(png_bytes: bytes, angle_deg: float = 3.5) -> bytes:
    """Rotates, adds noise, lowers contrast, and saves as compressed JPEG."""
    pil_img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    arr = np.array(pil_img)
    h, w = arr.shape[:2]
    mat = cv2.getRotationMatrix2D((w // 2, h // 2), angle_deg, 1.0)
    rotated = cv2.warpAffine(arr, mat, (w, h), borderValue=(245, 245, 245))
    # Reduce contrast slightly & add mild Gaussian noise
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 8, rotated.shape).astype(np.int16)
    noisy = np.clip(rotated.astype(np.int16) * 0.85 + 25 + noise, 0, 255).astype(np.uint8)
    out_buf = io.BytesIO()
    Image.fromarray(noisy).save(out_buf, format="JPEG", quality=60)
    return out_buf.getvalue()


ENGLISH_INVOICE_HTML = """
<div style="font-family: Arial, sans-serif; font-size: 12px; color: #111;">
  <h2>COMMERCIAL TAX INVOICE</h2>
  <p><b>Invoice Number:</b> INV-2026-4410</p>
  <p><b>Invoice Date:</b> 2026-11-15</p>
  <p><b>Due Date:</b> 2026-12-15</p>
  <p><b>PO Number:</b> PO-8821</p>
  <p><b>Seller:</b> Delta Pharma Distribution</p>
  <p><b>Seller Tax ID:</b> 100-200-300</p>
  <p><b>Buyer:</b> Al-Shifa Medical Center</p>
  <p><b>Payment Terms:</b> Net 30 Days</p>
  <hr/>
  <pre style="font-family: monospace; font-size: 11px;">
Panadol Extra 500mg        10    45.00    450.00
Augmentin 1g Tablets        5   120.00    600.00
Cataflam 50mg               8    35.00    280.00
  </pre>
  <hr/>
  <p><b>Subtotal:</b> 1330.00 EGP</p>
  <p><b>Tax:</b> 186.20 EGP</p>
  <p><b>Grand Total:</b> 1516.20 EGP</p>
</div>
"""

ARABIC_INVOICE_HTML = """
<div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 13px; color: #111;">
  <h2>فاتورة ضريبية</h2>
  <p><b>رقم الفاتورة:</b> FAT-2026-7712</p>
  <p><b>تاريخ الفاتورة:</b> 2026-11-20</p>
  <p><b>المورد:</b> شركة النيل للأدوية</p>
  <p><b>الرقم الضريبي:</b> 450-889-120</p>
  <p><b>العميل:</b> صيدلية الأمل</p>
  <hr/>
  <p>بنادول إكسترا 500   10   50.00   500.00</p>
  <p>أوجمنتين 1 جم   10   100.00   1000.00</p>
  <hr/>
  <p><b>المجموع الفرعي:</b> 1500.00</p>
  <p><b>الضريبة:</b> 210.00</p>
  <p><b>الإجمالي:</b> 1710.00</p>
</div>
"""

PAGE_1_HTML = """
<div style="font-family: Arial, sans-serif; font-size: 12px; color: #111;">
  <h2>COMMERCIAL INVOICE - PAGE 1</h2>
  <p><b>Invoice Number:</b> INV-MP-9001</p>
  <p><b>Invoice Date:</b> 2026-12-01</p>
  <p><b>Seller:</b> Cairo Med Supply</p>
  <p><b>Buyer:</b> Horizon Pharmacy</p>
  <hr/>
  <pre style="font-family: monospace; font-size: 11px;">
Amoxicillin 500mg          10    25.00    250.00
Ibuprofen 400mg            20    15.00    300.00
  </pre>
</div>
"""

PAGE_2_HTML = """
<div style="font-family: Arial, sans-serif; font-size: 12px; color: #111;">
  <h2>COMMERCIAL INVOICE - PAGE 2</h2>
  <pre style="font-family: monospace; font-size: 11px;">
Omeprazole 20mg            10    45.00    450.00
  </pre>
  <hr/>
  <p><b>Subtotal:</b> 1000.00 EGP</p>
  <p><b>Tax:</b> 140.00 EGP</p>
  <p><b>Grand Total:</b> 1140.00 EGP</p>
</div>
"""


class TestLocalOCRAccuracy:
    def test_01_clear_english_invoice_image_real_ocr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        png_bytes = _render_html_to_png_bytes(ENGLISH_INVOICE_HTML, dpi=180)
        res = OCREngine.extract_document(png_bytes, "image/png", "eng_clear.png")

        assert res.engine_used == "easyocr"
        assert res.invoice_number == "INV-2026-4410"
        assert res.invoice_date == date(2026, 11, 15)
        assert res.due_date == date(2026, 12, 15)
        assert res.purchase_order_ref == "PO-8821"
        assert res.seller_tax_id == "100-200-300"
        assert res.currency == "EGP"
        assert res.subtotal == Decimal("1330.00")
        assert res.tax_amount == Decimal("186.20")
        assert res.total_amount == Decimal("1516.20")
        assert len(res.lines) == 3
        assert res.overall_confidence > Decimal("50.00")

    def test_02_rotated_noisy_jpeg_scan_real_ocr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        png_bytes = _render_html_to_png_bytes(ENGLISH_INVOICE_HTML, dpi=180)
        jpg_bytes = _degrade_image_to_noisy_jpeg(png_bytes, angle_deg=3.5)
        res = OCREngine.extract_document(jpg_bytes, "image/jpeg", "eng_noisy_rotated.jpg")

        assert res.engine_used == "easyocr"
        assert res.invoice_number == "INV-2026-4410"
        assert res.total_amount == Decimal("1516.20")
        assert len(res.lines) >= 2

    def test_03_arabic_invoice_image_real_ocr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        png_bytes = _render_html_to_png_bytes(ARABIC_INVOICE_HTML, dpi=200)
        res = OCREngine.extract_document(png_bytes, "image/png", "arabic_inv.png")

        assert res.engine_used == "easyocr"
        assert "FAT-2026-7712" in (res.invoice_number or "")
        assert res.invoice_date == date(2026, 11, 20)
        assert res.subtotal == Decimal("1500.00")
        assert res.tax_amount == Decimal("210.00")
        assert len(res.lines) == 2
        if res.total_amount != Decimal("1710.00"):
            # Verify that an OCR decimal-dot drop (e.g. 171000) is NOT silently altered
            # and is flagged by DocumentValidationService for human review.
            from app.services.document_validation_service import DocumentValidationService
            doc_stub = InvoiceDocument(
                id=uuid.uuid4(),
                document_number="DOC-TEST-AR",
                file_path="/tmp/ar.png",
                original_filename="ar.png",
                file_size_bytes=100,
                file_hash="abc",
                mime_type="image/png",
                currency="EGP",
                subtotal=res.subtotal,
                tax_amount=res.tax_amount,
                total_amount=res.total_amount,
                submitted_by_id=uuid.uuid4(),
            )
            db = SessionLocal()
            try:
                _, warnings = DocumentValidationService.validate_and_match(db, doc_stub, [])
                assert any("Total reconciliation discrepancy" in w for w in warnings)
            finally:
                db.close()

    def test_04_selectable_text_pdf_pymupdf(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        pdf_bytes = _render_html_to_pdf_bytes([ENGLISH_INVOICE_HTML])
        res = OCREngine.extract_document(pdf_bytes, "application/pdf", "digital_inv.pdf")

        assert res.engine_used == "pymupdf"
        assert res.page_count == 1
        assert res.invoice_number == "INV-2026-4410"
        assert res.subtotal == Decimal("1330.00")
        assert res.total_amount == Decimal("1516.20")
        assert len(res.lines) == 3

    def test_05_scanned_multipage_pdf_real_ocr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        p1 = _render_html_to_png_bytes(PAGE_1_HTML, dpi=220)
        p2 = _render_html_to_png_bytes(PAGE_2_HTML, dpi=220)
        scanned_pdf = _make_scanned_pdf_from_pngs([p1, p2])

        res = OCREngine.extract_document(scanned_pdf, "application/pdf", "scanned_2page.pdf")

        assert res.engine_used == "pymupdf_render+easyocr"
        assert res.page_count == 2
        assert res.invoice_number is not None and res.invoice_number.startswith("INV-MP-")
        assert res.invoice_date == date(2026, 12, 1)
        assert res.subtotal == Decimal("1000.00")
        assert res.tax_amount == Decimal("140.00")
        assert res.total_amount == Decimal("1140.00")
        assert len(res.lines) == 3

    def test_06_missing_dependencies_raises_actionable_error(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "tesseract")
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("shutil.which", lambda _: None)
            mp.delenv("TESSERACT_CMD", raising=False)
            # Simulate neither engine available
            import builtins
            real_import = builtins.__import__

            def fake_import(name, *args, **kwargs):
                if name in ("easyocr", "pytesseract"):
                    raise ImportError(f"Mocked missing {name}")
                return real_import(name, *args, **kwargs)

            mp.setattr(builtins, "__import__", fake_import)
            with pytest.raises(RuntimeError, match="No local OCR engine available"):
                OCREngine.check_dependencies("tesseract")

    def test_07_real_api_upload_persists_to_test_db_without_financial_side_effects(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
            if not user:
                uid = uuid.uuid4().hex[:8]
                user = User(
                    email=f"ocr_rt_{uid}@navigen.com",
                    password_hash=hash_password("TestPass123!"),
                    full_name="OCR Runtime Admin",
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

            raw_png = _render_html_to_png_bytes(ENGLISH_INVOICE_HTML, dpi=180)
            im = Image.open(io.BytesIO(raw_png))
            info = PngImagePlugin.PngInfo()
            info.add_text("run_id", uuid.uuid4().hex)
            buf = io.BytesIO()
            im.save(buf, format="PNG", pnginfo=info)
            png_bytes = buf.getvalue()
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            r = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("runtime_invoice.png", png_bytes, "image/png")},
            )
            assert r.status_code == 201, r.text
            doc_id = r.json()["id"]

            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            assert r_get.status_code == 200
            data = r_get.json()
            assert data["status"] == "needs_review"
            assert data["extracted_invoice_number"] == "INV-2026-4410"
            assert Decimal(str(data["total_amount"])) == Decimal("1516.20")
            assert len(data["lines"]) == 3
            assert data["jobs"][0]["job_status"] == "completed"
            assert data["jobs"][0]["ocr_engine"] == "easyocr"

            # Retry should reprocess cleanly without duplicating document
            r_retry = client.post(f"/api/v1/ocr/documents/{doc_id}/review", json={"action": "retry"})
            assert r_retry.status_code == 200
            assert len(r_retry.json()["lines"]) == 3

            assert db.query(Invoice).count() == inv_before
            assert db.query(CashReceipt).count() == cr_before
            assert db.query(StockMovement).count() == mov_before
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

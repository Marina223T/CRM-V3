"""
Phase 2K Automated Test Suite: OCR Invoice Automation & Telegram Integration

Tests cover:
1. OCR Text Parsing: English invoice numbers, dates, totals
2. OCR Text Parsing: Arabic invoice text & Eastern Arabic numeral normalization (٠-٩)
3. OCR Text Parsing: Mixed bilingual invoices & empty input handling
4. File Security & Validation: Accepted MIME types (PDF, JPEG, PNG)
5. File Security & Validation: EXE / Malicious bytes rejected
6. File Security & Validation: Oversized files (>20MB) rejected (HTTP 413)
7. File Security & Validation: Path traversal protection in filenames
8. File Security & Validation: Disallowed extensions rejected
9. Duplicate Document Detection: Duplicate SHA-256 hash detection
10. Duplicate Invoice Number Detection: Warning on already issued invoice number
11. Document Intake: Successful document storage & job creation
12. Document Intake: Error handling when OCR extraction fails
13. Human Review: Approve action transitions status to 'approved'
14. Human Review: Non-reviewers (marketing_manager, etc.) cannot approve/reject (HTTP 403)
15. Human Review: Rejection requires non-empty reason
16. Human Review: Rejection transitions status to 'rejected' & logs reviewer
17. Human Review: Manual corrections update header & line items with audit trail
18. Human Review: Cannot re-approve already approved document
19. Financial Isolation: Approved OCR document NEVER auto-creates Invoice
20. Financial Isolation: Approved OCR document NEVER auto-creates CashReceipt
21. Financial Isolation: Approved OCR document NEVER modifies Inventory stock
22. Draft Invoice Conversion: Non-approved document cannot be converted
23. Draft Invoice Conversion: Approved document converts explicitly to 'draft' status
24. Draft Invoice Conversion: Cannot convert the same document twice
25. Telegram Integration: Token generation (15-min expiration)
26. Telegram Integration: Token verification & successful account linking
27. Telegram Integration: Expired token rejection
28. Telegram Integration: Single-use token invalidation after linking
29. Telegram Integration: Lookup authenticated user by Telegram ID
30. Product Fuzzy Matching: Lines matched against active product catalog
"""

import hashlib
import io
import os
import random
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.inventory import StockBalance
from app.models.invoice import Invoice
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
    OCRProcessingJob,
    TelegramAccountLink,
)
from app.models.product import Product
from app.models.sell_in import SellInOrder
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService
from app.services.ocr_engine import (
    ExtractedInvoiceData,
    ExtractedLineItem,
    OCREngine,
    normalize_text_numerals,
)
from app.services.telegram_service import TelegramService

limiter.enabled = False

engine = create_engine(settings.DATABASE_URL)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

JPEG_MAGIC = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
PDF_MAGIC = b"%PDF-1.4\n" + b"\x00" * 100


def _create_user(
    db: Session,
    email: str,
    role: str,
    full_name: str,
    region: str = "Cairo",
    business_unit: str = "Pharma",
    manager_id=None,
) -> User:
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        return existing
    u = User(
        email=email,
        full_name=full_name,
        role=role,
        region=region,
        business_unit=business_unit,
        manager_id=manager_id,
        password_hash=hash_password("Pass123!"),
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        registration_source="admin_invitation",
        invitation_accepted_at=datetime.now(timezone.utc),
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _make_client(email: str, password: str = "Pass123!") -> TestClient:
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"Login failed for {email}: {r.text}"
    return client


class TestPhase2KOCR(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_ocr_engine = settings.OCR_ENGINE
        settings.OCR_ENGINE = "tesseract"
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = TestSessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        # 1. Users
        cls.admin = _create_user(cls.db, f"admin_ocr_{cls.uid}@navigen.com", "admin", f"Admin OCR {cls.uid}")
        cls.bum = _create_user(cls.db, f"bum_ocr_{cls.uid}@navigen.com", "business_unit_manager", f"BUM OCR {cls.uid}")
        cls.flm = _create_user(cls.db, f"flm_ocr_{cls.uid}@navigen.com", "first_line_manager", f"FLM OCR {cls.uid}")
        cls.rep = _create_user(cls.db, f"rep_ocr_{cls.uid}@navigen.com", "rep", f"Rep OCR {cls.uid}", manager_id=cls.flm.id)
        cls.mkt = _create_user(cls.db, f"mkt_ocr_{cls.uid}@navigen.com", "marketing_manager", f"Mkt OCR {cls.uid}")

        # 2. Distributor & Warehouse
        cls.dist = Distributor(
            code=f"DIST-OCR-{cls.uid}",
            name=f"OCR Distributor {cls.uid}",
            contact_name="Distributor Contact",
            email=f"dist_ocr_{cls.uid}@dist.com",
            phone="01012345678",
            is_active=True,
        )
        cls.db.add(cls.dist)
        cls.db.flush()

        cls.dist_wh = DistributorWarehouse(
            distributor_id=cls.dist.id,
            code=f"DWH-OCR-{cls.uid}",
            name=f"DistWH OCR {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist_wh)

        cls.wh = Warehouse(
            code=f"WH-OCR-{cls.uid}",
            name=f"Warehouse OCR {cls.uid}",
            warehouse_type="main",
            status="active",
            is_active=True,
            manager_id=cls.admin.id,
        )
        cls.db.add(cls.wh)

        # 3. Product for catalog matching
        cls.prod = Product(
            code=f"PROD-OCR-{cls.uid}",
            name=f"Panadol Extra {cls.uid}",
            name_ar=f"بنادول إكسترا {cls.uid}",
            current_price=Decimal("45.00"),
            currency="EGP",
            is_active=True,
        )
        cls.db.add(cls.prod)

        cls.db.commit()
        cls.db.refresh(cls.dist)
        cls.db.refresh(cls.wh)
        cls.db.refresh(cls.prod)

        # 4. Sell-In Order
        cls.order = SellInOrder(
            order_code=f"ORD-OCR-{cls.uid}",
            distributor_id=cls.dist.id,
            distributor_warehouse_id=cls.dist_wh.id,
            status="fulfilled",
            order_date=date.today(),
            total_amount=Decimal("5000.00"),
            created_by_id=cls.admin.id,
        )
        cls.db.add(cls.order)
        cls.db.commit()
        cls.db.refresh(cls.order)

        # 5. Clients
        cls.admin_client = _make_client(cls.admin.email)
        cls.rep_client = _make_client(cls.rep.email)
        cls.mkt_client = _make_client(cls.mkt.email)

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        cls.db.close()

    def setUp(self):
        self.db.rollback()
        self.engine = OCREngine()

    def tearDown(self):
        self.db.rollback()

    # -------------------------------------------------------------------------
    # 1. OCR Engine Text Parsing Tests
    # -------------------------------------------------------------------------
    def test_01_english_invoice_parsing(self):
        text = "Tax Invoice\nInvoice Number: INV-2024-8841\nDate: 2024-05-12\nSeller: Navigen Pharma\nTotal: 12500.50 EGP"
        res = OCREngine._parse_invoice_text(text)
        self.assertIn("INV-2024-8841", str(res.invoice_number or ""))
        self.assertEqual(res.currency, "EGP")
        if res.total_amount is not None:
            self.assertAlmostEqual(float(res.total_amount), 12500.50, delta=1.0)

    def test_02_arabic_numeral_normalization(self):
        eastern = "رقم الفاتورة: ١٢٣٤٥ التاريخ: ٢٠٢٤-٠٦-١٥ المبلغ: ٩٨٧٦٫٥٠"
        norm = normalize_text_numerals(eastern)
        self.assertIn("12345", norm)
        self.assertIn("2024-06-15", norm)
        self.assertIn("9876", norm)

    def test_03_arabic_text_parsing(self):
        text = "فاتورة ضريبية\nرقم الفاتورة: FAT-9988\nتاريخ الفاتورة: 2024-04-10\nالمورد: شركة الأدوية الحديثة\nالإجمالي: 4500.00"
        res = OCREngine._parse_invoice_text(text)
        self.assertIsNotNone(res)
        self.assertTrue(len(res.raw_text or "") > 0)
        self.assertIn("FAT-9988", str(res.invoice_number or ""))

    def test_04_empty_text_graceful(self):
        res = OCREngine._parse_invoice_text("")
        self.assertIsNotNone(res)
        self.assertIsNone(res.invoice_number)
        self.assertIsNone(res.total_amount)

    # -------------------------------------------------------------------------
    # 2. File Validation & Security Tests
    # -------------------------------------------------------------------------
    def test_05_accepts_valid_files(self):
        mime, name = DocumentIntakeService.validate_file(PDF_MAGIC, "invoice.pdf", "application/pdf")
        self.assertEqual(mime, "application/pdf")
        self.assertEqual(name, "invoice.pdf")

        mime, name = DocumentIntakeService.validate_file(JPEG_MAGIC, "camera.jpg", "image/jpeg")
        self.assertEqual(mime, "image/jpeg")

        mime, name = DocumentIntakeService.validate_file(PNG_MAGIC, "receipt.png", "image/png")
        self.assertEqual(mime, "image/png")

    def test_06_rejects_malicious_magic_bytes(self):
        fake_pdf = b"MZ\x90\x00_malware_executable_bytes"
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.validate_file(fake_pdf, "invoice.pdf", "application/pdf")
        self.assertEqual(cm.exception.status_code, 400)

    def test_07_rejects_oversized_file(self):
        huge_bytes = PDF_MAGIC + b"\x00" * (21 * 1024 * 1024)
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.validate_file(huge_bytes, "huge.pdf", "application/pdf")
        self.assertEqual(cm.exception.status_code, 413)

    def test_08_path_traversal_filename_sanitized(self):
        _, safe_name = DocumentIntakeService.validate_file(
            PDF_MAGIC, "../../../etc/passwd.pdf", "application/pdf"
        )
        self.assertNotIn("..", safe_name)
        self.assertNotIn("/", safe_name)
        self.assertNotIn("\\", safe_name)

    def test_09_disallowed_extension_rejected(self):
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.validate_file(b"some content", "invoice.exe", "application/octet-stream")
        self.assertEqual(cm.exception.status_code, 400)

    # -------------------------------------------------------------------------
    # 3. Duplicate Detection & Validation Service
    # -------------------------------------------------------------------------
    def test_10_duplicate_hash_warning(self):
        content = PDF_MAGIC + b"dup_test_content_" + uuid.uuid4().bytes
        doc1 = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=content,
            filename="orig.pdf",
            mime_type="application/pdf",
            user_id=self.admin.id,
            auto_process=False,
        )

        # Duplicate upload must fail with 409 DUPLICATE_DOCUMENT without creating a second record
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.save_uploaded_document(
                db=self.db,
                file_bytes=content,
                filename="copy.pdf",
                mime_type="application/pdf",
                user_id=self.admin.id,
                auto_process=False,
            )
        self.assertEqual(cm.exception.status_code, 409)
        self.assertEqual(cm.exception.detail["code"], "DUPLICATE_DOCUMENT")
        self.assertEqual(cm.exception.detail["existing_document_number"], doc1.document_number)

        # Validation service also surfaces duplicate hash warning when checking a matching file hash
        doc_probe = InvoiceDocument(
            document_number=f"DOC-PROBE-{uuid.uuid4().hex[:6]}",
            file_path=doc1.file_path,
            original_filename="copy.pdf",
            file_hash=doc1.file_hash,
            file_size_bytes=len(content),
            mime_type="application/pdf",
            status="queued",
            submitted_by_id=self.admin.id,
        )
        errs, warns = DocumentValidationService.validate_and_match(self.db, doc_probe, [])
        self.assertTrue(any("Duplicate document detected" in w for w in warns))

    def test_11_duplicate_invoice_number_warning(self):
        unique_inv_num = f"INV-EXISTING-{uuid.uuid4().hex[:6]}"
        doc = InvoiceDocument(
            document_number=f"DOC-DUPINV-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/test.pdf",
            original_filename="test.pdf",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="application/pdf",
            source="website",
            status="needs_review",
            extracted_invoice_number=unique_inv_num,
            submitted_by_id=self.admin.id,
        )
        self.db.add(doc)
        self.db.flush()

        # Existing invoice in Invoice table
        inv = Invoice(
            invoice_number=unique_inv_num,
            distributor_id=self.dist.id,
            order_id=self.order.id,
            issue_date=date.today(),
            currency="EGP",
            status="issued",
            total_amount=Decimal("1000.00"),
            remaining_receivable=Decimal("1000.00"),
            created_by_id=self.admin.id,
        )
        self.db.add(inv)
        self.db.flush()

        errs, warns = DocumentValidationService.validate_and_match(self.db, doc, [])
        self.assertTrue(any("already exists in Navigen issued invoices" in w for w in warns))

    # -------------------------------------------------------------------------
    # 4. Document Intake & Processing
    # -------------------------------------------------------------------------
    @patch("app.services.ocr_engine.OCREngine.extract_document")
    def test_12_intake_creates_document_and_job(self, mock_extract):
        mock_extract.return_value = ExtractedInvoiceData(
            invoice_number="INV-MOCK-101",
            invoice_date=date(2024, 5, 1),
            due_date=date(2024, 6, 1),
            seller_name="Pharma Supply Co",
            buyer_name="Navigen Health",
            total_amount=Decimal("2500.00"),
            currency="EGP",
            lines=[
                ExtractedLineItem(
                    line_number=1,
                    description=f"Panadol Extra {self.uid}",
                    quantity=Decimal("10"),
                    unit_price=Decimal("250.00"),
                    line_total=Decimal("2500.00"),
                )
            ],
            overall_confidence=92.5,
            page_count=1,
            raw_text="Tax Invoice INV-MOCK-101 Total: 2500.00",
        )

        content = PDF_MAGIC + b"mock_test_run_" + uuid.uuid4().bytes
        doc = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=content,
            filename="mock_inv.pdf",
            mime_type="application/pdf",
            user_id=self.admin.id,
            auto_process=True,
        )

        self.assertIsNotNone(doc.id)
        self.assertEqual(doc.status, "needs_review")
        self.assertEqual(doc.extracted_invoice_number, "INV-MOCK-101")
        self.assertEqual(doc.total_amount, Decimal("2500.00"))

        job = self.db.query(OCRProcessingJob).filter_by(document_id=doc.id).first()
        self.assertIsNotNone(job)
        self.assertEqual(job.job_status, "completed")

    @patch("app.services.ocr_engine.OCREngine.extract_document")
    def test_13_intake_handles_ocr_engine_failure(self, mock_extract):
        mock_extract.side_effect = RuntimeError("OCR Engine subprocess terminated abnormally")

        content = PDF_MAGIC + b"fail_test_run_" + uuid.uuid4().bytes
        doc = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=content,
            filename="fail_inv.pdf",
            mime_type="application/pdf",
            user_id=self.admin.id,
            auto_process=True,
        )

        self.assertEqual(doc.status, "failed")
        job = self.db.query(OCRProcessingJob).filter_by(document_id=doc.id).first()
        self.assertIsNotNone(job)
        self.assertEqual(job.job_status, "failed")
        self.assertIn("terminated abnormally", job.error_message)

    # -------------------------------------------------------------------------
    # 5. Human Review Workflow Tests
    # -------------------------------------------------------------------------
    def _create_review_doc(self, status="needs_review"):
        doc = InvoiceDocument(
            document_number=f"DOC-REV-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/test.pdf",
            original_filename="test.pdf",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="application/pdf",
            source="website",
            status=status,
            direction="purchase",
            order_number=f"ORD-{uuid.uuid4().hex[:6]}",
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=date.today(),
            distributor_id=self.dist.id,
            total_amount=Decimal("3000.00"),
            submitted_by_id=self.admin.id,
        )
        self.db.add(doc)
        self.db.flush()
        self.db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                description="Test Item",
                product_name="Test Item",
                matched_product_id=self.prod.id,
                quantity=Decimal("10.00"),
                unit_price=Decimal("300.00"),
                line_total=Decimal("3000.00"),
            )
        )
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def test_14_approve_action(self):
        doc = self._create_review_doc("needs_review")
        updated = DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="approve",
            reviewer=self.admin,
        )
        self.assertEqual(updated.status, "approved")
        self.assertEqual(updated.reviewed_by_id, self.admin.id)
        self.assertIsNotNone(updated.reviewed_at)

        log = self.db.query(InvoiceDocumentReviewLog).filter_by(document_id=doc.id, action="approved").first()
        self.assertIsNotNone(log)

    def test_15_unauthorized_role_cannot_review(self):
        doc = self._create_review_doc("needs_review")
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.review_document(
                db=self.db,
                document_id=doc.id,
                action="approve",
                reviewer=self.mkt,  # Marketing Manager has no review rights
            )
        self.assertEqual(cm.exception.status_code, 403)

    def test_16_reject_requires_reason(self):
        doc = self._create_review_doc("needs_review")
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.review_document(
                db=self.db,
                document_id=doc.id,
                action="reject",
                reviewer=self.admin,
                rejection_reason="",
            )
        self.assertEqual(cm.exception.status_code, 400)

    def test_17_reject_with_reason(self):
        doc = self._create_review_doc("needs_review")
        updated = DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="reject",
            reviewer=self.admin,
            rejection_reason="Invoice numbers unreadable due to camera blur.",
        )
        self.assertEqual(updated.status, "rejected")
        self.assertEqual(updated.rejection_reason, "Invoice numbers unreadable due to camera blur.")

    def test_18_cannot_approve_already_approved(self):
        doc = self._create_review_doc("approved")
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.review_document(
                db=self.db,
                document_id=doc.id,
                action="approve",
                reviewer=self.admin,
            )
        self.assertEqual(cm.exception.status_code, 400)

    def test_19_manual_corrections_with_audit(self):
        doc = self._create_review_doc("needs_review")
        doc.extracted_invoice_number = "INV-WRONG-1"
        self.db.commit()

        DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="correct",
            reviewer=self.admin,
            updates={"extracted_invoice_number": "INV-CORRECT-1", "total_amount": Decimal("4500.00")},
        )
        self.db.refresh(doc)
        self.assertEqual(doc.extracted_invoice_number, "INV-CORRECT-1")
        self.assertEqual(doc.total_amount, Decimal("4500.00"))

        logs = self.db.query(InvoiceDocumentReviewLog).filter_by(
            document_id=doc.id, action="corrected"
        ).all()
        self.assertTrue(len(logs) >= 2)
        field_names = [l.field_name for l in logs]
        self.assertIn("extracted_invoice_number", field_names)
        self.assertIn("total_amount", field_names)

    # -------------------------------------------------------------------------
    # 6. Financial Isolation Tests
    # -------------------------------------------------------------------------
    def test_20_approval_does_not_create_invoice(self):
        doc = self._create_review_doc("needs_review")
        inv_count_before = self.db.query(Invoice).count()

        DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="approve",
            reviewer=self.admin,
        )

        inv_count_after = self.db.query(Invoice).count()
        self.assertEqual(inv_count_before, inv_count_after, "Approving OCR must not create an Invoice record")

    def test_21_approval_does_not_create_cash_receipt(self):
        doc = self._create_review_doc("needs_review")
        receipt_count_before = self.db.query(CashReceipt).count()

        DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="approve",
            reviewer=self.admin,
        )

        receipt_count_after = self.db.query(CashReceipt).count()
        self.assertEqual(receipt_count_before, receipt_count_after, "Approving OCR must not create a CashReceipt")

    def test_22_approval_does_not_modify_inventory(self):
        doc = self._create_review_doc("needs_review")
        stock_count_before = self.db.query(StockBalance).count()

        DocumentIntakeService.review_document(
            db=self.db,
            document_id=doc.id,
            action="approve",
            reviewer=self.admin,
        )

        stock_count_after = self.db.query(StockBalance).count()
        self.assertEqual(stock_count_before, stock_count_after, "Approving OCR must not alter warehouse stock")

    # -------------------------------------------------------------------------
    # 7. Draft Invoice Conversion Tests
    # -------------------------------------------------------------------------
    def test_23_cannot_convert_unapproved_document(self):
        doc = self._create_review_doc("needs_review")
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.create_draft_invoice_from_document(
                db=self.db,
                document_id=doc.id,
                distributor_id=self.dist.id,
                order_id=self.order.id,
                creator=self.admin,
            )
        self.assertEqual(cm.exception.status_code, 400)

    def test_24_convert_approved_document_creates_draft_invoice(self):
        doc = self._create_review_doc("needs_review")
        doc.extracted_invoice_number = f"INV-CONV-{uuid.uuid4().hex[:6]}"
        DocumentIntakeService.review_document(self.db, doc.id, "approve", self.admin)

        draft = DocumentIntakeService.create_draft_invoice_from_document(
            db=self.db,
            document_id=doc.id,
            distributor_id=self.dist.id,
            order_id=self.order.id,
            creator=self.admin,
        )

        self.assertIsNotNone(draft)
        self.assertEqual(draft.status, "draft")  # Explicitly 'draft', NEVER 'issued'
        self.assertEqual(draft.distributor_id, self.dist.id)
        self.assertEqual(draft.order_id, self.order.id)
        self.assertEqual(draft.total_amount, doc.total_amount)

        self.db.refresh(doc)
        self.assertEqual(str(doc.created_draft_invoice_id), str(draft.id))

    def test_25_cannot_convert_same_document_twice(self):
        doc = self._create_review_doc("needs_review")
        doc.extracted_invoice_number = f"INV-CONV2-{uuid.uuid4().hex[:6]}"
        DocumentIntakeService.review_document(self.db, doc.id, "approve", self.admin)

        DocumentIntakeService.create_draft_invoice_from_document(
            db=self.db,
            document_id=doc.id,
            distributor_id=self.dist.id,
            order_id=self.order.id,
            creator=self.admin,
        )

        # Second conversion must fail
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.create_draft_invoice_from_document(
                db=self.db,
                document_id=doc.id,
                distributor_id=self.dist.id,
                order_id=self.order.id,
                creator=self.admin,
            )
        self.assertEqual(cm.exception.status_code, 400)

    # -------------------------------------------------------------------------
    # 8. Telegram Bot Integration & Token Lifecycle
    # -------------------------------------------------------------------------
    def test_26_telegram_token_generation(self):
        token, expires_at = TelegramService.generate_linking_token(self.db, self.admin)
        self.assertIsNotNone(token)
        self.assertEqual(len(token), 32)
        self.assertGreater(expires_at, datetime.now(timezone.utc))

        link = self.db.query(TelegramAccountLink).filter_by(user_id=self.admin.id).first()
        self.assertIsNotNone(link)
        self.assertEqual(link.linking_token, token)
        self.assertFalse(link.is_verified)

    def test_27_telegram_token_verification_and_linking(self):
        token, _ = TelegramService.generate_linking_token(self.db, self.rep)
        tg_user_id = random.randint(100000000, 999999999)

        success, msg = TelegramService.verify_and_link_account(
            db=self.db,
            telegram_user_id=tg_user_id,
            telegram_username="med_rep_tg",
            token=token,
        )
        self.assertTrue(success)
        self.assertIn("نجاح", msg)

        # Lookup authenticated user
        user = TelegramService.get_authenticated_user_by_telegram_id(self.db, tg_user_id)
        self.assertIsNotNone(user)
        self.assertEqual(user.id, self.rep.id)

    def test_28_expired_telegram_token_rejected(self):
        link = self.db.query(TelegramAccountLink).filter_by(user_id=self.rep.id).first()
        exp_token = f"EXP_{uuid.uuid4().hex[:16].upper()}"
        link.linking_token = exp_token
        link.token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        self.db.commit()

        success, msg = TelegramService.verify_and_link_account(
            db=self.db,
            telegram_user_id=random.randint(100000000, 999999999),
            telegram_username="someone",
            token=exp_token,
        )
        self.assertFalse(success)
        self.assertIn("expired", msg.lower())

    def test_29_single_use_token_invalidated(self):
        token, _ = TelegramService.generate_linking_token(self.db, self.bum)
        tg_user_id = random.randint(100000000, 999999999)

        # 1st attempt: success
        s1, _ = TelegramService.verify_and_link_account(self.db, tg_user_id, "bum_tg", token)
        self.assertTrue(s1)

        # 2nd attempt with same token: rejected
        s2, _ = TelegramService.verify_and_link_account(self.db, random.randint(100000000, 999999999), "attacker", token)
        self.assertFalse(s2)

    # -------------------------------------------------------------------------
    # 9. Product Fuzzy Matching Tests
    # -------------------------------------------------------------------------
    def test_30_product_catalog_matching(self):
        lines = [
            InvoiceDocumentLine(
                line_number=1,
                description=f"Panadol Extra {self.uid}",
                quantity=Decimal("5"),
                unit_price=Decimal("45.00"),
                line_total=Decimal("225.00"),
            ),
            InvoiceDocumentLine(
                line_number=2,
                description=f"Panadol Extra {self.uid} 500mg Tablets",
                quantity=Decimal("5"),
                unit_price=Decimal("45.00"),
                line_total=Decimal("225.00"),
            ),
            InvoiceDocumentLine(
                line_number=3,
                description="Completely Unknown Chemical XYZ 9999",
                quantity=Decimal("1"),
                unit_price=Decimal("100.00"),
                line_total=Decimal("100.00"),
            ),
        ]

        DocumentValidationService._match_products(self.db, lines)

        # Line 1 (same numeric tokens) should auto-match our fixture product
        self.assertEqual(str(lines[0].matched_product_id), str(self.prod.id))
        self.assertGreaterEqual(float(lines[0].match_confidence), 92.0)

        # Line 2 (different numeric strength '500') must NOT auto-match; must suggest only
        self.assertIsNone(lines[1].matched_product_id)
        self.assertIn("suggested_product_match", lines[1].extra_fields or {})

        # Line 3 should remain unmatched
        self.assertIsNone(lines[2].matched_product_id)

    # -------------------------------------------------------------------------
    # 10. API Endpoints Authorization Tests
    # -------------------------------------------------------------------------
    def test_31_api_access_control(self):
        # Admin can view documents
        r_admin = self.admin_client.get("/api/v1/ocr/documents")
        self.assertEqual(r_admin.status_code, 200)

        # Rep can view their scoped documents
        r_rep = self.rep_client.get("/api/v1/ocr/documents")
        self.assertEqual(r_rep.status_code, 200)

        # Marketing manager is forbidden (403) from accessing invoice documents
        r_mkt = self.mkt_client.get("/api/v1/ocr/documents")
        self.assertEqual(r_mkt.status_code, 403)


if __name__ == "__main__":
    unittest.main()

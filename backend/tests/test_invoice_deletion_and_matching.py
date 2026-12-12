"""
Comprehensive tests for:
1. Safe API-backed deletion of Commercial Invoices (`DELETE /api/v1/invoices/{id}`)
   and OCR Intake Documents (`DELETE /api/v1/ocr/documents/{id}`)
2. Role-based authorization & cross-organization (business_unit) isolation
3. Financial protection (approved/issued invoices, CashReceiptAllocation, CreditNote)
4. Independent lifecycle & audit log preservation (`INVOICE_DELETED`, `OCR_DOCUMENT_DELETED`)
5. Safe post-commit private file cleanup only when unreferenced
6. Duplicate SHA-256 409 Conflict handling (no redundant docs/jobs created)
7. Real DB Distributor matching (`DocumentValidationService._match_distributor`) without arbitrary first-row fallback
"""

import os
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.invoice import CreditNote, Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, OCRProcessingJob
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService

limiter.enabled = False
JPEG_HEADER = b"\xff\xd8\xff\xe0"


def _make_user(
    db,
    email: str,
    role: str,
    full_name: str,
    business_unit: str = "Pharma-A",
    manager_id=None,
) -> User:
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        return existing
    u = User(
        email=email,
        full_name=full_name,
        role=role,
        region="Cairo",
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


def _client_for(email: str) -> TestClient:
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": "Pass123!"})
    assert r.status_code == 200, f"Login failed for {email}: {r.text}"
    return c


class TestInvoiceDeletionAndMatching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = SessionLocal()
        cls.uid = uuid.uuid4().hex[:6]

        cls.admin = _make_user(cls.db, f"del_admin_{cls.uid}@navigen.com", "admin", f"Del Admin {cls.uid}", "BU-Alpha")
        cls.bum_a = _make_user(cls.db, f"del_bum_a_{cls.uid}@navigen.com", "business_unit_manager", f"BUM A {cls.uid}", "BU-Alpha")
        cls.bum_b = _make_user(cls.db, f"del_bum_b_{cls.uid}@navigen.com", "business_unit_manager", f"BUM B {cls.uid}", "BU-Beta")
        cls.rep_a = _make_user(cls.db, f"del_rep_a_{cls.uid}@navigen.com", "rep", f"Rep A {cls.uid}", "BU-Alpha", manager_id=cls.bum_a.id)
        cls.rep_b = _make_user(cls.db, f"del_rep_b_{cls.uid}@navigen.com", "rep", f"Rep B {cls.uid}", "BU-Beta", manager_id=cls.bum_b.id)
        cls.mkt = _make_user(cls.db, f"del_mkt_{cls.uid}@navigen.com", "marketing_manager", f"Mkt {cls.uid}", "BU-Alpha")

        cls.dist = Distributor(
            code=f"DIST-DEL-{cls.uid}",
            name=f"Al Shifa Pharma Distribution {cls.uid}",
            name_ar=f"الشفا لتوزيع الأدوية {cls.uid}",
            governorate="Cairo",
            is_active=True,
        )
        cls.db.add(cls.dist)

        cls.prod = Product(
            code=f"SKU-DEL-{cls.uid}",
            name=f"Salater Tablets {cls.uid}",
            current_price=Decimal("360.00"),
            is_active=True,
        )
        cls.db.add(cls.prod)
        cls.db.commit()
        cls.db.refresh(cls.dist)
        cls.db.refresh(cls.prod)

        cls.admin_client = _client_for(cls.admin.email)
        cls.bum_a_client = _client_for(cls.bum_a.email)
        cls.bum_b_client = _client_for(cls.bum_b.email)
        cls.rep_a_client = _client_for(cls.rep_a.email)
        cls.rep_b_client = _client_for(cls.rep_b.email)
        cls.mkt_client = _client_for(cls.mkt.email)

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        cls.db.close()

    def _create_invoice(self, status: str = "draft", rep_id=None) -> Invoice:
        inv_num = f"INV-DEL-{uuid.uuid4().hex[:8].upper()}"
        inv = Invoice(
            invoice_number=inv_num,
            order_number=inv_num,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            distributor_id=self.dist.id,
            issue_date=date.today(),
            supply_date=date.today(),
            due_date=date.today(),
            currency="EGP",
            subtotal=Decimal("360.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("360.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("360.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("360.00"),
            status=status,
            created_by_id=rep_id or self.rep_a.id,
        )
        self.db.add(inv)
        self.db.flush()
        self.db.add(
            InvoiceLine(
                invoice_id=inv.id,
                order_line_id=None,
                product_id=self.prod.id,
                product_name=self.prod.name,
                invoiced_package_quantity=Decimal("1.0000"),
                invoiced_quantity=Decimal("1.0000"),
                base_unit="unit",
                unit_price=Decimal("360.0000"),
                line_subtotal=Decimal("360.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("360.00"),
            )
        )
        self.db.commit()
        self.db.refresh(inv)
        return inv

    # ── Commercial Invoice Deletion ──────────────────────────────────────────

    def test_01_authorized_draft_invoice_deletion_and_audit_preservation(self):
        inv = self._create_invoice(status="draft", rep_id=self.rep_a.id)
        inv_id = inv.id
        inv_id_str = str(inv_id)
        inv_num = inv.invoice_number

        r = self.bum_a_client.delete(
            f"/api/v1/invoices/{inv_id_str}?reason=Duplicate%20draft%20cleanup"
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "deleted")
        self.assertEqual(body["invoice_number"], inv_num)

        self.db.expire_all()
        self.assertIsNone(self.db.query(Invoice).filter(Invoice.id == inv_id).first())

        audit = (
            self.db.query(AuditLog)
            .filter(AuditLog.action == "INVOICE_DELETED", AuditLog.target_id == inv_id_str)
            .first()
        )
        self.assertIsNotNone(audit)
        self.assertEqual(audit.old_value["invoice_number"], inv_num)
        self.assertEqual(audit.new_value["reason"], "Duplicate draft cleanup")

    def test_02_unauthorized_and_cross_org_invoice_deletion_rejected(self):
        inv = self._create_invoice(status="draft", rep_id=self.rep_a.id)

        # Rep and marketing_manager cannot delete commercial invoices
        self.assertEqual(self.rep_a_client.delete(f"/api/v1/invoices/{inv.id}").status_code, 403)
        self.assertEqual(self.mkt_client.delete(f"/api/v1/invoices/{inv.id}").status_code, 403)

        # BUM in a different business_unit (BU-Beta vs BU-Alpha) cannot delete
        self.assertEqual(self.bum_b_client.delete(f"/api/v1/invoices/{inv.id}").status_code, 403)

        # Invoice still exists
        self.db.expire_all()
        self.assertIsNotNone(self.db.query(Invoice).filter(Invoice.id == inv.id).first())

    def test_03_issued_and_financially_referenced_invoices_protected(self):
        # Issued invoice cannot be deleted
        issued = self._create_invoice(status="issued", rep_id=self.rep_a.id)
        r_iss = self.admin_client.delete(f"/api/v1/invoices/{issued.id}")
        self.assertEqual(r_iss.status_code, 400)
        self.assertIn("draft", r_iss.json()["detail"].lower())

        # Draft invoice referenced by a CashReceiptAllocation cannot be deleted
        draft_paid = self._create_invoice(status="draft", rep_id=self.rep_a.id)
        receipt = CashReceipt(
            receipt_number=f"RCV-DEL-{uuid.uuid4().hex[:6]}",
            distributor_id=self.dist.id,
            receipt_date=date.today(),
            currency="EGP",
            amount=Decimal("100.00"),
            unallocated_amount=Decimal("0.00"),
            status="confirmed",
            created_by_id=self.admin.id,
        )
        self.db.add(receipt)
        self.db.flush()
        alloc = CashReceiptAllocation(
            receipt_id=receipt.id,
            invoice_id=draft_paid.id,
            allocated_amount=Decimal("100.00"),
        )
        self.db.add(alloc)
        self.db.commit()

        r_alloc = self.admin_client.delete(f"/api/v1/invoices/{draft_paid.id}")
        self.assertEqual(r_alloc.status_code, 400)
        self.assertIn("cash receipt", r_alloc.json()["detail"].lower())

        # Draft invoice referenced by a CreditNote cannot be deleted
        draft_cn = self._create_invoice(status="draft", rep_id=self.rep_a.id)
        cn = CreditNote(
            credit_note_number=f"CN-DEL-{uuid.uuid4().hex[:6]}",
            invoice_id=draft_cn.id,
            distributor_id=self.dist.id,
            issue_date=date.today(),
            currency="EGP",
            subtotal=Decimal("50.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("50.00"),
            reason="Test credit note protection",
            status="approved",
            created_by_id=self.admin.id,
        )
        self.db.add(cn)
        self.db.commit()

        r_cn = self.admin_client.delete(f"/api/v1/invoices/{draft_cn.id}")
        self.assertEqual(r_cn.status_code, 400)
        self.assertIn("credit note", r_cn.json()["detail"].lower())

    def test_04_deleting_draft_invoice_preserves_linked_ocr_document(self):
        inv = self._create_invoice(status="draft", rep_id=self.rep_a.id)
        payload = JPEG_HEADER + b"linked_inv_" + uuid.uuid4().bytes
        doc = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=payload,
            filename="linked.jpg",
            mime_type="image/jpeg",
            user_id=self.rep_a.id,
            auto_process=False,
        )
        doc.status = "approved"
        doc.created_draft_invoice_id = inv.id
        self.db.commit()

        r = self.admin_client.delete(f"/api/v1/invoices/{inv.id}")
        self.assertEqual(r.status_code, 200, r.text)

        self.db.expire_all()
        surviving_doc = self.db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
        self.assertIsNotNone(surviving_doc)
        self.assertIsNone(surviving_doc.created_draft_invoice_id)

    # ── OCR Document Deletion & Private File Cleanup ─────────────────────────

    def test_05_ocr_document_deletion_scoping_file_cleanup_and_audit(self):
        payload = JPEG_HEADER + b"ocr_del_unique_" + uuid.uuid4().bytes
        doc = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=payload,
            filename="del_ocr.jpg",
            mime_type="image/jpeg",
            user_id=self.rep_a.id,
            auto_process=False,
        )
        doc.status = "failed"
        self.db.commit()
        file_path = doc.file_path
        self.assertTrue(os.path.exists(file_path))

        # Cross-org BUM (BU-Beta) and cross-rep (Rep B) rejected
        self.assertEqual(self.bum_b_client.delete(f"/api/v1/ocr/documents/{doc.id}").status_code, 403)
        self.assertEqual(self.rep_b_client.delete(f"/api/v1/ocr/documents/{doc.id}").status_code, 403)
        self.assertTrue(os.path.exists(file_path))

        doc_id = doc.id
        doc_id_str = str(doc_id)
        # Same-BU BUM can delete eligible failed OCR document
        r = self.bum_a_client.delete(f"/api/v1/ocr/documents/{doc_id_str}?reason=Corrupt%20scan")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "deleted")

        self.db.expire_all()
        self.assertIsNone(self.db.query(InvoiceDocument).filter(InvoiceDocument.id == doc_id).first())
        self.assertFalse(os.path.exists(file_path), "Unreferenced private OCR file should be removed post-commit")

        audit = (
            self.db.query(AuditLog)
            .filter(AuditLog.action == "OCR_DOCUMENT_DELETED", AuditLog.target_id == doc_id_str)
            .first()
        )
        self.assertIsNotNone(audit)
        self.assertEqual(audit.new_value["reason"], "Corrupt scan")

    def test_06_approved_ocr_doc_and_shared_file_protection(self):
        payload = JPEG_HEADER + b"ocr_prot_" + uuid.uuid4().bytes
        doc = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=payload,
            filename="approved_ocr.jpg",
            mime_type="image/jpeg",
            user_id=self.rep_a.id,
            auto_process=False,
        )
        doc.status = "approved"
        self.db.commit()

        # Approved OCR doc cannot be deleted
        r = self.admin_client.delete(f"/api/v1/ocr/documents/{doc.id}")
        self.assertEqual(r.status_code, 400)

        # Shared file test: two documents referencing same file_path -> deleting one keeps file intact
        doc_a = DocumentIntakeService.save_uploaded_document(
            db=self.db,
            file_bytes=JPEG_HEADER + b"shared_file_" + uuid.uuid4().bytes,
            filename="shared_a.jpg",
            mime_type="image/jpeg",
            user_id=self.rep_a.id,
            auto_process=False,
        )
        doc_a.status = "rejected"
        doc_b = InvoiceDocument(
            document_number=f"DOC-SHARED-{uuid.uuid4().hex[:6]}",
            file_path=doc_a.file_path,
            original_filename="shared_b.jpg",
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            file_size_bytes=doc_a.file_size_bytes,
            mime_type="image/jpeg",
            status="rejected",
            submitted_by_id=self.rep_a.id,
        )
        self.db.add(doc_b)
        self.db.commit()

        r_del_a = self.admin_client.delete(f"/api/v1/ocr/documents/{doc_a.id}")
        self.assertEqual(r_del_a.status_code, 200)
        self.assertTrue(os.path.exists(doc_b.file_path), "Shared file must NOT be deleted while still referenced")

    # ── Duplicate 409 Conflict & Real DB Matching ────────────────────────────

    def test_07_duplicate_upload_returns_409_and_creates_no_extra_records(self):
        payload = JPEG_HEADER + b"dup409_test_" + uuid.uuid4().bytes
        r1 = self.rep_a_client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("dup1.jpg", payload, "image/jpeg")},
        )
        self.assertEqual(r1.status_code, 201, r1.text)
        doc1_id = r1.json()["id"]
        doc1_num = r1.json()["document_number"]

        docs_before = self.db.query(InvoiceDocument).count()
        jobs_before = self.db.query(OCRProcessingJob).count()

        r2 = self.rep_a_client.post(
            "/api/v1/ocr/upload?auto_process=true",
            files={"file": ("dup2.jpg", payload, "image/jpeg")},
        )
        self.assertEqual(r2.status_code, 409, r2.text)
        detail = r2.json()["detail"]
        self.assertEqual(detail["code"], "DUPLICATE_DOCUMENT")
        self.assertEqual(detail["existing_document_id"], doc1_id)
        self.assertEqual(detail["existing_document_number"], doc1_num)
        self.assertIn(detail["existing_status"], ("uploaded", "queued"))

        self.assertEqual(self.db.query(InvoiceDocument).count(), docs_before)
        self.assertEqual(self.db.query(OCRProcessingJob).count(), jobs_before)

    def test_08_real_db_distributor_matching_no_arbitrary_fallback(self):
        # Exact Arabic distributor name matches real DB Distributor record
        doc_match = InvoiceDocument(
            document_number=f"DOC-MATCH-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/m.jpg",
            original_filename="m.jpg",
            file_size_bytes=10,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            source="website",
            status="needs_review",
            customer_name=f"الشفا لتوزيع الأدوية {self.uid}",
            buyer_name=f"الشفا لتوزيع الأدوية {self.uid}",
            submitted_by_id=self.rep_a.id,
        )
        DocumentValidationService._match_customer_account(self.db, doc_match)
        self.assertEqual(doc_match.distributor_id, self.dist.id)

        # Unrelated company name returns None rather than substituting arbitrary first row
        doc_unmatched = InvoiceDocument(
            document_number=f"DOC-UNM-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/u.jpg",
            original_filename="u.jpg",
            file_size_bytes=10,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            source="website",
            status="needs_review",
            customer_name="Unknown Phantom Corp XYZ 99999",
            buyer_name="Unknown Phantom Corp XYZ 99999",
            submitted_by_id=self.rep_a.id,
        )
        DocumentValidationService._match_customer_account(self.db, doc_unmatched)
        self.assertIsNone(doc_unmatched.distributor_id)

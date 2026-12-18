"""
P0 Invoice Authorization Security Tests (navigen_test_db only).
Verifies Admin-only enforcement for:
1. Issuing commercial invoices (POST /api/v1/invoices/{id}/issue).
2. Approving OCR invoice documents (POST /api/v1/ocr/documents/{id}/review action='approve').
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"p0_auth_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"P0 {role}",
        password_hash="x",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_commercial_invoice_issue_is_admin_only():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        hco = HCO(
            name=f"P0 Pharmacy {uuid.uuid4().hex[:5]}",
            name_ar="صيدلية اختبار الصلاحيات",
            hco_type="pharmacy",
            is_active=True,
        )
        prod = Product(
            code=f"PRD-P0-{uuid.uuid4().hex[:5]}",
            name=f"P0 Drug {uuid.uuid4().hex[:5]}",
            name_ar="دواء اختبار",
            is_active=True,
        )
        db.add_all([hco, prod])
        db.flush()

        inv = Invoice(
            invoice_number=f"INV-P0-{uuid.uuid4().hex[:6].upper()}",
            hco_id=hco.id,
            issue_date=date.today(),
            currency="EGP",
            status="draft",
            subtotal=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("500.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("500.00"),
            created_by_id=admin.id,
        )
        db.add(inv)
        db.flush()
        db.add(
            InvoiceLine(
                invoice_id=inv.id,
                product_id=prod.id,
                product_name=prod.name,
                invoiced_package_quantity=Decimal("5"),
                invoiced_quantity=Decimal("5"),
                base_unit="unit",
                unit_price=Decimal("100.00"),
                line_subtotal=Decimal("500.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("500.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            )
        )
        db.commit()

        client = TestClient(app)
        for non_admin_role in ("business_unit_manager", "first_line_manager", "rep", "marketing_manager"):
            actor = _get_or_create_user(db, non_admin_role)
            app.dependency_overrides[get_current_user] = lambda u=actor: u
            res = client.post(f"/api/v1/invoices/{inv.id}/issue")
            assert res.status_code == 403, f"Expected 403 for {non_admin_role}, got {res.status_code}: {res.text}"

            db.expire_all()
            inv_check = db.query(Invoice).filter(Invoice.id == inv.id).first()
            assert inv_check.status == "draft"
            assert inv_check.issued_at is None
            assert inv_check.issued_by_id is None

        # Admin can issue
        app.dependency_overrides[get_current_user] = lambda: admin
        res_admin = client.post(f"/api/v1/invoices/{inv.id}/issue")
        assert res_admin.status_code == 200, res_admin.text
        assert res_admin.json()["status"] == "issued"
    finally:
        app.dependency_overrides.clear()
        db.rollback()
        db.close()


def test_ocr_invoice_approve_is_admin_only():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        wh = Warehouse(
            code=f"WH-P0-{uuid.uuid4().hex[:5]}",
            name=f"P0 WH {uuid.uuid4().hex[:4]}",
            warehouse_type="main",
            is_active=True,
        )
        hco = HCO(
            name=f"P0 OCR Pharm {uuid.uuid4().hex[:5]}",
            name_ar="صيدلية او سي ار",
            hco_type="pharmacy",
            is_active=True,
        )
        prod = Product(
            code=f"PRD-P0O-{uuid.uuid4().hex[:5]}",
            name=f"P0 OCR Drug {uuid.uuid4().hex[:5]}",
            name_ar="دواء او سي ار",
            is_active=True,
        )
        db.add_all([wh, hco, prod])
        db.flush()

        batch = Batch(
            product_id=prod.id,
            batch_number=f"B-{uuid.uuid4().hex[:5]}",
            expiry_date=date.today() + timedelta(days=365),
        )
        db.add(batch)
        db.flush()

        bal = StockBalance(
            product_id=prod.id,
            warehouse_id=wh.id,
            batch_id=batch.id,
            quantity=Decimal("50.0000"),
        )
        db.add(bal)
        db.flush()

        doc = InvoiceDocument(
            document_number=f"DOC-P0-{uuid.uuid4().hex[:6].upper()}",
            file_path="D:/CRM-V3/backend/uploads/test_dummy.jpg",
            original_filename="test_dummy.jpg",
            file_size_bytes=512,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            page_count=1,
            source="website",
            status="needs_review",
            direction="sale",
            source_warehouse_id=wh.id,
            hco_id=hco.id,
            order_number=f"ORD-{uuid.uuid4().hex[:5]}",
            supply_date=date.today(),
            customer_name=hco.name_ar,
            currency="EGP",
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("200.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()

        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                description=prod.name_ar,
                product_name=prod.name_ar,
                matched_product_id=prod.id,
                quantity=Decimal("2.0000"),
                unit_price=Decimal("100.0000"),
                discount=Decimal("0.00"),
                line_subtotal=Decimal("200.00"),
                line_total=Decimal("200.00"),
                batch_number=batch.batch_number,
            )
        )
        db.commit()

        cash_before = db.query(CashReceipt).count()
        mv_before = db.query(StockMovement).count()
        inv_before = db.query(Invoice).count()

        client = TestClient(app)
        for non_admin_role in ("business_unit_manager", "first_line_manager", "rep", "marketing_manager"):
            actor = _get_or_create_user(db, non_admin_role)
            app.dependency_overrides[get_current_user] = lambda u=actor: u
            res = client.post(f"/api/v1/ocr/documents/{doc.id}/review", json={"action": "approve"})
            assert res.status_code == 403, f"Expected 403 for {non_admin_role}, got {res.status_code}: {res.text}"

            db.expire_all()
            doc_check = db.query(InvoiceDocument).filter(InvoiceDocument.id == doc.id).first()
            assert doc_check.status == "needs_review"
            assert doc_check.posted_at is None
            assert doc_check.created_draft_invoice_id is None
            assert db.query(CashReceipt).count() == cash_before
            assert db.query(StockMovement).count() == mv_before
            assert db.query(Invoice).count() == inv_before

        # Admin can approve
        app.dependency_overrides[get_current_user] = lambda: admin
        res_admin = client.post(f"/api/v1/ocr/documents/{doc.id}/review", json={"action": "approve"})
        assert res_admin.status_code == 200, res_admin.text
        assert res_admin.json()["status"] == "approved"
        assert res_admin.json()["posted_at"] is not None
    finally:
        app.dependency_overrides.clear()
        db.rollback()
        db.close()

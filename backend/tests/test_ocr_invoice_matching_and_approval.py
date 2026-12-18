"""
Regression tests for Navigen OCR Invoice Matching, Provenance, Validation & Sale Approval.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService


def _get_or_create_user(db, role: str = "admin") -> User:
    u = db.query(User).filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved").first()
    if u:
        return u
    u = User(
        email=f"ocr_reg_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"Test {role.title()}",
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


def _make_doc(
    db,
    submitter: User,
    customer_name: str | None = None,
    employee_name: str | None = None,
    direction: str | None = None,
    source_warehouse_id=None,
    total_amount: Decimal | None = Decimal("10800.00"),
    prev_bal: Decimal | None = Decimal("35973.75"),
    curr_bal: Decimal | None = Decimal("46773.75"),
    prev_derived: bool = True,
) -> InvoiceDocument:
    doc = InvoiceDocument(
        document_number=f"DOC-TEST-{uuid.uuid4().hex[:8].upper()}",
        file_path="D:/CRM-V3/backend/uploads/test_dummy.jpg",
        original_filename="test_dummy.jpg",
        file_size_bytes=1024,
        file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        mime_type="image/jpeg",
        page_count=1,
        source="website",
        status="needs_review",
        direction=direction,
        source_warehouse_id=source_warehouse_id,
        order_number=f"ORD-{uuid.uuid4().hex[:6]}",
        supply_date=date.today(),
        customer_name=customer_name,
        buyer_name=customer_name,
        employee_name=employee_name,
        currency="EGP",
        tax_amount=Decimal("0.00"),
        total_amount=total_amount,
        previous_account_balance=prev_bal,
        current_account_balance=curr_bal,
        extra_fields={"previous_account_balance_derived": prev_derived} if prev_derived else {},
        submitted_by_id=submitter.id,
    )
    db.add(doc)
    db.flush()
    return doc


# ── 1. Customer Matching & Selection ──────────────────────────────────────────

def test_customer_arabic_ocr_variation_ranking_and_manual_selection():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        uid = uuid.uuid4().hex[:5]
        hco = HCO(
            name=f"Grand Hagar & Shorouk Pharma Store {uid}",
            name_ar=f"مخزن جراند هاجر وشروق {uid} لتجارة وتوزيع الأدوية",
            hco_type="pharmacy",
            is_active=True,
        )
        unrelated = HCO(
            name=f"Al Noor Drug Store {uuid.uuid4().hex[:5]}",
            name_ar="مخزن النور لتجارة الأدوية",
            hco_type="pharmacy",
            is_active=True,
        )
        db.add_all([hco, unrelated])
        db.flush()

        doc = _make_doc(db, admin, customer_name=f"مخزن جراند هاجر وشروق {uid} لتجارة يتوزع الأدوية")
        ranked = DocumentValidationService.rank_customer_candidates(db, doc.customer_name or "", limit=10)
        assert ranked[0]["id"] == str(hco.id)
        assert ranked[0]["score"] >= 85.0
        assert "Arabic OCR spelling tolerance" in ranked[0]["explanation"]
        # Generic-word-only match ('مخزن', 'لتجارة', 'الأدوية') must be capped low
        unrelated_row = next(r for r in ranked if r["id"] == str(unrelated.id))
        assert unrelated_row["score"] <= 45.0

        # Manual selection persists hco_id and preserves raw OCR text
        DocumentIntakeService.review_document(
            db,
            doc.id,
            action="correct",
            reviewer=admin,
            updates={"hco_id": str(hco.id), "customer_name": hco.name_ar},
        )
        db.refresh(doc)
        assert doc.hco_id == hco.id
        assert doc.extra_fields.get("raw_ocr_customer_name") == f"مخزن جراند هاجر وشروق {uid} لتجارة يتوزع الأدوية"
    finally:
        db.rollback()
        db.close()


def test_customer_ambiguous_candidates_not_auto_selected_and_unresolved_blocks():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        d1 = Distributor(name="Grand Hagar East", name_ar="مخزن جراند هاجر شرق", code=f"D-{uuid.uuid4().hex[:5]}", is_active=True)
        d2 = Distributor(name="Grand Hagar West", name_ar="مخزن جراند هاجر غرب", code=f"D-{uuid.uuid4().hex[:5]}", is_active=True)
        db.add_all([d1, d2])
        db.flush()

        doc = _make_doc(db, admin, customer_name="مخزن جراند هاجر", direction="sale")
        DocumentValidationService._match_customer_account(db, doc)
        # Ambiguous: neither should be silently auto-selected
        assert doc.distributor_id is None
        assert doc.hco_id is None

        val = DocumentIntakeService.get_approval_validation(db, doc)
        assert val["can_approve"] is False
        assert any(b["code"] == "unresolved_customer" for b in val["blockers"])
    finally:
        db.rollback()
        db.close()


# ── 2. Employee / HCP Distinction ─────────────────────────────────────────────

def test_employee_hcp_never_assigned_and_optional_for_sale():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        hcp = HCP(full_name="Dr. Sherin Ali", full_name_ar="د/شيرين على", is_active=True)
        db.add(hcp)
        db.flush()

        doc = _make_doc(db, admin, employee_name="د/شيرين على", direction="sale")
        DocumentValidationService._match_employee(db, doc)
        assert doc.employee_id is None
        assert doc.extra_fields.get("raw_ocr_employee_name") == "د/شيرين على"
        distinction = doc.extra_fields.get("employee_hcp_distinction") or {}
        assert distinction.get("classification") == "hcp_matched"
        assert distinction.get("matched_hcp_id") == str(hcp.id)

        val = DocumentIntakeService.get_approval_validation(db, doc)
        assert not any(b["field"] == "employee" for b in val["blockers"])
        assert any(w["code"] == "optional_employee_unmatched" and w["mandatory"] is False for w in val["warnings"])
    finally:
        db.rollback()
        db.close()


# ── 3. Product Matching ───────────────────────────────────────────────────────

def test_product_package_size_and_dosage_form_conflict_prevent_auto_match():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        uid = uuid.uuid4().hex[:5]
        prod_tab = Product(
            code=f"PRD-{uid}-T",
            name=f"bevato_tab_{uid}",
            name_ar=f"بيفاتو {uid} 30 قرص",
            dosage_form="tablet",
            standard_pack="30 tablets / box",
            is_active=True,
        )
        prod_syrup = Product(
            code=f"PRD-{uid}-S",
            name=f"bevato_syr_{uid}",
            name_ar=f"بيفاتو {uid} شراب",
            dosage_form="syrup",
            is_active=True,
        )
        db.add_all([prod_tab, prod_syrup])
        db.flush()

        doc = _make_doc(db, admin, direction="sale")
        line_pack = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description=f"بيفاتو {uid} مكمل غذائي 3 قرص D-34-3",
            product_name=f"بيفاتو {uid} مكمل غذائي 3 قرص D-34-3",
            quantity=Decimal("40"),
            unit_price=Decimal("360"),
            line_total=Decimal("10800.00"),
            batch_number="2602",
        )
        line_form = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=2,
            description=f"بيفاتو {uid} 30 قرص",
            product_name=f"بيفاتو {uid} 30 قرص",
            quantity=Decimal("1"),
            unit_price=Decimal("100"),
            line_total=Decimal("100.00"),
            batch_number="2602",
        )
        db.add_all([line_pack, line_form])
        db.flush()

        DocumentValidationService._match_products(db, [line_pack, line_form], document=doc)
        # Line 1: 3 قرص vs 30 قرص -> package_size_conflict must block auto-match
        assert line_pack.matched_product_id is None
        sug = line_pack.extra_fields.get("suggested_product_match") or {}
        assert sug.get("package_size_conflict") is True

        # Check dosage_form_conflict explicitly
        ranked_syrup = DocumentValidationService.rank_product_candidates(db, f"بيفاتو {uid} شراب", limit=5)
        tab_cand = next(c for c in ranked_syrup if c["product_id"] == str(prod_tab.id))
        assert tab_cand["dosage_form_conflict"] is True

        # Approval must be blocked while line_pack is unresolved
        val = DocumentIntakeService.get_approval_validation(db, doc)
        assert any(b["code"] == "unresolved_product" and b["line_number"] == 1 for b in val["blockers"])

        # Manual selection persists matched_product_id
        DocumentIntakeService.patch_document_line(
            db, doc.id, line_pack.id, {"product_id": str(prod_tab.id)}, reviewer=admin
        )
        db.refresh(line_pack)
        assert line_pack.matched_product_id == prod_tab.id
    finally:
        db.rollback()
        db.close()


# ── 4. Financial Provenance & Balance Separation ──────────────────────────────

def test_financial_provenance_preserved_on_human_correction():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        doc = _make_doc(
            db,
            admin,
            total_amount=Decimal("10800.00"),
            prev_bal=Decimal("35973.75"),
            curr_bal=Decimal("46773.75"),
            prev_derived=True,
        )
        assert doc.field_sources["previous_account_balance"] == "derived"

        DocumentIntakeService.review_document(
            db,
            doc.id,
            action="correct",
            reviewer=admin,
            updates={"previous_account_balance": "35973.75"},
        )
        db.refresh(doc)
        prov = doc.extra_fields.get("field_provenance", {}).get("previous_account_balance", {})
        assert prov.get("source") == "human_corrected"
        assert prov.get("derived_value") == "35973.75"
        assert prov.get("human_corrected_value") == "35973.75"
        assert doc.field_sources["previous_account_balance"] == "human_corrected"
    finally:
        db.rollback()
        db.close()


# ── 5. Direction, Sale Approval, Idempotency & RBAC ───────────────────────────

def test_sale_approval_idempotency_no_cash_in_and_rbac():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")

        wh = Warehouse(
            code=f"WH-REG-{uuid.uuid4().hex[:5]}",
            name=f"Reg WH {uuid.uuid4().hex[:4]}",
            warehouse_type="main",
            is_active=True,
        )
        hco = HCO(
            name=f"Pharmacy {uuid.uuid4().hex[:4]}",
            name_ar="صيدلية الاختبار",
            hco_type="pharmacy",
            is_active=True,
        )
        prod = Product(
            code=f"PRD-REG-{uuid.uuid4().hex[:5]}",
            name=f"Bevato Reg {uuid.uuid4().hex[:4]}",
            name_ar="بيفاتو 30 قرص",
            is_active=True,
        )
        db.add_all([wh, hco, prod])
        db.flush()

        batch = Batch(
            product_id=prod.id,
            batch_number="2602",
            expiry_date=date.today() + timedelta(days=365),
        )
        db.add(batch)
        db.flush()

        bal = StockBalance(
            product_id=prod.id,
            warehouse_id=wh.id,
            batch_id=batch.id,
            quantity=Decimal("100.0000"),
        )
        db.add(bal)
        db.flush()

        doc = _make_doc(
            db,
            admin,
            customer_name="صيدلية الاختبار",
            employee_name="د/شيرين على",
            direction=None,
            source_warehouse_id=None,
            total_amount=Decimal("10800.00"),
        )
        line = InvoiceDocumentLine(
            document_id=doc.id,
            line_number=1,
            description="بيفاتو 30 قرص",
            product_name="بيفاتو 30 قرص",
            matched_product_id=prod.id,
            quantity=Decimal("40.0000"),
            unit_price=Decimal("360.0000"),
            discount=Decimal("3600.00"),
            discount_value=Decimal("25.00"),
            discount_type="percentage",
            line_subtotal=Decimal("14400.00"),
            line_total=Decimal("10800.00"),
            batch_number="2602",
        )
        db.add(line)
        db.commit()

        # Unauthorized role (rep) cannot approve
        with pytest.raises(HTTPException) as exc_rbac:
            DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=rep)
        assert exc_rbac.value.status_code == 403

        # Missing direction & warehouse blocks approval
        val_before = DocumentIntakeService.get_approval_validation(db, doc)
        assert val_before["can_approve"] is False
        codes = {b["code"] for b in val_before["blockers"]}
        assert "missing_direction" in codes
        assert "unresolved_customer" in codes

        # Apply valid selections (without employee_id!)
        DocumentIntakeService.review_document(
            db,
            doc.id,
            action="correct",
            reviewer=admin,
            updates={
                "direction": "sale",
                "source_warehouse_id": str(wh.id),
                "hco_id": str(hco.id),
            },
        )
        db.refresh(doc)
        val_after = DocumentIntakeService.get_approval_validation(db, doc)
        assert val_after["can_approve"] is True

        cash_count_before = db.query(CashReceipt).count()
        DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=admin)
        db.refresh(doc)
        assert doc.status == "approved"
        assert doc.posted_at is not None
        assert doc.created_draft_invoice_id is not None

        # Zero Cash-In receipts created
        assert db.query(CashReceipt).count() == cash_count_before

        # Stock deducted from explicit warehouse
        db.refresh(bal)
        assert bal.quantity == Decimal("60.0000")

        # Repeated approval does not duplicate invoice or stock movement
        with pytest.raises(HTTPException) as exc_dup:
            DocumentIntakeService.review_document(db, doc.id, action="approve", reviewer=admin)
        assert exc_dup.value.status_code == 409
        assert db.query(Invoice).filter(Invoice.source_ocr_document_id == doc.id).count() == 1
        assert db.query(StockMovement).filter(StockMovement.reference_number == doc.posting_key).count() == 1
    finally:
        db.rollback()
        db.close()

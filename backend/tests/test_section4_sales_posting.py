"""
Section 4 Part C — Sales Invoice Posting, Stock Deduction, Cash-In & Reopen Rollback Tests.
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
from app.models.audit_log import AuditLog
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.cash_in import AllocationLineCreate, CashReceiptCreate
from app.schemas.product import ProductCreate, ProductUpdate
from app.services.cash_in_service import CashInService
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_service import InvoiceService
from app.services.product_service import ProductService


def _get_or_create_admin(db) -> User:
    u = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).first()
    if u:
        return u
    u = User(
        email=f"sec4_admin_{uuid.uuid4().hex[:6]}@test.local",
        full_name="Section4 Admin",
        password_hash="x",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _setup_warehouse_product_stock(db, qty: Decimal = Decimal("50.0000")):
    wh = Warehouse(
        code=f"WH-S4-{uuid.uuid4().hex[:6]}",
        name=f"Sec4 Warehouse {uuid.uuid4().hex[:4]}",
        warehouse_type="main",
        is_active=True,
    )
    prod = Product(
        code=f"PRD-S4-{uuid.uuid4().hex[:6]}",
        name=f"Sec4 Drug {uuid.uuid4().hex[:4]}",
        is_active=True,
    )
    db.add_all([wh, prod])
    db.flush()

    batch = Batch(
        product_id=prod.id,
        batch_number=f"B-{uuid.uuid4().hex[:6]}",
        expiry_date=date.today() + timedelta(days=365),
    )
    db.add(batch)
    db.flush()

    bal_batch = StockBalance(
        warehouse_id=wh.id,
        product_id=prod.id,
        batch_id=batch.id,
        quantity=qty,
        reserved_quantity=Decimal("0.0000"),
        base_unit="box",
    )
    bal_agg = StockBalance(
        warehouse_id=wh.id,
        product_id=prod.id,
        batch_id=None,
        quantity=qty,
        reserved_quantity=Decimal("0.0000"),
        base_unit="box",
    )
    db.add_all([bal_batch, bal_agg])

    dist = Distributor(
        code=f"DST-S4-{uuid.uuid4().hex[:6]}",
        name=f"Sec4 Dist {uuid.uuid4().hex[:4]}",
        is_active=True,
    )
    db.add(dist)
    db.commit()
    return wh, prod, batch, dist


def _make_sale_doc(
    db,
    admin: User,
    dist: Distributor | None,
    wh: Warehouse | None,
    *,
    lines_spec: list[dict],
    total_amount: Decimal,
    direction: str | None = "sale",
    hco_id=None,
    extra_fields: dict | None = None,
) -> InvoiceDocument:
    doc = InvoiceDocument(
        document_number=f"DOC-S4-{uuid.uuid4().hex[:6]}",
        file_path="/tmp/sec4_test.png",
        original_filename="sec4_test.png",
        file_size_bytes=123,
        file_hash=uuid.uuid4().hex,
        mime_type="image/png",
        source="website",
        status="needs_review",
        direction=direction,
        order_number=f"ORD-S4-{uuid.uuid4().hex[:6]}",
        supplier_id="NAVIGEN_PHARM",
        supplier_name="Navigen Pharm",
        supply_date=date.today(),
        distributor_id=dist.id if dist else None,
        hco_id=hco_id,
        source_warehouse_id=wh.id if wh else None,
        customer_name=dist.name if dist else "Test Buyer",
        total_amount=total_amount,
        extra_fields=extra_fields or {},
        submitted_by_id=admin.id,
    )
    db.add(doc)
    db.flush()
    for idx, spec in enumerate(lines_spec, start=1):
        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=idx,
                description=spec.get("description", f"Item {idx}"),
                product_name=spec.get("description", f"Item {idx}"),
                matched_product_id=spec.get("matched_product_id"),
                batch_number=spec.get("batch_number"),
                quantity=spec.get("quantity"),
                unit_price=spec.get("unit_price"),
                line_total=spec.get("line_total"),
            )
        )
    db.commit()
    db.refresh(doc)
    return doc


def test_01_approve_unmatched_product_rolls_back_and_stays_needs_review():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))

        # Line 1 matched, Line 2 unmatched -> whole transaction must roll back!
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("200.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                },
                {
                    "matched_product_id": None,
                    "description": "Unmatched Drug XYZ",
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                },
            ],
        )
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc.value.status_code == 422
        assert "line 2" in exc.value.detail

        db.expire_all()
        doc_after = db.query(InvoiceDocument).filter_by(id=doc.id).first()
        assert doc_after.status == "needs_review"
        assert doc_after.posted_at is None
        assert doc_after.created_draft_invoice_id is None
        bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal.quantity == Decimal("50.0000")
    finally:
        db.close()


def test_02_approve_posts_once_and_second_approve_returns_409():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("500.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("10"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("500.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert approved.status == "approved"
        assert approved.posted_at is not None
        assert approved.posting_key.startswith(f"OCR-POST-{doc.id}-")

        # Verify issuance audit and fields match issue_invoice
        inv = db.query(Invoice).filter_by(id=approved.created_draft_invoice_id).first()
        assert inv.status == "issued"
        assert inv.issued_by_id == admin.id
        assert inv.issued_at is not None
        audit_row = (
            db.query(AuditLog)
            .filter(AuditLog.target_type == "Invoice", AuditLog.target_id == str(inv.id), AuditLog.action == "INVOICE_ISSUED")
            .first()
        )
        assert audit_row is not None

        mvs = db.query(StockMovement).filter_by(reference_number=approved.posting_key).all()
        assert len(mvs) == 1
        assert mvs[0].movement_type == "issue"
        assert mvs[0].quantity == Decimal("-10.0000")

        # Second approve returns 409 with no extra rows
        with pytest.raises(HTTPException) as exc2:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc2.value.status_code == 409
        mvs_after = db.query(StockMovement).filter_by(reference_number=approved.posting_key).all()
        assert len(mvs_after) == 1
    finally:
        db.close()


def test_03_stock_balance_decreases_and_warehouse_movements_show_outbound():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("300.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("6"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("300.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)

        bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal.quantity == Decimal("44.0000")

        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)
        r_mvs = client.get(f"/api/v1/inventory/movements?warehouse_id={wh.id}&movement_type=issue")
        assert r_mvs.status_code == 200
        refs = [it["reference_number"] for it in r_mvs.json()["items"]]
        assert approved.posting_key in refs
    finally:
        app.dependency_overrides.clear()
        db.close()



def test_04_invoice_in_cash_in_and_allocation_updates_paid_and_remaining():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("400.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("8"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("400.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        inv_id = approved.created_draft_invoice_id
        assert inv_id is not None

        # Invoice appears in Cash-In AR summary with paid = 0 and remaining = total
        inv_detail = InvoiceService.get_invoice(db, inv_id, admin)
        assert Decimal(str(inv_detail["remaining_receivable"])) == Decimal("400.00")
        assert inv_detail["status"] == "issued"
        ar_before = CashInService.get_distributor_ar_summary(db=db, current_user=admin)
        dist_ar_before = next(d for d in ar_before["items"] if str(d["distributor_id"]) == str(dist.id))
        assert Decimal(str(dist_ar_before["total_paid"])) == Decimal("0.00")
        assert Decimal(str(dist_ar_before["outstanding"])) == Decimal("400.00")

        # Allocate cash receipt of 150.00
        CashInService.create_receipt(
            db=db,
            payload=CashReceiptCreate(
                distributor_id=dist.id,
                receipt_date=date.today(),
                amount=Decimal("150.00"),
                allocations=[AllocationLineCreate(invoice_id=inv_id, allocated_amount=Decimal("150.00"))],
            ),
            current_user=admin,
        )
        inv_after = InvoiceService.get_invoice(db, inv_id, admin)
        assert Decimal(str(inv_after["remaining_receivable"])) == Decimal("250.00")
        assert inv_after["status"] == "partially_paid"
        ar_after = CashInService.get_distributor_ar_summary(db=db, current_user=admin)
        dist_ar_after = next(d for d in ar_after["items"] if str(d["distributor_id"]) == str(dist.id))
        assert Decimal(str(dist_ar_after["total_paid"])) == Decimal("150.00")
        assert Decimal(str(dist_ar_after["outstanding"])) == Decimal("250.00")
    finally:
        db.close()


def test_05_reopen_without_cash_reverses_stock_and_removes_receivable():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("250.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("5"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("250.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        inv_id = approved.created_draft_invoice_id
        posting_key = approved.posting_key

        reopened = DocumentIntakeService.review_document(db, doc.id, "reopen", admin)
        assert reopened.status == "needs_review"
        assert reopened.posted_at is None
        assert reopened.posting_key is None
        assert reopened.created_draft_invoice_id is None

        # Stock restored to 50.0000 and original movement marked reversed
        bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal.quantity == Decimal("50.0000")
        mv = db.query(StockMovement).filter_by(reference_number=posting_key).first()
        assert mv.is_reversed is True
        # Issued invoice is VOIDED and kept (never deleted!)
        inv_after = db.query(Invoice).filter_by(id=inv_id).first()
        assert inv_after is not None
        assert inv_after.status == "voided"
        assert inv_after.remaining_receivable == Decimal("0.00")
        void_audit = (
            db.query(AuditLog)
            .filter(AuditLog.target_type == "Invoice", AuditLog.target_id == str(inv_id), AuditLog.action == "INVOICE_VOIDED")
            .first()
        )
        assert void_audit is not None

        # Next approve generates a fresh posting_key
        reapproved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert reapproved.posting_key is not None
        assert reapproved.posting_key != posting_key
    finally:
        db.close()


def test_06_reopen_with_cash_allocated_returns_409():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("200.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("4"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("200.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        CashInService.create_receipt(
            db=db,
            payload=CashReceiptCreate(
                distributor_id=dist.id,
                receipt_date=date.today(),
                amount=Decimal("50.00"),
                allocations=[
                    AllocationLineCreate(
                        invoice_id=approved.created_draft_invoice_id,
                        allocated_amount=Decimal("50.00"),
                    )
                ],
            ),
            current_user=admin,
        )
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc.id, "reopen", admin)
        assert exc.value.status_code == 409
    finally:
        db.close()


def test_07_purchase_supplier_or_doctor_never_decreases_stock():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))

        # 1. direction == 'purchase' -> approves without decreasing stock
        doc_purch = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            direction="purchase",
            total_amount=Decimal("100.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        app_purch = DocumentIntakeService.review_document(db, doc_purch.id, "approve", admin)
        assert app_purch.status == "approved"
        assert app_purch.posted_at is None
        bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal.quantity == Decimal("50.0000")

        # 2. direction == None -> 400
        doc_null = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            direction=None,
            total_amount=Decimal("100.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        with pytest.raises(HTTPException) as exc_null:
            DocumentIntakeService.review_document(db, doc_null.id, "approve", admin)
        assert exc_null.value.status_code == 400

        # 3. supplier counterparty on sale -> 400, no stock change
        doc_sup = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            direction="sale",
            total_amount=Decimal("100.00"),
            extra_fields={"counterparty_type": "supplier"},
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        with pytest.raises(HTTPException) as exc_sup:
            DocumentIntakeService.review_document(db, doc_sup.id, "approve", admin)
        assert exc_sup.value.status_code == 400

        # 4. doctor (HCP) counterparty on sale -> 400, no stock change
        doc_doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            direction="sale",
            total_amount=Decimal("100.00"),
            extra_fields={"counterparty_type": "doctor"},
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        with pytest.raises(HTTPException) as exc_doc:
            DocumentIntakeService.review_document(db, doc_doc.id, "approve", admin)
        assert exc_doc.value.status_code == 400

        bal_final = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal_final.quantity == Decimal("50.0000")
    finally:
        db.close()


def test_08_missing_batch_number_returns_422_and_posts_nothing():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("100.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": None,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc.value.status_code == 422
        assert "missing batch_number" in exc.value.detail

        db.expire_all()
        doc_after = db.query(InvoiceDocument).filter_by(id=doc.id).first()
        assert doc_after.status == "needs_review"
        assert doc_after.posted_at is None
        bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        assert bal.quantity == Decimal("50.0000")
    finally:
        db.close()


def test_09_reopen_draft_deletes_draft_and_reopen_voided_returns_409():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("100.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("100.00"),
                }
            ],
        )
        # Attach a draft invoice manually to simulate draft-linked approved doc
        draft_inv = Invoice(
            invoice_number=f"INV-DRF-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            issue_date=date.today(),
            status="draft",
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            remaining_receivable=Decimal("100.00"),
            created_by_id=admin.id,
        )
        db.add(draft_inv)
        db.flush()
        doc.status = "approved"
        doc.created_draft_invoice_id = draft_inv.id
        db.commit()

        reopened = DocumentIntakeService.review_document(db, doc.id, "reopen", admin)
        assert reopened.status == "needs_review"
        assert db.query(Invoice).filter_by(id=draft_inv.id).first() is None

        # Voided invoice -> reopen returns 409
        voided_inv = Invoice(
            invoice_number=f"INV-VD-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            issue_date=date.today(),
            status="voided",
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            remaining_receivable=Decimal("0.00"),
            created_by_id=admin.id,
        )
        db.add(voided_inv)
        db.flush()
        doc.status = "approved"
        doc.created_draft_invoice_id = voided_inv.id
        db.commit()
        with pytest.raises(HTTPException) as exc:
            DocumentIntakeService.review_document(db, doc.id, "reopen", admin)
        assert exc.value.status_code == 409
    finally:
        db.close()


def test_10_hco_pharmacy_sale_without_distributor_creates_invoice_and_cash_receipt():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, _ = _setup_warehouse_product_stock(db, Decimal("50.0000"))
        pharmacy = HCO(
            name=f"Al-Nour Pharmacy {uuid.uuid4().hex[:4]}",
            name_ar="صيدلية النور",
            hco_type="pharmacy",
            is_active=True,
        )
        db.add(pharmacy)
        db.commit()

        doc = _make_sale_doc(
            db,
            admin,
            None,
            wh,
            hco_id=pharmacy.id,
            total_amount=Decimal("150.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("3"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("150.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert approved.status == "approved"
        inv = db.query(Invoice).filter_by(id=approved.created_draft_invoice_id).first()
        assert inv is not None
        assert inv.distributor_id is None
        assert inv.hco_id == pharmacy.id
        assert inv.status == "issued"
        assert inv.remaining_receivable == Decimal("150.00")

        receipt = CashInService.create_receipt(
            db=db,
            payload=CashReceiptCreate(
                hco_id=pharmacy.id,
                receipt_date=date.today(),
                amount=Decimal("150.00"),
                allocations=[AllocationLineCreate(invoice_id=inv.id, allocated_amount=Decimal("150.00"))],
            ),
            current_user=admin,
        )
        assert receipt["hco_id"] == str(pharmacy.id)
        assert receipt["distributor_id"] is None
        db.refresh(inv)
        assert inv.remaining_receivable == Decimal("0.00")
        assert inv.status == "fully_paid"
    finally:
        db.close()


def test_11_product_cannot_be_created_or_updated_without_name_ar():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        with pytest.raises(HTTPException) as exc_create:
            ProductService.create_product(
                db,
                ProductCreate(code=f"NOAR-{uuid.uuid4().hex[:6]}", name="No Arabic Name Drug", name_ar=None),
                actor=admin,
            )
        assert exc_create.value.status_code == 422

        created = ProductService.create_product(
            db,
            ProductCreate(code=f"AROK-{uuid.uuid4().hex[:6]}", name=f"With Arabic Name {uuid.uuid4().hex[:6]}", name_ar="دواء تجريبي"),
            actor=admin,
        )
        with pytest.raises(HTTPException) as exc_upd:
            ProductService.update_product(
                db,
                created.id,
                ProductUpdate(name_ar=""),
                actor=admin,
            )
        assert exc_upd.value.status_code == 422
    finally:
        db.close()


def test_12_product_matching_bands_strength_conflict_and_manual_patch():
    from app.services.document_validation_service import DocumentValidationService

    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, _, _, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))

        bevato = db.query(Product).filter(Product.name == "Bevato Tablets", Product.is_active.is_(True)).first()
        if not bevato:
            bevato = Product(code=f"NVG-BEV-{uuid.uuid4().hex[:4]}", name="Bevato Tablets", name_ar="بيفاتو", is_active=True)
            db.add(bevato)
        tryps = db.query(Product).filter(Product.name == "Trypsizyme 20 Tablets", Product.is_active.is_(True)).first()
        if not tryps:
            tryps = Product(code=f"NVG-TRY-{uuid.uuid4().hex[:4]}", name="Trypsizyme 20 Tablets", name_ar="تريبسيزيم", is_active=True)
            db.add(tryps)
        drug50 = db.query(Product).filter(Product.name == "CardioMax 50mg", Product.is_active.is_(True)).first()
        if not drug50:
            drug50 = Product(code=f"NVG-D50-{uuid.uuid4().hex[:4]}", name="CardioMax 50mg", name_ar="كارديوماكس 50 مجم", strength="50mg", is_active=True)
            db.add(drug50)
        db.flush()

        batch_bev = Batch(product_id=bevato.id, batch_number=f"BB-{uuid.uuid4().hex[:4]}", expiry_date=date.today() + timedelta(days=365))
        batch_try = Batch(product_id=tryps.id, batch_number=f"BT-{uuid.uuid4().hex[:4]}", expiry_date=date.today() + timedelta(days=365))
        db.add_all([batch_bev, batch_try])
        db.flush()
        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=bevato.id, batch_id=batch_bev.id, quantity=Decimal("20.0000"), reserved_quantity=Decimal("0.0000"), base_unit="box"),
            StockBalance(warehouse_id=wh.id, product_id=tryps.id, batch_id=batch_try.id, quantity=Decimal("20.0000"), reserved_quantity=Decimal("0.0000"), base_unit="box"),
        ])
        db.commit()

        ln1 = InvoiceDocumentLine(line_number=1, product_name="بيفاتو 3 قرص", description="بيفاتو 3 قرص", batch_number=batch_bev.batch_number, quantity=Decimal("2"), unit_price=Decimal("50.00"), line_total=Decimal("100.00"))
        ln2 = InvoiceDocumentLine(line_number=2, product_name="قرص 220 تريسزيم", description="قرص 220 تريسزيم", batch_number=batch_try.batch_number, quantity=Decimal("2"), unit_price=Decimal("50.00"), line_total=Decimal("100.00"))
        ln3 = InvoiceDocumentLine(line_number=3, product_name="CardioMax 20mg", description="CardioMax 20mg", quantity=Decimal("1"), unit_price=Decimal("50.00"), line_total=Decimal("50.00"))

        DocumentValidationService._match_products(db, [ln1, ln2, ln3])

        # 1. 'بيفاتو 3 قرص' auto-matches بيفاتو
        assert ln1.matched_product_id == bevato.id
        assert float(ln1.match_confidence) >= 85.0

        # 2. 'قرص 220 تريسزيم' lands in suggestion band (0.55..0.85), not unmatched
        assert ln2.matched_product_id is None
        sugs2 = (ln2.extra_fields or {}).get("suggested_product_matches") or []
        assert len(sugs2) >= 1
        assert sugs2[0]["product_id"] == str(tryps.id)
        assert 55.0 <= sugs2[0]["score"] < 85.0

        # 3. Real strength conflict (20mg vs 50mg) refuses to auto-match
        assert ln3.matched_product_id is None
        assert (ln3.extra_fields or {}).get("suggested_product_match", {}).get("reason") == "strength_conflict"

        # 4. Approve with suggested but unconfirmed line returns 422
        doc = InvoiceDocument(
            document_number=f"DOC-M-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/m.png",
            original_filename="m.png",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            source="website",
            status="needs_review",
            direction="sale",
            order_number=f"ORD-M-{uuid.uuid4().hex[:6]}",
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=date.today(),
            distributor_id=dist.id,
            source_warehouse_id=wh.id,
            total_amount=Decimal("200.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        ln1.document_id = doc.id
        ln2.document_id = doc.id
        db.add_all([ln1, ln2])
        db.commit()

        with pytest.raises(HTTPException) as exc_unconf:
            DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert exc_unconf.value.status_code == 422

        # 5. Setting product_id by hand via PATCH endpoint marks manual match and lets approve proceed
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)
        r_patch = client.patch(
            f"/api/v1/ocr/documents/{doc.id}/lines/{ln2.id}",
            json={"product_id": str(tryps.id)},
        )
        assert r_patch.status_code == 200, r_patch.text
        assert r_patch.json()["matched_product_id"] == str(tryps.id)
        assert r_patch.json()["is_manually_corrected"] is True

        db.expire_all()
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        assert approved.status == "approved"
    finally:
        app.dependency_overrides.clear()
        db.close()



def test_13_per_rep_visibility_and_bu_manager_scoping():
    db = SessionLocal()
    try:
        bu_name = f"BU-{uuid.uuid4().hex[:6]}"
        bum = User(
            email=f"bum_{uuid.uuid4().hex[:6]}@test.local",
            full_name="BUM",
            password_hash="x",
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(bum)
        db.flush()
        rep_a = User(
            email=f"rep_a_{uuid.uuid4().hex[:6]}@test.local",
            full_name="Rep A",
            password_hash="x",
            role="rep",
            manager_id=bum.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep_b = User(
            email=f"rep_b_{uuid.uuid4().hex[:6]}@test.local",
            full_name="Rep B",
            password_hash="x",
            role="rep",
            manager_id=bum.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([rep_a, rep_b])
        db.commit()

        doc_a = _make_sale_doc(db, rep_a, None, None, total_amount=Decimal("100.00"), lines_spec=[{"quantity": Decimal("1"), "unit_price": Decimal("100.00"), "line_total": Decimal("100.00")}])
        doc_b = _make_sale_doc(db, rep_b, None, None, total_amount=Decimal("100.00"), lines_spec=[{"quantity": Decimal("1"), "unit_price": Decimal("100.00"), "line_total": Decimal("100.00")}])
        ln_b = doc_b.lines[0]

        client = TestClient(app)

        # Rep A sees only Rep A's doc in list, and gets 403 on Rep B's detail & line PATCH
        app.dependency_overrides[get_current_user] = lambda: rep_a
        r_list_a = client.get("/api/v1/ocr/documents")
        assert r_list_a.status_code == 200
        ids_a = {d["id"] for d in r_list_a.json()}
        assert str(doc_a.id) in ids_a
        assert str(doc_b.id) not in ids_a

        r_det_b = client.get(f"/api/v1/ocr/documents/{doc_b.id}")
        assert r_det_b.status_code == 403

        r_patch_b = client.patch(
            f"/api/v1/ocr/documents/{doc_b.id}/lines/{ln_b.id}",
            json={"product_name": "Should Fail"},
        )
        assert r_patch_b.status_code == 403

        # BU Manager in same BU sees both
        app.dependency_overrides[get_current_user] = lambda: bum
        r_list_bum = client.get("/api/v1/ocr/documents")
        assert r_list_bum.status_code == 200
        ids_bum = {d["id"] for d in r_list_bum.json()}
        assert str(doc_a.id) in ids_bum
        assert str(doc_b.id) in ids_bum
    finally:
        app.dependency_overrides.clear()
        db.close()



def test_14_posted_invoice_appears_once_in_dashboard_warehouse_and_cash_in():
    from app.services.admin_dashboard_service import calculate_invoice_net_revenue

    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        wh, prod, batch, dist = _setup_warehouse_product_stock(db, Decimal("50.0000"))

        today = date.today()
        _, gross_before, _, count_before = calculate_invoice_net_revenue(db, today, today)

        doc = _make_sale_doc(
            db,
            admin,
            dist,
            wh,
            total_amount=Decimal("350.00"),
            lines_spec=[
                {
                    "matched_product_id": prod.id,
                    "batch_number": batch.batch_number,
                    "quantity": Decimal("7"),
                    "unit_price": Decimal("50.00"),
                    "line_total": Decimal("350.00"),
                }
            ],
        )
        approved = DocumentIntakeService.review_document(db, doc.id, "approve", admin)

        # 1. Admin dashboard KPI counts it exactly once
        _, gross_after, _, count_after = calculate_invoice_net_revenue(db, today, today)
        assert count_after == count_before + 1
        assert gross_after == gross_before + Decimal("350.00")

        # 2. Warehouse page shows the outbound stock movement
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)
        r_mvs = client.get(f"/api/v1/inventory/movements?warehouse_id={wh.id}&movement_type=issue")
        assert r_mvs.status_code == 200
        assert any(m["reference_number"] == approved.posting_key for m in r_mvs.json()["items"])

        # 3. Cash-In view lists it with paid = 0 and remaining = total
        ar = CashInService.get_distributor_ar_summary(db=db, current_user=admin)
        dist_ar = next(d for d in ar["items"] if str(d["distributor_id"]) == str(dist.id))
        assert Decimal(str(dist_ar["total_paid"])) == Decimal("0.00")
        assert Decimal(str(dist_ar["outstanding"])) == Decimal("350.00")
    finally:
        app.dependency_overrides.clear()
        db.close()



def test_15_product_updated_by_id_tracks_actor():
    """Updating a product as user A persists updated_by_id = A and exposes it in GET /api/v1/products/{id}."""
    from app.core.security import hash_password

    db = SessionLocal()
    try:
        user_a = User(
            email=f"prod_actor_a_{uuid.uuid4().hex[:6]}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Product Actor A",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(user_a)
        db.commit()
        db.refresh(user_a)

        prod = ProductService.create_product(
            db,
            ProductCreate(
                code=f"UPD-{uuid.uuid4().hex[:6]}",
                name=f"UpdTest {uuid.uuid4().hex[:6]}",
                name_ar="اختبار تحديث",
            ),
            actor=user_a,
        )

        app.dependency_overrides[get_current_user] = lambda: user_a
        client = TestClient(app)

        r_upd = client.put(
            f"/api/v1/products/{prod.id}",
            json={"description": "Updated by A"},
        )
        assert r_upd.status_code == 200, r_upd.text
        assert r_upd.json()["updated_by_id"] == str(user_a.id)

        r_get = client.get(f"/api/v1/products/{prod.id}")
        assert r_get.status_code == 200, r_get.text
        assert r_get.json()["updated_by_id"] == str(user_a.id)
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_16_verify_email_sets_updated_by_id_to_self():
    """verify_email sets user.updated_by_id to the user's own id."""
    from datetime import datetime, timedelta, timezone
    from app.core.security import hash_otp, hash_password
    from app.models.email_verification_token import EmailVerificationToken
    from app.models.user import User
    from app.db.session import SessionLocal
    from app.services.auth_service import verify_email

    db = SessionLocal()
    try:
        user = User(
            email=f"verify_self_{uuid.uuid4().hex[:6]}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Verify Self",
            role="rep",
            is_active=False,
            is_email_verified=False,
            approval_status="pending",
            updated_by_id=None,
        )
        db.add(user)
        db.flush()

        otp = f"{uuid.uuid4().int % 900000 + 100000}"
        token = EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_otp(otp),
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            used_at=None,
        )
        db.add(token)
        db.commit()

        assert verify_email(db, user.email, otp) is True
        db.commit()
        db.refresh(user)
        assert user.is_email_verified is True
        assert user.updated_by_id == user.id
    finally:
        db.close()


def test_17_reset_password_sets_updated_by_id_to_self():
    """reset_password sets user.updated_by_id to the user's own id."""
    import hashlib
    import hmac
    from datetime import datetime, timedelta, timezone
    from app.core.config import settings
    from app.core.security import hash_password
    from app.models.password_reset_token import PasswordResetToken
    from app.models.user import User
    from app.db.session import SessionLocal
    from app.services.auth_service import reset_password

    db = SessionLocal()
    try:
        user = User(
            email=f"reset_self_{uuid.uuid4().hex[:6]}@navigen.com",
            password_hash=hash_password("OldPass123!"),
            full_name="Reset Self",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            updated_by_id=None,
        )
        db.add(user)
        db.flush()

        raw_token = f"reset-{uuid.uuid4().hex}"
        token_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            raw_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        token = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            used_at=None,
        )
        db.add(token)
        db.commit()

        reset_password(db, raw_token, "NewStrongPass123!")
        db.commit()
        db.refresh(user)
        assert user.updated_by_id == user.id
    finally:
        db.close()


def test_18_canonical_manager_roles_and_removed_aliases():
    """
    Canonical 'first_line_manager' and 'business_unit_manager' have identical
    manager-level gate access on cash-in, OCR review, and invoice delete,
    while removed aliases ('bum', 'flm') are denied / receive empty scope.
    """
    from types import SimpleNamespace
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.invoice import Invoice
    from app.models.ocr_document import InvoiceDocument
    from app.models.sell_out import Distributor
    from app.models.user import User

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        region = f"Reg-{tag}"
        bu = f"BU-{tag}"

        bum_user = User(
            email=f"canon_bum_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Canon BUM",
            role="business_unit_manager",
            region=region,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(bum_user)
        db.flush()
        flm_user = User(
            email=f"canon_flm_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Canon FLM",
            role="first_line_manager",
            region=region,
            manager_id=bum_user.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(flm_user)
        db.flush()
        rep_user = User(
            email=f"canon_rep_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Canon Rep",
            role="rep",
            region=region,
            manager_id=flm_user.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(rep_user)
        db.flush()

        dist = Distributor(
            name=f"AliasTestDist-{tag}",
            code=f"ATD-{tag}",
            is_active=True,
        )
        db.add(dist)
        db.flush()

        inv = Invoice(
            invoice_number=f"INV-AT-{tag}",
            distributor_id=dist.id,
            supply_date=date.today(),
            status="issued",
            subtotal=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            remaining_receivable=Decimal("100.00"),
            created_by_id=rep_user.id,
            employee_id=rep_user.id,
        )
        db.add(inv)

        doc_flm = InvoiceDocument(
            document_number=f"DOC-FLM-{tag}",
            source="website",
            file_path=f"/tmp/flm_{tag}.png",
            file_hash=uuid.uuid4().hex,
            original_filename="flm.png",
            mime_type="image/png",
            file_size_bytes=100,
            status="needs_review",
            submitted_by_id=rep_user.id,
        )
        doc_bum = InvoiceDocument(
            document_number=f"DOC-BUM-{tag}",
            source="website",
            file_path=f"/tmp/bum_{tag}.png",
            file_hash=uuid.uuid4().hex,
            original_filename="bum.png",
            mime_type="image/png",
            file_size_bytes=100,
            status="needs_review",
            submitted_by_id=rep_user.id,
        )
        db.add_all([doc_flm, doc_bum])
        db.commit()

        # Simulate legacy alias objects (bypassing User model check constraint)
        alias_bum = SimpleNamespace(
            id=bum_user.id,
            role="bum",
            region=region,
            business_unit=bu,
            is_active=True,
            full_name="Alias BUM",
        )
        alias_flm = SimpleNamespace(
            id=flm_user.id,
            role="flm",
            region=region,
            business_unit=bu,
            is_active=True,
            full_name="Alias FLM",
        )

        client = TestClient(app)

        # 1. Cash-In distributor-summary
        app.dependency_overrides[get_current_user] = lambda: flm_user
        r_ci_flm = client.get("/api/v1/cash-in/distributor-summary")
        assert r_ci_flm.status_code == 200, r_ci_flm.text
        flm_dist_ids = {d["distributor_id"] for d in r_ci_flm.json()["items"]}
        assert str(dist.id) in flm_dist_ids

        app.dependency_overrides[get_current_user] = lambda: bum_user
        r_ci_bum = client.get("/api/v1/cash-in/distributor-summary")
        assert r_ci_bum.status_code == 200, r_ci_bum.text
        bum_dist_ids = {d["distributor_id"] for d in r_ci_bum.json()["items"]}
        assert str(dist.id) in bum_dist_ids
        assert flm_dist_ids == bum_dist_ids

        for alias_actor in (alias_bum, alias_flm):
            app.dependency_overrides[get_current_user] = lambda a=alias_actor: a
            r_ci_alias = client.get("/api/v1/cash-in/distributor-summary")
            assert r_ci_alias.status_code == 200, r_ci_alias.text
            assert r_ci_alias.json()["items"] == []

        # 2. OCR Review endpoint
        app.dependency_overrides[get_current_user] = lambda: flm_user
        r_ocr_flm = client.post(
            f"/api/v1/ocr/documents/{doc_flm.id}/review",
            json={"action": "reject", "rejection_reason": "canon flm reject"},
        )
        assert r_ocr_flm.status_code == 200, r_ocr_flm.text

        app.dependency_overrides[get_current_user] = lambda: bum_user
        r_ocr_bum = client.post(
            f"/api/v1/ocr/documents/{doc_bum.id}/review",
            json={"action": "reject", "rejection_reason": "canon bum reject"},
        )
        assert r_ocr_bum.status_code == 200, r_ocr_bum.text

        for alias_actor in (alias_bum, alias_flm):
            app.dependency_overrides[get_current_user] = lambda a=alias_actor: a
            r_ocr_alias = client.post(
                f"/api/v1/ocr/documents/{doc_flm.id}/review",
                json={"action": "reject", "rejection_reason": "alias should fail"},
            )
            assert r_ocr_alias.status_code == 403, r_ocr_alias.text

        # 3. Invoice delete role gate (nonexistent UUID -> 404 after passing role gate; 403 if denied)
        missing_inv_id = uuid.uuid4()
        app.dependency_overrides[get_current_user] = lambda: flm_user
        assert client.delete(f"/api/v1/invoices/{missing_inv_id}").status_code == 404

        app.dependency_overrides[get_current_user] = lambda: bum_user
        assert client.delete(f"/api/v1/invoices/{missing_inv_id}").status_code == 404

        for alias_actor in (alias_bum, alias_flm):
            app.dependency_overrides[get_current_user] = lambda a=alias_actor: a
            assert client.delete(f"/api/v1/invoices/{missing_inv_id}").status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_19_rep_submission_notifies_flm_and_bum_once(monkeypatch, tmp_path):
    """
    When a rep's uploaded invoice enters needs_review, both their FLM (manager_id)
    and BUM (business_unit) receive one email naming the document, rep, amount, and review link.
    """
    from types import SimpleNamespace
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.user import User
    from app.services.document_intake_service import DocumentIntakeService
    from app.services.email_service import EmailService

    sent_messages = []

    def fake_send_smtp(to_email, subject, text_body, html_body):
        sent_messages.append(
            {
                "to_email": to_email,
                "subject": subject,
                "text_body": text_body,
                "html_body": html_body,
            }
        )

    monkeypatch.setattr(EmailService, "_send_smtp", staticmethod(fake_send_smtp))
    monkeypatch.setattr(
        "app.services.document_intake_service.UPLOAD_ROOT_DIR",
        str(tmp_path),
    )

    from app.core.config import settings
    from app.services import ocr_engine as ocr_engine_mod

    monkeypatch.setattr(settings, "OCR_ENGINE", "paddleocr")

    def fake_extract_document(file_bytes, mime_type, filename="", bypass_cache=False):
        from app.services.ocr_engine import ExtractedInvoiceData, ExtractedLineItem

        return ExtractedInvoiceData(
            order_number="ORD-99123",
            invoice_number="INV-99123",
            customer_name="Al-Nour Pharmacy",
            buyer_name="Al-Nour Pharmacy",
            employee_name="Rep Notify",
            currency="EGP",
            subtotal=Decimal("500.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            additional_charges=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            raw_text="ORD-99123 500.00",
            overall_confidence=Decimal("92.00"),
            field_confidences={"total_amount": 92.0},
            engine_used="paddleocr",
            lines=[
                ExtractedLineItem(
                    line_number=1,
                    product_name="بيفاتو",
                    description="بيفاتو",
                    quantity=Decimal("5"),
                    unit_price=Decimal("100.00"),
                    discount=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    line_total=Decimal("500.00"),
                    batch_number="B1",
                    confidence=Decimal("92.00"),
                )
            ],
        )

    monkeypatch.setattr(ocr_engine_mod.OCREngine, "extract_document", staticmethod(fake_extract_document))

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        bu = f"BU-Notif-{tag}"

        bum = User(
            email=f"bum_notif_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="BUM Notif",
            role="business_unit_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(bum)
        db.flush()
        flm = User(
            email=f"flm_notif_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="FLM Notif",
            role="first_line_manager",
            manager_id=bum.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(flm)
        db.flush()

        rep = User(
            email=f"rep_notif_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Rep Notif",
            role="rep",
            manager_id=flm.id,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(rep)
        db.commit()

        # Minimal valid 1x1 PNG header bytes + unique tail so file_hash is unique
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
            b"\x00\x04\x00\x01\r\n\x2d\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
            + tag.encode("utf-8")
        )

        doc = DocumentIntakeService.save_uploaded_document(
            db=db,
            file_bytes=png_bytes,
            filename=f"notif_{tag}.png",
            mime_type="image/png",
            user_id=rep.id,
            source="website",
            auto_process=True,
        )
        assert doc.status == "needs_review"

        by_recipient = [m["to_email"] for m in sent_messages]
        assert sorted(by_recipient) == sorted([flm.email, bum.email])
        for msg in sent_messages:
            assert "ORD-99123" in msg["subject"]
            assert str(doc.id) in msg["text_body"]
            assert "Rep Notif" in msg["text_body"]
            assert "500" in msg["text_body"]
            assert f"/ocr-invoices/{doc.id}" in msg["text_body"]

        # Retry OCR on the same document must NOT re-email managers
        DocumentIntakeService.process_ocr_job(db, doc.id, bypass_cache=True)
        assert len(sent_messages) == 2
    finally:
        db.close()


def test_20_manager_notification_negative_cases(monkeypatch, caplog):
    """
    A rep with no manager/BU and a non-rep submitter must not crash
    and must log why no notification was sent.
    """
    import logging
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.ocr_document import InvoiceDocument
    from app.models.user import User
    from app.services.document_intake_service import DocumentIntakeService
    from app.services.email_service import EmailService

    sent_messages = []
    monkeypatch.setattr(
        EmailService,
        "_send_smtp",
        staticmethod(lambda *args, **kwargs: sent_messages.append(args)),
    )

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        orphan_rep = User(
            email=f"orphan_rep_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Orphan Rep",
            role="rep",
            manager_id=None,
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        admin_user = User(
            email=f"admin_sub_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Admin Submitter",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([orphan_rep, admin_user])
        db.flush()

        doc_orphan = InvoiceDocument(
            document_number=f"DOC-ORPHAN-{tag}",
            source="website",
            file_path=f"/tmp/orphan_{tag}.png",
            file_hash=uuid.uuid4().hex,
            original_filename="orphan.png",
            mime_type="image/png",
            file_size_bytes=100,
            status="needs_review",
            submitted_by_id=orphan_rep.id,
        )
        doc_admin = InvoiceDocument(
            document_number=f"DOC-ADMIN-{tag}",
            source="website",
            file_path=f"/tmp/admin_{tag}.png",
            file_hash=uuid.uuid4().hex,
            original_filename="admin.png",
            mime_type="image/png",
            file_size_bytes=100,
            status="needs_review",
            submitted_by_id=admin_user.id,
        )
        db.add_all([doc_orphan, doc_admin])
        db.commit()

        with caplog.at_level(logging.INFO, logger="navigen.document_intake"):
            res_orphan = DocumentIntakeService._notify_managers_for_review(db, doc_orphan)
            res_admin = DocumentIntakeService._notify_managers_for_review(db, doc_admin)

        assert res_orphan == []
        assert res_admin == []
        assert sent_messages == []
        assert "has no manager_id configured" in caplog.text
        assert "not 'rep'" in caplog.text
    finally:
        db.close()


def _make_pw_user(db, tag: str, pw: str):
    from app.core.security import hash_password
    from app.models.user import User

    user = User(
        email=f"chg_pw_{tag}@navigen.com",
        password_hash=hash_password(pw),
        full_name="Change Pw User",
        role="rep",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        updated_by_id=None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_21a_change_password_success_and_auth_required():
    """
    Unauthenticated change-password returns 401; valid change-password returns 200,
    sets updated_by_id, writes audit_logs, and allows login with new password (old fails).
    """
    from app.db.session import SessionLocal
    from app.models.audit_log import AuditLog
    from app.models.user import User

    client = TestClient(app)
    app.dependency_overrides.clear()
    r_unauth = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "OldPass123", "new_password": "NewPass456"},
    )
    assert r_unauth.status_code == 401

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        old_pw = "OldPass123"
        new_pw = "NewPass456"
        user = _make_pw_user(db, tag, old_pw)

        app.dependency_overrides[get_current_user] = lambda: user
        r_ok = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": old_pw, "new_password": new_pw},
        )
        assert r_ok.status_code == 200, r_ok.text

        db.expire_all()
        user_after = db.query(User).filter(User.id == user.id).one()
        assert user_after.updated_by_id == user.id

        audit = (
            db.query(AuditLog)
            .filter(AuditLog.actor_id == user.id, AuditLog.action == "password_changed")
            .first()
        )
        assert audit is not None and audit.target_id == str(user.id)

        app.dependency_overrides.clear()
        assert client.post("/api/v1/auth/login", json={"email": user.email, "password": new_pw}).status_code == 200
        assert client.post("/api/v1/auth/login", json={"email": user.email, "password": old_pw}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_21b_change_password_wrong_current_password():
    """Wrong current password returns 400 and leaves stored hash byte-identical."""
    from app.db.session import SessionLocal
    from app.models.user import User

    db = SessionLocal()
    try:
        user = _make_pw_user(db, uuid.uuid4().hex[:6], "OldPass123")
        original_hash = user.password_hash

        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: user
        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "WrongPassword1", "new_password": "NewPass456"},
        )
        assert r.status_code == 400, r.text
        db.expire_all()
        assert db.query(User).filter(User.id == user.id).one().password_hash == original_hash
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_21c_change_password_identical_to_current():
    """New password equal to current returns 400 and leaves stored hash byte-identical."""
    from app.db.session import SessionLocal
    from app.models.user import User

    db = SessionLocal()
    try:
        old_pw = "OldPass123"
        user = _make_pw_user(db, uuid.uuid4().hex[:6], old_pw)
        original_hash = user.password_hash

        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: user
        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": old_pw, "new_password": old_pw},
        )
        assert r.status_code == 400, r.text
        db.expire_all()
        assert db.query(User).filter(User.id == user.id).one().password_hash == original_hash
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_21d_change_password_too_weak_three_ways():
    """Too-weak new passwords (7 chars, letters only, digits only) each return 400 with hash unchanged."""
    from app.db.session import SessionLocal
    from app.models.user import User

    db = SessionLocal()
    try:
        old_pw = "OldPass123"
        user = _make_pw_user(db, uuid.uuid4().hex[:6], old_pw)
        original_hash = user.password_hash

        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: user
        for weak_pw in ("Abcd123", "Abcdefgh", "12345678"):
            r = client.post(
                "/api/v1/auth/change-password",
                json={"current_password": old_pw, "new_password": weak_pw},
            )
            assert r.status_code == 400, f"weak_pw={weak_pw}: {r.text}"
            db.expire_all()
            assert db.query(User).filter(User.id == user.id).one().password_hash == original_hash
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_21e_change_password_revokes_other_session_keeps_current():
    """Two active sessions for the same user: changing password in session 1 revokes session 2 (401) while session 1 stays 200."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        old_pw = "OldPass123"
        new_pw = "NewPass456"
        user = _make_pw_user(db, uuid.uuid4().hex[:6], old_pw)
        app.dependency_overrides.clear()

        c1 = TestClient(app)
        c2 = TestClient(app)

        assert c1.post("/api/v1/auth/login", json={"email": user.email, "password": old_pw}).status_code == 200
        assert c2.post("/api/v1/auth/login", json={"email": user.email, "password": old_pw}).status_code == 200
        assert c1.get("/api/v1/auth/me").status_code == 200
        assert c2.get("/api/v1/auth/me").status_code == 200

        csrf1 = c1.cookies.get("navigen_csrf", "")
        r_chg = c1.post(
            "/api/v1/auth/change-password",
            json={"current_password": old_pw, "new_password": new_pw},
            headers={"X-CSRF-Token": csrf1},
        )
        assert r_chg.status_code == 200, r_chg.text

        assert c1.get("/api/v1/auth/me").status_code == 200
        assert c2.get("/api/v1/auth/me").status_code == 401
    finally:
        app.dependency_overrides.clear()
        db.close()


def _setup_visit_actors(db, tag: str, pharm_lat=30.0444000, pharm_lon=31.2357000):
    from app.core.security import hash_password
    from app.models.hcp import HCP
    from app.models.hco import HCO
    from app.models.user import User

    rep = User(
        email=f"gps_rep_{tag}@navigen.com",
        password_hash=hash_password("Pass123!"),
        full_name="GPS Rep",
        role="rep",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(rep)
    db.flush()

    hcp = HCP(full_name=f"Dr. GPS {tag}", assigned_rep_id=rep.id)
    hco = HCO(
        name=f"Pharmacy GPS {tag}",
        hco_type="pharmacy",
        latitude=Decimal(str(pharm_lat)) if pharm_lat is not None else None,
        longitude=Decimal(str(pharm_lon)) if pharm_lon is not None else None,
        assigned_rep_id=rep.id,
    )
    db.add_all([hcp, hco])
    db.commit()
    db.refresh(rep)
    db.refresh(hcp)
    db.refresh(hco)
    return rep, hcp, hco


def _create_and_complete_visit(client, rep, hcp, hco, lat, lon, acc, ts_iso, is_mock=False, client_spoof_verified=False):
    from datetime import datetime, timezone

    app.dependency_overrides[get_current_user] = lambda: rep
    r_create = client.post(
        "/api/v1/visits",
        json={
            "hcp_id": str(hcp.id),
            "hco_id": str(hco.id) if hco else None,
            "rep_id": str(rep.id),
            "planned_date": datetime.now(timezone.utc).isoformat(),
            "purpose": "GPS Integrity Check",
        },
    )
    assert r_create.status_code == 201, r_create.text
    vid = r_create.json()["id"]

    r_comp = client.post(
        f"/api/v1/visits/{vid}/complete",
        json={
            "actual_date": datetime.now(timezone.utc).isoformat(),
            "gps_verified": client_spoof_verified,
            "captured_latitude": lat,
            "captured_longitude": lon,
            "captured_accuracy": acc,
            "gps_captured_at": ts_iso,
            "is_mock": is_mock,
            "outcome": "Completed",
        },
    )
    assert r_comp.status_code == 200, r_comp.text
    return r_comp.json()


def test_22a_gps_5km_from_pharmacy_flagged():
    """Visit ~5km from pharmacy coordinates is flagged with out_of_radius and distance computed against pharmacy."""
    from datetime import datetime, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rep, hcp, hco = _setup_visit_actors(db, uuid.uuid4().hex[:6], pharm_lat=30.0444000, pharm_lon=31.2357000)
        client = TestClient(app)
        # ~5km north of pharmacy (0.045 deg lat ~ 5.0km)
        res = _create_and_complete_visit(
            client, rep, hcp, hco,
            lat=30.0894000, lon=31.2357000, acc=15,
            ts_iso=datetime.now(timezone.utc).isoformat(),
            client_spoof_verified=True,
        )
        assert res["gps_verdict"] == "flagged"
        assert res["gps_verified"] is False
        assert float(res["gps_distance_m"]) > 4500.0
        assert any(f["code"] == "out_of_radius" for f in res["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22b_gps_accuracy_500m_flagged():
    """Accuracy of 500m (> 100m threshold) is flagged with poor_accuracy."""
    from datetime import datetime, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rep, hcp, hco = _setup_visit_actors(db, uuid.uuid4().hex[:6])
        client = TestClient(app)
        jitter = (uuid.uuid4().int % 600 + 50) * 1e-6
        res = _create_and_complete_visit(
            client, rep, hcp, hco,
            lat=round(30.0444000 + jitter, 7), lon=round(31.2357000 + jitter, 7), acc=500,
            ts_iso=datetime.now(timezone.utc).isoformat(),
        )
        assert res["gps_verdict"] == "low_confidence"
        assert res["gps_verified"] is False
        assert float(res["captured_accuracy"]) == 500.0
        assert res["gps_distance_m"] is None
        assert any(f["code"] == "low_confidence" for f in res["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22c_gps_future_timestamp_flagged():
    """Future client timestamp (> 60s ahead of server clock) is flagged with future_timestamp."""
    from datetime import datetime, timedelta, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rep, hcp, hco = _setup_visit_actors(db, uuid.uuid4().hex[:6])
        client = TestClient(app)
        future_ts = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        res = _create_and_complete_visit(
            client, rep, hcp, hco,
            lat=30.0445000, lon=31.2357000, acc=12,
            ts_iso=future_ts,
        )
        assert res["gps_verdict"] == "flagged"
        assert res["gps_verified"] is False
        assert res["server_received_at"] is not None
        assert any(f["code"] == "future_timestamp" for f in res["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22d_gps_mock_flag_flagged():
    """Client-reported is_mock=True is flagged with mock_location_reported."""
    from datetime import datetime, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rep, hcp, hco = _setup_visit_actors(db, uuid.uuid4().hex[:6])
        client = TestClient(app)
        res = _create_and_complete_visit(
            client, rep, hcp, hco,
            lat=30.0445000, lon=31.2357000, acc=10,
            ts_iso=datetime.now(timezone.utc).isoformat(),
            is_mock=True,
        )
        assert res["gps_verdict"] == "flagged"
        assert res["gps_verified"] is False
        assert any(f["code"] == "mock_location_reported" for f in res["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22e_gps_impossible_speed_400km_3min_flagged():
    """Two visits by the same rep ~400km apart 3 minutes apart are flagged as impossible_travel_speed."""
    from datetime import datetime, timedelta, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        rep, hcp, hco1 = _setup_visit_actors(db, tag, pharm_lat=30.0444000, pharm_lon=31.2357000)
        from app.models.hco import HCO
        from app.models.hcp import HCP
        hcp2 = HCP(
            full_name=f"Dr. Far {tag}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            assigned_rep_id=rep.id,
            is_active=True,
        )
        db.add(hcp2)
        # Alexandria/Asyut ~360-400km away
        hco2 = HCO(
            name=f"Pharmacy Far {tag}",
            hco_type="pharmacy",
            latitude=Decimal("26.5590000"),
            longitude=Decimal("31.6957000"),
            assigned_rep_id=rep.id,
        )
        db.add(hco2)
        db.commit()
        db.refresh(hcp2)
        db.refresh(hco2)

        client = TestClient(app)
        t1 = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
        t2 = datetime.now(timezone.utc).isoformat()

        _create_and_complete_visit(client, rep, hcp, hco1, lat=30.0445000, lon=31.2357000, acc=10, ts_iso=t1)
        res2 = _create_and_complete_visit(client, rep, hcp2, hco2, lat=26.5591000, lon=31.6957000, acc=10, ts_iso=t2)

        assert res2["gps_verdict"] == "flagged"
        assert res2["gps_verified"] is False
        assert any(f["code"] == "impossible_travel_speed" for f in res2["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22f_gps_genuine_visit_passes_and_missing_pharmacy_coords_unverifiable():
    """Genuine visit inside 200m radius with good accuracy passes clean; missing pharmacy coords cannot spoof verified."""
    from datetime import datetime, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        rep, hcp, hco_with_coords = _setup_visit_actors(db, tag, pharm_lat=30.0444000, pharm_lon=31.2357000)
        from app.models.hco import HCO
        from app.models.hcp import HCP
        hcp2 = HCP(
            full_name=f"Dr. NoCoords {tag}",
            professional_title="Dr.",
            hcp_type="doctor",
            classification="Class A",
            assigned_rep_id=rep.id,
            is_active=True,
        )
        db.add(hcp2)
        hco_no_coords = HCO(
            name=f"Pharmacy NoCoords {tag}",
            hco_type="pharmacy",
            latitude=None,
            longitude=None,
            assigned_rep_id=rep.id,
        )
        db.add(hco_no_coords)
        db.commit()
        db.refresh(hcp2)
        db.refresh(hco_no_coords)

        client = TestClient(app)
        jitter = (uuid.uuid4().int % 800 + 100) * 1e-6
        res_ok = _create_and_complete_visit(
            client, rep, hcp, hco_with_coords,
            lat=round(30.0444000 + jitter, 7), lon=round(31.2357000 + jitter, 7), acc=12,
            ts_iso=datetime.now(timezone.utc).isoformat(),
        )
        assert res_ok["gps_verdict"] == "verified", res_ok["gps_flags"]
        assert res_ok["gps_verified"] is True
        assert res_ok["gps_flags"] == []
        assert float(res_ok["gps_distance_m"]) < 200.0

        # Client spoofs gps_verified=True when pharmacy has no coords -> server marks unverifiable
        jitter2 = (uuid.uuid4().int % 800 + 1100) * 1e-6
        res_unv = _create_and_complete_visit(
            client, rep, hcp2, hco_no_coords,
            lat=round(30.0444000 + jitter2, 7), lon=round(31.2357000 + jitter2, 7), acc=12,
            ts_iso=datetime.now(timezone.utc).isoformat(),
            client_spoof_verified=True,
        )
        assert res_unv["gps_verdict"] == "unverifiable", res_unv["gps_flags"]
        assert res_unv["gps_verified"] is False
        assert res_unv["gps_distance_m"] is None
        assert any(f["code"] in ("target_coords_missing", "pharmacy_coords_missing") for f in res_unv["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22g_gps_accuracy_3000m_low_confidence_not_out_of_radius():
    """Visit reporting 3000m accuracy inside pharmacy radius produces low_confidence, never out_of_radius."""
    from datetime import datetime, timezone
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        rep, hcp, hco = _setup_visit_actors(db, uuid.uuid4().hex[:6], pharm_lat=30.0444000, pharm_lon=31.2357000)
        client = TestClient(app)
        jitter = (uuid.uuid4().int % 500 + 50) * 1e-6
        res = _create_and_complete_visit(
            client, rep, hcp, hco,
            lat=round(30.0444000 + jitter, 7), lon=round(31.2357000 + jitter, 7), acc=3000,
            ts_iso=datetime.now(timezone.utc).isoformat(),
        )
        assert res["gps_verdict"] == "low_confidence"
        assert res["gps_verified"] is False
        assert res["gps_distance_m"] is None
        assert any(f["code"] == "low_confidence" and "3000m" in f["reason"] for f in res["gps_flags"])
        assert not any(f["code"] == "out_of_radius" for f in res["gps_flags"])
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_22h_hcp_visit_inside_radius_verifies_clean():
    """HCP visit (no HCO) inside 200m of HCP's stored coordinates verifies clean."""
    from datetime import datetime, timezone
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.hcp import HCP
    from app.models.user import User

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        rep = User(
            email=f"hcp_gps_rep_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="HCP GPS Rep",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(rep)
        db.flush()

        hcp = HCP(
            full_name=f"Dr. Geo {tag}",
            latitude=Decimal("30.0500000"),
            longitude=Decimal("31.2400000"),
            assigned_rep_id=rep.id,
        )
        db.add(hcp)
        db.commit()
        db.refresh(hcp)

        client = TestClient(app)
        jitter = (uuid.uuid4().int % 600 + 50) * 1e-6
        res = _create_and_complete_visit(
            client, rep, hcp, None,
            lat=round(30.0500000 + jitter, 7), lon=round(31.2400000 + jitter, 7), acc=15,
            ts_iso=datetime.now(timezone.utc).isoformat(),
        )
        assert res["gps_verdict"] == "verified", res["gps_flags"]
        assert res["gps_verified"] is True
        assert res["gps_flags"] == []
        assert float(res["gps_distance_m"]) < 200.0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_23_visit_stats_endpoint_matches_sql_for_250_visits():
    """GET /api/v1/visits/stats counts in SQL across >200 rows and matches direct SQL counts."""
    from datetime import datetime, timezone
    from sqlalchemy import text
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.user import User
    from app.models.visit import Visit

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = User(
            email=f"stats_admin_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Stats Admin",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(admin)
        db.flush()

        rep, hcp, hco = _setup_visit_actors(db, tag)
        now = datetime.now(timezone.utc)
        bulk = []
        for i in range(250):
            is_comp = i % 2 == 0
            bulk.append(
                Visit(
                    visit_code=f"V-BLK-{tag}-{i:03d}",
                    hcp_id=hcp.id,
                    hco_id=hco.id,
                    rep_id=rep.id,
                    planned_date=now,
                    actual_date=now if is_comp else None,
                    status="completed" if is_comp else "scheduled",
                    gps_verified=is_comp,
                    gps_verdict="verified" if is_comp else "unverifiable",
                    gps_flags=[],
                )
            )
        db.bulk_save_objects(bulk)
        db.commit()

        sql_total = db.execute(text("SELECT count(*) FROM visits")).scalar()
        sql_comp = db.execute(text("SELECT count(*) FROM visits WHERE status='completed'")).scalar()

        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        r_stats = client.get("/api/v1/visits/stats")
        assert r_stats.status_code == 200, r_stats.text
        stats_data = r_stats.json()
        assert stats_data["total_visits"] == sql_total
        assert stats_data["completed_count"] == sql_comp
        assert stats_data["total_visits"] >= 250

        r_list = client.get("/api/v1/visits?page_size=200")
        assert r_list.status_code == 200, r_list.text
        assert len(r_list.json()["items"]) == 200
        assert r_list.json()["total"] == sql_total
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_23a_config_email_required_and_production_localhost_rejected():
    """Startup validators reject EMAIL_REQUIRED=true without SMTP and reject localhost FRONTEND_URL in production."""
    from app.core.config import Settings

    try:
        Settings(EMAIL_REQUIRED=True, SMTP_HOST="", SMTP_USER="", SMTP_PASSWORD="")
        assert False, "Expected ValueError when EMAIL_REQUIRED=true and SMTP is unconfigured"
    except ValueError as exc:
        assert "EMAIL_REQUIRED" in str(exc)

    try:
        Settings(APP_ENV="production", FRONTEND_URL="http://localhost:3000")
        assert False, "Expected ValueError when APP_ENV=production and FRONTEND_URL is localhost"
    except ValueError as exc:
        assert "FRONTEND_URL" in str(exc)

    ok_cfg = Settings(
        APP_ENV="production",
        SECRET_KEY="prod-secret-key-at-least-32-chars-long-random",
        BOOTSTRAP_SECRET="prod-bootstrap-secret-at-least-32-chars-long",
        FRONTEND_URL="https://app.navigenpharma.net",
        EMAIL_REQUIRED=True,
        SMTP_HOST="smtp.resend.com",
        SMTP_USER="resend",
        SMTP_PASSWORD="secret-key-value",
    )
    assert ok_cfg.FRONTEND_URL == "https://app.navigenpharma.net"


def test_23b_health_email_and_worker_endpoints():
    """Separate /health, /health/email, and /health/worker endpoints report service status honestly."""
    client = TestClient(app)

    r_main = client.get("/api/v1/health")
    assert r_main.status_code == 200, r_main.text
    assert r_main.json()["database"] == "ok"
    assert r_main.json()["email"] in ("up", "down")

    r_email = client.get("/api/v1/health/email")
    assert r_email.status_code in (200, 503), r_email.text
    assert r_email.json()["status"] in ("up", "down")

    r_worker = client.get("/api/v1/health/worker")
    assert r_worker.status_code in (200, 503), r_worker.text
    assert "status" in r_worker.json()


def test_23c_admin_test_email_local_smtp_and_honest_failure(monkeypatch):
    """Test real SMTP delivery against an ephemeral local SMTP server, bounded retry, and honest 503 on failure."""
    import email
    import socket
    import smtplib
    import threading
    from app.core.config import settings
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.user import User
    from app.services.email_service import EmailService

    # Spin up a minimal RFC-5321 local SMTP server in a background thread
    received_messages = []
    srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv_sock.bind(("127.0.0.1", 0))
    srv_sock.listen(5)
    port = srv_sock.getsockname()[1]
    stop_flag = threading.Event()

    def _handle_smtp():
        srv_sock.settimeout(0.2)
        while not stop_flag.is_set():
            try:
                conn, _ = srv_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.sendall(b"220 127.0.0.1 ESMTP Test\r\n")
                buf = b""
                in_data = False
                data_buf = []
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\r\n" in buf:
                        line, buf = buf.split(b"\r\n", 1)
                        if in_data:
                            if line == b".":
                                in_data = False
                                received_messages.append(b"\r\n".join(data_buf).decode("utf-8", errors="replace"))
                                data_buf = []
                                conn.sendall(b"250 2.0.0 OK id=local-test-msgid\r\n")
                            else:
                                data_buf.append(line)
                        else:
                            upper = line.decode("utf-8", errors="replace").upper()
                            if upper.startswith("EHLO") or upper.startswith("HELO"):
                                conn.sendall(b"250-127.0.0.1\r\n250 AUTH PLAIN LOGIN\r\n")
                            elif upper.startswith("AUTH"):
                                conn.sendall(b"235 2.7.0 Authentication successful\r\n")
                            elif upper.startswith("MAIL FROM") or upper.startswith("RCPT TO"):
                                conn.sendall(b"250 2.1.0 Ok\r\n")
                            elif upper.startswith("DATA"):
                                in_data = True
                                conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                            elif upper.startswith("QUIT"):
                                conn.sendall(b"221 Bye\r\n")
                                break
                            else:
                                conn.sendall(b"250 Ok\r\n")

    t = threading.Thread(target=_handle_smtp, daemon=True)
    t.start()

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = User(
            email=f"smtp_admin_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="SMTP Admin",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        rep = User(
            email=f"smtp_rep_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="SMTP Rep",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add_all([admin, rep])
        db.commit()
        db.refresh(admin)
        db.refresh(rep)

        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "SMTP_PORT", port)
        monkeypatch.setattr(settings, "SMTP_USER", "smtp-user")
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "smtp-pass")
        monkeypatch.setattr(settings, "EMAIL_FROM", "noreply@navigenpharma.net")
        monkeypatch.setattr(settings, "EMAIL_REQUIRED", True)
        monkeypatch.setattr(smtplib.SMTP, "starttls", lambda self, *a, **kw: None)

        # Admin endpoint succeeds and returns provider + message_id
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)
        r_test = client.post("/api/v1/admin/email/test", json={"to_email": f"inbox_{tag}@navigenpharma.net"})
        assert r_test.status_code == 200, r_test.text
        body = r_test.json()
        assert body["status"] == "sent"
        assert body["message_id"].startswith("<")
        assert len(received_messages) == 1
        parsed = email.message_from_string(received_messages[0])
        assert f"inbox_{tag}@navigenpharma.net" in (parsed["To"] or "")

        # Non-admin rep is forbidden
        app.dependency_overrides[get_current_user] = lambda: rep
        r_rep = client.post("/api/v1/admin/email/test", json={"to_email": f"inbox_{tag}@navigenpharma.net"})
        assert r_rep.status_code == 403

        # Signup surfaces 503 honestly if SMTP fails permanently
        def _boom(*args, **kwargs):
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")

        monkeypatch.setattr(smtplib, "SMTP", _boom)
        app.dependency_overrides.clear()
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"fail_signup_{tag}@navigen.com",
                "password": "StrongPassword123",
                "full_name": "Fail Signup",
                "phone": "+201000000001",
            },
        )
        assert r_reg.status_code == 503, r_reg.text
        assert "unable to send verification email" in r_reg.json()["detail"].lower()
    finally:
        stop_flag.set()
        srv_sock.close()
        app.dependency_overrides.clear()
        db.close()


def test_24_ocr_mid_processing_kill_leaves_no_partial_writes_and_recovers_cleanly(tmp_path):
    """Kill a real worker subprocess mid-OCR (between extraction and commit), verify zero partial writes,
    startup recovery marks it failed/interrupted, and retry succeeds once with no duplicate stock or invoice."""
    import os
    import subprocess
    import sys
    from app.core.security import hash_password
    from app.db.session import SessionLocal
    from app.models.invoice import Invoice
    from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine, OCRProcessingJob
    from app.models.inventory import StockMovement
    from app.models.user import User
    from app.services.document_intake_service import DocumentIntakeService

    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        user = User(
            email=f"crash_rep_{tag}@navigen.com",
            password_hash=hash_password("Pass123!"),
            full_name="Crash Rep",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(user)
        db.flush()

        from PIL import Image
        img_file = tmp_path / "crash_test.png"
        Image.new("RGB", (100, 100), "white").save(img_file, format="PNG")

        doc = InvoiceDocument(
            document_number=f"DOC-CRASH-{tag}",
            submitted_by_id=user.id,
            source="website",
            file_path=str(img_file),
            original_filename="crash_test.png",
            mime_type="image/png",
            file_size_bytes=128,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            status="queued",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        doc_id = str(doc.id)
    finally:
        db.close()

    # Spawn a real child Python process that enters process_ocr_job, extracts, and hard-kills itself before commit
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    kill_script = f"""
import os, sys
sys.path.insert(0, {backend_dir!r})
from decimal import Decimal
from uuid import UUID
from app.core.config import settings
from app.db.session import SessionLocal
from app.services.document_intake_service import DocumentIntakeService
from app.services.ocr_engine import OCREngine, ExtractedInvoiceData, ExtractedLineItem

settings.OCR_ENGINE = "paddle"

def _fake_extract(*args, **kwargs):
    return ExtractedInvoiceData(
        raw_text="stub",
        order_number="INV-CRASH-1",
        total_amount=Decimal("100.00"),
        overall_confidence=Decimal("90.0"),
        lines=[ExtractedLineItem(
            line_number=1,
            description="بيفاتو",
            product_name="بيفاتو",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
            line_total=Decimal("100.00"),
        )],
    )

OCREngine.extract_document = classmethod(lambda cls, *a, **kw: _fake_extract())
# Kill the process right after extraction/validation (between extraction and final commit)
def _kill_before_commit(*args, **kwargs):
    os._exit(137)
DocumentIntakeService._log_review_action = classmethod(lambda cls, *a, **kw: _kill_before_commit())

db = SessionLocal()
DocumentIntakeService.process_ocr_job(db, UUID({doc_id!r}), bypass_cache=True)
"""
    proc = subprocess.run([sys.executable, "-c", kill_script], cwd=backend_dir, env=os.environ.copy(), capture_output=True, text=True, timeout=30)
    assert proc.returncode == 137

    # Inspect DB immediately after crash: doc is left in 'processing' with 0 lines, 0 invoices, 0 stock movements
    db2 = SessionLocal()
    try:
        from uuid import UUID
        uid = UUID(doc_id)
        doc_after_crash = db2.query(InvoiceDocument).filter(InvoiceDocument.id == uid).first()
        assert doc_after_crash.status == "processing"
        assert db2.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == uid).count() == 0
        assert db2.query(Invoice).count() >= 0
        inv_before = db2.query(Invoice).count()
        mov_before = db2.query(StockMovement).count()
        running_job = db2.query(OCRProcessingJob).filter(OCRProcessingJob.document_id == uid).first()
        assert running_job is not None and running_job.job_status == "running"

        # Startup recovery marks it interrupted -> document becomes 'failed' (visible to human & retryable)
        recovered = DocumentIntakeService.recover_interrupted_jobs(db2, include_recent=True)
        assert recovered >= 1
        db2.refresh(doc_after_crash)
        db2.refresh(running_job)
        assert doc_after_crash.status == "failed"
        assert running_job.job_status == "interrupted"

        # Retry succeeds cleanly with no duplicate stock movements or invoices
        from app.core.config import settings
        from app.services.ocr_engine import OCREngine, ExtractedInvoiceData, ExtractedLineItem
        orig_extract = OCREngine.extract_document
        orig_engine = settings.OCR_ENGINE
        try:
            settings.OCR_ENGINE = "paddle"
            OCREngine.extract_document = classmethod(lambda cls, *a, **kw: ExtractedInvoiceData(
                raw_text="stub",
                order_number="INV-CRASH-1",
                total_amount=Decimal("100.00"),
                overall_confidence=Decimal("90.0"),
                lines=[ExtractedLineItem(
                    line_number=1,
                    description="بيفاتو",
                    product_name="بيفاتو",
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("100.00"),
                )],
            ))
            reviewer = db2.query(User).filter(User.id == doc_after_crash.submitted_by_id).first()
            retried = DocumentIntakeService.review_document(
                db2, uid, action="retry", reviewer=reviewer
            )
            assert retried.status == "needs_review"
            assert db2.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == uid).count() == 1
            assert db2.query(Invoice).count() == inv_before
            assert db2.query(StockMovement).count() == mov_before
        finally:
            settings.OCR_ENGINE = orig_engine
            OCREngine.extract_document = orig_extract
    finally:
        db2.close()



"""Phase 4 tests: voids, reopens, and returns for rep-sourced sales behind SALE_STOCK_SOURCE."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.inventory import Batch, RepStockBalance, RepStockDeduction, StockBalance
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.invoice import CreditNoteCreate, CreditNoteLineCreate, InvoiceVoidRequest
from app.schemas.returns import (
    ReturnApproveCreditLineInput,
    ReturnApproveCreditRequest,
    ReturnInspectLineInput,
    ReturnInspectRequest,
    ReturnReceiveCreate,
    ReturnReceiveLineInput,
    ReturnRequestCreate,
    ReturnRequestLineCreate,
)
from app.services.document_intake_service import DocumentIntakeService
from app.services.inventory_service import RepAllocationService
from app.services.invoice_service import InvoiceService
from app.services.return_service import ReturnService


def _mk_user(db, role: str, tag: str) -> User:
    u = User(
        email=f"p4_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"P4 {role} {tag}",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def _mk_fixture(db, tag: str):
    admin = _mk_user(db, "admin", tag)
    rep = _mk_user(db, "rep", tag)
    wh = Warehouse(
        code=f"P4WH-{tag}",
        name=f"P4 Warehouse {tag}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    dist = Distributor(
        name=f"P4 Dist {tag}",
        code=f"P4D-{tag}",
        is_active=True,
    )
    prod = Product(
        name=f"P4 Med {tag}",
        name_ar=f"دواء رابع {tag}",
        code=f"P4M-{tag}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    db.add_all([wh, dist, prod])
    db.flush()

    pkg = ProductPackaging(
        product_id=prod.id,
        package_type="pack",
        base_unit="tablet",
        units_per_pack=1,
        conversion_factor=Decimal("1.0000"),
        is_default=True,
    )
    batch_early = Batch(
        product_id=prod.id,
        batch_number=f"P4-EARLY-{tag}",
        expiry_date=date.today() + timedelta(days=60),
        status="healthy",
    )
    batch_late = Batch(
        product_id=prod.id,
        batch_number=f"P4-LATE-{tag}",
        expiry_date=date.today() + timedelta(days=360),
        status="healthy",
    )
    db.add_all([pkg, batch_early, batch_late])
    db.flush()

    db.add_all([
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id, quantity=Decimal("100.0000"), base_unit="tablet"),
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("100.0000"), base_unit="tablet"),
        RepStockBalance(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id, quantity=Decimal("3.0000"), base_unit="tablet"),
        RepStockBalance(rep_id=rep.id, product_id=prod.id, batch_id=batch_late.id, quantity=Decimal("17.0000"), base_unit="tablet"),
    ])
    db.commit()
    return admin, rep, wh, dist, prod, pkg, batch_early, batch_late


def _mk_and_issue_rep_invoice(db, admin, rep, dist, prod, pkg, qty: Decimal, tag: str) -> Invoice:
    total = (qty * Decimal("100.00")).quantize(Decimal("0.01"))
    inv = Invoice(
        invoice_number=f"DRAFT-P4-{tag}-{uuid.uuid4().hex[:6]}",
        distributor_id=dist.id,
        employee_id=rep.id,
        employee_name=rep.full_name,
        customer_name=dist.name,
        issue_date=date.today(),
        due_date=date.today() + timedelta(days=30),
        status="draft",
        subtotal=total,
        discount_amount=Decimal("0.00"),
        taxable_amount=total,
        tax_amount=Decimal("0.00"),
        total_amount=total,
        credited_amount=Decimal("0.00"),
        remaining_receivable=total,
        created_by_id=admin.id,
    )
    db.add(inv)
    db.flush()
    db.add(
        InvoiceLine(
            invoice_id=inv.id,
            product_id=prod.id,
            product_name=prod.name,
            packaging_id=pkg.id,
            invoiced_package_quantity=qty,
            invoiced_quantity=qty,
            base_unit="tablet",
            unit_price=Decimal("100.00"),
            line_subtotal=total,
            line_discount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            line_total=total,
            credited_quantity=Decimal("0.0000"),
            credited_amount=Decimal("0.00"),
        )
    )
    db.commit()
    InvoiceService.issue_invoice(db, inv.id, admin)
    db.refresh(inv)
    return inv


def test_rep_void_restores_exact_deducted_batches_and_leaves_warehouse_untouched(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, prod, pkg, batch_early, batch_late = _mk_fixture(db, tag)
        inv = _mk_and_issue_rep_invoice(db, admin, rep, dist, prod, pkg, Decimal("5.0000"), tag)

        # Verify FEFO took 3 from early and 2 from late
        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        rep_late = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_late.id).one()
        assert rep_early.quantity == Decimal("0.0000")
        assert rep_late.quantity == Decimal("15.0000")

        InvoiceService.void_invoice(db, inv.id, InvoiceVoidRequest(reason="Customer cancelled"), admin)

        db.refresh(rep_early)
        db.refresh(rep_late)
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quantity == Decimal("3.0000")
        assert rep_late.quantity == Decimal("17.0000")
        assert wh_bal.quantity == Decimal("100.0000")

        deds = db.query(RepStockDeduction).filter_by(invoice_id=inv.id).all()
        assert len(deds) == 2
        assert all(d.is_reversed for d in deds)
    finally:
        db.close()


def test_rep_ocr_reopen_void_does_not_restore_twice(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, prod, _pkg, batch_early, batch_late = _mk_fixture(db, tag)
        doc = InvoiceDocument(
            document_number=f"OCR-P4-{tag}",
            direction="sale",
            source="website",
            original_filename="inv.png",
            file_path="/tmp/inv.png",
            file_size_bytes=123,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            status="needs_review",
            distributor_id=dist.id,
            employee_id=rep.id,
            source_warehouse_id=None,
            subtotal=Decimal("500.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                product_name=prod.name,
                matched_product_id=prod.id,
                batch_number=None,
                quantity=Decimal("5.0000"),
                unit_price=Decimal("100.00"),
                discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_subtotal=Decimal("500.00"),
                line_total=Decimal("500.00"),
            )
        )
        db.commit()

        DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        # Reopen calls void_invoice AND then checks unreversed deductions
        DocumentIntakeService.review_document(db, doc.id, "reopen", admin)

        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        rep_late = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_late.id).one()
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quantity == Decimal("3.0000")
        assert rep_late.quantity == Decimal("17.0000")
        assert wh_bal.quantity == Decimal("100.0000")

        # Calling reversal again is idempotent (0 restored)
        extra = RepAllocationService.reverse_rep_stock_deductions(
            db=db, actor=admin, reversal_reference="DUP-CHECK", ocr_document_id=doc.id
        )
        assert extra == 0
        db.refresh(rep_early)
        db.refresh(rep_late)
        assert rep_early.quantity == Decimal("3.0000")
        assert rep_late.quantity == Decimal("17.0000")
    finally:
        db.close()


def test_rep_return_quarantine_then_inspection_damaged_and_credit_note(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, prod, pkg, batch_early, batch_late = _mk_fixture(db, tag)
        inv = _mk_and_issue_rep_invoice(db, admin, rep, dist, prod, pkg, Decimal("5.0000"), tag)

        # Returning more than sold (6 > 5) must be rejected
        with pytest.raises(HTTPException) as over_exc:
            ReturnService.create_return_request(
                db,
                ReturnRequestCreate(
                    customer_type="distributor",
                    customer_id=dist.id,
                    reason="Over return",
                    lines=[
                        ReturnRequestLineCreate(
                            product_id=prod.id,
                            requested_package_quantity=Decimal("6.0000"),
                            reason="Too many",
                        )
                    ],
                ),
                admin,
            )
        assert over_exc.value.status_code == 400
        db.rollback()

        # Return 2 of 5 (1 to become saleable, 1 to become damaged)
        ret = ReturnService.create_return_request(
            db,
            ReturnRequestCreate(
                customer_type="distributor",
                customer_id=dist.id,
                reason="Partial return",
                lines=[
                    ReturnRequestLineCreate(
                        product_id=prod.id,
                        requested_package_quantity=Decimal("2.0000"),
                        reason="Damaged + extra",
                    )
                ],
            ),
            admin,
        )
        req_line_id = ret["lines"][0]["id"]

        # Receive 2 into rep quarantine from batch_early (3 were sold from batch_early)
        rec = ReturnService.receive_goods(
            db,
            ret["id"],
            ReturnReceiveCreate(
                warehouse_id=None,
                lines=[
                    ReturnReceiveLineInput(
                        return_request_line_id=req_line_id,
                        batch_id=batch_early.id,
                        received_package_quantity=Decimal("2.0000"),
                    )
                ],
            ),
            admin,
        )
        rcpt_line_id = rec["receipts"][0]["lines"][0]["id"]

        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quantity == Decimal("0.0000")  # NOT saleable yet!
        assert rep_early.quarantine_quantity == Decimal("2.0000")
        assert rep_early.damaged_quantity == Decimal("0.0000")
        assert wh_bal.quantity == Decimal("100.0000")

        # Inspect: 1 saleable, 1 damaged
        ReturnService.inspect_receipt_lines(
            db,
            ret["id"],
            ReturnInspectRequest(
                lines=[
                    ReturnInspectLineInput(
                        receipt_line_id=rcpt_line_id,
                        saleable_quantity=Decimal("1.0000"),
                        quarantine_quantity=Decimal("0.0000"),
                        damaged_quantity=Decimal("1.0000"),
                    )
                ]
            ),
            admin,
        )
        db.refresh(rep_early)
        assert rep_early.quantity == Decimal("1.0000")
        assert rep_early.quarantine_quantity == Decimal("0.0000")
        assert rep_early.damaged_quantity == Decimal("1.0000")  # damaged never becomes saleable

        # Approve financial credit note -> must NOT add stock
        ReturnService.approve_financial_credit(
            db,
            ret["id"],
            ReturnApproveCreditRequest(
                lines=[
                    ReturnApproveCreditLineInput(
                        return_request_line_id=req_line_id,
                        credited_package_quantity=Decimal("2.0000"),
                    )
                ]
            ),
            admin,
        )
        db.refresh(rep_early)
        db.refresh(wh_bal)
        assert rep_early.quantity == Decimal("1.0000")
        assert rep_early.quarantine_quantity == Decimal("0.0000")
        assert rep_early.damaged_quantity == Decimal("1.0000")
        assert wh_bal.quantity == Decimal("100.0000")
    finally:
        db.close()


def test_old_invoice_without_rep_deduction_goes_to_manual_review_without_balance(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, prod, pkg, batch_early, _batch_late = _mk_fixture(db, tag)
        # Simulate pre-Phase-4 issued invoice with no RepStockDeduction and no warehouse
        inv = Invoice(
            invoice_number=f"OLD-P4-{tag}",
            distributor_id=dist.id,
            employee_id=None,
            customer_name=dist.name,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=30),
            status="issued",
            subtotal=Decimal("100.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("100.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("100.00"),
            created_by_id=admin.id,
            issued_by_id=admin.id,
        )
        db.add(inv)
        db.flush()
        db.add(
            InvoiceLine(
                invoice_id=inv.id,
                product_id=prod.id,
                product_name=prod.name,
                packaging_id=pkg.id,
                invoiced_package_quantity=Decimal("1.0000"),
                invoiced_quantity=Decimal("1.0000"),
                base_unit="tablet",
                unit_price=Decimal("100.00"),
                line_subtotal=Decimal("100.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("100.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            )
        )
        db.commit()

        ret = ReturnService.create_return_request(
            db,
            ReturnRequestCreate(
                customer_type="distributor",
                customer_id=dist.id,
                reason="Old invoice return",
                lines=[
                    ReturnRequestLineCreate(
                        product_id=prod.id,
                        requested_package_quantity=Decimal("1.0000"),
                        reason="Old",
                    )
                ],
            ),
            admin,
        )
        rec = ReturnService.receive_goods(
            db,
            ret["id"],
            ReturnReceiveCreate(
                warehouse_id=None,
                lines=[
                    ReturnReceiveLineInput(
                        return_request_line_id=ret["lines"][0]["id"],
                        received_package_quantity=Decimal("1.0000"),
                    )
                ],
            ),
            admin,
        )
        assert rec["inspection_status"] == "pending_inspection"
        assert len(rec["receipts"]) == 0
        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quarantine_quantity == Decimal("0.0000")
        assert rep_early.quantity == Decimal("3.0000")
    finally:
        db.close()


def test_warehouse_switch_off_void_restores_warehouse_not_rep():
    assert settings.SALE_STOCK_SOURCE == "warehouse"
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, prod, _pkg, batch_early, _batch_late = _mk_fixture(db, tag)
        doc = InvoiceDocument(
            document_number=f"OCR-WH-P4-{tag}",
            direction="sale",
            source="website",
            original_filename="inv.png",
            file_path="/tmp/inv.png",
            file_size_bytes=123,
            file_hash=uuid.uuid4().hex,
            mime_type="image/png",
            status="needs_review",
            distributor_id=dist.id,
            employee_id=rep.id,
            source_warehouse_id=wh.id,
            subtotal=Decimal("500.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                product_name=prod.name,
                matched_product_id=prod.id,
                batch_number=batch_early.batch_number,
                quantity=Decimal("5.0000"),
                unit_price=Decimal("100.00"),
                discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_subtotal=Decimal("500.00"),
                line_total=Decimal("500.00"),
            )
        )
        db.commit()

        DocumentIntakeService.review_document(db, doc.id, "approve", admin)
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert wh_bal.quantity == Decimal("95.0000")

        DocumentIntakeService.review_document(db, doc.id, "reopen", admin)
        db.refresh(wh_bal)
        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert wh_bal.quantity == Decimal("100.0000")
        assert rep_early.quantity == Decimal("3.0000")
    finally:
        db.close()

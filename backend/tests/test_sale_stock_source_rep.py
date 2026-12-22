"""Phase 3 tests for SALE_STOCK_SOURCE ('warehouse' default vs 'rep')."""

from __future__ import annotations

import concurrent.futures
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.inventory import Batch, RepStockBalance, StockBalance
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_in import SellInOrder
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_service import InvoiceService


def _mk_user(db, role: str, tag: str) -> User:
    u = User(
        email=f"ssr_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"SSR {role} {tag}",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def _mk_base_entities(db, tag: str):
    admin = _mk_user(db, "admin", tag)
    rep = _mk_user(db, "rep", tag)
    wh = Warehouse(
        code=f"SSRWH-{tag}",
        name=f"SSR Warehouse {tag}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    dist = Distributor(
        name=f"SSR Dist {tag}",
        code=f"SSRD-{tag}",
        is_active=True,
    )
    prod = Product(
        name=f"SSR Med {tag}",
        name_ar=f"دواء {tag}",
        code=f"SSRM-{tag}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    db.add_all([wh, dist, prod])
    db.flush()

    dist_wh = DistributorWarehouse(
        distributor_id=dist.id,
        name=f"SSR Dist WH {tag}",
        code=f"SSRDW-{tag}",
        is_active=True,
    )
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
        batch_number=f"SSR-EARLY-{tag}",
        expiry_date=date.today() + timedelta(days=90),
        status="healthy",
    )
    batch_late = Batch(
        product_id=prod.id,
        batch_number=f"SSR-LATE-{tag}",
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    db.add_all([dist_wh, pkg, batch_early, batch_late])
    db.flush()

    wh_bal = StockBalance(
        warehouse_id=wh.id,
        product_id=prod.id,
        batch_id=batch_early.id,
        quantity=Decimal("100.0000"),
        base_unit="tablet",
    )
    wh_agg = StockBalance(
        warehouse_id=wh.id,
        product_id=prod.id,
        batch_id=None,
        quantity=Decimal("100.0000"),
        base_unit="tablet",
    )
    rep_bal_early = RepStockBalance(
        rep_id=rep.id,
        product_id=prod.id,
        batch_id=batch_early.id,
        quantity=Decimal("3.0000"),
    )
    rep_bal_late = RepStockBalance(
        rep_id=rep.id,
        product_id=prod.id,
        batch_id=batch_late.id,
        quantity=Decimal("17.0000"),
    )
    db.add_all([wh_bal, wh_agg, rep_bal_early, rep_bal_late])
    db.commit()
    return admin, rep, wh, dist, dist_wh, prod, pkg, batch_early, batch_late


def _mk_draft_invoice(
    db,
    actor: User,
    rep: User,
    dist: Distributor,
    prod: Product,
    pkg: ProductPackaging,
    qty: Decimal,
    tag: str,
    order_id=None,
) -> Invoice:
    total = (qty * Decimal("100.00")).quantize(Decimal("0.01"))
    inv = Invoice(
        invoice_number=f"DRAFT-SSR-{tag}-{uuid.uuid4().hex[:6]}",
        distributor_id=dist.id,
        order_id=order_id,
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
        created_by_id=actor.id,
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
    return inv


def test_default_switch_is_warehouse_and_preserves_warehouse_deduction():
    assert settings.SALE_STOCK_SOURCE == "warehouse"
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, _dwh, prod, _pkg, batch_early, _batch_late = _mk_base_entities(db, tag)
        doc = InvoiceDocument(
            document_number=f"OCR-WH-{tag}",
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
        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert wh_bal.quantity == Decimal("95.0000")
        assert rep_early.quantity == Decimal("3.0000")
    finally:
        db.close()


def test_rep_source_normal_invoice_deducts_fefo_and_leaves_warehouse_untouched(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, _dwh, prod, pkg, batch_early, batch_late = _mk_base_entities(db, tag)
        inv = _mk_draft_invoice(db, admin, rep, dist, prod, pkg, Decimal("5.0000"), tag)

        res = InvoiceService.issue_invoice(db, inv.id, admin)
        assert res["status"] == "issued"

        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        rep_late = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_late.id).one()
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quantity == Decimal("0.0000")
        assert rep_late.quantity == Decimal("15.0000")
        assert wh_bal.quantity == Decimal("100.0000")

        # Same invoice cannot deduct twice
        with pytest.raises(HTTPException) as exc:
            InvoiceService.issue_invoice(db, inv.id, admin)
        assert exc.value.status_code == 400
        db.refresh(rep_late)
        assert rep_late.quantity == Decimal("15.0000")
    finally:
        db.close()


def test_rep_source_ocr_invoice_deducts_selling_rep_not_approver(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, wh, dist, _dwh, prod, _pkg, batch_early, batch_late = _mk_base_entities(db, tag)
        # Give admin unrelated rep stock to prove approver is not deducted
        db.add(RepStockBalance(rep_id=admin.id, product_id=prod.id, batch_id=batch_early.id, quantity=Decimal("10.0000")))
        doc = InvoiceDocument(
            document_number=f"OCR-REP-{tag}",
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

        rep_early = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_early.id).one()
        rep_late = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch_late.id).one()
        admin_bal = db.query(RepStockBalance).filter_by(rep_id=admin.id, product_id=prod.id, batch_id=batch_early.id).one()
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch_early.id).one()
        assert rep_early.quantity == Decimal("0.0000")
        assert rep_late.quantity == Decimal("15.0000")
        assert admin_bal.quantity == Decimal("10.0000")
        assert wh_bal.quantity == Decimal("100.0000")
    finally:
        db.close()


def test_rep_source_insufficient_stock_blocks_without_partial_deduction(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, _wh, dist, _dwh, prod1, pkg1, _be, _bl = _mk_base_entities(db, tag)
        prod2 = Product(
            name=f"SSR Short {tag}",
            name_ar=f"ناقص {tag}",
            code=f"SSRS-{tag}",
            current_price=Decimal("50.00"),
            is_active=True,
        )
        db.add(prod2)
        db.flush()
        pkg2 = ProductPackaging(
            product_id=prod2.id,
            package_type="pack",
            base_unit="tablet",
            units_per_pack=1,
            conversion_factor=Decimal("1.0000"),
            is_default=True,
        )
        b2 = Batch(
            product_id=prod2.id,
            batch_number=f"SSR-B2-{tag}",
            expiry_date=date.today() + timedelta(days=120),
            status="healthy",
        )
        db.add_all([pkg2, b2])
        db.flush()
        db.add(RepStockBalance(rep_id=rep.id, product_id=prod2.id, batch_id=b2.id, quantity=Decimal("2.0000")))

        inv = Invoice(
            invoice_number=f"DRAFT-SHORT-{tag}",
            distributor_id=dist.id,
            employee_id=rep.id,
            employee_name=rep.full_name,
            customer_name=dist.name,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=30),
            status="draft",
            subtotal=Decimal("700.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("700.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("700.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("700.00"),
            created_by_id=admin.id,
        )
        db.add(inv)
        db.flush()
        db.add_all([
            InvoiceLine(
                invoice_id=inv.id,
                product_id=prod1.id,
                product_name=prod1.name,
                packaging_id=pkg1.id,
                invoiced_package_quantity=Decimal("5.0000"),
                invoiced_quantity=Decimal("5.0000"),
                base_unit="tablet",
                unit_price=Decimal("100.00"),
                line_subtotal=Decimal("500.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("500.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            ),
            InvoiceLine(
                invoice_id=inv.id,
                product_id=prod2.id,
                product_name=prod2.name,
                packaging_id=pkg2.id,
                invoiced_package_quantity=Decimal("4.0000"),
                invoiced_quantity=Decimal("4.0000"),
                base_unit="tablet",
                unit_price=Decimal("50.00"),
                line_subtotal=Decimal("200.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("200.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            ),
        ])
        db.commit()

        with pytest.raises(HTTPException) as exc:
            InvoiceService.issue_invoice(db, inv.id, admin)
        assert exc.value.status_code == 400
        assert rep.full_name in exc.value.detail
        assert "4" in exc.value.detail
        assert "2" in exc.value.detail
        db.rollback()

        total_p1 = sum(r.quantity for r in db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod1.id).all())
        total_p2 = sum(r.quantity for r in db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod2.id).all())
        assert total_p1 == Decimal("20.0000")
        assert total_p2 == Decimal("2.0000")
    finally:
        db.close()


def test_rep_source_sell_in_order_invoice_never_deducts_rep_again(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, _wh, dist, dist_wh, prod, pkg, _be, _bl = _mk_base_entities(db, tag)
        order = SellInOrder(
            order_code=f"SO-SSR-{tag}",
            distributor_id=dist.id,
            distributor_warehouse_id=dist_wh.id,
            rep_id=rep.id,
            status="fulfilled",
            subtotal=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            created_by_id=admin.id,
        )
        db.add(order)
        db.commit()

        inv = _mk_draft_invoice(db, admin, rep, dist, prod, pkg, Decimal("5.0000"), tag, order_id=order.id)
        res = InvoiceService.issue_invoice(db, inv.id, admin)
        assert res["status"] == "issued"

        total_rep = sum(r.quantity for r in db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id).all())
        assert total_rep == Decimal("20.0000")
    finally:
        db.close()


def test_rep_source_concurrent_issuances_never_oversell(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, rep, _wh, dist, _dwh, prod, pkg, _be, _bl = _mk_base_entities(db, tag)
        inv1 = _mk_draft_invoice(db, admin, rep, dist, prod, pkg, Decimal("15.0000"), f"{tag}-1")
        inv2 = _mk_draft_invoice(db, admin, rep, dist, prod, pkg, Decimal("15.0000"), f"{tag}-2")
        admin_id, inv1_id, inv2_id, rep_id, prod_id = admin.id, inv1.id, inv2.id, rep.id, prod.id
    finally:
        db.close()

    def _issue(invoice_id):
        s = SessionLocal()
        try:
            actor = s.query(User).filter_by(id=admin_id).one()
            try:
                InvoiceService.issue_invoice(s, invoice_id, actor)
                return "ok"
            except HTTPException as exc:
                s.rollback()
                return f"err:{exc.status_code}"
        finally:
            s.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_issue, [inv1_id, inv2_id]))

    assert sorted(results) == ["err:400", "ok"]

    verify_db = SessionLocal()
    try:
        total_rep = sum(r.quantity for r in verify_db.query(RepStockBalance).filter_by(rep_id=rep_id, product_id=prod_id).all())
        assert total_rep == Decimal("5.0000")
    finally:
        verify_db.close()

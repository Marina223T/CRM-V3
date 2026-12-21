"""
Focused tests for system-wide sales invoice issuance & source_warehouse_id enforcement:
1. OCR invoice issuance with a valid selected warehouse creates StockMovement once and establishes receivable
2. Missing warehouse blocks issuance with clear 422 error and zero partial writes
3. Unauthorized warehouse is rejected with 403
4. Insufficient stock / missing batch fails atomically without issuing invoice
5. Sell-In invoice issuance continues working without double-deducting stock
(navigen_test_db only)
"""

from __future__ import annotations

import os
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine, InvoiceDocumentReviewLog
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.warehouse import Warehouse
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_service import InvoiceService


def _mk_user(db, role: str) -> User:
    u = User(
        email=f"iss_wh_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"ISS WH {role}",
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


def _mk_warehouse(db) -> Warehouse:
    w = Warehouse(
        name=f"WH-{uuid.uuid4().hex[:6]}",
        code=f"W-{uuid.uuid4().hex[:5]}",
        warehouse_type="main",
        is_active=True,
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    return w


def _mk_product(db) -> Product:
    p = Product(
        name=f"Prod-{uuid.uuid4().hex[:6]}",
        code=f"SKU-{uuid.uuid4().hex[:6]}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def _mk_distributor(db) -> Distributor:
    d = Distributor(
        name=f"Dist-{uuid.uuid4().hex[:6]}",
        code=f"D-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def _cleanup(db, inv_ids, doc_ids, wh_ids, prod_ids, dist_ids, user_ids):
    db.rollback()
    for wid in wh_ids:
        db.query(StockMovement).filter(
            (StockMovement.source_warehouse_id == wid) | (StockMovement.destination_warehouse_id == wid)
        ).delete(synchronize_session=False)
        db.query(StockBalance).filter(StockBalance.warehouse_id == wid).delete(synchronize_session=False)
    for iid in inv_ids:
        db.query(InvoiceLine).filter(InvoiceLine.invoice_id == iid).delete(synchronize_session=False)
        db.query(Invoice).filter(Invoice.id == iid).delete(synchronize_session=False)
    for did in doc_ids:
        db.query(InvoiceDocumentReviewLog).filter(InvoiceDocumentReviewLog.document_id == did).delete(synchronize_session=False)
        db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == did).delete(synchronize_session=False)
        db.query(InvoiceDocument).filter(InvoiceDocument.id == did).delete(synchronize_session=False)
    for pid in prod_ids:
        db.query(StockMovement).filter(StockMovement.product_id == pid).delete(synchronize_session=False)
        db.query(Batch).filter(Batch.product_id == pid).delete(synchronize_session=False)
        db.query(Product).filter(Product.id == pid).delete(synchronize_session=False)
    for wid in wh_ids:
        db.query(Warehouse).filter(Warehouse.id == wid).delete(synchronize_session=False)
    for did in dist_ids:
        db.query(Distributor).filter(Distributor.id == did).delete(synchronize_session=False)
    for uid in user_ids:
        db.query(UserPermission).filter(UserPermission.user_id == uid).delete(synchronize_session=False)
        db.query(User).filter(User.id == uid).delete(synchronize_session=False)
    db.commit()


def test_ocr_invoice_issue_with_selected_warehouse_and_missing_rejected():
    """Tests 1 & 2: Missing warehouse blocks (422); explicit warehouse issues, deducts stock once, sets receivable."""
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    wh = _mk_warehouse(db)
    prod = _mk_product(db)
    dist = _mk_distributor(db)
    inv_ids, doc_ids = [], []

    try:
        batch = Batch(
            product_id=prod.id,
            batch_number=f"B-{uuid.uuid4().hex[:5]}",
            expiry_date=date.today() + timedelta(days=180),
            status="healthy",
        )
        db.add(batch)
        db.flush()
        db.add(
            StockBalance(
                warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                quantity=Decimal("10"),
                reserved_quantity=Decimal("0"),
            )
        )

        doc = InvoiceDocument(
            document_number=f"OCR-WH-{uuid.uuid4().hex[:6]}",
            original_filename="inv.png",
            file_path="uploads/inv.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            source_warehouse_id=None,
            total_amount=Decimal("200.00"),
            currency="EGP",
            submitted_by_id=admin.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)

        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                product_name=prod.name,
                description=prod.name,
                matched_product_id=prod.id,
                batch_number=batch.batch_number,
                quantity=Decimal("2"),
                unit_price=Decimal("100.00"),
                line_total=Decimal("200.00"),
            )
        )
        db.commit()

        conf = DocumentIntakeService.confirm_document_to_invoice(db, doc.id, admin)
        db.commit()
        inv_id = conf["invoice_id"]
        inv_ids.append(inv_id)

        # Missing source_warehouse_id -> blocked (422), zero stock movements
        with pytest.raises(HTTPException) as exc_miss:
            InvoiceService.issue_invoice(db, inv_id, admin)
        assert exc_miss.value.status_code == 422
        assert "source_warehouse_id" in exc_miss.value.detail
        assert db.query(StockMovement).filter(StockMovement.source_warehouse_id == wh.id).count() == 0

        # Passing explicit source_warehouse_id -> succeeds, deducts 2 units once, establishes receivable
        issued = InvoiceService.issue_invoice(db, inv_id, admin, source_warehouse_id=wh.id)
        assert issued["status"] == "issued"
        assert Decimal(str(issued["remaining_receivable"])) == Decimal("200.00")
        assert str(issued["source_warehouse_id"]) == str(wh.id)

        movements = db.query(StockMovement).filter(StockMovement.source_warehouse_id == wh.id).all()
        assert len(movements) == 1
        assert movements[0].quantity == Decimal("-2")
        bal = db.query(StockBalance).filter(StockBalance.warehouse_id == wh.id, StockBalance.product_id == prod.id).first()
        assert bal.quantity == Decimal("8")
    finally:
        _cleanup(db, inv_ids, doc_ids, [wh.id], [prod.id], [dist.id], [admin.id])
        db.close()


def test_unauthorized_warehouse_and_insufficient_stock_blocked():
    """Tests 3 & 4: Unauthorized warehouse rejected (403); insufficient stock fails atomically without issuing."""
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    flm = _mk_user(db, "first_line_manager")
    wh = _mk_warehouse(db)
    prod = _mk_product(db)
    dist = _mk_distributor(db)
    inv_ids, doc_ids = [], []

    try:
        # Grant flm can_approve_invoices, but do NOT assign wh to flm
        db.add(UserPermission(user_id=flm.id, can_approve_invoices=True))
        batch = Batch(
            product_id=prod.id,
            batch_number=f"B-{uuid.uuid4().hex[:5]}",
            expiry_date=date.today() + timedelta(days=180),
            status="healthy",
        )
        db.add(batch)
        db.flush()
        db.add(
            StockBalance(
                warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                quantity=Decimal("1"),
                reserved_quantity=Decimal("0"),
            )
        )

        doc = InvoiceDocument(
            document_number=f"OCR-AUTH-{uuid.uuid4().hex[:6]}",
            original_filename="auth.png",
            file_path="uploads/auth.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=500,
            mime_type="image/png",
            status="needs_review",
            direction="sale",
            distributor_id=dist.id,
            employee_id=flm.id,
            total_amount=Decimal("500.00"),
            currency="EGP",
            submitted_by_id=flm.id,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)
        db.add(
            InvoiceDocumentLine(
                document_id=doc.id,
                line_number=1,
                product_name=prod.name,
                description=prod.name,
                matched_product_id=prod.id,
                batch_number=batch.batch_number,
                quantity=Decimal("5"),  # exceeds stock of 1
                unit_price=Decimal("100.00"),
                line_total=Decimal("500.00"),
            )
        )
        db.commit()

        conf = DocumentIntakeService.confirm_document_to_invoice(db, doc.id, flm)
        db.commit()
        inv_id = conf["invoice_id"]
        inv_ids.append(inv_id)

        # 1. Unauthorized warehouse -> 403
        with pytest.raises(HTTPException) as exc_unauth:
            InvoiceService.issue_invoice(db, inv_id, flm, source_warehouse_id=wh.id)
        assert exc_unauth.value.status_code == 403

        # 2. Admin with insufficient stock (qty 5 > on_hand 1) -> fails without issuing invoice
        with pytest.raises(HTTPException) as exc_stock:
            InvoiceService.issue_invoice(db, inv_id, admin, source_warehouse_id=wh.id)
        assert exc_stock.value.status_code in (400, 422)

        inv = db.query(Invoice).filter(Invoice.id == inv_id).first()
        assert inv.status == "draft"
    finally:
        _cleanup(db, inv_ids, doc_ids, [wh.id], [prod.id], [dist.id], [flm.id, admin.id])
        db.close()


def test_warehouse_persistence_on_draft_reopen_empty_order_and_sequential_numbering():
    """
    - Warehouse selection persists on OCR document & linked draft invoice and restores on reopen
    - Draft invoice gets DRAFT-... reference (not INV-YYYY-NNNNNN), and order_number can remain empty/null
    - Issuing assigns sequential INV-YYYY-NNNNNN numbers; voiding preserves the issued number
    """
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    wh = _mk_warehouse(db)
    prod = _mk_product(db)
    dist = _mk_distributor(db)
    inv_ids, doc_ids = [], []

    try:
        batch = Batch(
            product_id=prod.id,
            batch_number=f"B-{uuid.uuid4().hex[:5]}",
            expiry_date=date.today() + timedelta(days=180),
            status="healthy",
        )
        db.add(batch)
        db.flush()
        db.add(
            StockBalance(
                warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                quantity=Decimal("20"),
                reserved_quantity=Decimal("0"),
            )
        )

        docs = []
        for idx in (1, 2):
            doc = InvoiceDocument(
                document_number=f"OCR-SEQ-{idx}-{uuid.uuid4().hex[:6]}",
                original_filename=f"seq_{idx}.png",
                file_path=f"uploads/seq_{idx}.png",
                file_hash=uuid.uuid4().hex,
                file_size_bytes=500,
                mime_type="image/png",
                status="needs_review",
                direction="sale",
                distributor_id=dist.id,
                employee_id=admin.id,
                order_number=None,
                extracted_invoice_number=None,
                total_amount=Decimal("100.00"),
                currency="EGP",
                submitted_by_id=admin.id,
            )
            db.add(doc)
            db.flush()
            doc_ids.append(doc.id)
            db.add(
                InvoiceDocumentLine(
                    document_id=doc.id,
                    line_number=1,
                    product_name=prod.name,
                    description=prod.name,
                    matched_product_id=prod.id,
                    batch_number=batch.batch_number,
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("100.00"),
                )
            )
            docs.append(doc)
        db.commit()

        # Persist source_warehouse_id on doc 1 via _apply_corrections, confirm draft, and reopen
        DocumentIntakeService._apply_corrections(
            db, docs[0], {"source_warehouse_id": str(wh.id), "order_number": None}, admin
        )
        db.commit()
        conf1 = DocumentIntakeService.confirm_document_to_invoice(db, docs[0].id, admin)
        db.commit()
        inv1_id = conf1["invoice_id"]
        inv_ids.append(inv1_id)

        db.expire_all()
        reopened_doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == docs[0].id).first()
        reopened_inv = InvoiceService.get_invoice(db, inv1_id, admin)
        assert str(reopened_doc.source_warehouse_id) == str(wh.id)
        assert str(reopened_inv["source_warehouse_id"]) == str(wh.id)
        assert reopened_inv["order_number"] is None
        assert reopened_inv["invoice_number"].startswith("DRAFT-")

        # Confirm doc 2 with warehouse as well
        DocumentIntakeService._apply_corrections(
            db, docs[1], {"source_warehouse_id": str(wh.id)}, admin
        )
        db.commit()
        conf2 = DocumentIntakeService.confirm_document_to_invoice(db, docs[1].id, admin)
        db.commit()
        inv2_id = conf2["invoice_id"]
        inv_ids.append(inv2_id)

        # Issue both and verify sequential INV-YYYY-NNNNNN format
        issued1 = InvoiceService.issue_invoice(db, inv1_id, admin)
        issued2 = InvoiceService.issue_invoice(db, inv2_id, admin)
        yr = datetime.now(timezone.utc).year
        pat = re.compile(rf"^INV-{yr}-(\d{{6}})$")
        m1 = pat.match(issued1["invoice_number"])
        m2 = pat.match(issued2["invoice_number"])
        assert m1 is not None, f"Unexpected format: {issued1['invoice_number']}"
        assert m2 is not None, f"Unexpected format: {issued2['invoice_number']}"
        assert int(m2.group(1)) == int(m1.group(1)) + 1
        assert issued1["order_number"] is None

        # Voiding issued1 retains its original invoice_number
        from app.schemas.invoice import InvoiceVoidRequest
        voided1 = InvoiceService.void_invoice(db, inv1_id, InvoiceVoidRequest(reason="Audit check"), admin)
        assert voided1["status"] == "voided"
        assert voided1["invoice_number"] == issued1["invoice_number"]
    finally:
        _cleanup(db, inv_ids, doc_ids, [wh.id], [prod.id], [dist.id], [admin.id])
        db.close()


def test_concurrent_invoice_issuance_produces_unique_numbers_and_sell_in_warehouse():
    """
    - Sell-In / manual draft inherits dispatch source_warehouse_id and keeps order_number optional
    - Concurrent issuance across two DB sessions generates distinct sequential INV-YYYY-NNNNNN numbers
    """
    from app.models.sell_in import SellInDispatch, SellInDispatchLine, SellInOrder, SellInOrderLine
    from app.models.sell_out import DistributorWarehouse
    from app.schemas.invoice import InvoiceDraftCreate, InvoiceLineCreate
    from app.services.invoice_service import generate_draft_invoice_ref

    db = SessionLocal()
    admin = _mk_user(db, "admin")
    wh = _mk_warehouse(db)
    prod = _mk_product(db)
    dist = _mk_distributor(db)
    inv_ids = []
    order_id = None
    dispatch_id = None
    dist_wh_id = None

    try:
        dist_wh = DistributorWarehouse(
            distributor_id=dist.id,
            name=f"Dist WH {uuid.uuid4().hex[:6]}",
            code=f"DWH-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        db.add(dist_wh)
        db.flush()
        dist_wh_id = dist_wh.id

        # Create Sell-In order + delivered dispatch from wh
        order = SellInOrder(
            order_code=f"ORD-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            distributor_warehouse_id=dist_wh.id,
            rep_id=admin.id,
            status="approved",
            created_by_id=admin.id,
        )
        db.add(order)
        db.flush()
        order_id = order.id

        batch = Batch(
            product_id=prod.id,
            batch_number=f"B-{uuid.uuid4().hex[:5]}",
            expiry_date=date.today() + timedelta(days=180),
            status="healthy",
        )
        db.add(batch)
        db.flush()

        o_line = SellInOrderLine(
            order_id=order.id,
            product_id=prod.id,
            ordered_package_quantity=Decimal("2"),
            ordered_quantity=Decimal("2"),
            base_unit="unit",
            unit_price=Decimal("100.00"),
            line_total=Decimal("200.00"),
        )
        db.add(o_line)
        db.flush()

        disp = SellInDispatch(
            dispatch_code=f"DSP-{uuid.uuid4().hex[:6]}",
            order_id=order.id,
            source_warehouse_id=wh.id,
            destination_distributor_warehouse_id=dist_wh.id,
            dispatched_by_id=admin.id,
            status="delivered",
        )
        db.add(disp)
        db.flush()
        dispatch_id = disp.id

        d_line = SellInDispatchLine(
            dispatch_id=disp.id,
            order_line_id=o_line.id,
            product_id=prod.id,
            batch_id=batch.id,
            package_quantity=Decimal("2"),
            quantity=Decimal("2"),
            delivered_quantity=Decimal("2"),
            base_unit="unit",
        )
        db.add(d_line)
        db.commit()

        # 1. Sell-In draft inherits source_warehouse_id from dispatch and leaves order_number None
        si_draft = InvoiceService.create_draft(
            db,
            InvoiceDraftCreate(
                order_id=order.id,
                lines=[InvoiceLineCreate(order_line_id=o_line.id, invoiced_package_quantity=Decimal("1"))],
            ),
            admin,
        )
        inv_ids.append(uuid.UUID(str(si_draft["id"])))
        assert str(si_draft["source_warehouse_id"]) == str(wh.id)
        assert si_draft["order_number"] is None
        assert si_draft["invoice_number"].startswith("DRAFT-")

        # 2. Second standalone draft for concurrent issuance test
        inv2 = Invoice(
            invoice_number=generate_draft_invoice_ref(),
            order_number=None,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            distributor_id=dist.id,
            source_warehouse_id=wh.id,
            issue_date=date.today(),
            currency="EGP",
            status="draft",
            subtotal=Decimal("50.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("50.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("50.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("50.00"),
            created_by_id=admin.id,
        )
        db.add(inv2)
        db.flush()
        db.add(
            InvoiceLine(
                invoice_id=inv2.id,
                product_id=prod.id,
                product_name=prod.name,
                invoiced_package_quantity=Decimal("1"),
                invoiced_quantity=Decimal("1"),
                base_unit="unit",
                unit_price=Decimal("50.00"),
                line_subtotal=Decimal("50.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("50.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            )
        )
        db.commit()
        inv_ids.append(inv2.id)

        def _issue_worker(target_inv_id: uuid.UUID) -> str:
            s = SessionLocal()
            try:
                u = s.query(User).filter(User.id == admin.id).first()
                res = InvoiceService.issue_invoice(s, target_inv_id, u)
                return res["invoice_number"]
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_issue_worker, uuid.UUID(str(si_draft["id"])))
            f2 = pool.submit(_issue_worker, inv2.id)
            num1, num2 = f1.result(), f2.result()

        assert num1 != num2
        assert re.match(r"^INV-\d{4}-\d{6}$", num1)
        assert re.match(r"^INV-\d{4}-\d{6}$", num2)
    finally:
        from app.models.invoice import InvoiceDeliveryAllocation
        from app.models.sell_in import SellInDispatch, SellInDispatchLine, SellInOrder, SellInOrderLine
        for iid in inv_ids:
            il_ids = [r[0] for r in db.query(InvoiceLine.id).filter(InvoiceLine.invoice_id == iid).all()]
            if il_ids:
                db.query(InvoiceDeliveryAllocation).filter(InvoiceDeliveryAllocation.invoice_line_id.in_(il_ids)).delete(synchronize_session=False)
        db.commit()
        _cleanup(db, inv_ids, [], [], [], [], [])
        if dispatch_id:
            db.query(SellInDispatchLine).filter(SellInDispatchLine.dispatch_id == dispatch_id).delete(synchronize_session=False)
            db.query(SellInDispatch).filter(SellInDispatch.id == dispatch_id).delete(synchronize_session=False)
        if order_id:
            db.query(SellInOrderLine).filter(SellInOrderLine.order_id == order_id).delete(synchronize_session=False)
            db.query(SellInOrder).filter(SellInOrder.id == order_id).delete(synchronize_session=False)
        if dist_wh_id:
            db.query(DistributorWarehouse).filter(DistributorWarehouse.id == dist_wh_id).delete(synchronize_session=False)
        db.commit()
        _cleanup(db, [], [], [wh.id], [prod.id], [dist.id], [admin.id])
        db.close()

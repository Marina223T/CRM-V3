"""
Focused tests for global, atomic sequential invoice numbering ('01', '02', ..., '10', ..., '100', ...).
Runs strictly against navigen_test_db.
"""

from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import Batch, StockBalance
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.sell_in import SellInOrder, SellInOrderLine
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.models.warehouse import Warehouse


def _auth(u: User):
    return SimpleNamespace(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        is_active=u.is_active,
        is_email_verified=u.is_email_verified,
        approval_status=u.approval_status,
        region=u.region,
    )


def _create_user(db, role: str) -> User:
    u = User(
        email=f"seq_inv_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"Seq {role}",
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


def _seed_stock_and_draft_invoice(db, creator: User, qty: Decimal = Decimal("2.0000"), with_stock: bool = True):
    dist = Distributor(
        name=f"Seq Dist {uuid.uuid4().hex[:6]}",
        code=f"SD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    prod = Product(
        name=f"Seq Prod {uuid.uuid4().hex[:6]}",
        code=f"SP-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    wh = Warehouse(
        name=f"Seq WH {uuid.uuid4().hex[:6]}",
        code=f"SW-{uuid.uuid4().hex[:6]}",
        warehouse_type="internal",
        is_active=True,
    )
    db.add_all([dist, prod, wh])
    db.flush()

    dist_wh = DistributorWarehouse(
        distributor_id=dist.id,
        code=f"DWH-{uuid.uuid4().hex[:6].upper()}",
        name="Seq Test Dist WH",
        is_active=True,
    )
    db.add(dist_wh)
    db.flush()

    pkg = ProductPackaging(
        product_id=prod.id,
        package_type="Box",
        base_unit="box",
        units_per_pack=Decimal("1"),
        conversion_factor=Decimal("1"),
        is_default=True,
    )
    price = ProductPrice(
        product_id=prod.id,
        price=Decimal("100.00"),
        currency="EGP",
        is_active=True,
    )
    batch = Batch(
        batch_number=f"SB-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod.id,
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    db.add_all([pkg, price, batch])
    db.flush()

    if with_stock:
        sb_batch = StockBalance(
            warehouse_id=wh.id,
            product_id=prod.id,
            batch_id=batch.id,
            quantity=Decimal("100.0000"),
            quarantine_quantity=Decimal("0.0000"),
            damaged_quantity=Decimal("0.0000"),
            base_unit="box",
        )
        sb_tot = StockBalance(
            warehouse_id=wh.id,
            product_id=prod.id,
            batch_id=None,
            quantity=Decimal("100.0000"),
            quarantine_quantity=Decimal("0.0000"),
            damaged_quantity=Decimal("0.0000"),
            base_unit="box",
        )
        db.add_all([sb_batch, sb_tot])

    order = SellInOrder(
        order_code=f"ORD-SEQ-{uuid.uuid4().hex[:6].upper()}",
        distributor_id=dist.id,
        distributor_warehouse_id=dist_wh.id,
        rep_id=creator.id,
        order_date=date.today(),
        status="fulfilled",
        total_amount=qty * Decimal("100.00"),
        created_by_id=creator.id,
    )
    db.add(order)
    db.flush()

    order_line = SellInOrderLine(
        order_id=order.id,
        product_id=prod.id,
        ordered_package_quantity=qty,
        ordered_quantity=qty,
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_total=qty * Decimal("100.00"),
    )
    db.add(order_line)
    db.flush()

    from app.services.invoice_service import generate_draft_invoice_ref

    inv = Invoice(
        invoice_number=generate_draft_invoice_ref(),
        distributor_id=dist.id,
        order_id=order.id,
        source_warehouse_id=wh.id,
        customer_name=dist.name,
        issue_date=date.today(),
        status="draft",
        subtotal=qty * Decimal("100.00"),
        taxable_amount=qty * Decimal("100.00"),
        tax_amount=Decimal("0.00"),
        total_amount=qty * Decimal("100.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=qty * Decimal("100.00"),
        created_by_id=creator.id,
    )
    db.add(inv)
    db.flush()

    inv_line = InvoiceLine(
        invoice_id=inv.id,
        order_line_id=order_line.id,
        product_id=prod.id,
        batch_number=batch.batch_number,
        expiry_date=batch.expiry_date,
        invoiced_package_quantity=qty,
        invoiced_quantity=qty,
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=qty * Decimal("100.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=qty * Decimal("100.00"),
    )
    db.add(inv_line)
    db.commit()
    return inv, inv_line, wh, dist


def test_sequential_invoice_numbering_and_draft_isolation_and_failed_issuance():
    db = SessionLocal()
    try:
        # Reset sequence in isolated test DB so we can verify exact '01', '02' output
        db.execute(text("ALTER SEQUENCE official_invoice_number_seq RESTART WITH 1"))
        db.commit()

        admin = _create_user(db, "admin")
        bum = _create_user(db, "business_unit_manager")
        rep = _create_user(db, "rep")

        # Seed a legacy issued invoice and confirm it is never renumbered
        legacy_inv, _, _, _ = _seed_stock_and_draft_invoice(db, admin)
        legacy_inv.invoice_number = "LEGACY-9999"
        legacy_inv.status = "issued"
        db.commit()

        # Pending OCR document does not consume any sequence number
        ocr_doc = InvoiceDocument(
            document_number=f"OCR-PENDING-{uuid.uuid4().hex[:6]}",
            original_filename="pending.png",
            file_path="uploads/pending.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=123,
            mime_type="image/png",
            status="needs_review",
            submitted_by_id=rep.id,
        )
        db.add(ocr_doc)
        db.commit()

        # Draft invoices created by Rep and BUM stay DRAFT-... and do not consume numbers
        inv1, _, wh1, _ = _seed_stock_and_draft_invoice(db, rep)
        inv2, _, wh2, _ = _seed_stock_and_draft_invoice(db, bum)
        inv_fail, _, wh_fail, _ = _seed_stock_and_draft_invoice(db, admin, with_stock=False)
        inv_fail.status = "voided"
        db.commit()
        assert inv1.invoice_number.startswith("DRAFT-")
        assert inv2.invoice_number.startswith("DRAFT-")
        assert inv_fail.invoice_number.startswith("DRAFT-")

        client = TestClient(app)

        # Failed/rejected issuance does NOT consume a sequence number
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        fail_res = client.post(
            f"/api/v1/invoices/{inv_fail.id}/issue",
            json={"source_warehouse_id": str(wh_fail.id)},
        )
        assert fail_res.status_code == 400
        db.refresh(inv_fail)
        assert inv_fail.invoice_number.startswith("DRAFT-")
        assert inv_fail.status == "voided"

        # Non-admin (BUM/Rep) cannot issue invoices (RBAC preserved)
        app.dependency_overrides[get_current_user] = lambda: _auth(bum)
        assert client.post(f"/api/v1/invoices/{inv1.id}/issue", json={"source_warehouse_id": str(wh1.id)}).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        assert client.post(f"/api/v1/invoices/{inv1.id}/issue", json={"source_warehouse_id": str(wh1.id)}).status_code == 403

        # Admin issues Rep's invoice -> '01'
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        res1 = client.post(f"/api/v1/invoices/{inv1.id}/issue", json={"source_warehouse_id": str(wh1.id)})
        assert res1.status_code == 200, res1.text
        assert res1.json()["invoice_number"] == "01"

        # Admin issues BUM's invoice -> '02' (global sequence across roles/users)
        res2 = client.post(f"/api/v1/invoices/{inv2.id}/issue", json={"source_warehouse_id": str(wh2.id)})
        assert res2.status_code == 200, res2.text
        assert res2.json()["invoice_number"] == "02"

        # Credit Note references the official invoice number '01'
        cn_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv1.id),
                "reason": "Price adjustment",
                "lines": [{"invoice_line_id": str(res1.json()["lines"][0]["id"]), "credited_package_quantity": "1"}],
            },
        )
        assert cn_res.status_code == 201, cn_res.text
        assert cn_res.json()["invoice_number"] == "01"

        # Legacy invoice remains untouched
        db.refresh(legacy_inv)
        assert legacy_inv.invoice_number == "LEGACY-9999"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_concurrent_invoice_issuance_and_three_digit_rollover():
    db = SessionLocal()
    try:
        # Test rollover from 99 -> 100 -> 101 and concurrent uniqueness
        db.execute(text("ALTER SEQUENCE official_invoice_number_seq RESTART WITH 99"))
        db.commit()

        admin = _create_user(db, "admin")
        inv_a, _, wh_a, _ = _seed_stock_and_draft_invoice(db, admin)
        inv_b, _, wh_b, _ = _seed_stock_and_draft_invoice(db, admin)
        inv_c, _, wh_c, _ = _seed_stock_and_draft_invoice(db, admin)

        from app.services.invoice_service import InvoiceService

        def _issue_in_own_session(inv_id: uuid.UUID, wh_id: uuid.UUID) -> str:
            s = SessionLocal()
            try:
                actor = s.query(User).filter(User.id == admin.id).first()
                res = InvoiceService.issue_invoice(
                    db=s, invoice_id=inv_id, current_user=actor, source_warehouse_id=wh_id
                )
                return res["invoice_number"]
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = [
                pool.submit(_issue_in_own_session, inv_a.id, wh_a.id),
                pool.submit(_issue_in_own_session, inv_b.id, wh_b.id),
                pool.submit(_issue_in_own_session, inv_c.id, wh_c.id),
            ]
            nums = [f.result() for f in futs]

        assert len(set(nums)) == 3
        assert set(nums) == {"99", "100", "101"}
    finally:
        db.close()


def test_standard_create_and_ocr_issuance_share_sequence_and_preserve_historical():
    db = SessionLocal()
    try:
        db.execute(text("ALTER SEQUENCE official_invoice_number_seq RESTART WITH 200"))
        db.commit()

        admin = _create_user(db, "admin")
        rep = _create_user(db, "rep")

        # 1. Standard Create Invoice draft -> must use DRAFT-... and NOT consume official_invoice_number_seq
        std_draft, _, std_wh, _ = _seed_stock_and_draft_invoice(db, rep)
        assert std_draft.invoice_number.startswith("DRAFT-")

        # Seed historical invoices in varied legacy formats (must remain untouched)
        hist_nums = ["14294", "28731", "3015", "INV-2026-000001"]
        hist_ids = []
        for hn in hist_nums:
            h_inv = Invoice(
                invoice_number=hn,
                distributor_id=std_draft.distributor_id,
                supplier_id="NAVIGEN_PHARM",
                supplier_name="Navigen Pharm",
                issue_date=date.today(),
                currency="EGP",
                status="issued",
                subtotal=Decimal("100.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=Decimal("100.00"),
                tax_amount=Decimal("0.00"),
                total_amount=Decimal("100.00"),
                credited_amount=Decimal("0.00"),
                remaining_receivable=Decimal("100.00"),
                created_by_id=admin.id,
            )
            db.add(h_inv)
            db.flush()
            hist_ids.append(h_inv.id)
        db.commit()

        # 2. OCR confirm_document_to_invoice -> must use DRAFT-... and NOT consume official_invoice_number_seq
        from app.models.ocr_document import InvoiceDocumentLine
        from app.services.document_intake_service import DocumentIntakeService

        ocr_draft_seed, _, ocr_wh, _ = _seed_stock_and_draft_invoice(db, rep)
        seed_line = ocr_draft_seed.lines[0]
        ocr_doc = InvoiceDocument(
            document_number=f"DOC-SEQ-{uuid.uuid4().hex[:8].upper()}",
            file_path="/tmp/test_seq.jpg",
            original_filename="test_seq.jpg",
            file_size_bytes=100,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            status="needs_review",
            direction="sale",
            source_warehouse_id=ocr_wh.id,
            distributor_id=ocr_draft_seed.distributor_id,
            subtotal=Decimal("200.00"),
            discount_total=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("200.00"),
            submitted_by_id=rep.id,
        )
        db.add(ocr_doc)
        db.flush()
        db.add(
            InvoiceDocumentLine(
                document_id=ocr_doc.id,
                line_number=1,
                product_name="Seq Prod",
                matched_product_id=seed_line.product_id,
                quantity=Decimal("2.0000"),
                unit_price=Decimal("100.0000"),
                discount=Decimal("0.00"),
                line_subtotal=Decimal("200.00"),
                line_total=Decimal("200.00"),
                batch_number=seed_line.batch_number,
                expiry_date=seed_line.expiry_date,
            )
        )
        db.commit()

        # Delete the helper draft so only ocr_doc creates its own OCR draft
        db.delete(ocr_draft_seed)
        db.commit()

        ocr_conf = DocumentIntakeService.confirm_document_to_invoice(db, ocr_doc.id, admin)
        assert ocr_conf["invoice_number"].startswith("DRAFT-")
        ocr_draft_id = ocr_conf["invoice_id"]

        # Sequence must still be unconsumed (last_value=200, is_called=False) after creating both drafts
        seq_row = db.execute(text("SELECT last_value, is_called FROM official_invoice_number_seq")).fetchone()
        assert (seq_row[0], seq_row[1]) == (200, False)

        # Updating a draft with a non-DRAFT- invoice_number must be rejected
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        bad_upd = client.patch(f"/api/v1/invoices/{std_draft.id}", json={"invoice_number": "3015"})
        assert bad_upd.status_code == 400

        # Issue standard draft -> '200'
        res_std = client.post(f"/api/v1/invoices/{std_draft.id}/issue", json={"source_warehouse_id": str(std_wh.id)})
        assert res_std.status_code == 200, res_std.text
        assert res_std.json()["invoice_number"] == "200"

        # Issue OCR draft -> '201' (same shared sequence)
        res_ocr = client.post(f"/api/v1/invoices/{ocr_draft_id}/issue", json={"source_warehouse_id": str(ocr_wh.id)})
        assert res_ocr.status_code == 200, res_ocr.text
        assert res_ocr.json()["invoice_number"] == "201"

        # Historical invoice numbers remain untouched
        for hid, expected_hn in zip(hist_ids, hist_nums):
            h_row = db.query(Invoice).filter(Invoice.id == hid).first()
            assert h_row is not None
            assert h_row.invoice_number == expected_hn
    finally:
        app.dependency_overrides.clear()
        db.close()

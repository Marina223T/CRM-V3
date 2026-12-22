"""
Focused tests for dual-dimension quantity targets (units + unit_price + stored monetary value):
1. Creating a quantity target with unit_price stores units, unit_price, and computed target_monetary_value
2. Stored target_monetary_value is not recomputed if product.current_price changes later
3. list_targets, get_target, and get_target_achievement return both units and monetary values
4. Achievement computes units achieved and actual invoiced value separately (not units * target unit_price)
5. Existing quantity targets without unit_price have null monetary target until updated with a unit_price
6. Value targets (sales_value) remain unchanged with null unit/monetary fields
(navigen_test_db only)
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import InvoiceDocument
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.target import Target, TargetAuditLog
from app.models.user import User
from app.schemas.target import TargetCreate, TargetUpdate
from app.services import target_service


def _mk_user(db, role: str) -> User:
    u = User(
        email=f"tuv_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"TUV {role}",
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


def test_quantity_target_stores_units_price_value_and_actual_invoiced_achievement():
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    rep = _mk_user(db, "rep")
    prod = Product(
        name=f"TUV Prod {uuid.uuid4().hex[:6]}",
        code=f"TUV-{uuid.uuid4().hex[:6]}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    dist = Distributor(
        name=f"TUV Dist {uuid.uuid4().hex[:6]}",
        code=f"TUVD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add_all([prod, dist])
    db.commit()
    db.refresh(prod)
    db.refresh(dist)

    target_ids: list[uuid.UUID] = []
    inv_id = None
    doc_id = None

    try:
        p_start = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        p_end = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

        # 1. Create sales_quantity target: 10 units @ 100 EGP = 1000 EGP
        created = target_service.create_target(
            db,
            TargetCreate(
                name=f"Qty Dual {uuid.uuid4().hex[:5]}",
                target_type="sales_quantity",
                scope_type="rep",
                scope_id=str(rep.id),
                product_id=prod.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("10"),
                unit_price=Decimal("100.00"),
            ),
            admin,
        )
        tid = uuid.UUID(str(created["id"]))
        target_ids.append(tid)
        assert Decimal(str(created["target_value"])) == Decimal("10")
        assert Decimal(str(created["unit_price"])) == Decimal("100.00")
        assert Decimal(str(created["target_monetary_value"])) == Decimal("1000.00")

        # 2. Changing product.current_price later must NOT recompute stored target_monetary_value
        prod.current_price = Decimal("250.00")
        db.commit()

        # 3. Record an issued OCR invoice for 5 units actually invoiced at 80 EGP/unit = 400 EGP
        doc = InvoiceDocument(
            document_number=f"OCR-TUV-{uuid.uuid4().hex[:6]}",
            original_filename="tuv.png",
            file_path="uploads/tuv.png",
            file_hash=uuid.uuid4().hex,
            file_size_bytes=100,
            mime_type="image/png",
            status="approved",
            direction="sale",
            distributor_id=dist.id,
            employee_id=rep.id,
            total_amount=Decimal("400.00"),
            currency="EGP",
            submitted_by_id=rep.id,
        )
        db.add(doc)
        db.flush()
        doc_id = doc.id

        inv = Invoice(
            invoice_number=f"INV-TUV-{uuid.uuid4().hex[:6]}",
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            employee_id=rep.id,
            distributor_id=dist.id,
            source_ocr_document_id=doc.id,
            issue_date=date(2026, 12, 15),
            currency="EGP",
            status="issued",
            subtotal=Decimal("400.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("400.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("400.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("400.00"),
            created_by_id=admin.id,
        )
        db.add(inv)
        db.flush()
        inv_id = inv.id
        db.add(
            InvoiceLine(
                invoice_id=inv.id,
                product_id=prod.id,
                product_name=prod.name,
                invoiced_package_quantity=Decimal("5"),
                invoiced_quantity=Decimal("5"),
                base_unit="unit",
                unit_price=Decimal("80.00"),
                line_subtotal=Decimal("400.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("400.00"),
                credited_quantity=Decimal("0"),
                credited_amount=Decimal("0.00"),
            )
        )
        db.commit()

        # 4. Verify list, get, and achievement all return both units and actual invoiced value separately
        listed = target_service.list_targets(db, admin, scope_type="rep", scope_id=str(rep.id))
        row = next(item for item in listed["items"] if str(item["id"]) == str(tid))
        assert Decimal(str(row["target_monetary_value"])) == Decimal("1000.00")
        assert Decimal(str(row["achieved_value"])) == Decimal("5")
        assert Decimal(str(row["achieved_monetary_value"])) == Decimal("400.00")  # NOT 5 * 100 = 500
        assert Decimal(str(row["achievement_pct"])) == Decimal("50")
        assert Decimal(str(row["monetary_achievement_pct"])) == Decimal("40")

        single = target_service.get_target(db, tid, admin)
        assert Decimal(str(single["target_monetary_value"])) == Decimal("1000.00")
        assert Decimal(str(single["achieved_monetary_value"])) == Decimal("400.00")

        ach = target_service.get_target_achievement(db, tid, admin)
        assert Decimal(str(ach["achieved_value"])) == Decimal("5")
        assert Decimal(str(ach["achieved_monetary_value"])) == Decimal("400.00")
        assert Decimal(str(ach["monetary_achievement_pct"])) == Decimal("40")

        # 5. Existing quantity target without unit_price -> null value until updated with unit_price
        legacy_qty = target_service.create_target(
            db,
            TargetCreate(
                name=f"Legacy Qty {uuid.uuid4().hex[:5]}",
                target_type="sellout_quantity",
                scope_type="rep",
                scope_id=str(rep.id),
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("20"),
            ),
            admin,
        )
        l_tid = uuid.UUID(str(legacy_qty["id"]))
        target_ids.append(l_tid)
        assert legacy_qty["unit_price"] is None
        assert legacy_qty["target_monetary_value"] is None

        updated_qty = target_service.update_target(db, l_tid, TargetUpdate(unit_price=Decimal("50.00")), admin)
        assert Decimal(str(updated_qty["unit_price"])) == Decimal("50.00")
        assert Decimal(str(updated_qty["target_monetary_value"])) == Decimal("1000.00")

        # 6. Value target remains unchanged (no units / dual monetary fields)
        val_tgt = target_service.create_target(
            db,
            TargetCreate(
                name=f"Val Target {uuid.uuid4().hex[:5]}",
                target_type="sales_value",
                scope_type="rep",
                scope_id=str(rep.id),
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("5000.00"),
            ),
            admin,
        )
        v_tid = uuid.UUID(str(val_tgt["id"]))
        target_ids.append(v_tid)
        val_ach = target_service.get_target_achievement(db, v_tid, admin)
        assert val_ach["unit_price"] is None
        assert val_ach["target_monetary_value"] is None
        assert val_ach["achieved_monetary_value"] is None
        assert val_ach["monetary_achievement_pct"] is None
        assert Decimal(str(val_ach["achieved_value"])) == Decimal("400.00")
    finally:
        if inv_id:
            db.query(InvoiceLine).filter(InvoiceLine.invoice_id == inv_id).delete(synchronize_session=False)
            db.query(Invoice).filter(Invoice.id == inv_id).delete(synchronize_session=False)
        if doc_id:
            db.query(InvoiceDocument).filter(InvoiceDocument.id == doc_id).delete(synchronize_session=False)
        for tid in target_ids:
            db.query(TargetAuditLog).filter(TargetAuditLog.target_id == tid).delete(synchronize_session=False)
            db.query(Target).filter(Target.id == tid).delete(synchronize_session=False)
        db.query(Product).filter(Product.id == prod.id).delete(synchronize_session=False)
        db.query(Distributor).filter(Distributor.id == dist.id).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([admin.id, rep.id])).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_summary_by_type_mixed_and_product_groups():
    """
    - Mixed types (e.g. Sales Value 220,000 + Collection 100,000) keep per-type totals non-zero and overall_attainment_pct=None
    - Two product quantity targets with different prices for the same period & scope sum into product_groups total_computed_value
    """
    db = SessionLocal()
    admin = _mk_user(db, "admin")
    rep = _mk_user(db, "rep")
    rep2 = _mk_user(db, "rep")
    p1 = Product(name=f"P1 {uuid.uuid4().hex[:5]}", code=f"P1-{uuid.uuid4().hex[:5]}", current_price=Decimal("40.00"), is_active=True)
    p2 = Product(name=f"P2 {uuid.uuid4().hex[:5]}", code=f"P2-{uuid.uuid4().hex[:5]}", current_price=Decimal("75.00"), is_active=True)
    db.add_all([p1, p2])
    db.commit()
    db.refresh(p1)
    db.refresh(p2)

    target_ids: list[uuid.UUID] = []
    try:
        p_start = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        p_end = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

        # 1. Mixed set on rep: 220,000 sales_value + 100,000 collection_value (across 4 targets)
        specs = [
            ("SV 1", "sales_value", Decimal("100000")),
            ("SV 2", "sales_value", Decimal("70000")),
            ("SV 3", "sales_value", Decimal("50000")),
            ("COL 1", "collection_value", Decimal("100000")),
        ]
        for nm, tt, val in specs:
            res = target_service.create_target(
                db,
                TargetCreate(
                    name=f"{nm} {uuid.uuid4().hex[:4]}",
                    target_type=tt,
                    scope_type="rep",
                    scope_id=str(rep.id),
                    period_type="monthly",
                    period_start=p_start,
                    period_end=p_end,
                    target_value=val,
                ),
                admin,
            )
            target_ids.append(uuid.UUID(str(res["id"])))

        summary = target_service.get_summary(db, rep)
        assert Decimal(str(summary["by_type"]["sales_value"]["target_value"])) == Decimal("220000")
        assert Decimal(str(summary["by_type"]["collection_value"]["target_value"])) == Decimal("100000")
        assert summary["overall_attainment_pct"] is None

        # 2. Two product targets with different prices for the same period and scope (rep2)
        t_p1 = target_service.create_target(
            db,
            TargetCreate(
                name=f"Prod 1 {uuid.uuid4().hex[:4]}",
                target_type="sales_quantity",
                scope_type="rep",
                scope_id=str(rep2.id),
                product_id=p1.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("10"),
                unit_price=Decimal("40.00"),  # 400
            ),
            admin,
        )
        t_p2 = target_service.create_target(
            db,
            TargetCreate(
                name=f"Prod 2 {uuid.uuid4().hex[:4]}",
                target_type="sales_quantity",
                scope_type="rep",
                scope_id=str(rep2.id),
                product_id=p2.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("20"),
                unit_price=Decimal("75.00"),  # 1500
            ),
            admin,
        )
        target_ids.extend([uuid.UUID(str(t_p1["id"])), uuid.UUID(str(t_p2["id"]))])

        summary2 = target_service.get_summary(db, rep2)
        assert len(summary2["product_groups"]) == 1
        grp = summary2["product_groups"][0]
        assert Decimal(str(grp["total_computed_value"])) == Decimal("1900.00")
        assert len(grp["products"]) == 2
        by_pid = {str(p["product_id"]): p for p in grp["products"]}
        assert Decimal(str(by_pid[str(p1.id)]["units"])) == Decimal("10")
        assert Decimal(str(by_pid[str(p1.id)]["unit_price"])) == Decimal("40.00")
        assert Decimal(str(by_pid[str(p1.id)]["computed_value"])) == Decimal("400.00")
        assert Decimal(str(by_pid[str(p2.id)]["computed_value"])) == Decimal("1500.00")
    finally:
        for tid in target_ids:
            db.query(TargetAuditLog).filter(TargetAuditLog.target_id == tid).delete(synchronize_session=False)
            db.query(Target).filter(Target.id == tid).delete(synchronize_session=False)
        db.query(Product).filter(Product.id.in_([p1.id, p2.id])).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([admin.id, rep.id, rep2.id])).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_sales_quantity_counts_eligible_invoices_net_of_credits_not_dispatches():
    """
    sales_quantity must:
    - count issued invoice with 50 units -> 50
    - reduce by credited_quantity on credited lines
    - ignore draft invoices
    - ignore delivered dispatches with no invoice
    - count two invoices once each
    - rep-scoped target only counts that rep's invoices
    """
    from datetime import date, timedelta
    from app.models.inventory import Batch
    from app.models.sell_in import SellInDispatch, SellInDispatchLine, SellInOrder, SellInOrderLine
    from app.models.sell_out import DistributorWarehouse
    from app.models.warehouse import Warehouse

    db = SessionLocal()
    admin = _mk_user(db, "admin")
    rep1 = _mk_user(db, "rep")
    rep2 = _mk_user(db, "rep")
    dist = Distributor(
        name=f"Qty Dist {uuid.uuid4().hex[:6]}",
        code=f"QD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    prod = Product(
        name=f"Qty Prod {uuid.uuid4().hex[:6]}",
        code=f"QP-{uuid.uuid4().hex[:6]}",
        current_price=Decimal("10.00"),
        is_active=True,
    )
    wh = Warehouse(name=f"WH-{uuid.uuid4().hex[:5]}", code=f"WH-{uuid.uuid4().hex[:5]}", is_active=True)
    db.add_all([dist, prod, wh])
    db.commit()
    db.refresh(dist)
    db.refresh(prod)
    db.refresh(wh)
    dist_wh = DistributorWarehouse(
        distributor_id=dist.id,
        name=f"Dist WH {uuid.uuid4().hex[:6]}",
        code=f"DWH-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    batch = Batch(
        product_id=prod.id,
        batch_number=f"B-{uuid.uuid4().hex[:5]}",
        expiry_date=date.today() + timedelta(days=180),
        status="healthy",
    )
    db.add_all([dist_wh, batch])
    db.commit()
    db.refresh(dist_wh)
    db.refresh(batch)

    target_ids: list = []
    inv_ids: list = []
    order_ids: list = []
    disp_ids: list = []
    try:
        p_start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc)
        p_end = datetime(2026, 11, 30, 23, 59, 59, tzinfo=timezone.utc)
        issue_dt = date(2026, 11, 15)

        t = target_service.create_target(
            db,
            TargetCreate(
                name=f"Qty Inv {uuid.uuid4().hex[:5]}",
                target_type="sales_quantity",
                scope_type="rep",
                scope_id=str(rep1.id),
                product_id=prod.id,
                period_type="monthly",
                period_start=p_start,
                period_end=p_end,
                target_value=Decimal("100"),
            ),
            admin,
        )
        tid = uuid.UUID(str(t["id"]))
        target_ids.append(tid)

        def _add_inv(rep_id, inv_status, qty, credited_qty=Decimal("0.0000")):
            inv = Invoice(
                invoice_number=f"INV-Q-{uuid.uuid4().hex[:6]}",
                supplier_id="NAVIGEN_PHARM",
                supplier_name="Navigen Pharm",
                employee_id=rep_id,
                distributor_id=dist.id,
                issue_date=issue_dt,
                currency="EGP",
                status=inv_status,
                subtotal=qty * Decimal("10.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=qty * Decimal("10.00"),
                tax_amount=Decimal("0.00"),
                total_amount=qty * Decimal("10.00"),
                credited_amount=credited_qty * Decimal("10.00"),
                remaining_receivable=(qty - credited_qty) * Decimal("10.00"),
                created_by_id=admin.id,
            )
            db.add(inv)
            db.flush()
            inv_ids.append(inv.id)
            db.add(
                InvoiceLine(
                    invoice_id=inv.id,
                    product_id=prod.id,
                    product_name=prod.name,
                    invoiced_package_quantity=qty,
                    invoiced_quantity=qty,
                    base_unit="unit",
                    unit_price=Decimal("10.00"),
                    line_subtotal=qty * Decimal("10.00"),
                    line_discount=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    line_total=qty * Decimal("10.00"),
                    credited_quantity=credited_qty,
                    credited_amount=credited_qty * Decimal("10.00"),
                )
            )
            return inv

        # 1. Issued invoice with 50 units -> 50
        _add_inv(rep1.id, "issued", Decimal("50.0000"))
        db.commit()
        ach1 = target_service.get_target_achievement(db, tid, admin)
        assert Decimal(str(ach1["achieved_value"])) == Decimal("50")
        assert "invoice_lines" in ach1["source_table"]
        assert "invoiced_quantity - invoice_lines.credited_quantity" in ach1["formula"]

        # 2. Delivered dispatch with NO invoice -> must NOT count (still 50)
        order = SellInOrder(
            order_code=f"ORD-Q-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            distributor_warehouse_id=dist_wh.id,
            rep_id=rep1.id,
            status="approved",
            created_by_id=admin.id,
        )
        db.add(order)
        db.flush()
        order_ids.append(order.id)
        ol = SellInOrderLine(
            order_id=order.id,
            product_id=prod.id,
            ordered_package_quantity=Decimal("30"),
            ordered_quantity=Decimal("30"),
            base_unit="unit",
            unit_price=Decimal("10.00"),
            line_total=Decimal("300.00"),
        )
        db.add(ol)
        db.flush()
        disp = SellInDispatch(
            dispatch_code=f"DSP-Q-{uuid.uuid4().hex[:6]}",
            order_id=order.id,
            source_warehouse_id=wh.id,
            destination_distributor_warehouse_id=dist_wh.id,
            dispatched_by_id=admin.id,
            status="delivered",
            dispatch_date=datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc),
        )
        db.add(disp)
        db.flush()
        disp_ids.append(disp.id)
        db.add(
            SellInDispatchLine(
                dispatch_id=disp.id,
                order_line_id=ol.id,
                product_id=prod.id,
                batch_id=batch.id,
                package_quantity=Decimal("30"),
                quantity=Decimal("30"),
                delivered_quantity=Decimal("30"),
                base_unit="unit",
            )
        )
        db.commit()
        ach2 = target_service.get_target_achievement(db, tid, admin)
        assert Decimal(str(ach2["achieved_value"])) == Decimal("50")

        # 3. Draft invoice (20 units) -> must NOT count (still 50)
        _add_inv(rep1.id, "draft", Decimal("20.0000"))
        # 4. Other rep's issued invoice (40 units) -> must NOT count (still 50)
        _add_inv(rep2.id, "issued", Decimal("40.0000"))
        # 5. Second eligible invoice for rep1 (30 units, 5 credited) -> +25 => 75
        _add_inv(rep1.id, "partially_credited", Decimal("30.0000"), credited_qty=Decimal("5.0000"))
        db.commit()

        ach3 = target_service.get_target_achievement(db, tid, admin)
        assert Decimal(str(ach3["achieved_value"])) == Decimal("75")
    finally:
        for did in disp_ids:
            db.query(SellInDispatchLine).filter(SellInDispatchLine.dispatch_id == did).delete(synchronize_session=False)
            db.query(SellInDispatch).filter(SellInDispatch.id == did).delete(synchronize_session=False)
        for oid in order_ids:
            db.query(SellInOrderLine).filter(SellInOrderLine.order_id == oid).delete(synchronize_session=False)
            db.query(SellInOrder).filter(SellInOrder.id == oid).delete(synchronize_session=False)
        for iid in inv_ids:
            db.query(InvoiceLine).filter(InvoiceLine.invoice_id == iid).delete(synchronize_session=False)
            db.query(Invoice).filter(Invoice.id == iid).delete(synchronize_session=False)
        for tid in target_ids:
            db.query(TargetAuditLog).filter(TargetAuditLog.target_id == tid).delete(synchronize_session=False)
            db.query(Target).filter(Target.id == tid).delete(synchronize_session=False)
        db.query(Batch).filter(Batch.id == batch.id).delete(synchronize_session=False)
        db.query(DistributorWarehouse).filter(DistributorWarehouse.id == dist_wh.id).delete(synchronize_session=False)
        db.query(Warehouse).filter(Warehouse.id == wh.id).delete(synchronize_session=False)
        db.query(Product).filter(Product.id == prod.id).delete(synchronize_session=False)
        db.query(Distributor).filter(Distributor.id == dist.id).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([admin.id, rep1.id, rep2.id])).delete(synchronize_session=False)
        db.commit()
        db.close()

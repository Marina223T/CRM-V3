"""Focused tests for Sell-in / Distributor Demand summary KPIs, orders listing, date filters, and empty state."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.sell_in import SellInOrder, SellInOrderLine
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User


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


def _create_admin(db) -> User:
    u = User(
        email=f"sellin_kpi_{uuid.uuid4().hex[:6]}@test.local",
        full_name="SellIn Admin",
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


def _truncate_test_tables(db):
    from sqlalchemy import text

    db_url = str(db.bind.url) if db.bind is not None else ""
    if "navigen_test_db" not in db_url:
        raise RuntimeError(f"Refusing to truncate non-test database: {db_url}")
    db.execute(
        text(
            "TRUNCATE TABLE cash_receipt_allocations, cash_receipts, invoice_lines, invoices, sell_in_dispatch_lines, sell_in_dispatches, sell_in_order_lines, sell_in_orders, stock_movements CASCADE"
        )
    )
    db.commit()


def test_sell_in_empty_state_with_pharmacy_invoices_and_real_distributor_demand():
    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_tables(db)

        admin = _create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        # Seed a Pharmacy HCO invoice (not a distributor SellInOrder)
        hco = HCO(name=f"Pharmacy {uuid.uuid4().hex[:6]}", hco_type="pharmacy", is_active=True)
        db.add(hco)
        db.flush()
        inv = Invoice(
            invoice_number=f"HIST-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="issued",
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
        db.commit()

        # 1. With 0 sell_in_orders and 1 direct issued HCO invoice (500.00):
        #    orders list is empty, while unified Sell-in Revenue & Issued Invoices reflect the direct issued invoice once
        empty_orders = client.get("/api/v1/sell-in/orders").json()
        assert empty_orders["total"] == 0
        assert empty_orders["items"] == []

        empty_kpis = client.get("/api/v1/sell-in/analytics/summary").json()
        assert empty_kpis["total_orders_count"] == 0
        assert empty_kpis["issued_invoices_count"] == 1
        assert Decimal(str(empty_kpis["total_revenue_egp"])) == Decimal("500.00")
        assert Decimal(str(empty_kpis["issued_invoices_value_egp"])) == Decimal("500.00")
        assert Decimal(str(empty_kpis["outstanding_receivables_egp"])) == Decimal("500.00")
        assert Decimal(str(empty_kpis["cash_collected_egp"])) == Decimal("0.00")
        assert Decimal(str(empty_kpis["total_units_delivered"])) == Decimal("0.0000")
        assert empty_kpis["pending_approvals_count"] == 0
        assert empty_kpis["approved_awaiting_dispatch_count"] == 0

        # 2. Seed real Distributor Sell-In orders across statuses
        dist = Distributor(name=f"Dist {uuid.uuid4().hex[:6]}", code=f"D-{uuid.uuid4().hex[:6]}", is_active=True)
        prod = Product(name=f"Prod {uuid.uuid4().hex[:6]}", code=f"P-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, prod])
        db.flush()
        dwh = DistributorWarehouse(distributor_id=dist.id, code=f"DW-{uuid.uuid4().hex[:6]}", name="Main WH", is_active=True)
        db.add(dwh)
        db.flush()

        today = date.today()
        yesterday = today - timedelta(days=1)

        def _add_order(status: str, total: Decimal, deliv_qty: Decimal, od: date):
            o = SellInOrder(
                order_code=f"ORD-{uuid.uuid4().hex[:8].upper()}",
                distributor_id=dist.id,
                distributor_warehouse_id=dwh.id,
                rep_id=admin.id,
                order_date=od,
                status=status,
                subtotal=total,
                discount_amount=Decimal("0.00"),
                total_amount=total,
                created_by_id=admin.id,
            )
            db.add(o)
            db.flush()
            db.add(
                SellInOrderLine(
                    order_id=o.id,
                    product_id=prod.id,
                    ordered_package_quantity=Decimal("10.0000"),
                    ordered_quantity=Decimal("10.0000"),
                    base_unit="box",
                    unit_price=Decimal("100.0000"),
                    line_total=total,
                    dispatched_quantity=deliv_qty,
                    delivered_quantity=deliv_qty,
                )
            )

        _add_order("fulfilled", Decimal("1000.00"), Decimal("10.0000"), today)
        _add_order("pending", Decimal("400.00"), Decimal("0.0000"), today)
        _add_order("approved", Decimal("300.00"), Decimal("0.0000"), yesterday)
        _add_order("rejected", Decimal("200.00"), Decimal("0.0000"), today)
        _add_order("cancelled", Decimal("100.00"), Decimal("0.0000"), today)
        db.commit()

        orders_res = client.get("/api/v1/sell-in/orders").json()
        assert orders_res["total"] == 5

        kpis = client.get("/api/v1/sell-in/analytics/summary").json()
        assert kpis["total_orders_count"] == 5
        assert kpis["pending_approvals_count"] == 1
        assert kpis["approved_awaiting_dispatch_count"] == 1
        assert kpis["fulfilled_count"] == 1
        # Unissued orders (even fulfilled) do not inflate revenue before official invoice issuance;
        # only the issued direct invoice (500.00) counts until an order's invoice is issued.
        assert Decimal(str(kpis["total_revenue_egp"])) == Decimal("500.00")
        assert Decimal(str(kpis["total_units_delivered"])) == Decimal("10.0000")

        # Date filter consistency between /orders and /analytics/summary
        today_orders = client.get(f"/api/v1/sell-in/orders?start_date={today}&end_date={today}").json()
        today_kpis = client.get(f"/api/v1/sell-in/analytics/summary?start_date={today}&end_date={today}").json()
        assert today_orders["total"] == 4
        assert today_kpis["total_orders_count"] == 4
        assert today_kpis["approved_awaiting_dispatch_count"] == 0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_sell_in_hco_and_navigen_source_warehouse_full_workflow():
    from datetime import timedelta
    from app.models.inventory import Batch, StockBalance, StockMovement
    from app.models.product_packaging import ProductPackaging
    from app.models.product_price import ProductPrice
    from app.models.warehouse import Warehouse

    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_tables(db)

        admin = _create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        wh = Warehouse(name=f"Nav WH {uuid.uuid4().hex[:6]}", code=f"NW-{uuid.uuid4().hex[:6]}", warehouse_type="internal", is_active=True)
        ext_hub = Warehouse(name=f"Ext Hub {uuid.uuid4().hex[:6]}", code=f"EH-{uuid.uuid4().hex[:6]}", warehouse_type="external_distributor_hub", is_active=True)
        hco = HCO(name=f"SellIn Pharm {uuid.uuid4().hex[:6]}", hco_type="pharmacy", is_active=True)
        prod = Product(name=f"SellIn Prod {uuid.uuid4().hex[:6]}", code=f"SP-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([wh, ext_hub, hco, prod])
        db.flush()

        pkg = ProductPackaging(product_id=prod.id, package_type="Box", base_unit="box", units_per_pack=Decimal("1"), conversion_factor=Decimal("1"), is_default=True)
        price = ProductPrice(product_id=prod.id, price=Decimal("100.00"), currency="EGP", is_active=True)
        batch = Batch(batch_number=f"SB-{uuid.uuid4().hex[:6].upper()}", product_id=prod.id, expiry_date=date.today() + timedelta(days=365), status="healthy")
        db.add_all([pkg, price, batch])
        db.flush()

        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("15.0000"), reserved_quantity=Decimal("0.0000"), base_unit="box"),
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("15.0000"), reserved_quantity=Decimal("0.0000"), base_unit="box"),
        ])
        db.commit()

        # 1. External distributor hub cannot be used as source_warehouse_id
        bad_hub = client.post(
            "/api/v1/sell-in/orders",
            json={
                "source_warehouse_id": str(ext_hub.id),
                "hco_id": str(hco.id),
                "lines": [{"product_id": str(prod.id), "ordered_package_quantity": 5, "unit_price": 100}],
            },
        )
        assert bad_hub.status_code == 400

        # 2. Overselling (> 15 available) is blocked
        bad_qty = client.post(
            "/api/v1/sell-in/orders",
            json={
                "source_warehouse_id": str(wh.id),
                "hco_id": str(hco.id),
                "lines": [{"product_id": str(prod.id), "ordered_package_quantity": 25, "unit_price": 100}],
            },
        )
        assert bad_qty.status_code == 400

        # 3. Create valid Sell-In order with Navigen source warehouse + HCO customer (no distributor required)
        create_res = client.post(
            "/api/v1/sell-in/orders",
            json={
                "source_warehouse_id": str(wh.id),
                "hco_id": str(hco.id),
                "lines": [{"product_id": str(prod.id), "ordered_package_quantity": 5, "unit_price": 100}],
            },
        )
        assert create_res.status_code == 201, create_res.text
        order_data = create_res.json()
        order_id = order_data["id"]
        order_line_id = order_data["lines"][0]["id"]
        assert order_data["hco_id"] == str(hco.id)
        assert order_data["source_warehouse_id"] == str(wh.id)
        assert order_data["customer_name"] == hco.name

        # 4. Approve -> Dispatch -> Confirm Delivery
        assert client.post(f"/api/v1/sell-in/orders/{order_id}/approve", json={}).status_code == 200
        disp_res = client.post(
            f"/api/v1/sell-in/orders/{order_id}/dispatch",
            json={
                "source_warehouse_id": str(wh.id),
                "lines": [{"order_line_id": order_line_id, "batch_id": str(batch.id), "package_quantity": 5}],
            },
        )
        assert disp_res.status_code == 201, disp_res.text
        disp_line_id = disp_res.json()["lines"][0]["id"]

        conf_res = client.post(
            f"/api/v1/sell-in/dispatches/{disp_res.json()['id']}/confirm-delivery",
            json={"lines": [{"dispatch_line_id": disp_line_id, "delivered_quantity": 5}]},
        )
        assert conf_res.status_code == 200, conf_res.text

        # Stock balance deducted from 15 to 10
        sb = db.query(StockBalance).filter(StockBalance.warehouse_id == wh.id, StockBalance.product_id == prod.id, StockBalance.batch_id == batch.id).first()
        assert sb.quantity == Decimal("10.0000")

        # 5. Create draft invoice -> Issue as Admin -> Partial Cash-In collection
        inv_draft = client.post(
            "/api/v1/invoices",
            json={
                "order_id": order_id,
                "source_warehouse_id": str(wh.id),
                "lines": [{"order_line_id": order_line_id, "invoiced_package_quantity": 5}],
            },
        )
        assert inv_draft.status_code == 201, inv_draft.text
        inv_id = inv_draft.json()["id"]

        inv_issued = client.post(f"/api/v1/invoices/{inv_id}/issue", json={"source_warehouse_id": str(wh.id)})
        assert inv_issued.status_code == 200, inv_issued.text
        issued_json = inv_issued.json()
        assert issued_json["invoice_number"].isdigit()
        assert Decimal(str(issued_json["remaining_receivable"])) == Decimal("500.00")

        # Partial Cash-In collection of 200.00 -> remaining_receivable becomes 300.00
        rcpt = client.post(
            "/api/v1/cash-in",
            json={
                "hco_id": str(hco.id),
                "receipt_date": str(date.today()),
                "amount": "200.00",
                "allocations": [{"invoice_id": inv_id, "allocated_amount": "200.00"}],
            },
        )
        assert rcpt.status_code == 201, rcpt.text
        inv_after = client.get(f"/api/v1/invoices/{inv_id}").json()
        assert Decimal(str(inv_after["remaining_receivable"])) == Decimal("300.00")

        # Verify unified KPIs count the linked order+invoice ONCE (500.00, NOT 1000.00),
        # receivables=300.00, cash_collected=200.00
        kpis_after = client.get("/api/v1/sell-in/analytics/summary").json()
        assert kpis_after["issued_invoices_count"] == 1
        assert Decimal(str(kpis_after["total_revenue_egp"])) == Decimal("500.00")
        assert Decimal(str(kpis_after["issued_invoices_value_egp"])) == Decimal("500.00")
        assert Decimal(str(kpis_after["outstanding_receivables_egp"])) == Decimal("300.00")
        assert Decimal(str(kpis_after["cash_collected_egp"])) == Decimal("200.00")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_sell_in_revenue_no_double_counting_credits_void_draft_and_cash():
    from app.models.cash_in import CashReceipt
    from sqlalchemy import text

    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_tables(db)

        admin = _create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        hco = HCO(name=f"RevPharm {uuid.uuid4().hex[:6]}", hco_type="pharmacy", is_active=True)
        dist = Distributor(name=f"RevDist {uuid.uuid4().hex[:6]}", code=f"RD-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([hco, dist])
        db.flush()
        dwh = DistributorWarehouse(distributor_id=dist.id, code=f"RW-{uuid.uuid4().hex[:6]}", name="WH", is_active=True)
        db.add(dwh)
        db.flush()

        # 1. Fulfilled Sell-in order (1000.00) + linked issued invoice (1000.00) -> MUST count ONCE (1000.00, not 2000.00)
        order = SellInOrder(
            order_code=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            distributor_id=dist.id,
            distributor_warehouse_id=dwh.id,
            rep_id=admin.id,
            order_date=date.today(),
            status="fulfilled",
            subtotal=Decimal("1000.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            created_by_id=admin.id,
        )
        db.add(order)
        db.flush()

        linked_inv = Invoice(
            invoice_number=f"L-{uuid.uuid4().hex[:6]}",
            order_id=order.id,
            distributor_id=dist.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="partially_paid",
            subtotal=Decimal("1000.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("1000.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("600.00"),
            created_by_id=admin.id,
        )
        # 2. Direct OCR/manual issued invoice with credit note (500.00 - 150.00 credit = 350.00 net)
        direct_credited_inv = Invoice(
            invoice_number=f"D-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="partially_credited",
            subtotal=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("500.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            credited_amount=Decimal("150.00"),
            remaining_receivable=Decimal("350.00"),
            created_by_id=admin.id,
        )
        # 3. Draft invoice (900.00) -> MUST be excluded
        draft_inv = Invoice(
            invoice_number=f"DRAFT-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="draft",
            subtotal=Decimal("900.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("900.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("900.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("900.00"),
            created_by_id=admin.id,
        )
        # 4. Voided invoice (800.00) -> MUST be excluded
        void_inv = Invoice(
            invoice_number=f"V-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="voided",
            subtotal=Decimal("800.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("800.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("800.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("0.00"),
            created_by_id=admin.id,
        )
        # 5. Confirmed cash receipt (400.00) vs Voided cash receipt (300.00)
        rcpt_confirmed = CashReceipt(
            receipt_number=f"CR-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            receipt_date=date.today(),
            currency="EGP",
            amount=Decimal("400.00"),
            unallocated_amount=Decimal("0.00"),
            status="confirmed",
            created_by_id=admin.id,
        )
        rcpt_voided = CashReceipt(
            receipt_number=f"CRV-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            receipt_date=date.today(),
            currency="EGP",
            amount=Decimal("300.00"),
            unallocated_amount=Decimal("0.00"),
            status="voided",
            created_by_id=admin.id,
        )
        db.add_all([linked_inv, direct_credited_inv, draft_inv, void_inv, rcpt_confirmed, rcpt_voided])
        db.commit()

        kpis = client.get("/api/v1/sell-in/analytics/summary").json()
        # 1000.00 (linked once) + 350.00 (direct net of credit) = 1350.00
        assert kpis["issued_invoices_count"] == 2
        assert Decimal(str(kpis["total_revenue_egp"])) == Decimal("1350.00")
        assert Decimal(str(kpis["issued_invoices_value_egp"])) == Decimal("1350.00")
        # 600.00 + 350.00 = 950.00 (excludes draft 900.00 and voided 0.00)
        assert Decimal(str(kpis["outstanding_receivables_egp"])) == Decimal("950.00")
        # Only confirmed cash receipt (400.00), excludes voided (300.00)
        assert Decimal(str(kpis["cash_collected_egp"])) == Decimal("400.00")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_sell_in_partial_collections_and_stock_movement_no_duplicate():
    from datetime import timedelta
    from app.models.inventory import Batch, StockBalance, StockMovement
    from app.models.warehouse import Warehouse
    from sqlalchemy import text

    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_tables(db)

        admin = _create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        dist = Distributor(name=f"WhCust {uuid.uuid4().hex[:6]}", code=f"WC-{uuid.uuid4().hex[:6]}", is_active=True)
        wh = Warehouse(name=f"Nav WH {uuid.uuid4().hex[:6]}", code=f"NWH-{uuid.uuid4().hex[:6]}", warehouse_type="internal", is_active=True)
        prod = Product(name=f"Prod {uuid.uuid4().hex[:6]}", code=f"PR-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, wh, prod])
        db.flush()

        batch = Batch(batch_number=f"B-{uuid.uuid4().hex[:6].upper()}", product_id=prod.id, expiry_date=date.today() + timedelta(days=365), status="healthy")
        db.add(batch)
        db.flush()

        # Issued warehouse/distributor invoice = EGP 5,000 + an associated StockMovement (must NOT double-count)
        inv = Invoice(
            invoice_number=f"INV-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            source_warehouse_id=wh.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=date.today(),
            currency="EGP",
            status="issued",
            subtotal=Decimal("5000.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("5000.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("5000.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("5000.00"),
            created_by_id=admin.id,
        )
        db.add(inv)
        db.flush()
        db.add(
            StockMovement(
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                movement_type="issue",
                package_quantity=Decimal("50.0000"),
                quantity=Decimal("-50.0000"),
                base_unit="box",
                reference_number=inv.invoice_number,
                actor_id=admin.id,
            )
        )
        db.commit()

        # Test A: First partial collection = EGP 2,500
        r1 = client.post(
            "/api/v1/cash-in",
            json={
                "distributor_id": str(dist.id),
                "receipt_date": str(date.today()),
                "amount": "2500.00",
                "allocations": [{"invoice_id": str(inv.id), "allocated_amount": "2500.00"}],
            },
        )
        assert r1.status_code == 201, r1.text

        kpis1 = client.get("/api/v1/sell-in/analytics/summary").json()
        assert kpis1["issued_invoices_count"] == 1
        assert Decimal(str(kpis1["total_revenue_egp"])) == Decimal("5000.00")
        assert Decimal(str(kpis1["cash_collected_egp"])) == Decimal("2500.00")
        assert Decimal(str(kpis1["outstanding_receivables_egp"])) == Decimal("2500.00")

        # Test B: Second partial collection = EGP 1,000
        r2 = client.post(
            "/api/v1/cash-in",
            json={
                "distributor_id": str(dist.id),
                "receipt_date": str(date.today()),
                "amount": "1000.00",
                "allocations": [{"invoice_id": str(inv.id), "allocated_amount": "1000.00"}],
            },
        )
        assert r2.status_code == 201, r2.text

        kpis2 = client.get("/api/v1/sell-in/analytics/summary").json()
        assert Decimal(str(kpis2["total_revenue_egp"])) == Decimal("5000.00")
        assert Decimal(str(kpis2["cash_collected_egp"])) == Decimal("3500.00")
        assert Decimal(str(kpis2["outstanding_receivables_egp"])) == Decimal("1500.00")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_dashboard_and_sell_in_revenue_reconciliation():
    from app.api.deps import require_admin
    from app.models.inventory import Batch, StockMovement
    from app.models.warehouse import Warehouse
    from sqlalchemy import text

    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_tables(db)

        admin = _create_admin(db)
        rep = User(
            email=f"rep_rec_{uuid.uuid4().hex[:6]}@test.local",
            full_name="Rep Rec",
            password_hash="x",
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(rep)
        db.commit()
        db.refresh(rep)

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        app.dependency_overrides[require_admin] = lambda: _auth(admin)

        dist = Distributor(name=f"RecDist {uuid.uuid4().hex[:6]}", code=f"RD-{uuid.uuid4().hex[:6]}", is_active=True)
        wh = Warehouse(name=f"RecWH {uuid.uuid4().hex[:6]}", code=f"RW-{uuid.uuid4().hex[:6]}", warehouse_type="internal", is_active=True)
        prod = Product(name=f"RecProd {uuid.uuid4().hex[:6]}", code=f"RP-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, wh, prod])
        db.flush()

        dwh = DistributorWarehouse(distributor_id=dist.id, code=f"DW-{uuid.uuid4().hex[:6]}", name="DW", is_active=True)
        batch = Batch(batch_number=f"RB-{uuid.uuid4().hex[:6].upper()}", product_id=prod.id, expiry_date=date.today() + timedelta(days=365), status="healthy")
        db.add_all([dwh, batch])
        db.flush()

        today = date.today()
        month_start = today.replace(day=1)
        prev_month_day = month_start - timedelta(days=5)
        year_start = today.replace(month=1, day=1)

        # Linked order (1000) + issued invoice in current month (1000, credited 200 -> net 800)
        linked_order = SellInOrder(
            order_code=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            distributor_id=dist.id,
            distributor_warehouse_id=dwh.id,
            rep_id=rep.id,
            order_date=today,
            status="fulfilled",
            subtotal=Decimal("1000.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            created_by_id=rep.id,
        )
        db.add(linked_order)
        db.flush()

        inv_cur = Invoice(
            invoice_number=f"REC-C-{uuid.uuid4().hex[:6]}",
            order_id=linked_order.id,
            distributor_id=dist.id,
            source_warehouse_id=wh.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="partially_credited",
            subtotal=Decimal("1000.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("1000.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            credited_amount=Decimal("200.00"),
            remaining_receivable=Decimal("800.00"),
            created_by_id=rep.id,
        )
        # Prior month issued invoice (created by admin, not rep): 2000.00
        inv_prev = Invoice(
            invoice_number=f"REC-P-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            source_warehouse_id=wh.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=prev_month_day,
            currency="EGP",
            status="issued",
            subtotal=Decimal("2000.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("2000.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("2000.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("2000.00"),
            created_by_id=admin.id,
        )
        # Excluded draft & voided invoices
        inv_draft = Invoice(
            invoice_number=f"REC-D-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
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
        inv_void = Invoice(
            invoice_number=f"REC-V-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="voided",
            subtotal=Decimal("600.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("600.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("600.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("0.00"),
            created_by_id=admin.id,
        )
        db.add_all([inv_cur, inv_prev, inv_draft, inv_void])
        db.flush()
        db.add(
            StockMovement(
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                movement_type="issue",
                package_quantity=Decimal("10.0000"),
                quantity=Decimal("-10.0000"),
                base_unit="box",
                reference_number=inv_cur.invoice_number,
                actor_id=admin.id,
            )
        )
        db.commit()

        # Real CreditNote row so FinancialReconciliationService preserves credited_amount=200.00
        from app.models.invoice import CreditNote

        cn = CreditNote(
            credit_note_number=f"CN-{uuid.uuid4().hex[:6]}",
            invoice_id=inv_cur.id,
            distributor_id=dist.id,
            issue_date=today,
            subtotal=Decimal("200.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("200.00"),
            reason="Test approved return",
            status="approved",
            created_by_id=admin.id,
            approved_by_id=admin.id,
        )
        db.add(cn)
        db.commit()

        # Partial payment of 300.00 must NOT reduce revenue
        rcpt = client.post(
            "/api/v1/cash-in",
            json={
                "distributor_id": str(dist.id),
                "receipt_date": str(today),
                "amount": "300.00",
                "allocations": [{"invoice_id": str(inv_cur.id), "allocated_amount": "300.00"}],
            },
        )
        assert rcpt.status_code == 201, rcpt.text

        # 1. Same month period: Dashboard == Sell-in == 800.00
        dash_month = client.get("/api/v1/admin/dashboard?date_range=month").json()
        sellin_month = client.get(f"/api/v1/sell-in/analytics/summary?start_date={month_start}&end_date={today}").json()
        assert Decimal(str(dash_month["revenue"]["net_revenue_egp"])) == Decimal("800.00")
        assert Decimal(str(sellin_month["total_revenue_egp"])) == Decimal("800.00")
        assert Decimal(str(sellin_month["cash_collected_egp"])) == Decimal("300.00")
        assert Decimal(str(sellin_month["outstanding_receivables_egp"])) == Decimal("500.00")

        # 2. Same year period (if prev_month_day in same year): Dashboard == Sell-in
        if prev_month_day.year == today.year:
            dash_year = client.get("/api/v1/admin/dashboard?date_range=year").json()
            sellin_year = client.get(f"/api/v1/sell-in/analytics/summary?start_date={year_start}&end_date={today}").json()
            assert Decimal(str(dash_year["revenue"]["net_revenue_egp"])) == Decimal("2800.00")
            assert Decimal(str(sellin_year["total_revenue_egp"])) == Decimal("2800.00")

        # 3. Rep scope: rep only sees their own 800.00 invoice, not admin's 2000.00 invoice
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        rep_sellin = client.get("/api/v1/sell-in/analytics/summary").json()
        assert Decimal(str(rep_sellin["total_revenue_egp"])) == Decimal("800.00")
    finally:
        app.dependency_overrides.clear()
        db.close()

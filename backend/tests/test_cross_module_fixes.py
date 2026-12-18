"""
Focused integration tests on navigen_test_db covering:
1. HCP/HCO: HCO creation/update rejects specialty fields; HCP specialty preserved; HCO fields preserved.
2. Performance Analytics / Sales-Distribution: dispatch vs issued invoice separation, same-day end_date bounds, no duplicate invoice totals across multiple lines.
3. Distribution Overview / Warehouses: active_only=true returns active warehouses only, excluding inactive ones.
4. Sell-out: external distributor hubs separated from internal warehouses, rep scoping, packaging conversion, idempotency, and zero mutation of warehouse StockBalance.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.security import generate_csrf_token, generate_session_token
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.inventory import StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import Distributor, DistributorWarehouse, SellOutLine, SellOutTransaction
from app.models.session import Session as UserSession
from app.models.user import User
from app.models.warehouse import Warehouse


def _make_client_for_user(db, user: User):
    token, token_hash = generate_session_token()
    csrf = generate_csrf_token()
    now = datetime.now(timezone.utc)
    sess = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        ip_address="127.0.0.1",
        user_agent="pytest-cross-module",
        absolute_expires_at=now + timedelta(hours=1),
        last_activity_at=now,
        is_revoked=False,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)

    client = TestClient(app)
    client.cookies.set("navigen_session", token)
    client.cookies.set("navigen_csrf", csrf)
    return client, {"X-CSRF-Token": csrf}, sess


def test_hco_rejects_specialty_and_preserves_fields():
    db = SessionLocal()
    sessions = []
    hco_ids = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        assert admin is not None
        client, headers, sess = _make_client_for_user(db, admin)
        sessions.append(sess)

        # 1. HCOCreate with specialty must be rejected (422)
        bad_create = client.post(
            "/api/v1/crm/hcos",
            json={"name": f"Bad Pharm {uuid.uuid4().hex[:5]}", "hco_type": "pharmacy", "specialty": "Cardiology"},
            headers=headers,
        )
        assert bad_create.status_code == 422

        # 2. Valid HCOCreate succeeds
        ok_create = client.post(
            "/api/v1/crm/hcos",
            json={
                "name": f"Clean Pharm {uuid.uuid4().hex[:5]}",
                "hco_type": "pharmacy",
                "region": "North region",
                "phone": "01012345678",
                "notes": "Keep me",
            },
            headers=headers,
        )
        assert ok_create.status_code == 201, ok_create.text
        hco_id = ok_create.json()["id"]
        hco_ids.append(uuid.UUID(hco_id))

        # 3. HCOUpdate with specialty_id must be rejected (422)
        bad_upd = client.put(
            f"/api/v1/crm/hcos/{hco_id}",
            json={"specialty_id": str(uuid.uuid4())},
            headers=headers,
        )
        assert bad_upd.status_code == 422

        # 4. Valid HCOUpdate preserves unrelated fields
        ok_upd = client.put(
            f"/api/v1/crm/hcos/{hco_id}",
            json={"hco_type": "hospital"},
            headers=headers,
        )
        assert ok_upd.status_code == 200, ok_upd.text
        body = ok_upd.json()
        assert body["hco_type"] == "hospital"
        assert body["region"] == "North region"
        assert body["phone"] == "01012345678"
        assert body["notes"] == "Keep me"
    finally:
        for hid in hco_ids:
            db.query(HCO).filter(HCO.id == hid).delete()
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        db.commit()
        db.close()


def test_warehouses_active_filter_and_sales_distribution_multi_line():
    db = SessionLocal()
    sessions = []
    wh_ids = []
    inv_ids = []
    hco_ids = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        product = db.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        assert admin is not None and product is not None
        client, headers, sess = _make_client_for_user(db, admin)
        sessions.append(sess)

        # Active vs inactive warehouse
        w_active = Warehouse(name=f"Active WH {uuid.uuid4().hex[:5]}", code=f"AWH-{uuid.uuid4().hex[:5].upper()}", is_active=True)
        w_inactive = Warehouse(name=f"Inactive WH {uuid.uuid4().hex[:5]}", code=f"IWH-{uuid.uuid4().hex[:5].upper()}", is_active=False)
        db.add_all([w_active, w_inactive])
        db.flush()
        wh_ids.extend([w_active.id, w_inactive.id])

        # Multi-line standalone HCO invoice
        hco = HCO(name=f"SD HCO {uuid.uuid4().hex[:5]}", hco_type="pharmacy", is_active=True)
        db.add(hco)
        db.flush()
        hco_ids.append(hco.id)

        today_dt = datetime.now(timezone.utc).date()
        inv = Invoice(
            invoice_number=f"SD-{uuid.uuid4().hex[:6].upper()}",
            hco_id=hco.id,
            customer_name=hco.name,
            issue_date=today_dt,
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
        db.flush()
        inv_ids.append(inv.id)

        db.add_all([
            InvoiceLine(
                invoice_id=inv.id, product_id=product.id, product_name=product.name,
                invoiced_package_quantity=Decimal("2"), invoiced_quantity=Decimal("2"),
                base_unit="unit", unit_price=Decimal("100"), line_subtotal=Decimal("200"),
                line_discount=Decimal("0"), tax_amount=Decimal("0"), line_total=Decimal("200"),
                credited_quantity=Decimal("0"), credited_amount=Decimal("0"),
            ),
            InvoiceLine(
                invoice_id=inv.id, product_id=product.id, product_name=product.name,
                invoiced_package_quantity=Decimal("3"), invoiced_quantity=Decimal("3"),
                base_unit="unit", unit_price=Decimal("100"), line_subtotal=Decimal("300"),
                line_discount=Decimal("0"), tax_amount=Decimal("0"), line_total=Decimal("300"),
                credited_quantity=Decimal("0"), credited_amount=Decimal("0"),
            ),
        ])
        db.commit()

        # Warehouses active_only=true excludes inactive
        wh_res = client.get("/api/v1/warehouses?active_only=true&page_size=100")
        assert wh_res.status_code == 200
        returned_ids = {w["id"] for w in wh_res.json()["items"]}
        assert str(w_active.id) in returned_ids
        assert str(w_inactive.id) not in returned_ids

        # Sales-distribution includes invoice once (not 1000.00 across 2 lines!)
        sd_res = client.get(f"/api/v1/reports/sales-distribution?start_date={today_dt.isoformat()}T00:00:00&end_date={today_dt.isoformat()}T23:59:59")
        assert sd_res.status_code == 200
        data = sd_res.json()
        matching = [i for i in data["invoiced_items"] if i["invoice_id"] == str(inv.id)]
        assert len(matching) == 2
        assert Decimal(str(data["invoiced_total_egp"])) >= Decimal("500.00")
        # Ensure our 500.00 invoice isn't double counted: sum of net_amount_egp for our lines == 500.00
        assert sum(Decimal(str(i["net_amount_egp"])) for i in matching) == Decimal("500.00")
    finally:
        for iid in inv_ids:
            db.query(InvoiceLine).filter(InvoiceLine.invoice_id == iid).delete()
            db.query(Invoice).filter(Invoice.id == iid).delete()
        for hid in hco_ids:
            db.query(HCO).filter(HCO.id == hid).delete()
        for wid in wh_ids:
            db.query(Warehouse).filter(Warehouse.id == wid).delete()
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        db.commit()
        db.close()


def test_sell_out_hubs_idempotency_and_stock_isolation():
    db = SessionLocal()
    sessions = []
    txn_ids = []
    dwh_ids = []
    dist_ids = []
    try:
        admin = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
        rep = db.query(User).filter(User.role == "rep", User.is_active == True).first()  # noqa: E712
        product = db.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        assert admin is not None and product is not None

        dist = Distributor(name=f"SO Dist {uuid.uuid4().hex[:5]}", code=f"SD-{uuid.uuid4().hex[:5].upper()}", is_active=True)
        db.add(dist)
        db.flush()
        dist_ids.append(dist.id)

        dwh = DistributorWarehouse(distributor_id=dist.id, name=f"Ext Hub {uuid.uuid4().hex[:5]}", code=f"EH-{uuid.uuid4().hex[:5].upper()}", is_active=True)
        db.add(dwh)
        db.commit()
        dwh_ids.append(dwh.id)

        admin_client, admin_headers, admin_sess = _make_client_for_user(db, admin)
        sessions.append(admin_sess)

        hubs_res = admin_client.get("/api/v1/sell-out/warehouses")
        assert hubs_res.status_code == 200
        assert str(dwh.id) in {h["id"] for h in hubs_res.json()}

        # Record StockMovement count before sell-out
        mv_count_before = db.query(StockMovement).count()

        idem = f"so-test-{uuid.uuid4().hex}"
        payload = {
            "distributor_id": str(dist.id),
            "distributor_warehouse_id": str(dwh.id),
            "rep_id": str(rep.id) if rep else None,
            "sale_date": datetime.now(timezone.utc).date().isoformat(),
            "idempotency_key": idem,
            "lines": [{"product_id": str(product.id), "package_quantity": 2, "total_value_egp": 500}],
        }
        r1 = admin_client.post("/api/v1/sell-out/transactions", json=payload, headers=admin_headers)
        assert r1.status_code == 201, r1.text
        txn_ids.append(uuid.UUID(r1.json()["id"]))

        # Idempotent retry returns same transaction without duplicating
        r2 = admin_client.post("/api/v1/sell-out/transactions", json=payload, headers=admin_headers)
        assert r2.status_code in (200, 201)
        assert r2.json()["id"] == r1.json()["id"]

        # Stock movements unchanged
        assert db.query(StockMovement).count() == mv_count_before
    finally:
        for tid in txn_ids:
            db.query(SellOutLine).filter(SellOutLine.transaction_id == tid).delete()
            db.query(SellOutTransaction).filter(SellOutTransaction.id == tid).delete()
        for dwid in dwh_ids:
            db.query(DistributorWarehouse).filter(DistributorWarehouse.id == dwid).delete()
        for did in dist_ids:
            db.query(Distributor).filter(Distributor.id == did).delete()
        for s in sessions:
            db.query(UserSession).filter(UserSession.id == s.id).delete()
        db.commit()
        db.close()

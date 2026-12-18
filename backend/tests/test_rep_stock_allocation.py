from __future__ import annotations

import concurrent.futures
import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import Batch, RepStockBalance, StockBalance, StockMovement
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment


def _mk_user(db, role: str, tag: str, bu: str | None = None, manager_id=None) -> User:
    u = User(
        email=f"rsa_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"RSA {role} {tag}",
        role=role,
        business_unit=bu,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def _setup_inventory_fixture(db, actor: User, tag: str):
    wh = Warehouse(
        code=f"RSAWH-{tag}",
        name=f"RSA Warehouse {tag}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    wh2 = Warehouse(
        code=f"RSAWH2-{tag}",
        name=f"RSA Dest Warehouse {tag}",
        warehouse_type="regional",
        status="active",
        capacity_units=2000,
        is_active=True,
    )
    prod = Product(
        code=f"RSAPRD-{tag}",
        name=f"RSA Product {tag}",
        is_active=True,
    )
    db.add_all([wh, wh2, prod])
    db.flush()

    b_early = Batch(
        product_id=prod.id,
        batch_number=f"B-EARLY-{tag}",
        expiry_date=date.today() + timedelta(days=90),
        status="healthy",
    )
    b_late = Batch(
        product_id=prod.id,
        batch_number=f"B-LATE-{tag}",
        expiry_date=date.today() + timedelta(days=365),
        status="healthy",
    )
    b_exp = Batch(
        product_id=prod.id,
        batch_number=f"B-EXP-{tag}",
        expiry_date=date.today() - timedelta(days=1),
        status="expired",
    )
    db.add_all([b_early, b_late, b_exp])
    db.flush()

    # Receive 30 into b_early and 50 into b_late (total 80)
    db.add_all([
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=b_early.id, quantity=Decimal("30.0000"), base_unit="unit"),
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=b_late.id, quantity=Decimal("50.0000"), base_unit="unit"),
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("80.0000"), base_unit="unit"),
        StockMovement(
            movement_type="receipt",
            product_id=prod.id,
            batch_id=b_early.id,
            destination_warehouse_id=wh.id,
            package_quantity=Decimal("30.0000"),
            quantity=Decimal("30.0000"),
            base_unit="unit",
            reason="Test setup",
            actor_id=actor.id,
        ),
        StockMovement(
            movement_type="receipt",
            product_id=prod.id,
            batch_id=b_late.id,
            destination_warehouse_id=wh.id,
            package_quantity=Decimal("50.0000"),
            quantity=Decimal("50.0000"),
            base_unit="unit",
            reason="Test setup",
            actor_id=actor.id,
        ),
    ])
    db.commit()
    return wh, wh2, prod, b_early, b_late, b_exp


def test_rep_stock_allocation_rbac_fefo_validation_and_reconciliation():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        bum_a = _mk_user(db, "business_unit_manager", f"ba_{tag}", bu=f"BUA-{tag}")
        bum_b = _mk_user(db, "business_unit_manager", f"bb_{tag}", bu=f"BUB-{tag}")
        flm_a = _mk_user(db, "first_line_manager", f"fa_{tag}", bu=f"BUA-{tag}", manager_id=bum_a.id)
        flm_other = _mk_user(db, "first_line_manager", f"fo_{tag}", bu=f"BUA-{tag}", manager_id=bum_a.id)
        rep_a = _mk_user(db, "rep", f"ra_{tag}", bu=f"BUA-{tag}", manager_id=flm_a.id)
        rep_b = _mk_user(db, "rep", f"rb_{tag}", bu=f"BUB-{tag}")
        wh, wh2, prod, b_early, b_late, b_exp = _setup_inventory_fixture(db, admin, tag)

        # Assign wh to bum_a and flm_a (not bum_b or flm_other)
        db.add_all([
            WarehouseUserAssignment(warehouse_id=wh.id, user_id=bum_a.id, role_in_warehouse="operator", assigned_by_id=admin.id),
            WarehouseUserAssignment(warehouse_id=wh.id, user_id=flm_a.id, role_in_warehouse="operator", assigned_by_id=admin.id),
        ])
        db.commit()

        client = TestClient(app)

        # 1. Rep cannot allocate to self or anyone
        app.dependency_overrides[get_current_user] = lambda: rep_a
        r_rep_self = client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 5,
            "reason": "Self allocation attempt",
        })
        assert r_rep_self.status_code == 403

        # 2. FLM cannot allocate to rep outside team; can allocate to direct rep
        app.dependency_overrides[get_current_user] = lambda: flm_other
        assert client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 5,
            "reason": "Out-of-team attempt",
        }).status_code == 403

        # 3. BUM cannot allocate outside BU
        app.dependency_overrides[get_current_user] = lambda: bum_a
        assert client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_b.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 5,
            "reason": "Cross-BU attempt",
        }).status_code == 403

        # 4. Validation: zero, negative, fractional, expired batch, over-available -> rejected
        app.dependency_overrides[get_current_user] = lambda: admin
        for bad_qty in (0, -5, "2.5"):
            assert client.post("/api/v1/inventory/rep-allocations", json={
                "rep_id": str(rep_a.id),
                "source_warehouse_id": str(wh.id),
                "product_id": str(prod.id),
                "quantity": bad_qty,
                "reason": "Invalid qty",
            }).status_code == 422

        assert client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(b_exp.id),
            "quantity": 1,
            "reason": "Expired batch attempt",
        }).status_code == 400

        assert client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 999,
            "reason": "Over available",
        }).status_code == 400

        # 5. FLM allocates 40 units to rep_a with automatic FEFO -> takes 30 from b_early + 10 from b_late
        app.dependency_overrides[get_current_user] = lambda: flm_a
        r_alloc = client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 40,
            "reason": "Weekly territory allocation",
            "idempotency_key": f"idem-{tag}",
        })
        assert r_alloc.status_code == 201, r_alloc.text
        data = r_alloc.json()
        assert Decimal(str(data["total_quantity"])) == Decimal("40")
        assert len(data["items"]) == 2
        assert data["items"][0]["batch_id"] == str(b_early.id)
        assert Decimal(str(data["items"][0]["quantity"])) == Decimal("30")
        assert data["items"][1]["batch_id"] == str(b_late.id)
        assert Decimal(str(data["items"][1]["quantity"])) == Decimal("10")

        # Idempotent retry returns same allocations without double-deducting
        r_dup = client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "quantity": 40,
            "reason": "Weekly territory allocation",
            "idempotency_key": f"idem-{tag}",
        })
        assert r_dup.status_code == 201
        assert [x["id"] for x in r_dup.json()["items"]] == [x["id"] for x in data["items"]]

        # 6. Admin allocates 10 units of b_late to rep_b
        app.dependency_overrides[get_current_user] = lambda: admin
        r_admin_alloc = client.post("/api/v1/inventory/rep-allocations", json={
            "rep_id": str(rep_b.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(b_late.id),
            "quantity": 10,
            "reason": "Admin cross-BU allocation",
        })
        assert r_admin_alloc.status_code == 201

        # 7. Visibility rules:
        # Rep_a sees only rep_a's 40 units; requesting rep_b returns 403
        app.dependency_overrides[get_current_user] = lambda: rep_a
        rb_a = client.get("/api/v1/inventory/rep-balances").json()["items"]
        assert all(i["rep_id"] == str(rep_a.id) for i in rb_a)
        assert sum(Decimal(str(i["quantity"])) for i in rb_a) == Decimal("40")
        assert client.get(f"/api/v1/inventory/rep-balances?rep_id={rep_b.id}").status_code == 403

        # FLM sees rep_a (not rep_b); BUM_b sees rep_b (not rep_a); Admin sees all
        app.dependency_overrides[get_current_user] = lambda: flm_a
        assert {i["rep_id"] for i in client.get("/api/v1/inventory/rep-balances").json()["items"]} == {str(rep_a.id)}

        app.dependency_overrides[get_current_user] = lambda: bum_b
        assert client.get(f"/api/v1/inventory/rep-balances?rep_id={rep_a.id}").status_code == 403
        assert {i["rep_id"] for i in client.get("/api/v1/inventory/rep-balances").json()["items"]} == {str(rep_b.id)}

        # 8. Warehouse reconciliation stays 0 discrepancies & warehouse transfer still works
        app.dependency_overrides[get_current_user] = lambda: admin
        rec = client.get(f"/api/v1/inventory/reconciliation?warehouse_id={wh.id}").json()
        assert rec["discrepancies_count"] == 0

        # 8b. Reversing a rep_allocation movement restores warehouse stock & deducts RepStockBalance cleanly
        mv_id = data["items"][1]["stock_movement_id"]
        r_rev = client.post(f"/api/v1/inventory/movements/{mv_id}/reverse?reason=Correction+of+rep+allocation")
        assert r_rev.status_code == 200, r_rev.text
        db.expire_all()
        rep_a_late = db.query(RepStockBalance).filter(
            RepStockBalance.rep_id == rep_a.id,
            RepStockBalance.product_id == prod.id,
            RepStockBalance.batch_id == b_late.id,
        ).first()
        assert rep_a_late.quantity == Decimal("0.0000")
        rec_after_rev = client.get(f"/api/v1/inventory/reconciliation?warehouse_id={wh.id}").json()
        assert rec_after_rev["discrepancies_count"] == 0

        r_trf = client.post("/api/v1/inventory/transfers", json={
            "source_warehouse_id": str(wh.id),
            "destination_warehouse_id": str(wh2.id),
            "product_id": str(prod.id),
            "batch_id": str(b_late.id),
            "quantity": 5,
            "reason": "Warehouse transfer preserved",
        })
        assert r_trf.status_code == 201
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_concurrent_duplicate_idempotency_key_returns_safe_single_allocation():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        rep = _mk_user(db, "rep", f"idemc_{tag}")
        wh = Warehouse(code=f"IWH-{tag}", name=f"Idem WH {tag}", warehouse_type="main", status="active", capacity_units=1000, is_active=True)
        prod = Product(code=f"IPRD-{tag}", name=f"Idem Prod {tag}", is_active=True)
        db.add_all([wh, prod])
        db.flush()
        batch = Batch(product_id=prod.id, batch_number=f"IB-{tag}", expiry_date=date.today() + timedelta(days=90), status="healthy")
        db.add(batch)
        db.flush()
        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("20.0000"), base_unit="unit"),
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("20.0000"), base_unit="unit"),
        ])
        db.commit()

        app.dependency_overrides[get_current_user] = lambda: admin
        idem_key = f"conc-idem-{tag}"

        def _send_dup():
            c = TestClient(app)
            r = c.post("/api/v1/inventory/rep-allocations", json={
                "rep_id": str(rep.id),
                "source_warehouse_id": str(wh.id),
                "product_id": str(prod.id),
                "batch_id": str(batch.id),
                "quantity": 6,
                "reason": "Concurrent duplicate idempotency test",
                "idempotency_key": idem_key,
            })
            return r.status_code, r.json()["items"][0]["id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            results = list(ex.map(lambda _: _send_dup(), range(3)))

        assert all(code == 201 for code, _ in results)
        assert len({alloc_id for _, alloc_id in results}) == 1

        db.expire_all()
        rem = db.query(StockBalance).filter(
            StockBalance.warehouse_id == wh.id,
            StockBalance.product_id == prod.id,
            StockBalance.batch_id == batch.id,
        ).first()
        assert rem.quantity == Decimal("14.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_concurrent_rep_allocation_cannot_overdraw_warehouse():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        rep = _mk_user(db, "rep", f"conc_{tag}")
        wh = Warehouse(code=f"CWH-{tag}", name=f"Conc WH {tag}", warehouse_type="main", status="active", capacity_units=1000, is_active=True)
        prod = Product(code=f"CPRD-{tag}", name=f"Conc Prod {tag}", is_active=True)
        db.add_all([wh, prod])
        db.flush()
        batch = Batch(product_id=prod.id, batch_number=f"CB-{tag}", expiry_date=date.today() + timedelta(days=120), status="healthy")
        db.add(batch)
        db.flush()
        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("10.0000"), base_unit="unit"),
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("10.0000"), base_unit="unit"),
        ])
        db.commit()

        app.dependency_overrides[get_current_user] = lambda: admin

        def _alloc():
            c = TestClient(app)
            return c.post("/api/v1/inventory/rep-allocations", json={
                "rep_id": str(rep.id),
                "source_warehouse_id": str(wh.id),
                "product_id": str(prod.id),
                "batch_id": str(batch.id),
                "quantity": 7,
                "reason": "Concurrent race test",
            }).status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            codes = list(ex.map(lambda _: _alloc(), range(4)))

        assert codes.count(201) == 1
        assert codes.count(400) == 3

        db.expire_all()
        rem = db.query(StockBalance).filter(
            StockBalance.warehouse_id == wh.id,
            StockBalance.product_id == prod.id,
            StockBalance.batch_id == batch.id,
        ).first()
        rep_bal = db.query(RepStockBalance).filter(
            RepStockBalance.rep_id == rep.id,
            RepStockBalance.product_id == prod.id,
            RepStockBalance.batch_id == batch.id,
        ).first()
        assert rem.quantity == Decimal("3.0000")
        assert rep_bal.quantity == Decimal("7.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()

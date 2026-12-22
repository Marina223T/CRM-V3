"""Phase 2 tests for three-level stock releases: Warehouse -> BUM -> Rep."""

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
from app.models.inventory import Batch, BumStockBalance, RepStockBalance, StockBalance, StockMovement, StockRelease
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.warehouse import Warehouse


def _mk_user(db, role: str, tag: str, manager_id=None, is_active: bool = True) -> User:
    u = User(
        email=f"tls_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"TLS {role} {tag}",
        role=role,
        manager_id=manager_id,
        is_active=is_active,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def _setup_stock_fixture(db, actor: User, tag: str):
    wh = Warehouse(
        code=f"TLSWH-{tag}",
        name=f"TLS Warehouse {tag}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    prod = Product(
        name=f"TLS Med {tag}",
        name_ar=f"دواء ثلاثي {tag}",
        code=f"TLSM-{tag}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    db.add_all([wh, prod])
    db.flush()

    pkg = ProductPackaging(
        product_id=prod.id,
        package_type="pack",
        base_unit="tablet",
        units_per_pack=10,
        conversion_factor=Decimal("10.0000"),
        is_default=True,
    )
    batch = Batch(
        product_id=prod.id,
        batch_number=f"TLS-B-{tag}",
        expiry_date=date.today() + timedelta(days=180),
        status="healthy",
    )
    expired_batch = Batch(
        product_id=prod.id,
        batch_number=f"TLS-EXP-{tag}",
        expiry_date=date.today() - timedelta(days=2),
        status="expired",
    )
    quarantined_batch = Batch(
        product_id=prod.id,
        batch_number=f"TLS-QUA-{tag}",
        expiry_date=date.today() + timedelta(days=180),
        status="quarantined",
    )
    db.add_all([pkg, batch, expired_batch, quarantined_batch])
    db.flush()

    # 80 tablets in warehouse (8 packs of 10)
    db.add_all([
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("80.0000"), base_unit="tablet"),
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("80.0000"), base_unit="tablet"),
        StockMovement(
            movement_type="receipt",
            product_id=prod.id,
            batch_id=batch.id,
            destination_warehouse_id=wh.id,
            package_quantity=Decimal("8.0000"),
            quantity=Decimal("80.0000"),
            base_unit="tablet",
            reason="Initial receipt",
            actor_id=actor.id,
        ),
    ])
    db.commit()
    return wh, prod, pkg, batch, expired_batch, quarantined_batch


def test_warehouse_to_bum_and_bum_to_rep_releases_with_packaging_and_scoping():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        bum_a = _mk_user(db, "business_unit_manager", f"ba_{tag}")
        bum_b = _mk_user(db, "business_unit_manager", f"bb_{tag}")
        rep_a = _mk_user(db, "rep", f"ra_{tag}", manager_id=bum_a.id)
        rep_b = _mk_user(db, "rep", f"rb_{tag}", manager_id=bum_b.id)
        wh, prod, pkg, batch, exp_batch, qua_batch = _setup_stock_fixture(db, admin, tag)

        client = TestClient(app)

        # 1. Non-admin cannot release from warehouse to BUM
        app.dependency_overrides[get_current_user] = lambda: bum_a
        assert client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 2,
            "month": "2026-12",
            "reason": "Unauthorized attempt",
        }).status_code == 403

        # 2. Admin rejects expired, quarantined, non-BUM target, and excess quantity (message uses 'pack')
        app.dependency_overrides[get_current_user] = lambda: admin
        assert client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(rep_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 1,
            "month": "2026-12",
            "reason": "Non-BUM target",
        }).status_code == 400

        assert client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(exp_batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 1,
            "month": "2026-12",
            "reason": "Expired batch",
        }).status_code == 400

        assert client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(qua_batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 1,
            "month": "2026-12",
            "reason": "Quarantined batch",
        }).status_code == 400

        r_over = client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 9,
            "month": "2026-12",
            "reason": "Too many packs",
        })
        assert r_over.status_code == 400
        assert "pack" in r_over.json()["detail"].lower()

        # 3. Admin releases 5 packs (= 50 tablets) to bum_a for 2026-12
        r_rel = client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum_a.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 5,
            "month": "2026-12",
            "reason": "December BU allocation",
        })
        assert r_rel.status_code == 201, r_rel.text
        rel_data = r_rel.json()
        assert Decimal(str(rel_data["entered_quantity"])) == Decimal("5")
        assert rel_data["entered_unit"] == "pack"
        assert Decimal(str(rel_data["quantity"])) == Decimal("50")
        assert rel_data["base_unit"] == "tablet"
        assert rel_data["month"] == "2026-12"
        assert rel_data["actor_id"] == str(admin.id)

        db.expire_all()
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id).first()
        bum_bal = db.query(BumStockBalance).filter_by(bum_id=bum_a.id, product_id=prod.id, batch_id=batch.id).first()
        assert wh_bal.quantity == Decimal("30.0000")
        assert bum_bal.quantity == Decimal("50.0000")

        # 4. BUM visibility: bum_a sees own balance, bum_b sees empty & gets 403 for bum_a's balance
        app.dependency_overrides[get_current_user] = lambda: bum_a
        assert len(client.get("/api/v1/inventory/bum-balances").json()["items"]) == 1
        app.dependency_overrides[get_current_user] = lambda: bum_b
        assert client.get("/api/v1/inventory/bum-balances").json()["items"] == []
        assert client.get(f"/api/v1/inventory/bum-balances?bum_id={bum_a.id}").status_code == 403

        # 5. BUM releases to rep: outside-scope rep -> 403, excess -> 400 (with 'pack'), valid 3 packs -> 30 tablets
        app.dependency_overrides[get_current_user] = lambda: bum_a
        assert client.post("/api/v1/inventory/bum-rep-releases", json={
            "rep_id": str(rep_b.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 1,
            "month": "2026-12",
            "reason": "Cross-BU rep attempt",
        }).status_code == 403

        r_bum_over = client.post("/api/v1/inventory/bum-rep-releases", json={
            "rep_id": str(rep_a.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 6,
            "month": "2026-12",
            "reason": "Exceeds BUM balance",
        })
        assert r_bum_over.status_code == 400
        assert "pack" in r_bum_over.json()["detail"].lower()

        r_rep_rel = client.post("/api/v1/inventory/bum-rep-releases", json={
            "rep_id": str(rep_a.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 3,
            "month": "2026-12",
            "reason": "Rep field allocation",
        })
        assert r_rep_rel.status_code == 201, r_rep_rel.text
        rep_rel = r_rep_rel.json()
        assert Decimal(str(rep_rel["entered_quantity"])) == Decimal("3")
        assert Decimal(str(rep_rel["quantity"])) == Decimal("30")
        assert rep_rel["month"] == "2026-12"
        assert rep_rel["actor_id"] == str(bum_a.id)

        db.expire_all()
        bum_bal_after = db.query(BumStockBalance).filter_by(bum_id=bum_a.id, product_id=prod.id, batch_id=batch.id).first()
        rep_bal_after = db.query(RepStockBalance).filter_by(rep_id=rep_a.id, product_id=prod.id, batch_id=batch.id).first()
        assert bum_bal_after.quantity == Decimal("20.0000")
        assert rep_bal_after.quantity == Decimal("30.0000")

        # 6. Warehouse reconciliation stays at 0 discrepancies
        app.dependency_overrides[get_current_user] = lambda: admin
        rec = client.get(f"/api/v1/inventory/reconciliation?warehouse_id={wh.id}").json()
        assert rec["discrepancies_count"] == 0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_concurrent_bum_releases_never_drive_balance_negative():
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        admin = _mk_user(db, "admin", tag)
        bum = _mk_user(db, "business_unit_manager", tag)
        rep = _mk_user(db, "rep", tag, manager_id=bum.id)
        wh, prod, pkg, batch, _, _ = _setup_stock_fixture(db, admin, tag)

        # Seed BUM with 5 packs (50 tablets)
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: admin
        assert client.post("/api/v1/inventory/bum-releases", json={
            "bum_id": str(bum.id),
            "source_warehouse_id": str(wh.id),
            "product_id": str(prod.id),
            "batch_id": str(batch.id),
            "packaging_id": str(pkg.id),
            "quantity": 5,
            "month": "2026-12",
            "reason": "Initial BUM stock",
        }).status_code == 201

        # Two concurrent 4-pack releases from 5-pack BUM balance -> only 1 succeeds
        app.dependency_overrides[get_current_user] = lambda: bum

        def _do_release(_idx: int) -> int:
            c = TestClient(app)
            r = c.post("/api/v1/inventory/bum-rep-releases", json={
                "rep_id": str(rep.id),
                "product_id": str(prod.id),
                "batch_id": str(batch.id),
                "packaging_id": str(pkg.id),
                "quantity": 4,
                "month": "2026-12",
                "reason": "Concurrent release",
            })
            return r.status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(list(pool.map(_do_release, range(2))))
        assert codes == [201, 400], f"Expected [201, 400], got {codes}"

        db.expire_all()
        bum_bal = db.query(BumStockBalance).filter_by(bum_id=bum.id, product_id=prod.id, batch_id=batch.id).first()
        rep_bal = db.query(RepStockBalance).filter_by(rep_id=rep.id, product_id=prod.id, batch_id=batch.id).first()
        assert bum_bal.quantity == Decimal("10.0000")
        assert rep_bal.quantity == Decimal("40.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()

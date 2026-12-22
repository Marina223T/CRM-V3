"""Phase 5 tests: inventory report by level (warehouse, BUM, rep), scoping, transfers, and export parity."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import Batch, BumStockBalance, RepStockBalance, StockBalance
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory import BumStockReleaseCreate, BumToRepReleaseCreate
from app.schemas.report import ReportFilterParams
from app.services.inventory_service import StockReleaseService
from app.services.report_service import get_inventory_report


def _mk_user(db, role: str, tag: str, manager_id=None) -> User:
    u = User(
        email=f"p5_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"P5 {role} {tag}",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def _mk_env(db, tag: str):
    admin = _mk_user(db, "admin", tag)
    bum1 = _mk_user(db, "business_unit_manager", f"b1_{tag}")
    bum2 = _mk_user(db, "business_unit_manager", f"b2_{tag}")
    rep1 = _mk_user(db, "rep", f"r1_{tag}", manager_id=bum1.id)
    rep2 = _mk_user(db, "rep", f"r2_{tag}", manager_id=bum2.id)

    wh = Warehouse(
        code=f"P5WH-{tag}",
        name=f"P5 Main WH {tag}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    prod = Product(
        name=f"P5 Med {tag}",
        name_ar=f"دواء خامس {tag}",
        code=f"P5M-{tag}",
        current_price=Decimal("50.00"),
        is_active=True,
    )
    db.add_all([wh, prod])
    db.flush()

    pkg = ProductPackaging(
        product_id=prod.id,
        package_type="pack",
        base_unit="tablet",
        units_per_pack=1,
        conversion_factor=Decimal("1.0000"),
        is_default=True,
    )
    batch = Batch(
        product_id=prod.id,
        batch_number=f"P5-B-{tag}",
        expiry_date=date.today() + timedelta(days=180),
        status="healthy",
    )
    db.add_all([pkg, batch])
    db.flush()

    db.add_all([
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("100.0000"), base_unit="tablet"),
        StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("100.0000"), base_unit="tablet"),
        BumStockBalance(bum_id=bum2.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("30.0000"), base_unit="tablet"),
        RepStockBalance(rep_id=rep2.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("12.0000"), base_unit="tablet"),
    ])
    db.commit()
    return admin, bum1, bum2, rep1, rep2, wh, prod, pkg, batch


def test_releases_appear_as_transfers_and_company_total_unchanged():
    assert settings.SALE_STOCK_SOURCE == "warehouse"
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, bum1, _bum2, rep1, _rep2, wh, prod, pkg, batch = _mk_env(db, tag)
        params = ReportFilterParams(product_id=prod.id)

        before = get_inventory_report(db, admin, params)
        assert before.kpis.total_stock_base_units == Decimal("142.0000")
        assert sum(i.quantity for i in before.stock_balances) == Decimal("142.0000")

        # Release 20 from warehouse to bum1, then 5 from bum1 to rep1
        StockReleaseService.release_to_bum(
            db,
            BumStockReleaseCreate(
                bum_id=bum1.id,
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                packaging_id=pkg.id,
                quantity=Decimal("20"),
                month="2026-12",
                reason="Monthly allocation",
            ),
            admin,
        )
        StockReleaseService.release_bum_to_rep(
            db,
            BumToRepReleaseCreate(
                rep_id=rep1.id,
                product_id=prod.id,
                batch_id=batch.id,
                packaging_id=pkg.id,
                quantity=Decimal("5"),
                month="2026-12",
                reason="Rep field stock",
            ),
            bum1,
        )

        after = get_inventory_report(db, admin, params)
        assert after.kpis.total_stock_base_units == Decimal("142.0000")
        assert sum(i.quantity for i in after.stock_balances) == Decimal("142.0000")

        by_level = {(i.level, i.owner_name): i.quantity for i in after.stock_balances}
        assert by_level[("warehouse", wh.name)] == Decimal("80.0000")
        assert by_level[("bum", bum1.full_name)] == Decimal("15.0000")
        assert by_level[("rep", rep1.full_name)] == Decimal("5.0000")

        transfer_mvs = [m for m in after.recent_movements if m.movement_type == "transfer" and m.direction == "transfer"]
        assert len(transfer_mvs) >= 2
    finally:
        db.close()


def test_bum_and_rep_scoping_and_table_header_export_parity():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin, bum1, bum2, rep1, rep2, wh, prod, pkg, batch = _mk_env(db, tag)
        StockReleaseService.release_to_bum(
            db,
            BumStockReleaseCreate(
                bum_id=bum1.id,
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                packaging_id=pkg.id,
                quantity=Decimal("20"),
                month="2026-12",
                reason="BUM1 stock",
            ),
            admin,
        )
        StockReleaseService.release_bum_to_rep(
            db,
            BumToRepReleaseCreate(
                rep_id=rep1.id,
                product_id=prod.id,
                batch_id=batch.id,
                packaging_id=pkg.id,
                quantity=Decimal("5"),
                month="2026-12",
                reason="Rep1 stock",
            ),
            bum1,
        )

        params = ReportFilterParams(product_id=prod.id)

        # BUM1 sees only own (15) + rep1 (5) = 20; no warehouse, no bum2, no rep2
        bum_report = get_inventory_report(db, bum1, params)
        assert bum_report.kpis.total_stock_base_units == Decimal("20.0000")
        assert sum(i.quantity for i in bum_report.stock_balances) == Decimal("20.0000")
        bum_owners = {(i.level, i.owner_name) for i in bum_report.stock_balances}
        assert bum_owners == {("bum", bum1.full_name), ("rep", rep1.full_name)}

        # Rep1 sees only own (5)
        rep_report = get_inventory_report(db, rep1, params)
        assert rep_report.kpis.total_stock_base_units == Decimal("5.0000")
        assert {(i.level, i.owner_name) for i in rep_report.stock_balances} == {("rep", rep1.full_name)}

        # Export CSV matches table and header KPIs, and BUM1 cannot reach BUM2 or rep2 via any endpoint
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: bum1
        try:
            exp = client.get(f"/api/v1/reports/export?report_type=inventory&export_format=csv&product_id={prod.id}")
            assert exp.status_code == 200
            csv_text = exp.content.decode("utf-8-sig")
            reader = list(csv.DictReader(io.StringIO(csv_text)))
            csv_total = sum(Decimal(r["Quantity"]) for r in reader)
            assert csv_total == bum_report.kpis.total_stock_base_units == Decimal("20.0000")
            assert {r["Owner / Warehouse"] for r in reader} == {bum1.full_name, rep1.full_name}

            # Cross-BUM isolation checks
            assert client.get(f"/api/v1/inventory/bum-balances?bum_id={bum2.id}").status_code == 403
            assert client.get(f"/api/v1/inventory/rep-balances?rep_id={rep2.id}").status_code == 403
            assert client.get(f"/api/v1/reports/inventory?rep_id={rep2.id}").status_code == 403
            assert client.get(f"/api/v1/reports/export?report_type=inventory&export_format=csv&rep_id={rep2.id}").status_code == 403
        finally:
            app.dependency_overrides.clear()
    finally:
        db.close()

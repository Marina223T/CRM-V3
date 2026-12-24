"""Tests for releasing and selling unbatched (batch_id=None) stock across Warehouse -> BUM -> Rep -> Sale."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import (
    Batch,
    BumStockBalance,
    RepStockBalance,
    RepStockDeduction,
    StockBalance,
    StockRelease,
)
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory import BumStockReleaseCreate, BumToRepReleaseCreate
from app.services.inventory_service import StockReleaseService
from app.services.invoice_service import InvoiceService


def _mk_user(db, role: str, tag: str, manager_id=None) -> User:
    u = User(
        email=f"unb_{role}_{tag}_{uuid.uuid4().hex[:6]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"Unb {role} {tag}",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.flush()
    return u


def test_unbatched_release_to_bum_to_rep_and_sale(monkeypatch):
    monkeypatch.setattr(settings, "SALE_STOCK_SOURCE", "rep")
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin", tag)
        bum = _mk_user(db, "business_unit_manager", tag)
        rep = _mk_user(db, "rep", tag, manager_id=bum.id)
        wh = Warehouse(
            code=f"UNBWH-{tag}",
            name=f"Unbatched WH {tag}",
            warehouse_type="main",
            status="active",
            capacity_units=10000,
            is_active=True,
        )
        dist = Distributor(name=f"Unb Dist {tag}", code=f"UNBD-{tag}", is_active=True)
        prod = Product(
            name=f"Bevato Sample {tag}",
            name_ar=f"عينة {tag}",
            code=f"UNBM-{tag}",
            current_price=Decimal("25.00"),
            is_active=True,
        )
        db.add_all([wh, dist, prod])
        db.flush()

        pkg = ProductPackaging(
            product_id=prod.id,
            package_type="unit",
            base_unit="unit",
            units_per_pack=1,
            conversion_factor=Decimal("1.0000"),
            is_default=True,
        )
        db.add(pkg)
        db.flush()

        # Unbatched warehouse stock (batch_id=None, quantity=5000)
        db.add(
            StockBalance(
                warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=None,
                quantity=Decimal("5000.0000"),
                base_unit="unit",
            )
        )
        db.commit()

        # 1. Release 200 unbatched units Warehouse -> BUM
        rel_bum = StockReleaseService.release_to_bum(
            db,
            BumStockReleaseCreate(
                bum_id=bum.id,
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=None,
                packaging_id=pkg.id,
                quantity=Decimal("200"),
                month="2026-12",
                reason="Unbatched BUM release",
            ),
            admin,
        )
        assert rel_bum.batch_id is None
        assert rel_bum.quantity == Decimal("200.0000")

        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=None).one()
        bum_bal = db.query(BumStockBalance).filter(
            BumStockBalance.bum_id == bum.id,
            BumStockBalance.product_id == prod.id,
            BumStockBalance.batch_id.is_(None),
        ).one()
        assert wh_bal.quantity == Decimal("4800.0000")
        assert bum_bal.quantity == Decimal("200.0000")

        # 2. BUM balance endpoint shows the unbatched row
        client = TestClient(app)
        app.dependency_overrides[get_current_user] = lambda: bum
        try:
            res = client.get(f"/api/v1/inventory/bum-balances?product_id={prod.id}")
            assert res.status_code == 200
            items = res.json()["items"]
            assert len(items) == 1
            assert items[0]["batch_id"] is None
            assert Decimal(str(items[0]["available_quantity"])) == Decimal("200.0000")
        finally:
            app.dependency_overrides.clear()

        # 3. Release 50 unbatched units BUM -> Rep
        rel_rep = StockReleaseService.release_bum_to_rep(
            db,
            BumToRepReleaseCreate(
                rep_id=rep.id,
                product_id=prod.id,
                batch_id=None,
                packaging_id=pkg.id,
                quantity=Decimal("50"),
                month="2026-12",
                reason="Unbatched rep release",
            ),
            bum,
        )
        assert rel_rep.batch_id is None
        db.refresh(bum_bal)
        rep_bal = db.query(RepStockBalance).filter(
            RepStockBalance.rep_id == rep.id,
            RepStockBalance.product_id == prod.id,
            RepStockBalance.batch_id.is_(None),
        ).one()
        assert bum_bal.quantity == Decimal("150.0000")
        assert rep_bal.quantity == Decimal("50.0000")

        # 4. Sale from that unbatched rep balance deducts correctly
        inv = Invoice(
            invoice_number=f"DRAFT-UNB-{tag}",
            distributor_id=dist.id,
            employee_id=rep.id,
            employee_name=rep.full_name,
            customer_name=dist.name,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=30),
            status="draft",
            subtotal=Decimal("250.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("250.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("250.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("250.00"),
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
                invoiced_package_quantity=Decimal("10.0000"),
                invoiced_quantity=Decimal("10.0000"),
                base_unit="unit",
                unit_price=Decimal("25.00"),
                line_subtotal=Decimal("250.00"),
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("250.00"),
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            )
        )
        db.commit()

        InvoiceService.issue_invoice(db, inv.id, admin)
        db.refresh(rep_bal)
        assert rep_bal.quantity == Decimal("40.0000")
        ded = db.query(RepStockDeduction).filter_by(invoice_id=inv.id).one()
        assert ded.batch_id is None
        assert ded.quantity == Decimal("10.0000")
    finally:
        db.close()


def test_batched_release_still_works_and_cannot_steal_as_unbatched():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin", tag)
        bum = _mk_user(db, "business_unit_manager", tag)
        wh = Warehouse(
            code=f"UNBBWH-{tag}",
            name=f"Batched WH {tag}",
            warehouse_type="main",
            status="active",
            capacity_units=1000,
            is_active=True,
        )
        prod = Product(
            name=f"Batched Med {tag}",
            name_ar=f"دواء {tag}",
            code=f"UNBBM-{tag}",
            current_price=Decimal("50.00"),
            is_active=True,
        )
        db.add_all([wh, prod])
        db.flush()
        pkg = ProductPackaging(
            product_id=prod.id,
            package_type="unit",
            base_unit="unit",
            units_per_pack=1,
            conversion_factor=Decimal("1.0000"),
            is_default=True,
        )
        batch = Batch(
            product_id=prod.id,
            batch_number=f"UNB-B-{tag}",
            expiry_date=date.today() + timedelta(days=120),
            status="healthy",
        )
        db.add_all([pkg, batch])
        db.flush()
        db.add_all([
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=batch.id, quantity=Decimal("30.0000"), base_unit="unit"),
            StockBalance(warehouse_id=wh.id, product_id=prod.id, batch_id=None, quantity=Decimal("30.0000"), base_unit="unit"),
        ])
        db.commit()

        # Cannot release aggregate row as unbatched when all 30 belong to a batch
        with pytest.raises(HTTPException) as exc:
            StockReleaseService.release_to_bum(
                db,
                BumStockReleaseCreate(
                    bum_id=bum.id,
                    source_warehouse_id=wh.id,
                    product_id=prod.id,
                    batch_id=None,
                    packaging_id=pkg.id,
                    quantity=Decimal("5"),
                    month="2026-12",
                    reason="Should fail",
                ),
                admin,
            )
        assert exc.value.status_code == 400
        db.rollback()

        # Batched release succeeds
        rel = StockReleaseService.release_to_bum(
            db,
            BumStockReleaseCreate(
                bum_id=bum.id,
                source_warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=batch.id,
                packaging_id=pkg.id,
                quantity=Decimal("10"),
                month="2026-12",
                reason="Batched release",
            ),
            admin,
        )
        assert rel.batch_id == batch.id
        assert rel.quantity == Decimal("10.0000")
    finally:
        db.close()


def test_duplicate_short_idempotency_key_creates_single_release():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin", tag)
        bum = _mk_user(db, "business_unit_manager", tag)
        wh = Warehouse(
            code=f"IDEMWH-{tag}",
            name=f"Idem WH {tag}",
            warehouse_type="main",
            status="active",
            capacity_units=1000,
            is_active=True,
        )
        prod = Product(
            name=f"Idem Med {tag}",
            name_ar=f"دواء {tag}",
            code=f"IDEMM-{tag}",
            current_price=Decimal("50.00"),
            is_active=True,
        )
        db.add_all([wh, prod])
        db.flush()
        pkg = ProductPackaging(
            product_id=prod.id,
            package_type="unit",
            base_unit="unit",
            units_per_pack=1,
            conversion_factor=Decimal("1.0000"),
            is_default=True,
        )
        db.add(pkg)
        db.flush()
        db.add(
            StockBalance(
                warehouse_id=wh.id,
                product_id=prod.id,
                batch_id=None,
                quantity=Decimal("100.0000"),
                base_unit="unit",
            )
        )
        db.commit()

        short_key = str(uuid.uuid4())
        assert len(short_key) <= 100

        payload = BumStockReleaseCreate(
            bum_id=bum.id,
            source_warehouse_id=wh.id,
            product_id=prod.id,
            batch_id=None,
            packaging_id=pkg.id,
            quantity=Decimal("15"),
            month="2026-12",
            reason="Rapid double-submit test",
            idempotency_key=short_key,
        )
        r1 = StockReleaseService.release_to_bum(db, payload, admin)
        r2 = StockReleaseService.release_to_bum(db, payload, admin)
        assert r1.id == r2.id

        count = db.query(StockRelease).filter_by(idempotency_key=short_key).count()
        assert count == 1
        wh_bal = db.query(StockBalance).filter_by(warehouse_id=wh.id, product_id=prod.id, batch_id=None).one()
        assert wh_bal.quantity == Decimal("85.0000")
    finally:
        db.close()

"""Phase 1 tests for BumStockBalance model constraints (data model only)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.inventory import Batch, BumStockBalance
from app.models.product import Product
from app.models.user import User


def _seed_bum_product_batch(db):
    tag = uuid.uuid4().hex[:8]
    bum = User(
        email=f"bum_sb_{tag}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name=f"BUM SB {tag}",
        role="business_unit_manager",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    prod = Product(
        name=f"BUMSB Prod {tag}",
        name_ar=f"دواء {tag}",
        code=f"BSB-{tag}",
        current_price=Decimal("100.00"),
        is_active=True,
    )
    db.add_all([bum, prod])
    db.flush()
    batch = Batch(
        product_id=prod.id,
        batch_number=f"BB-{tag}",
        expiry_date=date.today() + timedelta(days=180),
        status="healthy",
    )
    db.add(batch)
    db.flush()
    return bum, prod, batch


def test_bum_stock_balance_unique_constraint_rejects_duplicate():
    db = SessionLocal()
    try:
        bum, prod, batch = _seed_bum_product_batch(db)
        row1 = BumStockBalance(
            bum_id=bum.id,
            product_id=prod.id,
            batch_id=batch.id,
            quantity=Decimal("25.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="unit",
        )
        db.add(row1)
        db.flush()

        row2 = BumStockBalance(
            bum_id=bum.id,
            product_id=prod.id,
            batch_id=batch.id,
            quantity=Decimal("10.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="unit",
        )
        db.add(row2)
        with pytest.raises(IntegrityError):
            db.flush()
    finally:
        db.rollback()
        db.close()


def test_bum_stock_balance_rejects_negative_quantity():
    db = SessionLocal()
    try:
        bum, prod, batch = _seed_bum_product_batch(db)
        bad_row = BumStockBalance(
            bum_id=bum.id,
            product_id=prod.id,
            batch_id=batch.id,
            quantity=Decimal("-5.0000"),
            reserved_quantity=Decimal("0.0000"),
            base_unit="unit",
        )
        db.add(bad_row)
        with pytest.raises(IntegrityError):
            db.flush()
    finally:
        db.rollback()
        db.close()

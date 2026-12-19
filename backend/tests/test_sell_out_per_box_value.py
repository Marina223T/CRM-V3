"""
Sell-out per-box price & value calculation tests (navigen_test_db only).
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import Distributor, DistributorWarehouse, SellOutLine, SellOutTransaction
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
        business_unit=u.business_unit,
        region=u.region,
    )


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"so_val_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"SOVal {role}",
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


def _seed_sellout_catalog(db):
    dist = Distributor(
        name=f"SOVal Dist {uuid.uuid4().hex[:6]}",
        code=f"SVD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(dist)
    db.flush()

    wh = DistributorWarehouse(
        distributor_id=dist.id,
        name=f"SOVal WH {uuid.uuid4().hex[:6]}",
        code=f"SVW-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(wh)
    db.flush()

    prod = Product(
        name=f"SOVal Prod {uuid.uuid4().hex[:6]}",
        code=f"SVP-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(prod)
    db.flush()

    pkg = ProductPackaging(
        product_id=prod.id,
        package_type="box",
        conversion_factor=Decimal("20.0000"),
        base_unit="tablet",
        is_default=True,
    )
    db.add(pkg)
    db.commit()
    return dist, wh, prod, pkg


def test_sell_out_per_box_price_and_dashboard_consistency():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        mkt = _get_or_create_user(db, "marketing_manager")
        dist, wh, prod, pkg = _seed_sellout_catalog(db)
        client = TestClient(app)

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        # Isolate period far in the past for clean dashboard/summary assertions
        sale_day = date(2025, 1, 15)

        # 1. 2 boxes of 20 tablets at 120 EGP/box, no explicit total -> total_value_egp = 240, quantity = 40
        res1 = client.post(
            "/api/v1/sell-out/transactions",
            json={
                "distributor_id": str(dist.id),
                "distributor_warehouse_id": str(wh.id),
                "sale_date": sale_day.isoformat(),
                "idempotency_key": f"so-val-1-{uuid.uuid4().hex[:8]}",
                "lines": [
                    {
                        "product_id": str(prod.id),
                        "packaging_id": str(pkg.id),
                        "package_quantity": "2",
                        "unit_price": "120",
                    }
                ],
            },
        )
        assert res1.status_code == 201, res1.text
        t1 = res1.json()
        line1 = t1["lines"][0]
        assert Decimal(str(line1["package_quantity"])) == Decimal("2")
        assert Decimal(str(line1["quantity"])) == Decimal("40")
        assert Decimal(str(line1["total_value_egp"])) == Decimal("240.00")
        assert Decimal(str(t1["total_value_egp"])) == Decimal("240.00")
        assert "4800" not in res1.text

        # Check sell-out summary, admin dashboard, and marketing sales-distribution report
        sum_res = client.get(
            "/api/v1/sell-out/analytics/summary",
            params={"distributor_id": str(dist.id), "start_date": "2025-01-01", "end_date": "2025-01-31"},
        )
        assert sum_res.status_code == 200, sum_res.text
        sum_data = sum_res.json()
        assert Decimal(str(sum_data["total_net_quantity"])) == Decimal("40")
        assert Decimal(str(sum_data["total_recorded_value_egp"])) == Decimal("240.00")
        assert "4800" not in sum_res.text

        dash_res = client.get(
            "/api/v1/admin/dashboard",
            params={"start_date": "2025-01-01", "end_date": "2025-01-31"},
        )
        assert dash_res.status_code == 200, dash_res.text
        assert "4800" not in dash_res.text
        assert Decimal(str(dash_res.json()["sell_out"]["net_sell_out_egp"])) >= Decimal("240.00")

        app.dependency_overrides[get_current_user] = lambda: _auth(mkt)
        mkt_res = client.get(
            "/api/v1/reports/sales-distribution",
            params={"distributor_id": str(dist.id), "start_date": "2025-01-01", "end_date": "2025-01-31"},
        )
        assert mkt_res.status_code == 200, mkt_res.text
        assert Decimal(str(mkt_res.json()["kpis"]["sell_out_net_qty"])) == Decimal("40")
        assert "4800" not in mkt_res.text

        app.dependency_overrides[get_current_user] = lambda: _auth(admin)

        # 2. Explicit total 240 with price 120 on 2 boxes -> stays 240
        res2 = client.post(
            "/api/v1/sell-out/transactions",
            json={
                "distributor_id": str(dist.id),
                "distributor_warehouse_id": str(wh.id),
                "sale_date": sale_day.isoformat(),
                "idempotency_key": f"so-val-2-{uuid.uuid4().hex[:8]}",
                "lines": [
                    {
                        "product_id": str(prod.id),
                        "package_quantity": "2",
                        "unit_price": "120",
                        "total_value_egp": "240",
                    }
                ],
            },
        )
        assert res2.status_code == 201, res2.text
        assert Decimal(str(res2.json()["lines"][0]["total_value_egp"])) == Decimal("240.00")

        # 3. Explicit total 250 with price 120 on 2 boxes -> preserved as 250 (no 400 rejection), qty = 40
        res3 = client.post(
            "/api/v1/sell-out/transactions",
            json={
                "distributor_id": str(dist.id),
                "distributor_warehouse_id": str(wh.id),
                "sale_date": sale_day.isoformat(),
                "idempotency_key": f"so-val-3-{uuid.uuid4().hex[:8]}",
                "lines": [
                    {
                        "product_id": str(prod.id),
                        "package_quantity": "2",
                        "unit_price": "120",
                        "total_value_egp": "250",
                    }
                ],
            },
        )
        assert res3.status_code == 201, res3.text
        line3 = res3.json()["lines"][0]
        assert Decimal(str(line3["quantity"])) == Decimal("40")
        assert Decimal(str(line3["total_value_egp"])) == Decimal("250.00")

        # 4. No price and no total -> total_value_egp is None (NULL), summary marks has_unknown_values=True
        dist2, wh2, prod2, _pkg2 = _seed_sellout_catalog(db)
        res4 = client.post(
            "/api/v1/sell-out/transactions",
            json={
                "distributor_id": str(dist2.id),
                "distributor_warehouse_id": str(wh2.id),
                "sale_date": sale_day.isoformat(),
                "idempotency_key": f"so-val-4-{uuid.uuid4().hex[:8]}",
                "lines": [
                    {
                        "product_id": str(prod2.id),
                        "package_quantity": "2",
                    }
                ],
            },
        )
        assert res4.status_code == 201, res4.text
        t4 = res4.json()
        assert t4["total_value_egp"] is None
        assert t4["lines"][0]["total_value_egp"] is None
        assert Decimal(str(t4["lines"][0]["quantity"])) == Decimal("40")

        sum4 = client.get(
            "/api/v1/sell-out/analytics/summary",
            params={"distributor_id": str(dist2.id), "start_date": "2025-01-01", "end_date": "2025-01-31"},
        )
        assert sum4.status_code == 200, sum4.text
        assert Decimal(str(sum4.json()["total_net_quantity"])) == Decimal("40")
        assert sum4.json()["total_recorded_value_egp"] is None
        assert sum4.json()["has_unknown_values"] is True

        # 5. Legacy/older row with unit_price=120 and total_value_egp=NULL must read as unrecorded (not derived)
        dist3, wh3, prod3, pkg3 = _seed_sellout_catalog(db)
        legacy_date = date(2024, 11, 15)
        legacy_txn = SellOutTransaction(
            id=uuid.uuid4(),
            transaction_code=f"SO-LEG-{uuid.uuid4().hex[:6].upper()}",
            distributor_id=dist3.id,
            distributor_warehouse_id=wh3.id,
            rep_id=admin.id,
            transaction_type="sale",
            sale_date=legacy_date,
            reporting_month="2024-11",
            source_type="manual",
            created_by_id=admin.id,
        )
        db.add(legacy_txn)
        db.flush()
        db.add(
            SellOutLine(
                id=uuid.uuid4(),
                transaction_id=legacy_txn.id,
                product_id=prod3.id,
                packaging_id=pkg3.id,
                package_quantity=Decimal("2"),
                quantity=Decimal("40"),
                base_unit="tablet",
                unit_price=Decimal("120.00"),
                total_value_egp=None,
            )
        )
        db.commit()

        sum5 = client.get(
            "/api/v1/sell-out/analytics/summary",
            params={"distributor_id": str(dist3.id), "start_date": "2024-11-01", "end_date": "2024-11-30"},
        )
        assert sum5.status_code == 200, sum5.text
        assert Decimal(str(sum5.json()["total_net_quantity"])) == Decimal("40")
        assert sum5.json()["total_recorded_value_egp"] is None
        assert sum5.json()["has_unknown_values"] is True

        dash5 = client.get(
            "/api/v1/admin/dashboard",
            params={"start_date": "2024-11-01", "end_date": "2024-11-30"},
        )
        assert dash5.status_code == 200, dash5.text
        assert dash5.json()["sell_out"]["net_sell_out_egp"] == 0.0
    finally:
        app.dependency_overrides.clear()
        db.close()

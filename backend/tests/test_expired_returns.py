"""
Expired Returns Card Tests (navigen_test_db only).
Counts distinct return requests with at least one receipt line whose batch expiry_date
was on or before its recorded receipt date.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.inventory import Batch
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.sell_out import Distributor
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
        business_unit=u.business_unit,
        region=u.region,
    )


def _get_or_create_admin(db) -> User:
    u = (
        db.query(User)
        .filter(User.role == "admin", User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"exp_card_admin_{uuid.uuid4().hex[:6]}@test.local",
        full_name="ExpCard Admin",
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


def _make_rep(db) -> User:
    u = User(
        email=f"exp_card_rep_{uuid.uuid4().hex[:6]}@test.local",
        full_name="ExpCard Rep",
        password_hash="x",
        role="rep",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _seed_fixture(db, creator: User):
    dist = Distributor(
        name=f"ExpCard Dist {uuid.uuid4().hex[:6]}",
        code=f"ECD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(dist)
    db.flush()

    prod1 = Product(name=f"ExpCard P1 {uuid.uuid4().hex[:6]}", code=f"ECP1-{uuid.uuid4().hex[:6]}", is_active=True)
    prod2 = Product(name=f"ExpCard P2 {uuid.uuid4().hex[:6]}", code=f"ECP2-{uuid.uuid4().hex[:6]}", is_active=True)
    db.add_all([prod1, prod2])
    db.flush()

    today = date.today()
    # Expired on or before today
    exp_batch1 = Batch(
        batch_number=f"EXP1-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod1.id,
        expiry_date=today - timedelta(days=10),
        status="healthy",
    )
    exp_batch2 = Batch(
        batch_number=f"EXP2-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod2.id,
        expiry_date=today,
        status="healthy",
    )
    # Batch that was NOT expired at an earlier receipt_date (today - 30), even though expired by today
    became_exp_later = Batch(
        batch_number=f"LATE-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod1.id,
        expiry_date=today - timedelta(days=5),
        status="healthy",
    )
    # Unexpired batch
    good_batch = Batch(
        batch_number=f"GOOD-{uuid.uuid4().hex[:6].upper()}",
        product_id=prod1.id,
        expiry_date=today + timedelta(days=180),
        status="healthy",
    )
    db.add_all([exp_batch1, exp_batch2, became_exp_later, good_batch])
    db.flush()

    wh = Warehouse(
        code=f"WHEC-{uuid.uuid4().hex[:6].upper()}",
        name=f"ExpCard WH {uuid.uuid4().hex[:6]}",
        warehouse_type="main",
        status="active",
        capacity_units=5000,
        is_active=True,
    )
    db.add(wh)
    db.flush()

    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-EC-{uuid.uuid4().hex[:8].upper()}",
        distributor_id=dist.id,
        customer_name=dist.name,
        issue_date=today,
        currency="EGP",
        status="issued",
        subtotal=Decimal("2000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("2000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("2000.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("2000.00"),
        created_by_id=creator.id,
        issued_by_id=creator.id,
        issued_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    db.flush()

    line1 = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod1.id,
        invoiced_package_quantity=Decimal("10.0000"),
        invoiced_quantity=Decimal("10.0000"),
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=Decimal("1000.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
        batch_number=None,
        expiry_date=None,
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
        created_at=now,
    )
    line2 = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod2.id,
        invoiced_package_quantity=Decimal("10.0000"),
        invoiced_quantity=Decimal("10.0000"),
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=Decimal("1000.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
        batch_number=None,
        expiry_date=None,
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
        created_at=now,
    )
    db.add_all([line1, line2])
    db.commit()
    return inv, line1, line2, exp_batch1, exp_batch2, became_exp_later, good_batch, wh


def test_expired_returns_card_count_and_baseline_flow():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        rep = _make_rep(db)
        other_rep = _make_rep(db)
        inv, line1, line2, exp_batch1, exp_batch2, became_exp_later, good_batch, wh = _seed_fixture(db, rep)
        client = TestClient(app)
        today = date.today()

        # 1. No expired returns -> 0
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        r0 = client.get("/api/v1/returns/expired-count")
        assert r0.status_code == 200, r0.text
        assert r0.json() == {"expired_returns_count": 0}

        # 2. Return with NO batch -> not counted (still 0)
        req_nobatch = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "No batch",
                "lines": [{"invoice_line_id": str(line1.id), "requested_package_quantity": "1"}],
            },
        ).json()
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv_nb = client.post(
            f"/api/v1/returns/{req_nobatch['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [{"return_request_line_id": req_nobatch["lines"][0]["id"], "received_package_quantity": "1"}],
            },
        )
        assert recv_nb.status_code == 200, recv_nb.text

        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        assert client.get("/api/v1/returns/expired-count").json()["expired_returns_count"] == 0

        # 3. Return received BEFORE expiry (received_date = today - 30, expiry = today - 5) -> NOT counted even after expiry passes
        req_early = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Received before expiry",
                "lines": [{"invoice_line_id": str(line1.id), "requested_package_quantity": "1"}],
            },
        ).json()
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv_early = client.post(
            f"/api/v1/returns/{req_early['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "received_date": (today - timedelta(days=30)).isoformat(),
                "lines": [
                    {
                        "return_request_line_id": req_early["lines"][0]["id"],
                        "received_package_quantity": "1",
                        "batch_id": str(became_exp_later.id),
                    }
                ],
            },
        )
        assert recv_early.status_code == 200, recv_early.text

        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        assert client.get("/api/v1/returns/expired-count").json()["expired_returns_count"] == 0

        # 4. Normal unexpired return can still be received and inspected to saleable (regression for removed rejection)
        req_good = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Good return",
                "lines": [{"invoice_line_id": str(line1.id), "requested_package_quantity": "2"}],
            },
        ).json()
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv_good = client.post(
            f"/api/v1/returns/{req_good['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [
                    {
                        "return_request_line_id": req_good["lines"][0]["id"],
                        "received_package_quantity": "2",
                        "batch_id": str(good_batch.id),
                    }
                ],
            },
        )
        assert recv_good.status_code == 200, recv_good.text
        good_rcpt_line_id = recv_good.json()["receipts"][0]["lines"][0]["id"]
        insp_good = client.post(
            f"/api/v1/returns/{req_good['id']}/inspect",
            json={
                "lines": [
                    {
                        "receipt_line_id": good_rcpt_line_id,
                        "saleable_quantity": "2",
                        "quarantine_quantity": "0",
                        "damaged_quantity": "0",
                    }
                ]
            },
        )
        assert insp_good.status_code == 200, insp_good.text

        # 5. One request with TWO expired lines counts ONCE (expired_returns_count == 1)
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        req_two_exp = client.post(
            "/api/v1/returns",
            json={
                "invoice_id": str(inv.id),
                "reason": "Two expired lines",
                "lines": [
                    {"invoice_line_id": str(line1.id), "requested_package_quantity": "2"},
                    {"invoice_line_id": str(line2.id), "requested_package_quantity": "3"},
                ],
            },
        ).json()
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv_two = client.post(
            f"/api/v1/returns/{req_two_exp['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "received_date": today.isoformat(),
                "lines": [
                    {
                        "return_request_line_id": req_two_exp["lines"][0]["id"],
                        "received_package_quantity": "2",
                        "batch_id": str(exp_batch1.id),
                    },
                    {
                        "return_request_line_id": req_two_exp["lines"][1]["id"],
                        "received_package_quantity": "3",
                        "batch_id": str(exp_batch2.id),
                    },
                ],
            },
        )
        assert recv_two.status_code == 200, recv_two.text

        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        assert client.get("/api/v1/returns/expired-count").json()["expired_returns_count"] == 1

        # Other rep does not see rep's expired return
        app.dependency_overrides[get_current_user] = lambda: _auth(other_rep)
        assert client.get("/api/v1/returns/expired-count").json()["expired_returns_count"] == 0
    finally:
        app.dependency_overrides.clear()
        db.close()

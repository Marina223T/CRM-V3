"""Targeted verification tests for the 18-item fix phase."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.inventory import StockBalance
from app.models.invoice import Invoice, InvoiceLine
from app.models.returns import ReturnReceipt, ReturnReceiptLine, ReturnRequest, ReturnRequestLine
from app.models.target import Target
from app.models.user import User
from app.models.user_permission import ALL_STANDARD_PAGES, DEFAULT_ROLE_PERMISSIONS
from app.models.warehouse import Warehouse
from app.models.visit import Visit
from app.models.hco import HCO
from app.models.product import Product
from app.schemas.invoice import CreditNoteCreate, CreditNoteLineCreate
from app.services.admin_dashboard_service import get_admin_dashboard_metrics
from app.services.admin_service import get_reporting_hierarchy
from app.services.invoice_service import InvoiceService
from app.services.return_service import ReturnService
from app.services.sell_out_service import DistributorService
from app.services.target_service import get_summary
from app.services.visit_service import VisitService

TEST_DB_URL = settings.DATABASE_URL.replace("/navigen_db", "/navigen_test_db")
engine = create_engine(TEST_DB_URL)
TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture
def db():
    session = TestSession()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _make_user(db, role: str, full_name: str, manager_id=None) -> User:
    uid = uuid.uuid4()
    u = User(
        id=uid,
        email=f"{role}_{uid.hex[:8]}@navigen-test.com",
        password_hash="hashed",
        full_name=full_name,
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        manager_id=manager_id,
    )
    db.add(u)
    db.flush()
    return u


def test_item4_and_17_role_default_permissions():
    for removed in ("Invoices", "Sell-in", "Performance Analytics"):
        assert removed not in ALL_STANDARD_PAGES
    for required in ("Cash In", "Targets", "Visits", "Visit plan", "Daily Report", "Budgets"):
        assert required in ALL_STANDARD_PAGES
    for role in ("business_unit_manager", "first_line_manager"):
        pages = DEFAULT_ROLE_PERMISSIONS[role]["pages"]
        assert "Stock" in pages
        assert "Warehouses" in pages


def test_item9_warehouse_type_default_and_sellout_hub_filter(db):
    admin = _make_user(db, "admin", "Test Admin")
    wh_internal = Warehouse(
        id=uuid.uuid4(),
        code=f"INT-{uuid.uuid4().hex[:6]}",
        name="Internal WH",
        status="active",
        is_active=True,
    )
    wh_hub = Warehouse(
        id=uuid.uuid4(),
        code=f"HUB-{uuid.uuid4().hex[:6]}",
        name="External Hub Test",
        warehouse_type="external_distributor_hub",
        status="active",
        is_active=True,
    )
    db.add_all([wh_internal, wh_hub])
    db.flush()
    assert wh_internal.warehouse_type == "internal"

    items, _ = DistributorService.list_distributor_warehouses(db, is_active=True)
    ids = {item["id"] for item in items}
    assert wh_hub.id in ids
    assert wh_internal.id not in ids
    assert admin.id is not None


def test_item11_targets_summary_counts_all_active_targets_including_children(db):
    admin = _make_user(db, "admin", "Target Admin")
    bum = _make_user(db, "business_unit_manager", "Target BUM", manager_id=admin.id)
    rep = _make_user(db, "rep", "Target Rep", manager_id=bum.id)
    now = datetime.now(timezone.utc)
    parent = Target(
        id=uuid.uuid4(),
        name="Parent SV",
        target_type="sales_value",
        period_type="monthly",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        scope_type="bum",
        scope_id=bum.id,
        target_value=Decimal("100000"),
        status="active",
        created_by_id=admin.id,
        created_at=now,
        updated_at=now,
    )
    child = Target(
        id=uuid.uuid4(),
        name="Child SV",
        target_type="sales_value",
        period_type="monthly",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        scope_type="rep",
        scope_id=rep.id,
        parent_target_id=parent.id,
        target_value=Decimal("20000"),
        status="active",
        created_by_id=admin.id,
        created_at=now,
        updated_at=now,
    )
    db.add_all([parent, child])
    db.flush()

    summary = get_summary(db, admin)
    sv = summary["by_type"]["sales_value"]
    assert sv["target_count"] >= 2
    assert Decimal(str(sv["target_value"])) >= Decimal("120000")


def test_item15a_gps_accuracy_threshold_200m(db):
    v1 = Visit(id=uuid.uuid4())
    VisitService._evaluate_gps_integrity(
        db=db,
        visit=v1,
        captured_latitude=Decimal("30.0444"),
        captured_longitude=Decimal("31.2357"),
        captured_accuracy=Decimal("150"),
        gps_captured_at=datetime.now(timezone.utc),
        is_mock=False,
        actual_date=datetime.now(timezone.utc),
    )
    assert not any(f["code"] == "low_confidence" for f in (v1.gps_flags or []))

    v2 = Visit(id=uuid.uuid4())
    VisitService._evaluate_gps_integrity(
        db=db,
        visit=v2,
        captured_latitude=Decimal("30.0444"),
        captured_longitude=Decimal("31.2357"),
        captured_accuracy=Decimal("250"),
        gps_captured_at=datetime.now(timezone.utc),
        is_mock=False,
        actual_date=datetime.now(timezone.utc),
    )
    assert any(f["code"] == "low_confidence" for f in (v2.gps_flags or []))


def test_item16_reporting_hierarchy_nests_direct_to_admin_users(db):
    admin = db.query(User).filter(User.role == "admin").first() or _make_user(db, "admin", "Root Admin")
    direct_bum = _make_user(db, "business_unit_manager", "Direct BUM", manager_id=None)
    roots = get_reporting_hierarchy(db, admin)
    root_ids = {r["id"] for r in roots}
    assert str(direct_bum.id) not in root_ids
    admin_nodes = [r for r in roots if r["role"] == "admin"]
    assert any(
        str(direct_bum.id) in {s["id"] for s in a["subordinates"]}
        for a in admin_nodes
    )


def test_item2b_approve_credit_missing_distributor_returns_400_not_500(db):
    admin = _make_user(db, "admin", "Credit Admin")
    hco = HCO(id=uuid.uuid4(), name=f"Test HCO {uuid.uuid4().hex[:6]}", hco_type="pharmacy", is_active=True)
    prod = Product(id=uuid.uuid4(), code=f"PR-{uuid.uuid4().hex[:6]}", name="Credit Test Product", is_active=True)
    db.add_all([hco, prod])
    db.flush()
    inv = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-TEST-{uuid.uuid4().hex[:6]}",
        distributor_id=None,
        hco_id=hco.id,
        issue_date=date(2026, 12, 1),
        currency="EGP",
        status="issued",
        subtotal=Decimal("100.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("100.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("100.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("100.00"),
        created_by_id=admin.id,
    )
    db.add(inv)
    db.flush()
    inv_line = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod.id,
        invoiced_package_quantity=Decimal("1.0000"),
        invoiced_quantity=Decimal("1.0000"),
        base_unit="unit",
        unit_price=Decimal("100.00"),
        line_subtotal=Decimal("100.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=Decimal("100.00"),
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
    )
    db.add(inv_line)
    db.flush()
    with pytest.raises(HTTPException) as exc:
        InvoiceService.create_credit_note(
            db=db,
            payload=CreditNoteCreate(
                invoice_id=inv.id,
                reason="Test return credit",
                lines=[CreditNoteLineCreate(invoice_line_id=inv_line.id, credited_package_quantity=Decimal("1.0000"))],
            ),
            current_user=admin,
            commit=False,
        )
    assert exc.value.status_code == 400


def test_item18a_dashboard_revenue_pacing_zero_baseline_is_stable(db):
    resp = get_admin_dashboard_metrics(db, date_range="year", start_date_str="2010-01-01", end_date_str="2010-12-31")
    assert resp.revenue.net_revenue_egp == 0.0
    assert resp.revenue.growth_pct == 0.0

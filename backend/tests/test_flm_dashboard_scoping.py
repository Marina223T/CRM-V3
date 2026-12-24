"""Focused backend tests for FLM Dashboard scoping and business rules."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.hco import HCO
from app.models.invoice import Invoice, InvoiceLine
from app.models.product import Product
from app.models.user import User
from app.schemas.report import ReportFilterParams
from app.services.report_service import get_sales_distribution_report, get_visits_medical_report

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


def test_flm_sees_only_own_team_sales_and_issued_invoices(db):
    flm1 = _make_user(db, "first_line_manager", "FLM One")
    flm2 = _make_user(db, "first_line_manager", "FLM Two")
    rep1 = _make_user(db, "rep", "Rep Team 1", manager_id=flm1.id)
    rep2 = _make_user(db, "rep", "Rep Team 2", manager_id=flm2.id)

    hco = HCO(id=uuid.uuid4(), name=f"FLM Test HCO {uuid.uuid4().hex[:6]}", hco_type="pharmacy", is_active=True)
    prod = Product(id=uuid.uuid4(), code=f"FLM-{uuid.uuid4().hex[:6]}", name="FLM Product", is_active=True)
    db.add_all([hco, prod])
    db.flush()

    inv1 = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-FLM1-{uuid.uuid4().hex[:6]}",
        hco_id=hco.id,
        employee_id=rep1.id,
        issue_date=date(2026, 12, 10),
        currency="EGP",
        status="issued",
        subtotal=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("1000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("1000.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("1000.00"),
        created_by_id=rep1.id,
    )
    inv_draft = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-DRAFT-{uuid.uuid4().hex[:6]}",
        hco_id=hco.id,
        employee_id=rep1.id,
        issue_date=date(2026, 12, 11),
        currency="EGP",
        status="draft",
        subtotal=Decimal("5000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("5000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("5000.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("5000.00"),
        created_by_id=rep1.id,
    )
    inv2 = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-FLM2-{uuid.uuid4().hex[:6]}",
        hco_id=hco.id,
        employee_id=rep2.id,
        issue_date=date(2026, 12, 10),
        currency="EGP",
        status="issued",
        subtotal=Decimal("9999.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("9999.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("9999.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("9999.00"),
        created_by_id=rep2.id,
    )
    db.add_all([inv1, inv_draft, inv2])
    db.flush()

    for inv_obj, amt in [(inv1, Decimal("1000.00")), (inv_draft, Decimal("5000.00")), (inv2, Decimal("9999.00"))]:
        db.add(
            InvoiceLine(
                id=uuid.uuid4(),
                invoice_id=inv_obj.id,
                product_id=prod.id,
                invoiced_package_quantity=Decimal("10.0000"),
                invoiced_quantity=Decimal("10.0000"),
                base_unit="unit",
                unit_price=amt / Decimal("10"),
                line_subtotal=amt,
                line_discount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=amt,
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
            )
        )
    db.flush()

    params = ReportFilterParams(
        start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    res_flm1 = get_sales_distribution_report(db, flm1, params)
    assert res_flm1.invoiced_total_egp == Decimal("1000.00")
    rep_ids = {item.rep_id for item in res_flm1.invoiced_items}
    assert rep1.id in rep_ids
    assert rep2.id not in rep_ids

    visits_flm1 = get_visits_medical_report(db, flm1, params)
    assert visits_flm1.kpis.total_visits == 0

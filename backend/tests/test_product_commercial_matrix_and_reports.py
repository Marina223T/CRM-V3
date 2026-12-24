"""Focused tests for Product Commercial Performance Matrix and Sales Reports by_product."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user, require_admin
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.invoice import CreditNote, Invoice, InvoiceLine
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.sell_out import Distributor, DistributorWarehouse, SellOutLine, SellOutTransaction
from app.models.target import Target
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
        region=u.region,
    )


def _create_admin(db) -> User:
    u = User(
        email=f"matrix_adm_{uuid.uuid4().hex[:6]}@test.local",
        full_name="Matrix Admin",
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


def _truncate_test_db(db):
    db_url = str(db.bind.url) if db.bind is not None else ""
    if "navigen_test_db" not in db_url:
        raise RuntimeError(f"Refusing to truncate non-test database: {db_url}")
    db.execute(
        text(
            "TRUNCATE TABLE sell_out_lines, sell_out_transactions, credit_note_lines, credit_notes, "
            "cash_receipt_allocations, cash_receipts, invoice_lines, invoices, targets CASCADE"
        )
    )
    db.commit()


def test_product_commercial_matrix_and_sales_report_reconciliation():
    db = SessionLocal()
    client = TestClient(app)
    try:
        _truncate_test_db(db)

        admin = _create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        app.dependency_overrides[require_admin] = lambda: _auth(admin)

        bu = ProductCategory(name=f"Cardio-{uuid.uuid4().hex[:5]}", name_ar="القلب", is_active=True)
        db.add(bu)
        db.flush()

        p1 = Product(name=f"ProdA-{uuid.uuid4().hex[:5]}", code=f"PA-{uuid.uuid4().hex[:4]}", category_id=bu.id, is_active=True)
        p2 = Product(name=f"ProdB-{uuid.uuid4().hex[:5]}", code=f"PB-{uuid.uuid4().hex[:4]}", category_id=bu.id, is_active=True)
        p_idle = Product(name=f"ProdIdle-{uuid.uuid4().hex[:5]}", code=f"PI-{uuid.uuid4().hex[:4]}", category_id=bu.id, is_active=True)
        dist = Distributor(name=f"Dist-{uuid.uuid4().hex[:5]}", code=f"D-{uuid.uuid4().hex[:5]}", is_active=True)
        hco = HCO(name=f"Pharm-{uuid.uuid4().hex[:5]}", hco_type="pharmacy", is_active=True)
        db.add_all([p1, p2, p_idle, dist, hco])
        db.flush()

        dwh = DistributorWarehouse(distributor_id=dist.id, code=f"DW-{uuid.uuid4().hex[:5]}", name="Main", is_active=True)
        db.add(dwh)
        db.flush()

        today = date.today()
        month_start = today.replace(day=1)

        # Invoice 1 (multi-product: p1 + p2)
        inv1 = Invoice(
            invoice_number=f"M1-{uuid.uuid4().hex[:6]}",
            distributor_id=dist.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="partially_credited",
            subtotal=Decimal("1500.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("1500.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("1500.00"),
            credited_amount=Decimal("200.00"),
            remaining_receivable=Decimal("1300.00"),
            created_by_id=admin.id,
        )
        # Invoice 2 (second invoice for p1 + unmapped line)
        inv2 = Invoice(
            invoice_number=f"M2-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="issued",
            subtotal=Decimal("700.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("700.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("700.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("700.00"),
            created_by_id=admin.id,
        )
        # Draft & voided invoices (must be excluded)
        inv_draft = Invoice(
            invoice_number=f"MD-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="draft",
            subtotal=Decimal("900.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("900.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("900.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("900.00"),
            created_by_id=admin.id,
        )
        inv_void = Invoice(
            invoice_number=f"MV-{uuid.uuid4().hex[:6]}",
            hco_id=hco.id,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            issue_date=today,
            currency="EGP",
            status="voided",
            subtotal=Decimal("800.00"),
            discount_amount=Decimal("0.00"),
            taxable_amount=Decimal("800.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("800.00"),
            credited_amount=Decimal("0.00"),
            remaining_receivable=Decimal("0.00"),
            created_by_id=admin.id,
        )
        db.add_all([inv1, inv2, inv_draft, inv_void])
        db.flush()

        # Lines:
        # p1: 10 units @ 100 = 1000, credited 2 units / 200 EGP -> net 8 units / 800 EGP
        #     + 5 units @ 100 = 500 on inv2 -> total p1 = 13 units / 1300 EGP
        # p2: 5 units @ 100 = 500 on inv1
        # unmapped line: 200 on inv2
        db.add_all([
            InvoiceLine(
                invoice_id=inv1.id, product_id=p1.id, product_name=p1.name,
                invoiced_package_quantity=Decimal("10"), invoiced_quantity=Decimal("10"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("1000.00"),
                line_total=Decimal("1000.00"), credited_quantity=Decimal("2"), credited_amount=Decimal("200.00"),
            ),
            InvoiceLine(
                invoice_id=inv1.id, product_id=p2.id, product_name=p2.name,
                invoiced_package_quantity=Decimal("5"), invoiced_quantity=Decimal("5"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("500.00"),
                line_total=Decimal("500.00"), credited_quantity=Decimal("0"), credited_amount=Decimal("0.00"),
            ),
            InvoiceLine(
                invoice_id=inv2.id, product_id=p1.id, product_name=p1.name,
                invoiced_package_quantity=Decimal("5"), invoiced_quantity=Decimal("5"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("500.00"),
                line_total=Decimal("500.00"), credited_quantity=Decimal("0"), credited_amount=Decimal("0.00"),
            ),
            InvoiceLine(
                invoice_id=inv2.id, product_id=None, product_name="Legacy OCR Item",
                invoiced_package_quantity=Decimal("2"), invoiced_quantity=Decimal("2"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("200.00"),
                line_total=Decimal("200.00"), credited_quantity=Decimal("0"), credited_amount=Decimal("0.00"),
            ),
            InvoiceLine(
                invoice_id=inv_draft.id, product_id=p1.id, product_name=p1.name,
                invoiced_package_quantity=Decimal("9"), invoiced_quantity=Decimal("9"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("900.00"),
                line_total=Decimal("900.00"),
            ),
            InvoiceLine(
                invoice_id=inv_void.id, product_id=p2.id, product_name=p2.name,
                invoiced_package_quantity=Decimal("8"), invoiced_quantity=Decimal("8"),
                base_unit="box", unit_price=Decimal("100.00"), line_subtotal=Decimal("800.00"),
                line_total=Decimal("800.00"),
            ),
        ])

        # Sell-out for p1 only (4 sold - 1 returned = 3 net units, 300 net EGP); p2 & p_idle have 0 Sell-out
        so_sale = SellOutTransaction(
            transaction_code=f"SO-{uuid.uuid4().hex[:6]}", distributor_id=dist.id,
            distributor_warehouse_id=dwh.id, rep_id=admin.id, transaction_type="sale", sale_date=today,
            reporting_month=today.strftime("%Y-%m"), created_by_id=admin.id,
        )
        so_ret = SellOutTransaction(
            transaction_code=f"SR-{uuid.uuid4().hex[:6]}", distributor_id=dist.id,
            distributor_warehouse_id=dwh.id, rep_id=admin.id, transaction_type="return", sale_date=today,
            reporting_month=today.strftime("%Y-%m"), created_by_id=admin.id,
        )
        db.add_all([so_sale, so_ret])
        db.flush()
        db.add_all([
            SellOutLine(transaction_id=so_sale.id, product_id=p1.id, package_quantity=Decimal("4"), quantity=Decimal("4"), base_unit="box", total_value_egp=Decimal("400.00")),
            SellOutLine(transaction_id=so_ret.id, product_id=p1.id, package_quantity=Decimal("1"), quantity=Decimal("1"), base_unit="box", total_value_egp=Decimal("100.00")),
        ])

        # Product targets: p1 (sales_quantity=26 -> 13/26 = 50%), p_idle (sales_quantity=30 -> 0%)
        p_start_dt = datetime.combine(month_start, datetime.min.time(), tzinfo=timezone.utc)
        p_end_dt = datetime.combine(today + timedelta(days=1), datetime.max.time(), tzinfo=timezone.utc)
        db.add_all([
            Target(
                name="P1 Target", target_type="sales_quantity", scope_type="company", scope_id="company",
                product_id=p1.id, target_value=Decimal("26.0000"), period_type="monthly",
                period_start=p_start_dt, period_end=p_end_dt, status="active", created_by_id=admin.id,
            ),
            Target(
                name="Idle Target", target_type="sales_quantity", scope_type="company", scope_id="company",
                product_id=p_idle.id, target_value=Decimal("30.0000"), period_type="monthly",
                period_start=p_start_dt, period_end=p_end_dt, status="active", created_by_id=admin.id,
            ),
        ])
        db.commit()

        # 1. Admin Dashboard Product Commercial Performance Matrix
        dash = client.get("/api/v1/admin/dashboard?date_range=month").json()
        matrix = {row["product_code"]: row for row in dash["product_performance"]}

        assert matrix[p1.code]["business_unit"] == bu.name
        assert Decimal(str(matrix[p1.code]["sell_in_quantity"])) == Decimal("13")
        assert Decimal(str(matrix[p1.code]["sell_in_value_egp"])) == Decimal("1300")
        assert Decimal(str(matrix[p1.code]["sell_out_quantity"])) == Decimal("3")
        assert Decimal(str(matrix[p1.code]["sell_out_value_egp"])) == Decimal("300")
        assert Decimal(str(matrix[p1.code]["net_invoice_revenue_egp"])) == Decimal("1300")
        assert matrix[p1.code]["target_type"] == "sales_quantity"
        assert Decimal(str(matrix[p1.code]["target_value"])) == Decimal("26")
        assert Decimal(str(matrix[p1.code]["achievement_pct"])) == Decimal("50")

        assert Decimal(str(matrix[p2.code]["sell_in_quantity"])) == Decimal("5")
        assert Decimal(str(matrix[p2.code]["net_invoice_revenue_egp"])) == Decimal("500")
        assert Decimal(str(matrix[p2.code]["sell_out_quantity"])) == Decimal("0")

        assert Decimal(str(matrix[p_idle.code]["net_invoice_revenue_egp"])) == Decimal("0")
        assert Decimal(str(matrix[p_idle.code]["target_value"])) == Decimal("30")
        assert Decimal(str(matrix[p_idle.code]["achievement_pct"])) == Decimal("0")

        # Reconciliation: SUM(matrix net_invoice_revenue_egp) == Dashboard net_revenue_egp == 2000.00
        matrix_total = sum(Decimal(str(r["net_invoice_revenue_egp"])) for r in dash["product_performance"])
        assert matrix_total == Decimal(str(dash["revenue"]["net_revenue_egp"])) == Decimal("2000")

        # 2. Sales Distribution Report by_product reconciles with invoiced_total_egp
        rep = client.get(f"/api/v1/reports/sales-distribution?start_date={month_start}T00:00:00&end_date={today}T23:59:59").json()
        by_prod = {row["product_name"]: row for row in rep["by_product"]}
        assert Decimal(str(by_prod[p1.name]["delivered_qty"])) == Decimal("13")
        assert Decimal(str(by_prod[p1.name]["delivered_value_egp"])) == Decimal("1300")
        assert Decimal(str(by_prod[p1.name]["sell_out_net_qty"])) == Decimal("3")
        assert Decimal(str(by_prod[p2.name]["delivered_value_egp"])) == Decimal("500")

        rep_prod_total = sum(Decimal(str(r["delivered_value_egp"])) for r in rep["by_product"])
        assert rep_prod_total == Decimal(str(rep["invoiced_total_egp"])) == Decimal("2000")
    finally:
        app.dependency_overrides.clear()
        db.close()

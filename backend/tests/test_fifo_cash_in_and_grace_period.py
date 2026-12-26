"""Unit tests for FIFO account-level cash collection, excess credit balance, and distributor grace period."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from app.models.cash_in import CashReceipt
from app.models.invoice import Invoice
from app.models.sell_out import Distributor
from app.schemas.cash_in import CashReceiptCreate
from app.schemas.sell_out import DistributorCreate, DistributorUpdate
from app.services.cash_in_service import CashInService
from app.services.financial_reconciliation_service import (
    FinancialReconciliationService,
    InvoiceFinancialState,
)


def test_effective_due_date_respects_explicit_due_date_and_uses_grace_period_when_missing():
    dist = Distributor(id=uuid.uuid4(), code="D1", name="Warehouse A", grace_period_days=90)
    # Explicit due_date must be respected
    inv_explicit = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-001",
        issue_date=date(2026, 10, 1),
        due_date=date(2026, 10, 31),
        distributor=dist,
    )
    assert FinancialReconciliationService.effective_due_date(inv_explicit) == date(2026, 10, 31)

    # When due_date is None, issue_date + grace_period_days is used
    inv_no_due = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-002",
        issue_date=date(2026, 10, 1),
        due_date=None,
        distributor=dist,
    )
    assert FinancialReconciliationService.effective_due_date(inv_no_due) == date(2026, 12, 30)

    # When grace_period_days is updated on distributor, open invoices without explicit due_date reflect it
    dist.grace_period_days = 60
    assert FinancialReconciliationService.effective_due_date(inv_no_due) == date(2026, 11, 30)


def test_get_kpis_exposes_credit_balance_and_net_receivables():
    admin_user = SimpleNamespace(id=uuid.uuid4(), role="admin")
    inv_open = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-100",
        issue_date=date(2026, 12, 1),
        due_date=date(2027, 1, 30),
        status="issued",
        total_amount=Decimal("800.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("800.00"),
    )

    db = MagicMock()

    def _query_side_effect(*entities):
        q = MagicMock()
        if len(entities) == 1 and entities[0] is Invoice:
            q.filter.return_value.all.return_value = [inv_open]
        elif len(entities) == 1 and entities[0] is CashReceipt:
            q.filter.return_value.count.return_value = 1
        else:
            s = str(entities[0])
            if "unallocated_amount" in s:
                q.filter.return_value.scalar.return_value = Decimal("200.00")
            elif "Receipt" in s or "CashReceipt" in s:
                q.filter.return_value.scalar.return_value = Decimal("1000.00")
            else:
                q.filter.return_value.scalar.return_value = Decimal("800.00")
                q.join.return_value.join.return_value.filter.return_value.scalar.return_value = Decimal("800.00")
        return q

    db.query.side_effect = _query_side_effect

    res = CashInService.get_kpis(db=db, current_user=admin_user)
    assert res["outstanding_receivables"] == Decimal("800.00")
    assert res["credit_balance"] == Decimal("200.00")
    assert res["net_receivables"] == Decimal("600.00")


def test_distributor_schema_grace_period_validation():
    d = DistributorCreate(code="W1", name="Al-Gharbia", grace_period_days=60)
    assert d.grace_period_days == 60

    du = DistributorUpdate(grace_period_days=90)
    assert du.grace_period_days == 90

    with pytest.raises(ValidationError):
        DistributorCreate(code="W2", name="Bad", grace_period_days=-1)


def test_create_receipt_fifo_allocates_oldest_first_and_keeps_excess_credit():
    dist_id = uuid.uuid4()
    user = SimpleNamespace(id=uuid.uuid4(), role="admin", full_name="Admin")
    dist = Distributor(id=dist_id, code="D1", name="Warehouse 1", grace_period_days=60)

    inv_old = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-OLD",
        distributor_id=dist_id,
        issue_date=date(2026, 10, 1),
        status="issued",
        total_amount=Decimal("300.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("300.00"),
    )
    inv_new = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-NEW",
        distributor_id=dist_id,
        issue_date=date(2026, 11, 1),
        status="issued",
        total_amount=Decimal("500.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("500.00"),
    )

    payload = CashReceiptCreate(
        distributor_id=dist_id,
        receipt_date=date(2026, 12, 26),
        amount=Decimal("1000.00"),
        allocations=None,
        auto_allocate_fifo=True,
    )

    added_objects = []
    db = MagicMock()
    db.add.side_effect = added_objects.append

    # Mock query chains:
    # 1. Distributor lookup -> dist
    # 2. Invoice open_q -> [inv_old, inv_new]
    # 3. _next_receipt_number count & uniqueness -> 0, None
    def _query_side_effect(model):
        q = MagicMock()
        if model is Distributor:
            q.filter.return_value.first.return_value = dist
        elif model is Invoice:
            q.filter.return_value.filter.return_value.order_by.return_value.with_for_update.return_value.all.return_value = [
                inv_old,
                inv_new,
            ]
        elif model is CashReceipt.id:
            q.filter.return_value.first.return_value = None
        else:
            q.scalar.return_value = 0
        return q

    db.query.side_effect = _query_side_effect

    def _fake_state(_db, inv):
        return InvoiceFinancialState(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            status=inv.status,
            total_amount=inv.total_amount,
            approved_credit_amount=Decimal("0.00"),
            confirmed_paid_amount=Decimal("0.00"),
            remaining_receivable=inv.remaining_receivable,
            is_voided=False,
        )

    with (
        patch.object(FinancialReconciliationService, "compute_invoice_financial_state", side_effect=_fake_state),
        patch.object(FinancialReconciliationService, "reconcile_invoice") as mock_reconcile,
        patch("app.services.cash_in_service.log_action"),
    ):
        res = CashInService.create_receipt(db=db, payload=payload, current_user=user)

    assert res["amount"] == Decimal("1000.00")
    assert res["unallocated_amount"] == Decimal("200.00")
    assert mock_reconcile.call_count == 2
    allocs = [obj for obj in added_objects if hasattr(obj, "allocated_amount")]
    assert len(allocs) == 2
    assert allocs[0].invoice_id == inv_old.id
    assert allocs[0].allocated_amount == Decimal("300.00")
    assert allocs[1].invoice_id == inv_new.id
    assert allocs[1].allocated_amount == Decimal("500.00")


def test_audit_invariants_allows_positive_unallocated_credit_when_balanced():
    r = CashReceipt(
        id=uuid.uuid4(),
        receipt_number="RCP-0001",
        distributor_id=uuid.uuid4(),
        receipt_date=date(2026, 12, 26),
        amount=Decimal("1000.00"),
        unallocated_amount=Decimal("200.00"),
        status="confirmed",
        created_by_id=uuid.uuid4(),
    )

    db = MagicMock()

    def _query_side_effect(model):
        q = MagicMock()
        if model is Invoice:
            q.all.return_value = []
        elif model is CashReceipt:
            q.all.return_value = [r]
        else:
            q.filter.return_value.scalar.return_value = Decimal("800.00")
        return q

    db.query.side_effect = _query_side_effect

    report = FinancialReconciliationService.audit_all_financial_invariants(db)
    assert report["audit_passed"] is True
    assert report["receipt_violations"] == []


def test_effective_due_date_zero_day_and_default_30_day_grace_period():
    # Zero-day grace period -> due on issue_date
    dist_zero = Distributor(id=uuid.uuid4(), code="D0", name="Cash Only Dist", grace_period_days=0)
    inv_zero = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-ZERO",
        issue_date=date(2026, 12, 10),
        due_date=None,
        distributor=dist_zero,
    )
    assert FinancialReconciliationService.effective_due_date(inv_zero) == date(2026, 12, 10)

    # No distributor -> default 30-day grace period
    inv_default = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-DEF",
        issue_date=date(2026, 12, 1),
        due_date=None,
        distributor=None,
    )
    assert FinancialReconciliationService.effective_due_date(inv_default) == date(2026, 12, 31)


@pytest.mark.parametrize(
    "receipt_amount,open_amounts,expected_allocs,expected_unalloc",
    [
        (Decimal("300.00"), [Decimal("300.00")], [Decimal("300.00")], Decimal("0.00")),  # fully allocated
        (Decimal("200.00"), [Decimal("500.00")], [Decimal("200.00")], Decimal("0.00")),  # partial payment
        (Decimal("450.00"), [], [], Decimal("450.00")),  # fully unallocated (no open invoices)
    ],
)
def test_create_receipt_fifo_allocation_variants(receipt_amount, open_amounts, expected_allocs, expected_unalloc):
    dist_id = uuid.uuid4()
    user = SimpleNamespace(id=uuid.uuid4(), role="admin", full_name="Admin")
    dist = Distributor(id=dist_id, code="D1", name="Warehouse 1", grace_period_days=30)

    open_invoices = [
        Invoice(
            id=uuid.uuid4(),
            invoice_number=f"INV-{i}",
            distributor_id=dist_id,
            issue_date=date(2026, 11, i + 1),
            status="issued",
            total_amount=amt,
            credited_amount=Decimal("0.00"),
            remaining_receivable=amt,
        )
        for i, amt in enumerate(open_amounts)
    ]

    payload = CashReceiptCreate(
        distributor_id=dist_id,
        receipt_date=date(2026, 12, 26),
        amount=receipt_amount,
        allocations=None,
        auto_allocate_fifo=True,
    )

    added_objects = []
    db = MagicMock()
    db.add.side_effect = added_objects.append

    def _query_side_effect(model):
        q = MagicMock()
        if model is Distributor:
            q.filter.return_value.first.return_value = dist
        elif model is Invoice:
            q.filter.return_value.filter.return_value.order_by.return_value.with_for_update.return_value.all.return_value = open_invoices
        elif model is CashReceipt.id:
            q.filter.return_value.first.return_value = None
        else:
            q.scalar.return_value = 0
        return q

    db.query.side_effect = _query_side_effect

    def _fake_state(_db, inv):
        return InvoiceFinancialState(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            status=inv.status,
            total_amount=inv.total_amount,
            approved_credit_amount=Decimal("0.00"),
            confirmed_paid_amount=Decimal("0.00"),
            remaining_receivable=inv.remaining_receivable,
            is_voided=False,
        )

    with (
        patch.object(FinancialReconciliationService, "compute_invoice_financial_state", side_effect=_fake_state),
        patch.object(FinancialReconciliationService, "reconcile_invoice"),
        patch("app.services.cash_in_service.log_action"),
    ):
        res = CashInService.create_receipt(db=db, payload=payload, current_user=user)

    assert res["unallocated_amount"] == expected_unalloc
    allocs = [obj for obj in added_objects if hasattr(obj, "allocated_amount")]
    assert [a.allocated_amount for a in allocs] == expected_allocs


def test_get_kpis_when_credit_exceeds_outstanding_invoices():
    admin_user = SimpleNamespace(id=uuid.uuid4(), role="admin")
    inv_open = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-200",
        issue_date=date(2026, 12, 1),
        due_date=date(2027, 1, 30),
        status="issued",
        total_amount=Decimal("400.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("400.00"),
    )

    db = MagicMock()

    def _query_side_effect(*entities):
        q = MagicMock()
        if len(entities) == 1 and entities[0] is Invoice:
            q.filter.return_value.all.return_value = [inv_open]
        elif len(entities) == 1 and entities[0] is CashReceipt:
            q.filter.return_value.count.return_value = 2
        else:
            s = str(entities[0])
            if "unallocated_amount" in s:
                q.filter.return_value.scalar.return_value = Decimal("650.00")
            else:
                q.filter.return_value.scalar.return_value = Decimal("400.00")
                q.join.return_value.join.return_value.filter.return_value.scalar.return_value = Decimal("400.00")
        return q

    db.query.side_effect = _query_side_effect
    res = CashInService.get_kpis(db=db, current_user=admin_user)
    assert res["outstanding_receivables"] == Decimal("400.00")
    assert res["credit_balance"] == Decimal("650.00")
    assert res["net_receivables"] == Decimal("-250.00")


def test_get_cash_collection_kpi_and_invoice_summary_kpis_use_effective_due_date():
    from datetime import timedelta
    from app.services import admin_dashboard_service
    from app.services.invoice_service import InvoiceService

    today = date.today()
    dist_zero = Distributor(id=uuid.uuid4(), code="DZ", name="Zero Grace", grace_period_days=0)
    dist_long = Distributor(id=uuid.uuid4(), code="DL", name="Long Grace", grace_period_days=90)

    # 1) Explicit due_date in future -> NOT overdue even if issue_date + 0 < today
    inv_explicit_future = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-EXP-FUT",
        issue_date=today - timedelta(days=40),
        due_date=today + timedelta(days=10),
        status="issued",
        total_amount=Decimal("500.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("500.00"),
        distributor=dist_zero,
    )
    # 2) Null due_date with 0-day grace and issue_date < today -> OVERDUE
    inv_null_zero = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-NULL-ZERO",
        issue_date=today - timedelta(days=5),
        due_date=None,
        status="issued",
        total_amount=Decimal("300.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("300.00"),
        distributor=dist_zero,
    )
    # 3) Null due_date with 90-day grace and issue_date 40 days ago -> NOT overdue
    inv_null_long = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-NULL-LONG",
        issue_date=today - timedelta(days=40),
        due_date=None,
        status="issued",
        total_amount=Decimal("200.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("200.00"),
        distributor=dist_long,
    )

    invs = [inv_explicit_future, inv_null_zero, inv_null_long]

    # Test get_cash_collection_kpi
    db_dash = MagicMock()
    exec_calls = []

    def _exec_dash(stmt):
        exec_calls.append(stmt)
        res = MagicMock()
        if len(exec_calls) <= 2:
            res.scalar.return_value = Decimal("0.00")
        else:
            res.scalars.return_value.all.return_value = invs
        return res

    db_dash.execute.side_effect = _exec_dash
    kpi = admin_dashboard_service.get_cash_collection_kpi(
        db_dash, today - timedelta(days=30), today, today - timedelta(days=60), today - timedelta(days=31)
    )
    assert kpi.total_overdue_egp == 300.0

    # Test InvoiceService.get_summary_kpis
    admin_user = SimpleNamespace(id=uuid.uuid4(), role="admin")
    db_inv = MagicMock()
    db_inv.query.return_value.all.return_value = invs
    inv_kpis = InvoiceService.get_summary_kpis(db=db_inv, current_user=admin_user)
    assert inv_kpis["overdue_receivable_egp"] == Decimal("300.00")
    assert inv_kpis["net_receivable_egp"] == Decimal("1000.00")


def test_financial_report_aging_uses_effective_due_date():
    from datetime import timedelta
    from app.schemas.report import ReportFilterParams
    from app.services.report_service import get_financial_report

    today = date.today()
    dist_90 = Distributor(id=uuid.uuid4(), code="D90", name="Dist 90", grace_period_days=90)
    dist_0 = Distributor(id=uuid.uuid4(), code="D0", name="Dist 0", grace_period_days=0)

    # Null due_date, 90-day grace, issued 40 days ago -> eff_due = today + 50 -> days_over = 0 (0-30 bucket)
    inv_within_grace = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-R1",
        distributor_id=dist_90.id,
        issue_date=today - timedelta(days=40),
        due_date=None,
        status="issued",
        total_amount=Decimal("400.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("400.00"),
        distributor=dist_90,
    )
    # Null due_date, 0-day grace, issued 45 days ago -> eff_due = today - 45 -> days_over = 45 (31-60 bucket)
    inv_over_45 = Invoice(
        id=uuid.uuid4(),
        invoice_number="INV-R2",
        distributor_id=dist_0.id,
        issue_date=today - timedelta(days=45),
        due_date=None,
        status="issued",
        total_amount=Decimal("250.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("250.00"),
        distributor=dist_0,
    )

    admin_user = SimpleNamespace(id=uuid.uuid4(), role="admin")
    db = MagicMock()
    db.execute.return_value.all.return_value = [
        (inv_within_grace, "Dist 90", Decimal("0.00")),
        (inv_over_45, "Dist 0", Decimal("0.00")),
    ]

    rep = get_financial_report(db=db, current_user=admin_user, params=ReportFilterParams())
    assert rep.aging.current_0_30 == Decimal("400.00")
    assert rep.aging.bucket_31_60 == Decimal("250.00")
    assert rep.invoices[0].days_overdue == 0
    assert rep.invoices[1].days_overdue == 45

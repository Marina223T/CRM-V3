"""Unit tests verifying get_product_commercial_matrix filters strictly for company-wide targets."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.dialects import postgresql

from app.models.target import Target
from app.services import admin_dashboard_service


def _compile_sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_product_commercial_matrix_queries_only_company_scope_targets():
    prod_id = uuid.uuid4()
    product_row = SimpleNamespace(
        id=prod_id,
        code="BEV-001",
        name="Bevato",
        name_ar="بيفاتو",
        dosage_form="Tablet",
        strength="10mg",
        bu_name="Cardio",
        bu_name_ar="القلب",
    )
    company_target = Target(
        id=uuid.uuid4(),
        name="Bevato Company Target",
        target_type="sales_quantity",
        scope_type="company",
        scope_id="company",
        product_id=prod_id,
        period_type="monthly",
        target_value=Decimal("1380.0000"),
        status="active",
    )

    executed_stmts = []

    def _fake_execute(stmt):
        executed_stmts.append(stmt)
        res = MagicMock()
        idx = len(executed_stmts)
        if idx == 1:
            res.all.return_value = [product_row]
        elif idx in (2, 3):
            res.all.return_value = []
        elif idx == 4:
            res.scalars.return_value.all.return_value = [company_target]
        return res

    db = MagicMock()
    db.execute.side_effect = _fake_execute

    with (
        patch.object(admin_dashboard_service, "compute_achievement", return_value=(Decimal("0"), Decimal("0.0"), Decimal("0"), Decimal("0"), "on_track")),
        patch.object(admin_dashboard_service, "calculate_invoice_net_revenue", return_value=(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)),
    ):
        matrix = admin_dashboard_service.get_product_commercial_matrix(db, date(2026, 12, 1), date(2026, 12, 31))

    assert len(executed_stmts) == 4
    target_sql = _compile_sql(executed_stmts[3])
    assert "targets.scope_type = 'company'" in target_sql
    assert "ORDER BY targets.period_start DESC, targets.created_at DESC" in target_sql

    assert len(matrix) == 1
    assert matrix[0].product_id == str(prod_id)
    assert matrix[0].target_value == 1380.0
    assert matrix[0].target_type == "sales_quantity"


def test_bum_product_commercial_matrix_uses_only_bum_or_assigned_territory_targets():
    prod_id = uuid.uuid4()
    bum_id = uuid.uuid4()
    terr_id = uuid.uuid4()
    bum_user = SimpleNamespace(id=bum_id, role="business_unit_manager")

    product_row = SimpleNamespace(
        id=prod_id,
        code="BEV-001",
        name="Bevato",
        name_ar="بيفاتو",
        dosage_form="Tablet",
        strength="10mg",
        bu_name="Cardio",
        bu_name_ar="القلب",
    )
    gharbia_target = Target(
        id=uuid.uuid4(),
        name="Bevato Gharbia Target",
        target_type="sales_quantity",
        scope_type="territory",
        scope_id=str(terr_id),
        product_id=prod_id,
        period_type="monthly",
        target_value=Decimal("338.0000"),
        status="active",
    )

    executed_stmts = []

    def _fake_execute(stmt):
        executed_stmts.append(stmt)
        res = MagicMock()
        idx = len(executed_stmts)
        if idx == 1:
            res.scalars.return_value.all.return_value = [terr_id]
        elif idx == 2:
            res.scalars.return_value.all.return_value = []
        elif idx == 3:
            res.all.return_value = [product_row]
        elif idx in (4, 5):
            res.all.return_value = []
        elif idx == 6:
            res.scalars.return_value.all.return_value = [gharbia_target]
        return res

    db = MagicMock()
    db.execute.side_effect = _fake_execute

    with (
        patch("app.services.org_scope.get_scoped_rep_ids", return_value=set()),
        patch.object(admin_dashboard_service, "compute_achievement", return_value=(Decimal("0"), Decimal("0.0"), Decimal("0"), Decimal("0"), "on_track")),
    ):
        matrix = admin_dashboard_service.get_bum_product_commercial_matrix(
            db, date(2026, 12, 1), date(2026, 12, 31), bum_user
        )

    target_sql = _compile_sql(executed_stmts[5])
    assert "targets.scope_type = 'bum'" in target_sql
    assert "targets.scope_type = 'territory'" in target_sql
    assert "targets.scope_type = 'company'" not in target_sql
    assert str(terr_id) in target_sql
    assert len(matrix) == 1
    assert matrix[0].target_value == 338.0

    # Verify inactive UserTerritoryAssignment rows are excluded
    assign_sql = _compile_sql(executed_stmts[1])
    assert "user_territory_assignments.is_active IS true" in assign_sql


def test_bum_product_matrix_endpoint_rejects_non_bum_roles():
    from fastapi import HTTPException
    from app.api.v1.targets import get_bum_product_matrix

    for role in ("admin", "rep"):
        user = SimpleNamespace(id=uuid.uuid4(), role=role)
        try:
            get_bum_product_matrix(start_date=None, end_date=None, db=MagicMock(), current_user=user)
            assert False, f"Expected 403 for role={role}"
        except HTTPException as exc:
            assert exc.status_code == 403


def test_product_commercial_matrix_handles_missing_targets_and_empty_products():
    # Empty products list -> returns []
    db_empty = MagicMock()
    db_empty.execute.return_value.all.return_value = []
    assert admin_dashboard_service.get_product_commercial_matrix(db_empty, date(2026, 12, 1), date(2026, 12, 31)) == []

    # Product with no active company target -> target_value=None, achievement_pct=None
    prod_id = uuid.uuid4()
    product_row = SimpleNamespace(
        id=prod_id,
        code="FAST-001",
        name="Fastliz",
        name_ar="فاستليز",
        dosage_form="Capsule",
        strength="50mg",
        bu_name="General",
        bu_name_ar="عام",
    )
    executed = []

    def _fake_exec(stmt):
        executed.append(stmt)
        res = MagicMock()
        idx = len(executed)
        if idx in (1,):
            res.all.return_value = [product_row]
        elif idx in (2, 3):
            res.all.return_value = []
        elif idx == 4:
            res.scalars.return_value.all.return_value = []
        return res

    db = MagicMock()
    db.execute.side_effect = _fake_exec
    with patch.object(admin_dashboard_service, "calculate_invoice_net_revenue", return_value=(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)):
        matrix = admin_dashboard_service.get_product_commercial_matrix(db, date(2026, 12, 1), date(2026, 12, 31))

    assert len(matrix) == 1
    assert matrix[0].target_value is None
    assert matrix[0].achievement_pct is None

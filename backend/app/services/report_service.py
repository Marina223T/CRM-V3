"""
Phase 2J — Reports & Analytics Service

Authoritative operational and financial queries across all 5 report categories:
- Sales & Distribution (Sell-in, Deliveries, Shortages, Damages, Sell-out net of returns)
- Visits & Medical (Visits completed/scheduled/cancelled, HCP/HCO coverage, Samples, Quotas)
- Inventory & Stock (Balances, Batches, FEFO Expiry Buckets, Stock Movements)
- Financial & Accounts Receivable (Invoices, Credit Notes, Cash Collections, Aging Buckets, Reconciliation)
- Targets & Performance (Target vs. Actual, Attainment %, By-Dimension Breakdown)
- Multi-format Export (CSV with UTF-8 BOM and native Excel XLSX generation)
"""
from __future__ import annotations

import csv
import io
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import and_, case, cast, func, or_, select, String, text
from sqlalchemy.orm import Session

from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.inventory import Batch, BumStockBalance, RepStockBalance, StockBalance, StockMovement, StockRelease
from app.models.invoice import CreditNote, CreditNoteLine, Invoice, InvoiceLine
from app.models.product import Product
from app.models.report import ReportExportLog
from app.models.sell_in import (
    SellInDispatch,
    SellInDispatchLine,
    SellInOrder,
    SellInOrderLine,
)
from app.models.sell_out import (
    Distributor,
    DistributorWarehouse,
    SellOutLine,
    SellOutTransaction,
)
from app.models.target import Target
from app.models.territory import Territory
from app.models.user import User
from app.models.visit import SampleQuotaPolicy, SampleTransaction, Visit
from app.models.warehouse import Warehouse
from app.schemas.report import (
    AgingBuckets,
    DistributorARAgg,
    DistributorSalesAgg,
    FinancialKPIs,
    FinancialReportResponse,
    InventoryKPIs,
    InventoryReportResponse,
    InvoiceReportItem,
    InvoicedSalesItem,
    ProductSalesAgg,
    ProductSampleAgg,
    QuotaConsumptionItem,
    ReportFilterParams,
    RepVisitAgg,
    SalesDistributionKPIs,
    SalesDistributionLineItem,
    SalesDistributionReportResponse,
    StockBalanceItem,
    StockMovementItem,
    TargetPerformanceItem,
    TargetsPerformanceKPIs,
    TargetsPerformanceReportResponse,
    VisitReportItem,
    VisitsMedicalKPIs,
    VisitsMedicalReportResponse,
    DimensionPerformanceAgg,
)
from app.services.financial_reconciliation_service import FinancialReconciliationService
from app.services.target_service import compute_achievement


# ---------------------------------------------------------------------------
# Scope Resolution & Authorization Helpers
# ---------------------------------------------------------------------------

def _get_subordinate_rep_ids(db: Session, manager_id: uuid.UUID) -> List[uuid.UUID]:
    rows = db.execute(
        select(User.id).where(and_(User.manager_id == manager_id, User.role == "rep"))
    ).scalars().all()
    return list(rows)


def _resolve_authorized_rep_ids(
    db: Session, current_user: User, filter_rep_id: Optional[uuid.UUID] = None
) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of allowed rep UUIDs based on the user's role and hierarchy.
    Returns None if the user has company-wide visibility (admin) and specified no filter.
    """
    role = current_user.role

    if role == "admin":
        return [filter_rep_id] if filter_rep_id else None

    if role == "rep":
        return [current_user.id]

    if role == "business_unit_manager":
        from app.services.org_scope import get_scoped_rep_ids

        sub_ids = list(get_scoped_rep_ids(db, current_user, include_inactive=True) or set())
        if filter_rep_id:
            if filter_rep_id not in sub_ids:
                return []
            return [filter_rep_id]
        return sub_ids

    return []


def _assert_report_access(current_user: User, report_name: str) -> None:
    """Enforce report-level RBAC (e.g. financial reports restricted to admin/managers)."""
    if report_name == "financial" and current_user.role not in ("admin", "business_unit_manager"):
        raise HTTPException(
            status_code=403,
            detail="Field representatives are not authorized to access financial reports.",
        )


# ---------------------------------------------------------------------------
# 1. Sales & Distribution Report
# ---------------------------------------------------------------------------

def get_sales_distribution_report(
    db: Session, current_user: User, params: ReportFilterParams
) -> SalesDistributionReportResponse:
    _assert_report_access(current_user, "sales_distribution")
    allowed_rep_ids = _resolve_authorized_rep_ids(db, current_user, params.rep_id)

    # Base query for delivered dispatches & sell-in lines
    net_factor = case(
        (SellInOrder.subtotal > 0, SellInOrder.total_amount / SellInOrder.subtotal),
        else_=Decimal("1"),
    )
    q = (
        select(
            SellInOrder.order_code,
            SellInDispatch.dispatch_code,
            Distributor.name.label("distributor_name"),
            User.full_name.label("rep_name"),
            Territory.name.label("territory_name"),
            Product.name.label("product_name"),
            Product.id.label("product_id"),
            Distributor.id.label("distributor_id"),
            SellInOrderLine.id.label("order_line_id"),
            SellInOrderLine.ordered_quantity,
            SellInDispatchLine.delivered_quantity,
            SellInDispatchLine.shortage_quantity,
            SellInDispatchLine.damaged_quantity,
            SellInOrderLine.unit_price,
            (
                SellInDispatchLine.delivered_quantity
                * (SellInOrderLine.line_total / SellInOrderLine.ordered_quantity)
                * net_factor
            ).label("delivered_value"),
            SellInDispatch.status.label("dispatch_status"),
            SellInDispatch.dispatch_date,
            SellInOrder.total_amount.label("order_total"),
        )
        .select_from(SellInDispatchLine)
        .join(SellInDispatch, SellInDispatch.id == SellInDispatchLine.dispatch_id)
        .join(SellInOrder, SellInOrder.id == SellInDispatch.order_id)
        .join(SellInOrderLine, SellInOrderLine.id == SellInDispatchLine.order_line_id)
        .join(Distributor, Distributor.id == SellInOrder.distributor_id)
        .join(Product, Product.id == SellInDispatchLine.product_id)
        .outerjoin(User, User.id == SellInOrder.rep_id)
        .outerjoin(Territory, Territory.id == SellInOrder.territory_id)
        .where(SellInDispatch.status.in_(["delivered", "partially_delivered"]))
    )

    if allowed_rep_ids is not None:
        q = q.where(SellInOrder.rep_id.in_(allowed_rep_ids))
    if params.distributor_id:
        q = q.where(SellInOrder.distributor_id == params.distributor_id)
    if params.product_id:
        q = q.where(SellInDispatchLine.product_id == params.product_id)
    if params.territory_id:
        q = q.where(SellInOrder.territory_id == params.territory_id)
    if params.start_date:
        q = q.where(SellInDispatch.dispatch_date >= params.start_date)
    if params.end_date:
        end_dt = params.end_date
        if end_dt.hour == 0 and end_dt.minute == 0 and end_dt.second == 0:
            end_dt = end_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        q = q.where(SellInDispatch.dispatch_date <= end_dt)

    rows = db.execute(q).all()

    # Calculate KPIs and breakdown
    total_ordered_amount = Decimal("0.00")
    total_delivered_amount = Decimal("0.00")
    total_ordered_qty = Decimal("0.00")
    total_delivered_qty = Decimal("0.00")
    total_shortage_qty = Decimal("0.00")
    total_damaged_qty = Decimal("0.00")

    items: List[SalesDistributionLineItem] = []
    prod_map: Dict[uuid.UUID, Dict[str, Any]] = {}
    dist_map: Dict[uuid.UUID, Dict[str, Any]] = {}

    seen_orders = set()
    seen_order_lines = set()

    for r in rows:
        deliv_val = Decimal(str(r.delivered_value or 0))
        deliv_qty = Decimal(str(r.delivered_quantity or 0))
        ord_qty = Decimal(str(r.ordered_quantity or 0))
        short_qty = Decimal(str(r.shortage_quantity or 0))
        dam_qty = Decimal(str(r.damaged_quantity or 0))

        total_delivered_amount += deliv_val
        total_delivered_qty += deliv_qty
        if r.order_line_id not in seen_order_lines:
            seen_order_lines.add(r.order_line_id)
            total_ordered_qty += ord_qty
        total_shortage_qty += short_qty
        total_damaged_qty += dam_qty

        if r.order_code not in seen_orders:
            seen_orders.add(r.order_code)
            total_ordered_amount += Decimal(str(r.order_total or 0))

        items.append(
            SalesDistributionLineItem(
                order_code=r.order_code,
                dispatch_code=r.dispatch_code,
                distributor_name=r.distributor_name,
                rep_name=r.rep_name,
                territory_name=r.territory_name,
                product_name=r.product_name,
                ordered_qty=ord_qty,
                delivered_qty=deliv_qty,
                shortage_qty=short_qty,
                damaged_qty=dam_qty,
                unit_price=Decimal(str(r.unit_price or 0)),
                delivered_value_egp=deliv_val,
                status=r.dispatch_status,
                dispatch_date=r.dispatch_date,
            )
        )

        # Product breakdown
        pid = r.product_id
        if pid not in prod_map:
            prod_map[pid] = {
                "product_id": pid,
                "product_name": r.product_name,
                "delivered_qty": Decimal("0"),
                "delivered_value_egp": Decimal("0"),
                "sell_out_net_qty": Decimal("0"),
            }
        prod_map[pid]["delivered_qty"] += deliv_qty
        prod_map[pid]["delivered_value_egp"] += deliv_val

        # Distributor breakdown
        did = r.distributor_id
        if did not in dist_map:
            dist_map[did] = {
                "distributor_id": did,
                "distributor_name": r.distributor_name,
                "delivered_qty": Decimal("0"),
                "delivered_value_egp": Decimal("0"),
            }
        dist_map[did]["delivered_qty"] += deliv_qty
        dist_map[did]["delivered_value_egp"] += deliv_val

    # Query Sell-out figures (net of returns)
    so_q = (
        select(
            SellOutLine.product_id,
            SellOutTransaction.transaction_type,
            func.coalesce(func.sum(SellOutLine.quantity), Decimal("0")),
        )
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .group_by(SellOutLine.product_id, SellOutTransaction.transaction_type)
    )
    if allowed_rep_ids is not None:
        so_q = so_q.where(SellOutTransaction.rep_id.in_(allowed_rep_ids))
    if params.distributor_id:
        so_q = so_q.where(SellOutTransaction.distributor_id == params.distributor_id)
    if params.start_date:
        so_q = so_q.where(SellOutTransaction.sale_date >= params.start_date.date())
    if params.end_date:
        so_q = so_q.where(SellOutTransaction.sale_date <= params.end_date.date())

    so_rows = db.execute(so_q).all()
    sell_out_gross = Decimal("0")
    sell_out_ret = Decimal("0")

    for pid, ttype, qty in so_rows:
        val = Decimal(str(qty))
        if ttype == "sale":
            sell_out_gross += val
            if pid in prod_map:
                prod_map[pid]["sell_out_net_qty"] += val
        elif ttype == "return":
            sell_out_ret += val
            if pid in prod_map:
                prod_map[pid]["sell_out_net_qty"] -= val

    fulfillment_rate = None
    if total_ordered_qty > 0:
        fulfillment_rate = (total_delivered_qty / total_ordered_qty) * Decimal("100")

    # Separate issued-invoice sales view (includes HCO + Distributor + standalone OCR invoices)
    from app.models.hco import HCO
    from app.models.invoice import Invoice, InvoiceLine

    inv_q = (
        select(
            Invoice,
            InvoiceLine,
            func.coalesce(Distributor.name, HCO.name, Invoice.customer_name, "Customer").label("counterparty_name"),
            Product.name.label("catalog_product_name"),
        )
        .select_from(Invoice)
        .join(InvoiceLine, InvoiceLine.invoice_id == Invoice.id)
        .outerjoin(Distributor, Distributor.id == Invoice.distributor_id)
        .outerjoin(HCO, HCO.id == Invoice.hco_id)
        .outerjoin(Product, Product.id == InvoiceLine.product_id)
        .where(Invoice.status.notin_(["draft", "voided", "void", "pending", "rejected"]))
    )
    if params.distributor_id:
        inv_q = inv_q.where(Invoice.distributor_id == params.distributor_id)
    if params.hco_id:
        inv_q = inv_q.where(Invoice.hco_id == params.hco_id)
    if params.product_id:
        inv_q = inv_q.where(InvoiceLine.product_id == params.product_id)
    if params.start_date:
        inv_q = inv_q.where(Invoice.issue_date >= params.start_date.date())
    if params.end_date:
        inv_q = inv_q.where(Invoice.issue_date <= params.end_date.date())
    if allowed_rep_ids is not None:
        inv_q = inv_q.where(
            or_(
                Invoice.employee_id.in_(allowed_rep_ids),
                Invoice.created_by_id.in_(allowed_rep_ids),
            )
        )

    inv_rows = db.execute(inv_q).all()
    invoiced_items: List[InvoicedSalesItem] = []
    invoiced_total_egp = Decimal("0.00")
    standalone_invoiced_egp = Decimal("0.00")
    invoiced_qty = Decimal("0.00")
    seen_inv_ids = set()

    for inv, inv_line, cp_name, cat_prod_name in inv_rows:
        qty = Decimal(str(inv_line.invoiced_quantity or 0)) - Decimal(str(inv_line.credited_quantity or 0))
        net_line = Decimal(str(inv_line.line_total or 0)) - Decimal(str(inv_line.credited_amount or 0))
        invoiced_qty += qty
        if inv.id not in seen_inv_ids:
            seen_inv_ids.add(inv.id)
            inv_net = Decimal(str(inv.total_amount or 0)) - Decimal(str(inv.credited_amount or 0))
            invoiced_total_egp += inv_net
            if inv.order_id is None:
                standalone_invoiced_egp += inv_net

        cp_type = "distributor" if inv.distributor_id else ("hco" if inv.hco_id else "customer")
        invoiced_items.append(
            InvoicedSalesItem(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                rep_id=inv.employee_id or (inv.order.rep_id if inv.order else None),
                issue_date=inv.issue_date,
                counterparty_name=cp_name or "Customer",
                counterparty_type=cp_type,
                product_name=cat_prod_name or inv_line.product_name,
                quantity=qty,
                net_amount_egp=net_line,
                status=inv.status,
                is_order_linked=inv.order_id is not None,
            )
        )

    # Authoritative product-level Sell-in & Sell-out aggregation (based on issued InvoiceLines + SellOutLines)
    inv_prod_map: Dict[uuid.UUID, Dict[str, Any]] = {}
    for inv, inv_line, _cp_name, cat_prod_name in inv_rows:
        pid = inv_line.product_id or uuid.UUID(int=0)
        pname = cat_prod_name or inv_line.product_name or "Unmapped Product"
        qty = Decimal(str(inv_line.invoiced_quantity or 0)) - Decimal(str(inv_line.credited_quantity or 0))
        net_line = Decimal(str(inv_line.line_total or 0)) - Decimal(str(inv_line.credited_amount or 0))
        if pid not in inv_prod_map:
            inv_prod_map[pid] = {
                "product_id": pid,
                "product_name": pname,
                "delivered_qty": Decimal("0"),
                "delivered_value_egp": Decimal("0"),
                "sell_out_net_qty": Decimal("0"),
            }
        inv_prod_map[pid]["delivered_qty"] += qty
        inv_prod_map[pid]["delivered_value_egp"] += net_line

    for pid, ttype, qty in so_rows:
        val = Decimal(str(qty))
        if pid in inv_prod_map:
            if ttype == "sale":
                inv_prod_map[pid]["sell_out_net_qty"] += val
            elif ttype == "return":
                inv_prod_map[pid]["sell_out_net_qty"] -= val
        elif pid in prod_map:
            if pid not in inv_prod_map:
                inv_prod_map[pid] = {
                    "product_id": pid,
                    "product_name": prod_map[pid]["product_name"],
                    "delivered_qty": Decimal("0"),
                    "delivered_value_egp": Decimal("0"),
                    "sell_out_net_qty": prod_map[pid]["sell_out_net_qty"],
                }

    kpis = SalesDistributionKPIs(
        total_ordered_amount_egp=total_ordered_amount,
        total_delivered_amount_egp=total_delivered_amount,
        total_ordered_qty=total_ordered_qty,
        total_delivered_qty=total_delivered_qty,
        total_shortage_qty=total_shortage_qty,
        total_damaged_qty=total_damaged_qty,
        fulfillment_rate_pct=fulfillment_rate,
        sell_out_gross_qty=sell_out_gross,
        sell_out_returned_qty=sell_out_ret,
        sell_out_net_qty=sell_out_gross - sell_out_ret,
    )

    return SalesDistributionReportResponse(
        kpis=kpis,
        items=items,
        by_product=[ProductSalesAgg(**p) for p in inv_prod_map.values()],
        by_distributor=[DistributorSalesAgg(**d) for d in dist_map.values()],
        invoiced_total_egp=invoiced_total_egp,
        invoiced_qty=invoiced_qty,
        invoiced_count=len(seen_inv_ids),
        standalone_invoiced_egp=standalone_invoiced_egp,
        invoiced_items=invoiced_items,
        generated_at=datetime.now(timezone.utc),
        filters_applied=params.model_dump(exclude_none=True),
    )


# ---------------------------------------------------------------------------
# 2. Visits & Medical Activities Report
# ---------------------------------------------------------------------------

def get_visits_medical_report(
    db: Session, current_user: User, params: ReportFilterParams
) -> VisitsMedicalReportResponse:
    _assert_report_access(current_user, "visits_medical")
    allowed_rep_ids = _resolve_authorized_rep_ids(db, current_user, params.rep_id)

    q = (
        select(
            Visit.visit_code,
            User.full_name.label("rep_name"),
            User.id.label("rep_id"),
            HCP.full_name.label("hcp_name"),
            HCP.id.label("hcp_id"),
            HCO.name.label("hco_name"),
            HCO.id.label("hco_id"),
            Visit.planned_date,
            Visit.actual_date,
            Visit.status,
            Visit.samples_quantity,
        )
        .select_from(Visit)
        .join(User, User.id == Visit.rep_id)
        .join(HCP, HCP.id == Visit.hcp_id)
        .outerjoin(HCO, HCO.id == Visit.hco_id)
    )

    if allowed_rep_ids is not None:
        q = q.where(Visit.rep_id.in_(allowed_rep_ids))
    if params.hcp_id:
        q = q.where(Visit.hcp_id == params.hcp_id)
    if params.hco_id:
        q = q.where(Visit.hco_id == params.hco_id)
    if params.status:
        q = q.where(Visit.status == params.status)
    if params.start_date:
        q = q.where(Visit.planned_date >= params.start_date)
    if params.end_date:
        q = q.where(Visit.planned_date <= params.end_date)

    rows = db.execute(q).all()

    total_visits = len(rows)
    completed_visits = 0
    scheduled_visits = 0
    cancelled_visits = 0
    total_samples = Decimal("0")
    unique_hcps = set()
    unique_hcos = set()

    items: List[VisitReportItem] = []
    rep_map: Dict[uuid.UUID, Dict[str, Any]] = {}

    for r in rows:
        st = r.status
        samples = Decimal(str(r.samples_quantity or 0))

        if st == "completed":
            completed_visits += 1
            total_samples += samples
            unique_hcps.add(r.hcp_id)
            if r.hco_id:
                unique_hcos.add(r.hco_id)
        elif st == "scheduled":
            scheduled_visits += 1
        elif st == "cancelled":
            cancelled_visits += 1

        items.append(
            VisitReportItem(
                visit_code=r.visit_code,
                rep_name=r.rep_name,
                hcp_name=r.hcp_name,
                hco_name=r.hco_name,
                planned_date=r.planned_date,
                actual_date=r.actual_date,
                status=r.status,
                samples_quantity=samples,
            )
        )

        rid = r.rep_id
        if rid not in rep_map:
            rep_map[rid] = {
                "rep_id": rid,
                "rep_name": r.rep_name,
                "total_visits": 0,
                "completed_visits": 0,
                "cancelled_visits": 0,
                "samples_count": Decimal("0"),
            }
        rep_map[rid]["total_visits"] += 1
        if st == "completed":
            rep_map[rid]["completed_visits"] += 1
            rep_map[rid]["samples_count"] += samples
        elif st == "cancelled":
            rep_map[rid]["cancelled_visits"] += 1

    # Product sample distribution
    psamp_q = (
        select(
            Product.id,
            Product.name,
            func.coalesce(func.sum(SampleTransaction.quantity), Decimal("0")),
        )
        .select_from(SampleTransaction)
        .join(Product, Product.id == SampleTransaction.product_id)
        .where(SampleTransaction.is_reversed == False)
        .group_by(Product.id, Product.name)
    )
    if allowed_rep_ids is not None:
        psamp_q = psamp_q.where(SampleTransaction.issued_by_id.in_(allowed_rep_ids))
    if params.product_id:
        psamp_q = psamp_q.where(SampleTransaction.product_id == params.product_id)

    psamp_rows = db.execute(psamp_q).all()
    samples_by_prod = [
        ProductSampleAgg(
            product_id=p[0],
            product_name=p[1],
            total_samples_distributed=Decimal(str(p[2])),
        )
        for p in psamp_rows
    ]

    # Quota consumption
    quota_q = (
        select(
            HCP.id,
            HCP.full_name,
            Product.id,
            Product.name,
            SampleQuotaPolicy.allowed_quantity,
        )
        .select_from(SampleQuotaPolicy)
        .join(HCP, HCP.id == SampleQuotaPolicy.hcp_id)
        .join(Product, Product.id == SampleQuotaPolicy.product_id)
        .where(SampleQuotaPolicy.status == "active")
    )
    quota_rows = db.execute(quota_q).all()
    quota_items = []
    from app.services.visit_service import QuotaService

    quota_q = (
        select(
            SampleQuotaPolicy,
            HCP.full_name.label("hcp_name"),
            Product.name.label("product_name"),
        )
        .join(HCP, HCP.id == SampleQuotaPolicy.hcp_id)
        .join(Product, Product.id == SampleQuotaPolicy.product_id)
        .where(SampleQuotaPolicy.status == "active")
    )
    quota_rows = db.execute(quota_q).all()
    quota_items = []
    for policy, q_hcp_name, q_prod_name in quota_rows:
        q_hcp_id = policy.hcp_id
        q_prod_id = policy.product_id
        allowed_q = Decimal(str(policy.allowed_quantity))
        consumed_d = QuotaService.consumed_quantity(db, policy)
        quota_items.append(
            QuotaConsumptionItem(
                hcp_id=q_hcp_id,
                hcp_name=q_hcp_name,
                product_name=q_prod_name,
                allowed_quantity=allowed_q,
                consumed_quantity=consumed_d,
                remaining_quantity=max(Decimal("0"), allowed_q - consumed_d),
            )
        )

    from app.models.visit_plan import VisitPlan, VisitPlanItem

    plan_q = (
        select(
            func.count(VisitPlanItem.id).label("planned_total"),
            func.count(VisitPlanItem.id).filter(VisitPlanItem.status == "completed").label("planned_completed"),
        )
        .select_from(VisitPlanItem)
        .join(VisitPlan, VisitPlan.id == VisitPlanItem.plan_id)
        .where(VisitPlan.status == "approved")
    )
    if allowed_rep_ids is not None:
        plan_q = plan_q.where(VisitPlan.rep_id.in_(allowed_rep_ids))
    if params.start_date:
        plan_q = plan_q.where(VisitPlanItem.planned_date >= params.start_date.date())
    if params.end_date:
        plan_q = plan_q.where(VisitPlanItem.planned_date <= params.end_date.date())
    p_row = db.execute(plan_q).one()
    planned_total = int(p_row.planned_total or 0)
    planned_completed = int(p_row.planned_completed or 0)
    plan_adherence = (
        (Decimal(str(planned_completed)) / Decimal(str(planned_total))) * Decimal("100")
        if planned_total > 0
        else None
    )
    unplanned_q = select(func.count(Visit.id)).where(Visit.is_unplanned.is_(True))
    if allowed_rep_ids is not None:
        unplanned_q = unplanned_q.where(Visit.rep_id.in_(allowed_rep_ids))
    if params.start_date:
        unplanned_q = unplanned_q.where(Visit.planned_date >= params.start_date)
    if params.end_date:
        unplanned_q = unplanned_q.where(Visit.planned_date <= params.end_date)
    unplanned_cnt = int(db.execute(unplanned_q).scalar() or 0)

    completion_rate = None
    if total_visits > 0:
        completion_rate = (Decimal(str(completed_visits)) / Decimal(str(total_visits))) * Decimal("100")

    kpis = VisitsMedicalKPIs(
        total_visits=total_visits,
        completed_visits=completed_visits,
        scheduled_visits=scheduled_visits,
        cancelled_visits=cancelled_visits,
        completion_rate_pct=completion_rate,
        hcp_coverage_count=len(unique_hcps),
        hco_coverage_count=len(unique_hcos),
        total_samples_distributed=total_samples,
        planned_visits_count=planned_total,
        completed_planned_visits_count=planned_completed,
        unplanned_visits_count=unplanned_cnt,
        plan_adherence_pct=plan_adherence,
    )

    return VisitsMedicalReportResponse(
        kpis=kpis,
        items=items,
        by_rep=[RepVisitAgg(**r) for r in rep_map.values()],
        samples_by_product=samples_by_prod,
        quota_consumption=quota_items,
        generated_at=datetime.now(timezone.utc),
        filters_applied=params.model_dump(exclude_none=True),
    )


# ---------------------------------------------------------------------------
# 3. Inventory Report
# ---------------------------------------------------------------------------

def get_inventory_report(
    db: Session, current_user: User, params: ReportFilterParams
) -> InventoryReportResponse:
    _assert_report_access(current_user, "inventory")

    is_global = current_user.role == "admin"
    is_bum = current_user.role == "business_unit_manager"
    is_rep = current_user.role == "rep"
    scoped_reps = _resolve_authorized_rep_ids(db, current_user, params.rep_id)
    if params.rep_id is not None and scoped_reps is not None and params.rep_id not in scoped_reps:
        raise HTTPException(
            status_code=403,
            detail="Access denied: representative is outside your organizational scope.",
        )

    today = date.today()
    near_expiry_cutoff = today + timedelta(days=90)

    total_stock = Decimal("0")
    healthy_stock = Decimal("0")
    near_expiry_stock = Decimal("0")
    expired_stock = Decimal("0")

    balance_items: List[StockBalanceItem] = []
    seen_batches = set()

    def _append_balance(level: str, owner_name: str, warehouse_name: str, product_name: str, batch_number: Optional[str], expiry_date: Optional[date], raw_qty: Any, base_unit: str) -> None:
        nonlocal total_stock, healthy_stock, near_expiry_stock, expired_stock
        qty = Decimal(str(raw_qty or 0))
        total_stock += qty

        if expiry_date:
            if batch_number:
                seen_batches.add(batch_number)
            if expiry_date <= today:
                status_str = "expired"
                expired_stock += qty
            elif expiry_date <= near_expiry_cutoff:
                status_str = "near_expiry"
                near_expiry_stock += qty
            else:
                status_str = "healthy"
                healthy_stock += qty
        else:
            status_str = "healthy"
            healthy_stock += qty

        balance_items.append(
            StockBalanceItem(
                level=level,
                owner_name=owner_name,
                warehouse_name=warehouse_name,
                product_name=product_name,
                batch_number=batch_number,
                expiry_date=expiry_date,
                quantity=qty,
                base_unit=base_unit,
                expiry_status=status_str,
            )
        )

    # 1. Main Warehouse level (Admin only, unless filtering by rep_id)
    if is_global and not params.rep_id:
        q = (
            select(
                Warehouse.name.label("warehouse_name"),
                Product.name.label("product_name"),
                Batch.batch_number,
                Batch.expiry_date,
                StockBalance.quantity,
                StockBalance.base_unit,
            )
            .select_from(StockBalance)
            .join(Warehouse, Warehouse.id == StockBalance.warehouse_id)
            .join(Product, Product.id == StockBalance.product_id)
            .outerjoin(Batch, Batch.id == StockBalance.batch_id)
            .where(StockBalance.batch_id.isnot(None))
        )
        if params.warehouse_id:
            q = q.where(StockBalance.warehouse_id == params.warehouse_id)
        if params.product_id:
            q = q.where(StockBalance.product_id == params.product_id)

        for r in db.execute(q).all():
            _append_balance("warehouse", r.warehouse_name, r.warehouse_name, r.product_name, r.batch_number, r.expiry_date, r.quantity, r.base_unit)

    # 2. BUM level (Admin sees all BUMs; BUM sees only own balance)
    if (is_global or is_bum) and not params.warehouse_id and not params.rep_id:
        bq = (
            select(
                User.full_name.label("bum_name"),
                Product.name.label("product_name"),
                Batch.batch_number,
                Batch.expiry_date,
                BumStockBalance.quantity,
                BumStockBalance.base_unit,
            )
            .select_from(BumStockBalance)
            .join(User, User.id == BumStockBalance.bum_id)
            .join(Product, Product.id == BumStockBalance.product_id)
            .outerjoin(Batch, Batch.id == BumStockBalance.batch_id)
        )
        if is_bum:
            bq = bq.where(BumStockBalance.bum_id == current_user.id)
        if params.product_id:
            bq = bq.where(BumStockBalance.product_id == params.product_id)

        for r in db.execute(bq).all():
            _append_balance("bum", r.bum_name, f"BUM: {r.bum_name}", r.product_name, r.batch_number, r.expiry_date, r.quantity, r.base_unit)

    # 3. Rep level (Admin sees all reps unless rep_id filtered; BUM/FLM see scoped reps; Rep sees own)
    if not params.warehouse_id:
        if scoped_reps is None or len(scoped_reps) > 0:
            rq = (
                select(
                    User.full_name.label("rep_name"),
                    Product.name.label("product_name"),
                    Batch.batch_number,
                    Batch.expiry_date,
                    RepStockBalance.quantity,
                    RepStockBalance.base_unit,
                )
                .select_from(RepStockBalance)
                .join(User, User.id == RepStockBalance.rep_id)
                .join(Product, Product.id == RepStockBalance.product_id)
                .outerjoin(Batch, Batch.id == RepStockBalance.batch_id)
            )
            if scoped_reps is not None:
                rq = rq.where(RepStockBalance.rep_id.in_(scoped_reps))
            if params.product_id:
                rq = rq.where(RepStockBalance.product_id == params.product_id)

            for r in db.execute(rq).all():
                _append_balance("rep", r.rep_name, f"Rep: {r.rep_name}", r.product_name, r.batch_number, r.expiry_date, r.quantity, r.base_unit)

    # Active warehouses count (only for global viewers)
    active_wh_count = 0
    if is_global:
        active_wh_count = db.execute(
            select(func.count(Warehouse.id)).where(Warehouse.status == "active")
        ).scalar() or 0

    # Internal stock releases (warehouse->BUM and BUM->rep) always appear as transfers
    rel_q = (
        select(
            StockRelease.release_number.label("movement_code"),
            StockRelease.direction,
            StockRelease.from_warehouse_id,
            StockRelease.from_user_id,
            StockRelease.to_user_id,
            StockRelease.stock_movement_id,
            func.coalesce(Warehouse.name, "Internal Transfer").label("warehouse_name"),
            Product.name.label("product_name"),
            Batch.batch_number,
            StockRelease.quantity,
            StockRelease.created_at,
            StockRelease.reason,
        )
        .select_from(StockRelease)
        .outerjoin(Warehouse, Warehouse.id == StockRelease.from_warehouse_id)
        .join(Product, Product.id == StockRelease.product_id)
        .outerjoin(Batch, Batch.id == StockRelease.batch_id)
        .order_by(StockRelease.created_at.desc())
        .limit(100)
    )
    if params.warehouse_id:
        rel_q = rel_q.where(StockRelease.from_warehouse_id == params.warehouse_id)
    if params.product_id:
        rel_q = rel_q.where(StockRelease.product_id == params.product_id)
    if is_bum:
        bum_scopes = [StockRelease.from_user_id == current_user.id, StockRelease.to_user_id == current_user.id]
        if scoped_reps:
            bum_scopes.append(StockRelease.to_user_id.in_(scoped_reps))
        rel_q = rel_q.where(or_(*bum_scopes))
    elif is_rep:
        rel_q = rel_q.where(StockRelease.to_user_id == current_user.id)
    elif scoped_reps is not None:
        if scoped_reps:
            rel_q = rel_q.where(StockRelease.to_user_id.in_(scoped_reps))
        else:
            rel_q = rel_q.where(text("1 = 0"))

    rel_rows = db.execute(rel_q).all()
    linked_sm_ids = [r.stock_movement_id for r in rel_rows if r.stock_movement_id is not None]

    recent_movements: List[StockMovementItem] = [
        StockMovementItem(
            movement_code=r.movement_code,
            movement_type="transfer",
            warehouse_name=r.warehouse_name,
            product_name=r.product_name,
            batch_number=r.batch_number,
            quantity=Decimal(str(r.quantity)),
            direction="transfer",
            created_at=r.created_at,
            reason=r.reason,
        )
        for r in rel_rows
    ]

    # Warehouse movements (global viewers only; exclude movements already represented by StockRelease transfers)
    if is_global and not params.rep_id:
        wh_id_col = func.coalesce(StockMovement.destination_warehouse_id, StockMovement.source_warehouse_id)
        mv_q = (
            select(
                func.coalesce(StockMovement.reference_number, func.substr(cast(StockMovement.id, String), 1, 8)).label("movement_code"),
                StockMovement.movement_type,
                func.coalesce(Warehouse.name, "—").label("warehouse_name"),
                Product.name.label("product_name"),
                Batch.batch_number,
                StockMovement.quantity,
                case(
                    (StockMovement.movement_type == "transfer", "transfer"),
                    (StockMovement.destination_warehouse_id.isnot(None), "in"),
                    else_="out",
                ).label("direction"),
                StockMovement.created_at,
                StockMovement.reason,
            )
            .select_from(StockMovement)
            .outerjoin(Warehouse, Warehouse.id == wh_id_col)
            .join(Product, Product.id == StockMovement.product_id)
            .outerjoin(Batch, Batch.id == StockMovement.batch_id)
            .order_by(StockMovement.created_at.desc())
            .limit(100)
        )
        if linked_sm_ids:
            mv_q = mv_q.where(~StockMovement.id.in_(linked_sm_ids))
        if params.warehouse_id:
            mv_q = mv_q.where(or_(StockMovement.destination_warehouse_id == params.warehouse_id, StockMovement.source_warehouse_id == params.warehouse_id))
        if params.product_id:
            mv_q = mv_q.where(StockMovement.product_id == params.product_id)

        for m in db.execute(mv_q).all():
            recent_movements.append(
                StockMovementItem(
                    movement_code=m.movement_code,
                    movement_type=m.movement_type,
                    warehouse_name=m.warehouse_name,
                    product_name=m.product_name,
                    batch_number=m.batch_number,
                    quantity=Decimal(str(m.quantity)),
                    direction=m.direction,
                    created_at=m.created_at,
                    reason=m.reason,
                )
            )

    recent_movements.sort(key=lambda x: x.created_at, reverse=True)
    recent_movements = recent_movements[:100]

    kpis = InventoryKPIs(
        total_stock_base_units=total_stock,
        healthy_stock_base_units=healthy_stock,
        near_expiry_stock_base_units=near_expiry_stock,
        expired_stock_base_units=expired_stock,
        total_batches_count=len(seen_batches),
        active_warehouses_count=active_wh_count,
    )

    return InventoryReportResponse(
        kpis=kpis,
        stock_balances=balance_items,
        recent_movements=recent_movements,
        generated_at=datetime.now(timezone.utc),
        filters_applied=params.model_dump(exclude_none=True),
    )


# ---------------------------------------------------------------------------
# 4. Financial & AR Report
# ---------------------------------------------------------------------------

def get_financial_report(
    db: Session, current_user: User, params: ReportFilterParams
) -> FinancialReportResponse:
    _assert_report_access(current_user, "financial")

    # Subquery for confirmed cash allocations per invoice
    paid_subq = (
        select(
            CashReceiptAllocation.invoice_id,
            func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")).label("paid_total"),
        )
        .join(CashReceipt, CashReceipt.id == CashReceiptAllocation.receipt_id)
        .where(CashReceipt.status == "confirmed")
        .group_by(CashReceiptAllocation.invoice_id)
        .subquery()
    )

    from app.models.hco import HCO

    # Invoices query — outerjoin both Distributor and HCO so HCO invoices are never dropped
    q = (
        select(
            Invoice,
            func.coalesce(Distributor.name, HCO.name, Invoice.customer_name, "Customer").label("counterparty_name"),
            func.coalesce(paid_subq.c.paid_total, Decimal("0.00")).label("paid_amount"),
        )
        .outerjoin(Distributor, Distributor.id == Invoice.distributor_id)
        .outerjoin(HCO, HCO.id == Invoice.hco_id)
        .outerjoin(paid_subq, paid_subq.c.invoice_id == Invoice.id)
        .where(Invoice.status.notin_(["draft", "voided", "void", "pending", "rejected"]))  # Exclude draft and voided
    )

    if params.distributor_id:
        q = q.where(Invoice.distributor_id == params.distributor_id)
    if params.status:
        q = q.where(Invoice.status == params.status)
    if params.start_date:
        q = q.where(Invoice.issue_date >= params.start_date.date())
    if params.end_date:
        q = q.where(Invoice.issue_date <= params.end_date.date())

    rows = db.execute(q).all()

    total_invoiced = Decimal("0.00")
    total_credited = Decimal("0.00")
    total_collected = Decimal("0.00")
    total_remaining = Decimal("0.00")

    aging_0_30 = Decimal("0.00")
    aging_31_60 = Decimal("0.00")
    aging_61_90 = Decimal("0.00")
    aging_90_plus = Decimal("0.00")

    today = date.today()
    invoices_list: List[InvoiceReportItem] = []
    dist_map: Dict[Tuple[str, uuid.UUID], Dict[str, Any]] = {}

    for inv, cp_name, paid_val in rows:
        tot = inv.total_amount
        cred = inv.credited_amount
        paid = Decimal(str(paid_val or 0))

        # Use authoritative FinancialReconciliationService calculation
        rem = FinancialReconciliationService.calculate_remaining_receivable(tot, cred, paid)

        total_invoiced += tot
        total_credited += cred
        total_collected += paid
        total_remaining += rem

        eff_due = FinancialReconciliationService.effective_due_date(inv)
        days_over = max(0, (today - eff_due).days) if rem > 0 and eff_due and today > eff_due else 0

        # Aging allocation for unsettled amounts
        if rem > 0:
            if days_over <= 30:
                aging_0_30 += rem
            elif days_over <= 60:
                aging_31_60 += rem
            elif days_over <= 90:
                aging_61_90 += rem
            else:
                aging_90_plus += rem

        if inv.distributor_id is not None:
            cp_type = "distributor"
            cp_id = inv.distributor_id
        elif inv.hco_id is not None:
            cp_type = "hco"
            cp_id = inv.hco_id
        else:
            cp_type = "customer"
            cp_id = inv.id

        resolved_name = cp_name or "Customer"

        invoices_list.append(
            InvoiceReportItem(
                id=inv.id,
                invoice_number=inv.invoice_number,
                order_number=inv.order_number or inv.invoice_number,
                distributor_name=resolved_name,
                counterparty_id=cp_id if cp_type in ("distributor", "hco") else None,
                counterparty_type=cp_type,
                counterparty_name=resolved_name,
                issue_date=inv.issue_date,
                supply_date=inv.supply_date or inv.issue_date,
                due_date=inv.due_date,
                total_amount=tot,
                credited_amount=cred,
                paid_amount=paid,
                remaining_receivable=rem,
                status=inv.status,
                days_overdue=days_over,
            )
        )

        agg_key = (cp_type, cp_id)
        if agg_key not in dist_map:
            dist_map[agg_key] = {
                "distributor_id": cp_id if cp_type in ("distributor", "hco") else None,
                "distributor_name": resolved_name,
                "counterparty_id": cp_id if cp_type in ("distributor", "hco") else None,
                "counterparty_type": cp_type,
                "total_invoiced": Decimal("0.00"),
                "total_credited": Decimal("0.00"),
                "total_paid": Decimal("0.00"),
                "remaining_receivable": Decimal("0.00"),
                "overdue_balance": Decimal("0.00"),
            }
        dist_map[agg_key]["total_invoiced"] += tot
        dist_map[agg_key]["total_credited"] += cred
        dist_map[agg_key]["total_paid"] += paid
        dist_map[agg_key]["remaining_receivable"] += rem
        if days_over > 0:
            dist_map[agg_key]["overdue_balance"] += rem

    collection_rate = None
    net_receivable_target = total_invoiced - total_credited
    if net_receivable_target > 0:
        collection_rate = (total_collected / net_receivable_target) * Decimal("100")

    kpis = FinancialKPIs(
        total_invoiced_egp=total_invoiced,
        total_credited_egp=total_credited,
        total_collected_egp=total_collected,
        total_remaining_receivable_egp=total_remaining,
        overall_collection_rate_pct=collection_rate,
    )

    aging = AgingBuckets(
        current_0_30=aging_0_30,
        bucket_31_60=aging_31_60,
        bucket_61_90=aging_61_90,
        bucket_90_plus=aging_90_plus,
    )

    return FinancialReportResponse(
        kpis=kpis,
        aging=aging,
        invoices=invoices_list,
        distributor_ar=[DistributorARAgg(**d) for d in dist_map.values()],
        generated_at=datetime.now(timezone.utc),
        filters_applied=params.model_dump(exclude_none=True),
    )


# ---------------------------------------------------------------------------
# 5. Targets & Performance Report
# ---------------------------------------------------------------------------

def get_targets_performance_report(
    db: Session, current_user: User, params: ReportFilterParams
) -> TargetsPerformanceReportResponse:
    _assert_report_access(current_user, "targets_performance")

    q = select(Target).where(Target.status != "archived")

    # Scoping
    role = current_user.role
    if role == "rep":
        q = q.where(and_(Target.scope_type == "rep", Target.scope_id == str(current_user.id)))
    elif role == "business_unit_manager":
        from app.services.org_scope import get_scoped_rep_ids

        bu_reps = [str(r) for r in (get_scoped_rep_ids(db, current_user, include_inactive=True) or set())]
        conditions = [
            and_(Target.scope_type == "bum", Target.scope_id == str(current_user.id)),
        ]
        if bu_reps:
            conditions.append(and_(Target.scope_type == "rep", Target.scope_id.in_(bu_reps)))
        if conditions:
            q = q.where(or_(*conditions))
        else:
            from sqlalchemy import literal
            q = q.where(literal(False))

    if params.product_id:
        q = q.where(Target.product_id == params.product_id)
    if params.status:
        q = q.where(Target.status == params.status)
    if params.start_date:
        q = q.where(Target.period_end >= params.start_date.date())
    if params.end_date:
        q = q.where(Target.period_start <= params.end_date.date())

    targets = db.execute(q).scalars().all()

    total_count = len(targets)
    active_count = 0
    achieved_count = 0

    items: List[TargetPerformanceItem] = []
    dim_map: Dict[str, Dict[str, Any]] = {}

    for t in targets:
        if t.status == "active":
            active_count += 1

        achieved, pct, _, _, _ = compute_achievement(db, t)
        if pct >= 100:
            achieved_count += 1

        items.append(
            TargetPerformanceItem(
                id=t.id,
                name=t.name,
                target_type=t.target_type,
                scope_type=t.scope_type,
                scope_name=t.scope_id,
                period_type=t.period_type,
                period_start=t.period_start,
                period_end=t.period_end,
                target_value=t.target_value,
                achieved_value=achieved,
                achievement_pct=pct,
                status=t.status,
            )
        )

        tt = t.target_type
        if tt not in dim_map:
            dim_map[tt] = {
                "target_type": tt,
                "target_count": 0,
                "total_target_value": Decimal("0"),
                "total_achieved_value": Decimal("0"),
                "attainment_pct": None,
            }
        dim_map[tt]["target_count"] += 1
        dim_map[tt]["total_target_value"] += t.target_value
        dim_map[tt]["total_achieved_value"] += achieved

    for d in dim_map.values():
        if d["total_target_value"] > 0:
            d["attainment_pct"] = (d["total_achieved_value"] / d["total_target_value"]) * Decimal("100")

    overall_pct = None
    if total_count > 0:
        overall_pct = (Decimal(str(achieved_count)) / Decimal(str(total_count))) * Decimal("100")

    kpis = TargetsPerformanceKPIs(
        total_targets_count=total_count,
        active_targets_count=active_count,
        achieved_targets_count=achieved_count,
        overall_attainment_pct=overall_pct,
    )

    return TargetsPerformanceReportResponse(
        kpis=kpis,
        items=items,
        by_dimension=[DimensionPerformanceAgg(**d) for d in dim_map.values()],
        generated_at=datetime.now(timezone.utc),
        filters_applied=params.model_dump(exclude_none=True),
    )


# ---------------------------------------------------------------------------
# 6. Export Functions (CSV with UTF-8 BOM & Pure-Python XLSX)
# ---------------------------------------------------------------------------

def generate_csv_bytes(headers: List[str], rows: List[List[Any]]) -> bytes:
    """
    Generates CSV bytes prefixed with UTF-8 BOM (\ufeff).
    Preserves Arabic text and opens correctly in Microsoft Excel.
    """
    out = io.StringIO()
    # Write UTF-8 BOM
    out.write("\ufeff")
    writer = csv.writer(out)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([str(v) if v is not None else "" for v in r])
    return out.getvalue().encode("utf-8")


def generate_xlsx_bytes(sheet_name: str, headers: List[str], rows: List[List[Any]]) -> bytes:
    """
    Pure-Python XLSX generation using standard library zipfile and XML.
    Generates a 100% compliant .xlsx spreadsheet with zero external dependencies.
    """
    def _xml_escape(val: str) -> str:
        return (
            val.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    # Build worksheet sheet1.xml
    ws_rows = []

    # Header row (row 1)
    hdr_cells = []
    for col_idx, h in enumerate(headers, 1):
        col_letter = chr(64 + col_idx) if col_idx <= 26 else f"A{chr(64 + col_idx - 26)}"
        escaped_val = _xml_escape(str(h))
        hdr_cells.append(
            f'<c r="{col_letter}1" t="inlineStr"><is><t>{escaped_val}</t></is></c>'
        )
    ws_rows.append(f'<row r="1">{"".join(hdr_cells)}</row>')

    # Data rows
    for row_idx, r in enumerate(rows, 2):
        row_cells = []
        for col_idx, val in enumerate(r, 1):
            col_letter = chr(64 + col_idx) if col_idx <= 26 else f"A{chr(64 + col_idx - 26)}"
            if val is None:
                continue
            if isinstance(val, (int, float, Decimal)):
                row_cells.append(f'<c r="{col_letter}{row_idx}"><v>{val}</v></c>')
            else:
                escaped = _xml_escape(str(val))
                row_cells.append(
                    f'<c r="{col_letter}{row_idx}" t="inlineStr"><is><t>{escaped}</t></is></c>'
                )
        ws_rows.append(f'<row r="{row_idx}">{"".join(row_cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
        f'<sheetData>{"".join(ws_rows)}</sheetData>\n'
        '</worksheet>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="xml" ContentType="application/xml"/>\n'
        '  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\n'
        '  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
        '</Types>'
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>\n'
        '</Relationships>'
    )

    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>\n'
        '</Relationships>'
    )

    clean_sheet_name = _xml_escape(sheet_name[:31])
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">\n'
        '  <sheets>\n'
        f'    <sheet name="{clean_sheet_name}" sheetId="1" r:id="rId1"/>\n'
        '  </sheets>\n'
        '</workbook>'
    )

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

    return bio.getvalue()


def log_export(
    db: Session,
    current_user: User,
    report_type: str,
    export_format: str,
    filters_applied: dict,
    row_count: int,
) -> ReportExportLog:
    """Audit every report export transaction."""
    safe_filters = {
        k: (
            v.isoformat()
            if isinstance(v, (date, datetime))
            else str(v)
            if isinstance(v, (uuid.UUID, Decimal))
            else v
        )
        for k, v in (filters_applied or {}).items()
    }
    log_entry = ReportExportLog(
        report_type=report_type,
        export_format=export_format,
        filters_applied=safe_filters,
        row_count=row_count,
        exported_by_id=current_user.id,
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    return log_entry

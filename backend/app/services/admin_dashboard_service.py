"""
Admin Dashboard Business Logic Service

Authoritative operational and financial aggregations specifically for the Admin Dashboard:
1. Total Revenue: Strict invoice-based net revenue (Eligible Invoices minus Approved Returns/Credits).
   Excludes draft, rejected, and voided invoices.
   Attributed to the invoice issue period.
   Uses Decimal calculations and never silently clamps negative results.
2. Sell-out: Secondary sales made by distributors net of returns.
3. Doctor Visit Frequency: Replaces doctor class coverage.
   Measures actual completed doctor visits, distinct HCPs visited, average visit frequency,
   and distribution buckets (1, 2, 3-4, 5+ visits) with division-by-zero protection.
4. Product Commercial Performance Matrix:
   Breakdown by Product/Drug under their Business Units (ProductCategory).
   Itemizes Sell-in (delivered), Sell-out (net), Net Invoice Revenue, and Product Targets.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, case, cast, Date, func, or_, select
from sqlalchemy.orm import Session

from app.models.cash_in import CashReceipt
from app.models.inventory import Batch, StockBalance
from app.models.invoice import CreditNote, Invoice, InvoiceLine
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.sell_in import (
    SellInDispatch,
    SellInDispatchLine,
    SellInOrder,
    SellInOrderLine,
)
from app.models.sell_out import (
    Distributor,
    SellOutLine,
    SellOutTransaction,
)
from app.models.target import Target
from app.models.user import User
from app.models.visit import Visit
from app.schemas.admin import (
    AdminDashboardActionCenter,
    AdminDashboardCashCollectionKPI,
    AdminDashboardDoctorFrequency,
    AdminDashboardPacingTrendPoint,
    AdminDashboardProductPerformance,
    AdminDashboardRecentActivity,
    AdminDashboardRevenueKPI,
    AdminDashboardResponse,
    AdminDashboardSellOutKPI,
    AdminDashboardTopRep,
    DoctorVisitFrequencyBucket,
)
from app.services.target_service import compute_achievement

logger = logging.getLogger(__name__)

# Valid eligible invoice statuses that represent authorized commercial claims
ELIGIBLE_INVOICE_STATUSES = (
    "issued",
    "partially_credited",
    "fully_credited",
    "partially_paid",
    "fully_paid",
)


def resolve_dashboard_period(
    date_range: str = "month",
    start_date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
) -> Tuple[date, date, date, date, str]:
    """
    Resolves the active and previous comparative period dates.
    Returns: (period_start, period_end, prev_start, prev_end, range_type)
    """
    today = date.today()

    if start_date_str and end_date_str:
        try:
            d1 = date.fromisoformat(start_date_str)
            d2 = date.fromisoformat(end_date_str)
            if d1 > d2:
                d1, d2 = d2, d1
            span_days = (d2 - d1).days + 1
            prev_d1 = d1 - timedelta(days=span_days)
            prev_d2 = d1 - timedelta(days=1)
            return d1, d2, prev_d1, prev_d2, "custom"
        except ValueError:
            pass

    range_lower = (date_range or "month").lower()

    if range_lower == "quarter":
        quarter = (today.month - 1) // 3 + 1
        q_start_month = 3 * (quarter - 1) + 1
        p_start = date(today.year, q_start_month, 1)
        if quarter == 4:
            p_end = date(today.year, 12, 31)
        else:
            p_end = date(today.year, q_start_month + 3, 1) - timedelta(days=1)

        if quarter == 1:
            prev_start = date(today.year - 1, 10, 1)
            prev_end = date(today.year - 1, 12, 31)
        else:
            prev_q_start_month = 3 * (quarter - 2) + 1
            prev_start = date(today.year, prev_q_start_month, 1)
            prev_end = date(today.year, prev_q_start_month + 3, 1) - timedelta(days=1)
        return p_start, p_end, prev_start, prev_end, "quarter"

    elif range_lower == "year":
        p_start = date(today.year, 1, 1)
        p_end = date(today.year, 12, 31)
        prev_start = date(today.year - 1, 1, 1)
        prev_end = date(today.year - 1, 12, 31)
        return p_start, p_end, prev_start, prev_end, "year"

    else:  # default 'month'
        p_start = date(today.year, today.month, 1)
        if today.month == 12:
            p_end = date(today.year, 12, 31)
        else:
            p_end = date(today.year, today.month + 1, 1) - timedelta(days=1)

        if today.month == 1:
            prev_start = date(today.year - 1, 12, 1)
            prev_end = date(today.year - 1, 12, 31)
        else:
            prev_start = date(today.year, today.month - 1, 1)
            prev_end = date(today.year, today.month, 1) - timedelta(days=1)
        return p_start, p_end, prev_start, prev_end, "month"


# ─────────────────────────────────────────────────────────────────────────────
# 1. Total Net Revenue (Invoice-Based)
# ─────────────────────────────────────────────────────────────────────────────

def calculate_invoice_net_revenue(
    db: Session,
    start_date: date,
    end_date: date,
) -> Tuple[Decimal, Decimal, Decimal, int]:
    """
    Computes Net Revenue = Total Eligible Issued Invoices − Approved Returns/Credits
    Strict rules:
    - Include only valid issued invoices: status in ('issued', 'partially_credited', 'fully_credited', 'partially_paid', 'fully_paid')
    - Exclude 'draft', 'rejected', and 'voided' invoices.
    - Returns/credits are attributed to the invoice issue date.
    - Strict Decimal arithmetic; no silent zero-clamping.
    Returns: (net_revenue, gross_invoiced, total_credited, count)
    """
    query = (
        select(
            func.coalesce(func.sum(Invoice.total_amount), Decimal("0.00")).label("gross_invoiced"),
            func.coalesce(func.sum(Invoice.credited_amount), Decimal("0.00")).label("total_credited"),
            func.count(Invoice.id).label("invoice_count"),
        )
        .where(
            and_(
                Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES),
                Invoice.issue_date >= start_date,
                Invoice.issue_date <= end_date,
            )
        )
    )

    row = db.execute(query).one()
    gross_invoiced = Decimal(str(row.gross_invoiced or "0.00"))
    total_credited = Decimal(str(row.total_credited or "0.00"))
    count = int(row.invoice_count or 0)

    # Financial Integrity Guard:
    if total_credited > gross_invoiced:
        logger.error(
            "Financial Integrity Violation: Total credited amount %s exceeds gross invoiced %s in period %s to %s",
            total_credited, gross_invoiced, start_date, end_date,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Financial integrity error: approved credits exceed gross issued invoices.",
        )

    net_revenue = gross_invoiced - total_credited
    if net_revenue < Decimal("0.00"):
        logger.error("Financial Integrity Violation: Net revenue cannot be negative: %s", net_revenue)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Financial integrity error: negative net revenue calculated.",
        )

    return net_revenue, gross_invoiced, total_credited, count


# ─────────────────────────────────────────────────────────────────────────────
# 2. Sell-Out KPI (Secondary Sales Net of Returns)
# ─────────────────────────────────────────────────────────────────────────────

def calculate_sell_out_kpi(
    db: Session,
    start_date: date,
    end_date: date,
) -> Tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    """
    Computes distributor secondary sales from SellOutTransaction and SellOutLine:
    - Gross sales: transaction_type == 'sale'
    - Deduct approved returns: transaction_type == 'return'
    - Exclude invalid/cancelled/other transactions.
    Returns: (net_egp, gross_egp, returned_egp, net_qty, gross_qty, returned_qty)
    """
    query = (
        select(
            SellOutTransaction.transaction_type,
            func.coalesce(
                func.sum(SellOutLine.total_value_egp),
                Decimal("0.00"),
            ).label("total_val"),
            func.coalesce(func.sum(SellOutLine.quantity), Decimal("0.00")).label("total_qty"),
        )
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .where(
            and_(
                SellOutTransaction.transaction_type.in_(["sale", "return"]),
                SellOutTransaction.sale_date >= start_date,
                SellOutTransaction.sale_date <= end_date,
            )
        )
        .group_by(SellOutTransaction.transaction_type)
    )

    rows = db.execute(query).all()
    gross_egp = Decimal("0.00")
    returned_egp = Decimal("0.00")
    gross_qty = Decimal("0.00")
    returned_qty = Decimal("0.00")

    for ttype, val, qty in rows:
        v = Decimal(str(val or "0.00"))
        q = Decimal(str(qty or "0.00"))
        if ttype == "sale":
            gross_egp += v
            gross_qty += q
        elif ttype == "return":
            returned_egp += v
            returned_qty += q

    net_egp = gross_egp - returned_egp
    net_qty = gross_qty - returned_qty

    return net_egp, gross_egp, returned_egp, net_qty, gross_qty, returned_qty


# ─────────────────────────────────────────────────────────────────────────────
# 3. Doctor Visit Frequency (Replaces Doctor Class Coverage)
# ─────────────────────────────────────────────────────────────────────────────

def calculate_doctor_visit_frequency(
    db: Session,
    start_date: date,
    end_date: date,
) -> AdminDashboardDoctorFrequency:
    """
    Measures field-force visit frequency across target physicians (HCPs):
    - Completed visits only (Visit.status == 'completed').
    - Excludes scheduled, cancelled, or missed visits.
    - Handles 0 visits gracefully (no division by zero).
    - Categorizes doctors into frequency buckets:
      1 visit, 2 visits, 3-4 visits, 5+ visits.
    """
    visit_date_col = func.cast(func.coalesce(Visit.actual_date, Visit.planned_date), Date)

    query = (
        select(
            Visit.hcp_id,
            func.count(Visit.id).label("visit_count"),
        )
        .where(
            and_(
                Visit.status == "completed",
                Visit.hcp_id.isnot(None),
                visit_date_col >= start_date,
                visit_date_col <= end_date,
            )
        )
        .group_by(Visit.hcp_id)
    )

    rows = db.execute(query).all()

    distinct_doctors = len(rows)
    total_completed_visits = sum(int(r.visit_count) for r in rows)

    if distinct_doctors > 0:
        avg_frequency = round(total_completed_visits / distinct_doctors, 2)
    else:
        avg_frequency = 0.0

    bucket_1 = 0
    bucket_2 = 0
    bucket_3_4 = 0
    bucket_5_plus = 0

    for r in rows:
        c = int(r.visit_count)
        if c == 1:
            bucket_1 += 1
        elif c == 2:
            bucket_2 += 1
        elif 3 <= c <= 4:
            bucket_3_4 += 1
        elif c >= 5:
            bucket_5_plus += 1

    def _pct(count: int) -> float:
        if distinct_doctors == 0:
            return 0.0
        return round((count / distinct_doctors) * 100.0, 1)

    buckets = [
        DoctorVisitFrequencyBucket(
            bucket_label="1 visit",
            bucket_label_ar="زيارة واحدة",
            doctor_count=bucket_1,
            percentage=_pct(bucket_1),
        ),
        DoctorVisitFrequencyBucket(
            bucket_label="2 visits",
            bucket_label_ar="زيارتان",
            doctor_count=bucket_2,
            percentage=_pct(bucket_2),
        ),
        DoctorVisitFrequencyBucket(
            bucket_label="3–4 visits",
            bucket_label_ar="3 إلى 4 زيارات",
            doctor_count=bucket_3_4,
            percentage=_pct(bucket_3_4),
        ),
        DoctorVisitFrequencyBucket(
            bucket_label="5+ visits",
            bucket_label_ar="5 زيارات فأكثر",
            doctor_count=bucket_5_plus,
            percentage=_pct(bucket_5_plus),
        ),
    ]

    return AdminDashboardDoctorFrequency(
        total_completed_doctor_visits=total_completed_visits,
        distinct_doctors_visited=distinct_doctors,
        average_visits_per_doctor=avg_frequency,
        buckets=buckets,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. Product Commercial Performance Matrix
# ─────────────────────────────────────────────────────────────────────────────

def get_product_commercial_matrix(
    db: Session,
    start_date: date,
    end_date: date,
) -> List[AdminDashboardProductPerformance]:
    """
    Computes commercial performance broken down by Product/Drug:
    - Products grouped/associated with Business Units (ProductCategory).
    - Sell-in delivered quantity and value.
    - Sell-out net quantity and value.
    - Attributable invoice-based net revenue (line_total - credited_amount).
    - Target vs Actual where product-level targets exist (Target.product_id == Product.id).
    """
    # 1. Fetch active products with categories
    prod_q = (
        select(
            Product.id,
            Product.code,
            Product.name,
            Product.name_ar,
            Product.dosage_form,
            Product.strength,
            func.coalesce(ProductCategory.name, "General").label("bu_name"),
            ProductCategory.name_ar.label("bu_name_ar"),
        )
        .outerjoin(ProductCategory, ProductCategory.id == Product.category_id)
        .where(Product.is_active.is_(True))
        .order_by(ProductCategory.name.asc().nulls_last(), Product.name.asc())
    )
    products = db.execute(prod_q).all()
    if not products:
        return []

    prod_ids = [p.id for p in products]

    # 2. Sell-In & Attributable Net Invoiced Revenue (Source of Truth: eligible issued invoice lines net of credits)
    inv_line_q = (
        select(
            InvoiceLine.product_id,
            func.coalesce(
                func.sum(func.coalesce(InvoiceLine.invoiced_quantity, Decimal("0.00")) - func.coalesce(InvoiceLine.credited_quantity, Decimal("0.00"))),
                Decimal("0.00"),
            ).label("net_qty"),
            func.coalesce(
                func.sum(func.coalesce(InvoiceLine.line_total, Decimal("0.00")) - func.coalesce(InvoiceLine.credited_amount, Decimal("0.00"))),
                Decimal("0.00"),
            ).label("net_val"),
        )
        .select_from(InvoiceLine)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            and_(
                Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES),
                Invoice.issue_date >= start_date,
                Invoice.issue_date <= end_date,
            )
        )
        .group_by(InvoiceLine.product_id)
    )
    si_rows: Dict[Optional[uuid.UUID], Tuple[Decimal, Decimal]] = {}
    inv_rows: Dict[Optional[uuid.UUID], Decimal] = {}
    for r in db.execute(inv_line_q).all():
        qty_val = Decimal(str(r.net_qty or "0.00"))
        net_val = Decimal(str(r.net_val or "0.00"))
        si_rows[r.product_id] = (qty_val, net_val)
        inv_rows[r.product_id] = net_val

    # 3. Sell-Out secondary sales in period
    so_q = (
        select(
            SellOutLine.product_id,
            SellOutTransaction.transaction_type,
            func.coalesce(func.sum(SellOutLine.quantity), Decimal("0.00")).label("qty"),
            func.coalesce(
                func.sum(SellOutLine.total_value_egp),
                Decimal("0.00"),
            ).label("val"),
        )
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .where(
            and_(
                SellOutTransaction.transaction_type.in_(["sale", "return"]),
                SellOutTransaction.sale_date >= start_date,
                SellOutTransaction.sale_date <= end_date,
                SellOutLine.product_id.in_(prod_ids),
            )
        )
        .group_by(SellOutLine.product_id, SellOutTransaction.transaction_type)
    )
    so_data: Dict[uuid.UUID, Dict[str, Decimal]] = {}
    for pid, ttype, qty, val in db.execute(so_q).all():
        if pid not in so_data:
            so_data[pid] = {"net_qty": Decimal("0.00"), "net_val": Decimal("0.00")}
        q = Decimal(str(qty))
        v = Decimal(str(val))
        if ttype == "sale":
            so_data[pid]["net_qty"] += q
            so_data[pid]["net_val"] += v
        elif ttype == "return":
            so_data[pid]["net_qty"] -= q
            so_data[pid]["net_val"] -= v

    # 5. Product-level Targets (strictly company-wide: scope_type == 'company' and Target.product_id == Product.id)
    target_q = (
        select(Target)
        .where(
            and_(
                Target.scope_type == "company",
                Target.product_id.in_(prod_ids),
                Target.status == "active",
                Target.period_start <= end_date,
                Target.period_end >= start_date,
            )
        )
        .order_by(Target.period_start.desc(), Target.created_at.desc())
    )
    product_targets: Dict[uuid.UUID, Target] = {}
    for tgt in db.execute(target_q).scalars().all():
        if tgt.product_id and tgt.product_id not in product_targets:
            product_targets[tgt.product_id] = tgt

    results: List[AdminDashboardProductPerformance] = []
    for p in products:
        pid = p.id
        si_qty, si_val = si_rows.get(pid, (Decimal("0.00"), Decimal("0.00")))
        so = so_data.get(pid, {"net_qty": Decimal("0.00"), "net_val": Decimal("0.00")})
        net_rev = inv_rows.get(pid, Decimal("0.00"))

        tgt = product_targets.get(pid)
        target_val = None
        target_type = None
        achieve_pct = None

        if tgt:
            target_val = float(tgt.target_value)
            target_type = tgt.target_type
            _, pct, _, _, _ = compute_achievement(db, tgt)
            achieve_pct = float(pct)

        results.append(
            AdminDashboardProductPerformance(
                product_id=str(pid),
                product_code=p.code,
                product_name=p.name,
                product_name_ar=p.name_ar,
                business_unit=p.bu_name,
                business_unit_ar=p.bu_name_ar,
                dosage_form=p.dosage_form,
                strength=p.strength,
                sell_in_quantity=float(si_qty),
                sell_in_value_egp=float(si_val),
                sell_out_quantity=float(so["net_qty"]),
                sell_out_value_egp=float(so["net_val"]),
                net_invoice_revenue_egp=float(net_rev),
                target_value=target_val,
                target_type=target_type,
                achievement_pct=achieve_pct,
            )
        )

    # Include any unmapped invoice lines (product_id IS NULL) or issued invoices missing line items
    # so matrix totals always reconcile 100% with calculate_invoice_net_revenue for the same period.
    period_net_rev, _, _, _ = calculate_invoice_net_revenue(db, start_date, end_date)
    sum_all_line_rev = sum(inv_rows.values(), Decimal("0.00"))
    unattributed_header_diff = period_net_rev - sum_all_line_rev
    unmapped_line_val = inv_rows.get(None, Decimal("0.00"))
    unmapped_line_qty = si_rows[None][0] if None in si_rows else Decimal("0.00")
    total_unmapped_rev = unmapped_line_val + unattributed_header_diff

    if total_unmapped_rev != Decimal("0.00") or unmapped_line_qty != Decimal("0.00"):
        results.append(
            AdminDashboardProductPerformance(
                product_id="00000000-0000-0000-0000-000000000000",
                product_code="UNMAPPED",
                product_name="Unmapped / Header-Only Invoice Revenue",
                product_name_ar="إيرادات فواتير غير مربوطة بصنف",
                business_unit="General",
                business_unit_ar="عام",
                dosage_form=None,
                strength=None,
                sell_in_quantity=float(unmapped_line_qty),
                sell_in_value_egp=float(total_unmapped_rev),
                sell_out_quantity=0.0,
                sell_out_value_egp=0.0,
                net_invoice_revenue_egp=float(total_unmapped_rev),
                target_value=None,
                target_type=None,
                achievement_pct=None,
            )
        )

    return results


def get_bum_product_commercial_matrix(
    db: Session,
    start_date: date,
    end_date: date,
    bum_user: User,
) -> List[AdminDashboardProductPerformance]:
    """
    Regional Manager (BUM) scoped Product Commercial Performance Matrix.
    - Sell-In / Net Revenue / Sell-Out are restricted to the BUM's scoped team.
    - Targets are strictly restricted to the BUM's own scope (`scope_type='bum'` with
      `scope_id == str(bum_user.id)` or `scope_type='territory'` for territories managed by `bum_user`).
    - Never returns company-wide targets or other regions' targets.
    """
    from sqlalchemy import or_
    from app.models.territory import Territory, UserTerritoryAssignment
    from app.services.org_scope import get_scoped_rep_ids

    scoped_reps = get_scoped_rep_ids(db, bum_user, include_inactive=True) or set()
    team_ids = list(scoped_reps | {bum_user.id})

    # Territories assigned to this BUM
    direct_terr = db.execute(
        select(Territory.id).where(Territory.primary_manager_id == bum_user.id)
    ).scalars().all()
    assigned_terr = db.execute(
        select(UserTerritoryAssignment.territory_id).where(
            UserTerritoryAssignment.user_id == bum_user.id,
            UserTerritoryAssignment.is_active.is_(True),
        )
    ).scalars().all()
    bum_territory_strs = [str(tid) for tid in (set(direct_terr) | set(assigned_terr))]

    prod_q = (
        select(
            Product.id,
            Product.code,
            Product.name,
            Product.name_ar,
            Product.dosage_form,
            Product.strength,
            func.coalesce(ProductCategory.name, "General").label("bu_name"),
            ProductCategory.name_ar.label("bu_name_ar"),
        )
        .outerjoin(ProductCategory, ProductCategory.id == Product.category_id)
        .where(Product.is_active.is_(True))
        .order_by(ProductCategory.name.asc().nulls_last(), Product.name.asc())
    )
    products = db.execute(prod_q).all()
    if not products:
        return []

    prod_ids = [p.id for p in products]

    # Scoped Sell-In & Net Revenue
    inv_line_q = (
        select(
            InvoiceLine.product_id,
            func.coalesce(
                func.sum(func.coalesce(InvoiceLine.invoiced_quantity, Decimal("0.00")) - func.coalesce(InvoiceLine.credited_quantity, Decimal("0.00"))),
                Decimal("0.00"),
            ).label("net_qty"),
            func.coalesce(
                func.sum(func.coalesce(InvoiceLine.line_total, Decimal("0.00")) - func.coalesce(InvoiceLine.credited_amount, Decimal("0.00"))),
                Decimal("0.00"),
            ).label("net_val"),
        )
        .select_from(InvoiceLine)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            and_(
                Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES),
                Invoice.issue_date >= start_date,
                Invoice.issue_date <= end_date,
                or_(Invoice.employee_id.in_(team_ids), Invoice.created_by_id.in_(team_ids)),
            )
        )
        .group_by(InvoiceLine.product_id)
    )
    si_rows: Dict[Optional[uuid.UUID], Tuple[Decimal, Decimal]] = {}
    inv_rows: Dict[Optional[uuid.UUID], Decimal] = {}
    for r in db.execute(inv_line_q).all():
        qty_val = Decimal(str(r.net_qty or "0.00"))
        net_val = Decimal(str(r.net_val or "0.00"))
        si_rows[r.product_id] = (qty_val, net_val)
        inv_rows[r.product_id] = net_val

    # Scoped Sell-Out
    so_q = (
        select(
            SellOutLine.product_id,
            SellOutTransaction.transaction_type,
            func.coalesce(func.sum(SellOutLine.quantity), Decimal("0.00")).label("qty"),
            func.coalesce(func.sum(SellOutLine.total_value_egp), Decimal("0.00")).label("val"),
        )
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .where(
            and_(
                SellOutTransaction.transaction_type.in_(["sale", "return"]),
                SellOutTransaction.sale_date >= start_date,
                SellOutTransaction.sale_date <= end_date,
                SellOutLine.product_id.in_(prod_ids),
                SellOutTransaction.rep_id.in_(team_ids),
            )
        )
        .group_by(SellOutLine.product_id, SellOutTransaction.transaction_type)
    )
    so_data: Dict[uuid.UUID, Dict[str, Decimal]] = {}
    for pid, ttype, qty, val in db.execute(so_q).all():
        if pid not in so_data:
            so_data[pid] = {"net_qty": Decimal("0.00"), "net_val": Decimal("0.00")}
        q = Decimal(str(qty))
        v = Decimal(str(val))
        if ttype == "sale":
            so_data[pid]["net_qty"] += q
            so_data[pid]["net_val"] += v
        elif ttype == "return":
            so_data[pid]["net_qty"] -= q
            so_data[pid]["net_val"] -= v

    # Scoped Product-level Targets (BUM's own scope or BUM's assigned territories ONLY)
    scope_conditions = [
        and_(Target.scope_type == "bum", Target.scope_id == str(bum_user.id)),
    ]
    if bum_territory_strs:
        scope_conditions.append(
            and_(Target.scope_type == "territory", Target.scope_id.in_(bum_territory_strs))
        )

    target_q = (
        select(Target)
        .where(
            and_(
                or_(*scope_conditions),
                Target.product_id.in_(prod_ids),
                Target.status == "active",
                Target.period_start <= end_date,
                Target.period_end >= start_date,
            )
        )
        .order_by(Target.period_start.desc(), Target.created_at.desc())
    )
    product_targets: Dict[uuid.UUID, Target] = {}
    for tgt in db.execute(target_q).scalars().all():
        if tgt.product_id and tgt.product_id not in product_targets:
            product_targets[tgt.product_id] = tgt

    results: List[AdminDashboardProductPerformance] = []
    for p in products:
        pid = p.id
        si_qty, si_val = si_rows.get(pid, (Decimal("0.00"), Decimal("0.00")))
        so = so_data.get(pid, {"net_qty": Decimal("0.00"), "net_val": Decimal("0.00")})
        net_rev = inv_rows.get(pid, Decimal("0.00"))

        tgt = product_targets.get(pid)
        target_val = None
        target_type = None
        achieve_pct = None
        if tgt:
            target_val = float(tgt.target_value)
            target_type = tgt.target_type
            _, pct, _, _, _ = compute_achievement(db, tgt)
            achieve_pct = float(pct)

        results.append(
            AdminDashboardProductPerformance(
                product_id=str(pid),
                product_code=p.code,
                product_name=p.name,
                product_name_ar=p.name_ar,
                business_unit=p.bu_name,
                business_unit_ar=p.bu_name_ar,
                dosage_form=p.dosage_form,
                strength=p.strength,
                sell_in_quantity=float(si_qty),
                sell_in_value_egp=float(si_val),
                sell_out_quantity=float(so["net_qty"]),
                sell_out_value_egp=float(so["net_val"]),
                net_invoice_revenue_egp=float(net_rev),
                target_value=target_val,
                target_type=target_type,
                achievement_pct=achieve_pct,
            )
        )

    return results


# ─────────────────────────────────────────────────────────────────────────────
# 5. Supporting Metrics & Action Center
# ─────────────────────────────────────────────────────────────────────────────

def get_cash_collection_kpi(
    db: Session,
    start_date: date,
    end_date: date,
    prev_start: date,
    prev_end: date,
) -> AdminDashboardCashCollectionKPI:
    today = date.today()

    # Confirmed cash receipts in period
    coll_q = select(func.coalesce(func.sum(CashReceipt.amount), Decimal("0.00"))).where(
        and_(
            CashReceipt.status == "confirmed",
            CashReceipt.receipt_date >= start_date,
            CashReceipt.receipt_date <= end_date,
        )
    )
    total_coll = Decimal(str(db.execute(coll_q).scalar() or "0.00"))

    # Confirmed cash receipts in previous period
    prev_coll_q = select(func.coalesce(func.sum(CashReceipt.amount), Decimal("0.00"))).where(
        and_(
            CashReceipt.status == "confirmed",
            CashReceipt.receipt_date >= prev_start,
            CashReceipt.receipt_date <= prev_end,
        )
    )
    prev_coll = Decimal(str(db.execute(prev_coll_q).scalar() or "0.00"))

    # Overdue receivables on active invoices (using authoritative effective_due_date)
    from app.services.financial_reconciliation_service import FinancialReconciliationService

    open_invs_q = select(Invoice).where(
        and_(
            Invoice.status.in_(["issued", "partially_credited", "partially_paid"]),
            Invoice.remaining_receivable > Decimal("0.00"),
        )
    )
    overdue = sum(
        (
            inv.remaining_receivable
            for inv in db.execute(open_invs_q).scalars().all()
            if (eff_due := FinancialReconciliationService.effective_due_date(inv)) and eff_due < today
        ),
        Decimal("0.00"),
    )

    growth = None
    if prev_coll > Decimal("0.00"):
        growth = round(float((total_coll - prev_coll) / prev_coll * 100), 1)

    return AdminDashboardCashCollectionKPI(
        total_collected_egp=float(total_coll),
        total_overdue_egp=float(overdue),
        previous_period_collected_egp=float(prev_coll),
        growth_pct=growth,
    )


def get_action_center_counts(db: Session) -> AdminDashboardActionCenter:
    today = date.today()

    # Pending user registrations
    pending_users = db.execute(
        select(func.count(User.id)).where(User.approval_status == "pending")
    ).scalar() or 0

    # Visit plans awaiting manager approval
    from app.models.visit_plan import VisitPlan
    pending_plans = db.execute(
        select(func.count(VisitPlan.id)).where(VisitPlan.status == "pending")
    ).scalar() or 0

    # Expiring batches in next 90 days with active stock
    cutoff_90 = today + timedelta(days=90)
    expiring_batches = db.execute(
        select(func.count(func.distinct(Batch.id)))
        .select_from(Batch)
        .join(StockBalance, StockBalance.batch_id == Batch.id)
        .where(
            and_(
                Batch.expiry_date >= today,
                Batch.expiry_date <= cutoff_90,
                StockBalance.quantity > Decimal("0.00"),
            )
        )
    ).scalar() or 0

    return AdminDashboardActionCenter(
        pending_users_count=int(pending_users),
        pending_plans_count=int(pending_plans),
        expiring_batches_count=int(expiring_batches),
    )


def get_revenue_pacing_trend(
    db: Session,
) -> List[AdminDashboardPacingTrendPoint]:
    """Generates monthly net invoice revenue data points for the last 6 months."""
    today = date.today()
    points: List[AdminDashboardPacingTrendPoint] = []

    # Last 6 months backwards
    for i in range(5, -1, -1):
        # Calculate month i months ago
        m = today.month - i
        y = today.year
        while m <= 0:
            m += 12
            y -= 1

        m_start = date(y, m, 1)
        if m == 12:
            m_end = date(y, 12, 31)
        else:
            m_end = date(y, m + 1, 1) - timedelta(days=1)

        net_rev, _, _, _ = calculate_invoice_net_revenue(db, m_start, m_end)
        label = m_start.strftime("%b %Y")
        points.append(AdminDashboardPacingTrendPoint(label=label, revenue_egp=float(net_rev)))

    return points


def get_top_reps_leaderboard(
    db: Session,
    start_date: date,
    end_date: date,
    limit: int = 5,
) -> List[AdminDashboardTopRep]:
    """Top field representatives by eligible net issued invoice sales in the period."""
    net_sales_expr = func.coalesce(
        func.sum(Invoice.total_amount - Invoice.credited_amount),
        Decimal("0.00"),
    )
    q = (
        select(
            User.id,
            User.full_name,
            net_sales_expr.label("total_sales"),
        )
        .select_from(Invoice)
        .join(User, User.id == Invoice.employee_id)
        .where(
            and_(
                User.role == "rep",
                User.is_active.is_(True),
                Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES),
                Invoice.issue_date >= start_date,
                Invoice.issue_date <= end_date,
            )
        )
        .group_by(User.id, User.full_name)
        .order_by(net_sales_expr.desc())
        .limit(limit)
    )

    rows = db.execute(q).all()
    reps: List[AdminDashboardTopRep] = []
    for r in rows:
        val = Decimal(str(r.total_sales or "0.00"))
        tgt = db.execute(
            select(Target)
            .where(
                and_(
                    Target.scope_type == "rep",
                    Target.scope_id == str(r.id),
                    Target.target_type == "sales_value",
                    Target.status == "active",
                    Target.period_start <= end_date,
                    Target.period_end >= start_date,
                )
            )
            .order_by(Target.period_start.desc())
        ).scalars().first()

        achieve: Optional[float] = None
        if tgt and tgt.target_value and Decimal(str(tgt.target_value)) > Decimal("0.00"):
            achieve = round(float(val / Decimal(str(tgt.target_value)) * 100), 1)

        reps.append(
            AdminDashboardTopRep(
                id=str(r.id),
                name=r.full_name,
                achievement_pct=achieve,
                sales_egp=float(val),
            )
        )

    return reps


def get_recent_activities(db: Session) -> List[AdminDashboardRecentActivity]:
    """Real recent operational activities: latest issued invoices and completed visits."""
    activities: List[AdminDashboardRecentActivity] = []

    from app.models.hco import HCO

    # Latest 3 eligible invoices
    invs = (
        db.execute(
            select(
                Invoice,
                Distributor.name.label("dist_name"),
                HCO.name.label("hco_name"),
                User.full_name.label("creator_name"),
            )
            .outerjoin(Distributor, Distributor.id == Invoice.distributor_id)
            .outerjoin(HCO, HCO.id == Invoice.hco_id)
            .join(User, User.id == Invoice.created_by_id)
            .where(Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES))
            .order_by(Invoice.issue_date.desc(), Invoice.created_at.desc())
            .limit(3)
        )
        .all()
    )
    for inv, dist_name, hco_name, creator in invs:
        if dist_name:
            cp_detail = f"Distributor: {dist_name}"
        elif hco_name:
            cp_detail = f"HCO: {hco_name}"
        elif inv.customer_name:
            cp_detail = f"Customer: {inv.customer_name}"
        else:
            cp_detail = "Customer: N/A"
        activities.append(
            AdminDashboardRecentActivity(
                id=f"inv-{inv.id}",
                entity_id=str(inv.id),
                activity_type="invoice",
                title=f"Sales Invoice Issued: {inv.invoice_number}",
                title_ar=f"فاتورة مبيعات معتمدة: {inv.invoice_number}",
                timestamp=str(inv.issue_date),
                actor=creator or "Admin",
                badge_text=f"{float(inv.total_amount):,.0f} EGP",
                badge_variant="blue",
                detail=cp_detail,
            )
        )

    # Latest 2 completed visits
    visits = (
        db.execute(
            select(Visit, User.full_name.label("rep_name"))
            .join(User, User.id == Visit.rep_id)
            .where(Visit.status == "completed")
            .order_by(Visit.actual_date.desc().nulls_last(), Visit.planned_date.desc())
            .limit(2)
        )
        .all()
    )
    for v, rep_name in visits:
        v_date = v.actual_date or v.planned_date
        ts = v_date.strftime("%Y-%m-%d") if v_date else "Recent"
        activities.append(
            AdminDashboardRecentActivity(
                id=f"visit-{v.id}",
                entity_id=str(v.id),
                activity_type="visit",
                title=f"Field Visit Completed: {v.visit_code}",
                title_ar=f"زيارة طبية مكتملة: {v.visit_code}",
                timestamp=ts,
                actor=rep_name or "Medical Rep",
                badge_text="Completed",
                badge_variant="green",
                detail=v.outcome or v.notes or "Doctor detailing completed",
            )
        )

    return activities


# ─────────────────────────────────────────────────────────────────────────────
# Master Aggregator: get_admin_dashboard_metrics
# ─────────────────────────────────────────────────────────────────────────────

def get_admin_dashboard_metrics(
    db: Session,
    date_range: str = "month",
    start_date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
) -> AdminDashboardResponse:
    """
    Authoritative handler returning all data needed for the updated Admin Dashboard:
    - Net Revenue (Eligible Invoices minus Approved Returns/Credits)
    - Sell-out KPI Card
    - Doctor Visit Frequency (replaces class coverage)
    - Product Commercial Performance Matrix (replaces BU matrix)
    - Cash Collections, Action Center, Trends, Leaderboard, Activities
    """
    p_start, p_end, prev_start, prev_end, range_type = resolve_dashboard_period(
        date_range, start_date_str, end_date_str
    )

    # 1. Total Net Revenue
    net_rev, gross_inv, total_cred, inv_count = calculate_invoice_net_revenue(db, p_start, p_end)
    prev_net_rev, _, _, _ = calculate_invoice_net_revenue(db, prev_start, prev_end)
    rev_growth = None
    if prev_net_rev > Decimal("0.00"):
        rev_growth = round(float((net_rev - prev_net_rev) / prev_net_rev * 100), 1)
    elif net_rev == Decimal("0.00"):
        rev_growth = 0.0

    revenue_kpi = AdminDashboardRevenueKPI(
        net_revenue_egp=float(net_rev),
        gross_invoiced_egp=float(gross_inv),
        credited_amount_egp=float(total_cred),
        eligible_invoices_count=inv_count,
        previous_period_net_revenue_egp=float(prev_net_rev),
        growth_pct=rev_growth,
        currency="EGP",
        calculation_policy="Net Revenue = Total Eligible Issued Invoices − Approved Returns/Credits",
    )

    # 2. Sell-Out KPI
    so_net_val, so_gross_val, so_ret_val, so_net_q, so_gross_q, so_ret_q = calculate_sell_out_kpi(
        db, p_start, p_end
    )
    prev_so_net_val, _, _, _, _, _ = calculate_sell_out_kpi(db, prev_start, prev_end)
    so_growth = None
    if prev_so_net_val > Decimal("0.00"):
        so_growth = round(float((so_net_val - prev_so_net_val) / prev_so_net_val * 100), 1)
    elif so_net_val == Decimal("0.00"):
        so_growth = 0.0

    sell_out_kpi = AdminDashboardSellOutKPI(
        net_sell_out_egp=float(so_net_val),
        gross_sell_out_egp=float(so_gross_val),
        returned_sell_out_egp=float(so_ret_val),
        net_sold_quantity=float(so_net_q),
        gross_sold_quantity=float(so_gross_q),
        returned_quantity=float(so_ret_q),
        previous_period_net_sell_out_egp=float(prev_so_net_val),
        growth_pct=so_growth,
        currency="EGP",
    )

    # 3. Doctor Visit Frequency
    doctor_frequency = calculate_doctor_visit_frequency(db, p_start, p_end)

    # 4. Product Commercial Performance Matrix
    product_performance = get_product_commercial_matrix(db, p_start, p_end)

    # 5. Supporting Metrics
    cash_collection = get_cash_collection_kpi(db, p_start, p_end, prev_start, prev_end)
    action_center = get_action_center_counts(db)
    pacing_trend = get_revenue_pacing_trend(db)
    top_reps = get_top_reps_leaderboard(db, p_start, p_end)
    recent_acts = get_recent_activities(db)

    # Enterprise Target Quota: strictly company-level sales_value targets overlapping the selected period
    company_target_q = (
        select(Target)
        .where(
            and_(
                Target.scope_type == "company",
                Target.product_id.is_(None),
                Target.target_type == "sales_value",
                Target.status == "active",
                Target.period_start <= p_end,
                Target.period_end >= p_start,
            )
        )
        .order_by(Target.period_start.desc(), Target.created_at.desc())
    )
    comp_tgt = db.execute(company_target_q).scalars().first()
    active_reps_cnt = db.execute(
        select(func.count(User.id)).where(and_(User.role == "rep", User.is_active.is_(True)))
    ).scalar() or 0

    if comp_tgt:
        tgt_amount = float(comp_tgt.target_value)
        quota_pct = round((float(net_rev) / tgt_amount * 100), 1) if tgt_amount > 0 else 0.0
    else:
        tgt_amount = None
        quota_pct = None

    enterprise_quota = {
        "target_amount_egp": tgt_amount,
        "achieved_amount_egp": float(net_rev),
        "achievement_pct": quota_pct,
        "target_configured": tgt_amount is not None,
        "active_reps_count": int(active_reps_cnt),
        "is_on_track": quota_pct >= 80.0 if quota_pct is not None else None,
    }

    return AdminDashboardResponse(
        date_range_type=range_type,
        period_start=str(p_start),
        period_end=str(p_end),
        previous_period_start=str(prev_start),
        previous_period_end=str(prev_end),
        revenue=revenue_kpi,
        sell_out=sell_out_kpi,
        cash_collection=cash_collection,
        enterprise_quota=enterprise_quota,
        doctor_frequency=doctor_frequency,
        product_performance=product_performance,
        top_reps=top_reps,
        action_center=action_center,
        pacing_trend=pacing_trend,
        recent_activities=recent_acts,
    )

"""
Phase 2I — Targets & Performance Management Service

Achievement formulas (all date-range-inclusive on period_start..period_end):

sales_value:
  SUM(siol.unit_price * sidl.delivered_quantity)
  FROM sell_in_dispatch_lines sidl
  JOIN sell_in_order_lines siol ON siol.id = sidl.order_line_id
  JOIN sell_in_dispatches sid ON sid.id = sidl.dispatch_id
  JOIN sell_in_orders sio ON sio.id = sid.order_id
  WHERE sid.status IN ('delivered','partially_delivered')
    AND sid.dispatch_date BETWEEN period_start AND period_end
    [AND sio.rep_id = scope_id | territory_id | distributor_id | IN team_rep_ids]
    [AND siol.product_id = product_id]

sales_quantity:
  SUM(sidl.delivered_quantity) — same joins/filters, base units

sellout_quantity:
  SUM(sol.quantity) — net of returns
  FROM sell_out_lines sol
  JOIN sell_out_transactions sot ON sot.id = sol.transaction_id
  WHERE sot.transaction_type = 'sale'
    AND sot.sale_date BETWEEN period_start AND period_end
    [AND sot.rep_id | territory_id | distributor_id | IN team_rep_ids]
    [AND sol.product_id = product_id]
  MINUS
  SUM(sol.returned_quantity or matching return lines)

visit_count:
  COUNT(v.id)
  FROM visits v
  WHERE v.status = 'completed'
    AND v.actual_date BETWEEN period_start AND period_end
    [AND v.rep_id = scope_id | IN team_rep_ids]

sample_quantity:
  SUM(st.quantity)   -- base units
  FROM sample_transactions st
  JOIN visits v ON v.id = st.visit_id
  WHERE st.is_reversed = FALSE
    AND v.actual_date BETWEEN period_start AND period_end
    [AND v.rep_id = scope_id | IN team_rep_ids]
    [AND st.product_id = product_id]

collection_value:
  SUM(cra.allocated_amount)
  FROM cash_receipt_allocations cra
  JOIN cash_receipts cr ON cr.id = cra.receipt_id
  JOIN invoices inv ON inv.id = cra.invoice_id
  WHERE cr.status = 'confirmed'
    AND cr.receipt_date BETWEEN period_start AND period_end
    [AND inv.distributor_id = scope_id | IN distributor_ids_for_scope]
"""
from __future__ import annotations

import threading
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

_CAIRO_TZ = ZoneInfo("Africa/Cairo")

_IDEMPOTENCY_LOCK = threading.Lock()
_IDEMPOTENCY_CACHE: Dict[Tuple[str, str], Tuple[uuid.UUID, float]] = {}
_IDEMPOTENCY_TTL_SECONDS = 300.0
_UUID_SCOPE_TYPES = {"rep", "flm_team", "bum", "territory", "distributor"}


def _safe_uuid(value: Optional[str]) -> Optional[uuid.UUID]:
    """Parse a UUID string safely without raising ValueError on legacy/malformed values."""
    if not value:
        return None
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError, AttributeError):
        return None

from sqlalchemy import func, select, and_, or_, text
from sqlalchemy.orm import Session

from app.models.target import Target, TargetAuditLog, TargetManualAchievement
from app.models.user import User
from app.models.sell_in import SellInOrder, SellInOrderLine, SellInDispatch, SellInDispatchLine
from app.models.sell_out import SellOutTransaction, SellOutLine, Distributor
from app.models.visit import Visit, SampleTransaction
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.invoice import Invoice
from app.models.territory import Territory
from app.schemas.target import (
    TargetCreate,
    TargetUpdate,
    TargetResponse,
    TargetListResponse,
    TargetAchievementDetail,
    TargetSummaryResponse,
    RepLeaderboardEntry,
    RepLeaderboardResponse,
)


# ---------------------------------------------------------------------------
# Permission helpers
# ---------------------------------------------------------------------------

def _assert_admin(current_user: User) -> None:
    if current_user.role != "admin":
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Admin access required.")


def _get_subordinate_rep_ids(db: Session, manager_id: uuid.UUID) -> List[uuid.UUID]:
    """Return UUIDs of all reps whose direct manager is manager_id."""
    rows = db.execute(
        select(User.id).where(
            and_(User.manager_id == manager_id, User.role == "rep")
        )
    ).scalars().all()
    return list(rows)


def _resolve_territory_ids(db: Session, territory_id_str: Optional[str]) -> List[uuid.UUID]:
    """Resolve a territory UUID to itself plus all descendant territories (e.g. governorate -> bricks)."""
    tid = _safe_uuid(territory_id_str)
    if not tid:
        return []
    all_terrs = db.scalars(select(Territory)).all()
    children_by_parent: dict[uuid.UUID, List[uuid.UUID]] = {}
    for t in all_terrs:
        if t.parent_id is not None:
            children_by_parent.setdefault(t.parent_id, []).append(t.id)
    result: List[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    stack = [tid]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        result.append(cur)
        stack.extend(children_by_parent.get(cur, []))
    return result


def _resolve_scope_rep_ids(db: Session, target: Target) -> Optional[List[uuid.UUID]]:
    """
    Returns a list of rep UUIDs when the scope can be narrowed to reps.
    Returns None when scope is 'company' (no filter) or non-rep-based scope type
    that is handled differently (territory, distributor).
    """
    st = target.scope_type
    sid = target.scope_id

    if st == "company":
        return None  # global — no rep filter
    if st == "rep":
        uid = _safe_uuid(sid)
        return [uid] if uid else []
    if st == "flm_team":
        uid = _safe_uuid(sid)
        return _get_subordinate_rep_ids(db, uid) if uid else []
    if st == "bum":
        from app.services.org_scope import get_scoped_rep_ids

        uid = _safe_uuid(sid)
        bum_user = db.get(User, uid) if uid else None
        if not bum_user or bum_user.role != "business_unit_manager":
            return []
        return list(get_scoped_rep_ids(db, bum_user, include_inactive=True) or set())
    return None  # territory and distributor handled per-query


# ---------------------------------------------------------------------------
# Scope name resolver
# ---------------------------------------------------------------------------

def _resolve_scope_name(db: Session, scope_type: str, scope_id: Optional[str]) -> Optional[str]:
    if not scope_id:
        return "Company-wide"
    if scope_type == "rep":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        u = db.get(User, uid)
        return u.full_name if u else scope_id
    if scope_type == "territory":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        t = db.get(Territory, uid)
        return t.name if t else scope_id
    if scope_type == "distributor":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        d = db.get(Distributor, uid)
        return d.name if d else scope_id
    if scope_type == "bum":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        u = db.get(User, uid)
        return u.full_name if u else scope_id
    if scope_type == "flm_team":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        u = db.get(User, uid)
        return f"Team of {u.full_name}" if u else scope_id
    return scope_id


# ---------------------------------------------------------------------------
# Achievement calculators
# ---------------------------------------------------------------------------

def _calc_sales_value(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """
    SUM(net invoice value) from confirmed invoices (net of credit notes) in period.
    Eligible statuses: issued, partially_credited, fully_credited, partially_paid, fully_paid.
    scope: rep/territory/distributor/flm_team/business_unit/company
    """
    from app.models.invoice import Invoice, InvoiceLine
    from app.models.hco import HCO

    ELIGIBLE = ("issued", "partially_credited", "fully_credited", "partially_paid", "fully_paid")
    p_start_date = target.period_start.astimezone(_CAIRO_TZ).date()
    p_end_date = target.period_end.astimezone(_CAIRO_TZ).date()
    rep_ids = _resolve_scope_rep_ids(db, target)

    if target.product_id:
        q = (
            select(
                func.coalesce(
                    func.sum(InvoiceLine.line_total - InvoiceLine.credited_amount),
                    Decimal("0.0000"),
                )
            )
            .select_from(InvoiceLine)
            .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
            .where(
                and_(
                    Invoice.status.in_(ELIGIBLE),
                    Invoice.issue_date >= p_start_date,
                    Invoice.issue_date <= p_end_date,
                    InvoiceLine.product_id == target.product_id,
                )
            )
        )
        source_tbl = "invoice_lines ⋈ invoices"
        formula = "SUM(invoice_lines.line_total - invoice_lines.credited_amount) WHERE invoice.status IN eligible"
    else:
        q = (
            select(
                func.coalesce(
                    func.sum(Invoice.total_amount - Invoice.credited_amount),
                    Decimal("0.0000"),
                )
            )
            .select_from(Invoice)
            .where(
                and_(
                    Invoice.status.in_(ELIGIBLE),
                    Invoice.issue_date >= p_start_date,
                    Invoice.issue_date <= p_end_date,
                )
            )
        )
        source_tbl = "invoices"
        formula = "SUM(invoices.total_amount - invoices.credited_amount) WHERE invoice.status IN eligible"

    filters_applied: dict = {
        "invoice.status": "|".join(ELIGIBLE),
        "invoice.issue_date": f"{p_start_date}..{p_end_date}",
    }

    if target.scope_type == "territory":
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.outerjoin(Distributor, Distributor.id == Invoice.distributor_id).outerjoin(HCO, HCO.id == Invoice.hco_id).where(
            or_(Distributor.territory_id.in_(tids), HCO.territory_id.in_(tids))
        )
        filters_applied["territory_id"] = target.scope_id
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.where(Invoice.distributor_id == did)
        filters_applied["invoice.distributor_id"] = target.scope_id
    if rep_ids is not None:
        q = q.outerjoin(SellInOrder, SellInOrder.id == Invoice.order_id).where(
            func.coalesce(Invoice.employee_id, SellInOrder.rep_id).in_(rep_ids)
        )
        filters_applied["rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    return Decimal(str(result)), formula, source_tbl, filters_applied


def _calc_sales_quantity(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """
    SUM(net invoiced quantity in base units) from confirmed invoices (net of credit notes) in period.
    Eligible statuses: issued, partially_credited, fully_credited, partially_paid, fully_paid.
    scope: rep/territory/distributor/flm_team/business_unit/company
    """
    from app.models.invoice import Invoice, InvoiceLine
    from app.models.hco import HCO

    ELIGIBLE = ("issued", "partially_credited", "fully_credited", "partially_paid", "fully_paid")
    p_start_date = target.period_start.astimezone(_CAIRO_TZ).date()
    p_end_date = target.period_end.astimezone(_CAIRO_TZ).date()
    rep_ids = _resolve_scope_rep_ids(db, target)

    source_tbl = "invoice_lines ⋈ invoices"
    formula = "SUM(invoice_lines.invoiced_quantity - invoice_lines.credited_quantity) WHERE invoice.status IN eligible"

    q = (
        select(
            func.coalesce(
                func.sum(InvoiceLine.invoiced_quantity - InvoiceLine.credited_quantity),
                Decimal("0.0000"),
            )
        )
        .select_from(InvoiceLine)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            and_(
                Invoice.status.in_(ELIGIBLE),
                Invoice.issue_date >= p_start_date,
                Invoice.issue_date <= p_end_date,
            )
        )
    )

    filters_applied: dict = {
        "invoice.status": "|".join(ELIGIBLE),
        "invoice.issue_date": f"{p_start_date}..{p_end_date}",
    }

    if target.scope_type == "territory":
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.outerjoin(Distributor, Distributor.id == Invoice.distributor_id).outerjoin(HCO, HCO.id == Invoice.hco_id).where(
            or_(Distributor.territory_id.in_(tids), HCO.territory_id.in_(tids))
        )
        filters_applied["territory_id"] = target.scope_id
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.where(Invoice.distributor_id == did)
        filters_applied["invoice.distributor_id"] = target.scope_id
    if rep_ids is not None:
        q = q.outerjoin(SellInOrder, SellInOrder.id == Invoice.order_id).where(
            func.coalesce(Invoice.employee_id, SellInOrder.rep_id).in_(rep_ids)
        )
        filters_applied["rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        q = q.where(InvoiceLine.product_id == target.product_id)
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    return Decimal(str(result)), formula, source_tbl, filters_applied


def _calc_sellout_quantity(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """
    Net sell-out quantity in base units: SUM(sale.quantity) - SUM(return.quantity).
    """
    from sqlalchemy import case
    rep_ids = _resolve_scope_rep_ids(db, target)

    net_qty_expr = case(
        (SellOutTransaction.transaction_type == "sale", SellOutLine.quantity),
        (SellOutTransaction.transaction_type == "return", -SellOutLine.quantity),
        else_=Decimal("0.0000"),
    )
    q = (
        select(
            func.coalesce(func.sum(net_qty_expr), Decimal("0.0000"))
        )
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .where(
            and_(
                SellOutTransaction.transaction_type.in_(["sale", "return"]),
                SellOutTransaction.sale_date >= target.period_start.astimezone(_CAIRO_TZ).date(),
                SellOutTransaction.sale_date <= target.period_end.astimezone(_CAIRO_TZ).date(),
            )
        )
    )

    filters_applied: dict = {
        "transaction.transaction_type": "sale",
        "transaction.sale_date": f"{target.period_start}..{target.period_end}",
    }

    if target.scope_type == "territory":
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0.0000"), "SUM(sell_out_line.quantity) WHERE transaction.transaction_type='sale'", "sell_out_lines ⋈ sell_out_transactions", filters_applied
        q = q.where(SellOutTransaction.territory_id.in_(tids))
        filters_applied["transaction.territory_id"] = target.scope_id
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), "SUM(sell_out_line.quantity) WHERE transaction.transaction_type='sale'", "sell_out_lines ⋈ sell_out_transactions", filters_applied
        q = q.where(SellOutTransaction.distributor_id == did)
        filters_applied["transaction.distributor_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(SellOutTransaction.rep_id.in_(rep_ids))
        filters_applied["transaction.rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        q = q.where(SellOutLine.product_id == target.product_id)
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    formula = "SUM(sell_out_line.quantity) WHERE transaction.transaction_type='sale'"
    return Decimal(str(result)), formula, "sell_out_lines ⋈ sell_out_transactions", filters_applied


def _calc_visit_count(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """COUNT completed visits in period scoped by rep/team/BU/company."""
    rep_ids = _resolve_scope_rep_ids(db, target)

    q = (
        select(func.count(Visit.id))
        .where(
            and_(
                Visit.status == "completed",
                Visit.actual_date >= target.period_start,
                Visit.actual_date <= target.period_end,
            )
        )
    )

    filters_applied: dict = {
        "visit.status": "completed",
        "visit.actual_date": f"{target.period_start}..{target.period_end}",
    }

    if target.scope_type == "territory":
        from app.models.hco import HCO
        from app.models.hcp import HCP
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0"), "COUNT(visits) WHERE status='completed'", "visits", filters_applied
        q = q.outerjoin(HCO, HCO.id == Visit.hco_id).outerjoin(HCP, HCP.id == Visit.hcp_id).where(
            or_(HCO.territory_id.in_(tids), HCP.territory_id.in_(tids))
        )
        filters_applied["territory_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(Visit.rep_id.in_(rep_ids))
        filters_applied["visit.rep_id"] = [str(r) for r in rep_ids]

    result = db.execute(q).scalar() or 0
    formula = "COUNT(visits) WHERE status='completed'"
    return Decimal(str(result)), formula, "visits", filters_applied


def _calc_sample_quantity(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """SUM(sample_transactions.quantity) for non-reversed samples in period."""
    rep_ids = _resolve_scope_rep_ids(db, target)

    q = (
        select(func.coalesce(func.sum(SampleTransaction.quantity), Decimal("0.0000")))
        .select_from(SampleTransaction)
        .join(Visit, Visit.id == SampleTransaction.visit_id)
        .where(
            and_(
                SampleTransaction.is_reversed == False,
                SampleTransaction.reversed_transaction_id.is_(None),
                Visit.actual_date >= target.period_start,
                Visit.actual_date <= target.period_end,
            )
        )
    )

    filters_applied: dict = {
        "sample_transaction.is_reversed": False,
        "visit.actual_date": f"{target.period_start}..{target.period_end}",
    }

    if target.scope_type == "territory":
        from app.models.hco import HCO
        from app.models.hcp import HCP
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0"), "COUNT(visits) WHERE status='completed'", "visits", filters_applied
        q = q.outerjoin(HCO, HCO.id == Visit.hco_id).outerjoin(HCP, HCP.id == Visit.hcp_id).where(
            or_(HCO.territory_id.in_(tids), HCP.territory_id.in_(tids))
        )
        filters_applied["territory_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(Visit.rep_id.in_(rep_ids))
        filters_applied["visit.rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        q = q.where(SampleTransaction.product_id == target.product_id)
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    formula = "SUM(sample_transaction.quantity) WHERE is_reversed=FALSE"
    return Decimal(str(result)), formula, "sample_transactions ⋈ visits", filters_applied


def _calc_collection_value(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """SUM(cash_receipt_allocations.allocated_amount) for confirmed receipts in period."""
    rep_ids = _resolve_scope_rep_ids(db, target)
    q = (
        select(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.0000")))
        .select_from(CashReceiptAllocation)
        .join(CashReceipt, CashReceipt.id == CashReceiptAllocation.receipt_id)
        .join(Invoice, Invoice.id == CashReceiptAllocation.invoice_id)
        .outerjoin(SellInOrder, SellInOrder.id == Invoice.order_id)
        .where(
            and_(
                CashReceipt.status == "confirmed",
                CashReceipt.receipt_date >= target.period_start.astimezone(_CAIRO_TZ).date(),
                CashReceipt.receipt_date <= target.period_end.astimezone(_CAIRO_TZ).date(),
            )
        )
    )

    filters_applied: dict = {
        "receipt.status": "confirmed",
        "receipt.receipt_date": f"{target.period_start}..{target.period_end}",
    }

    if target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), "SUM(cash_receipt_allocations.allocated_amount) WHERE receipt.status='confirmed'", "cash_receipt_allocations ⋈ cash_receipts ⋈ invoices", filters_applied
        q = q.where(Invoice.distributor_id == did)
        filters_applied["invoice.distributor_id"] = target.scope_id
    elif target.scope_type == "territory":
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0.0000"), "SUM(cash_receipt_allocations.allocated_amount) WHERE receipt.status='confirmed'", "cash_receipt_allocations ⋈ cash_receipts ⋈ invoices", filters_applied
        q = q.where(SellInOrder.territory_id.in_(tids))
        filters_applied["order.territory_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(SellInOrder.rep_id.in_(rep_ids))
        filters_applied["order.rep_id"] = [str(r) for r in rep_ids]

    result = db.execute(q).scalar() or Decimal("0.0000")
    formula = "SUM(cash_receipt_allocations.allocated_amount) WHERE receipt.status='confirmed'"
    return Decimal(str(result)), formula, "cash_receipt_allocations ⋈ cash_receipts ⋈ invoices", filters_applied


CALCULATORS = {
    "sales_value": _calc_sales_value,
    "sales_quantity": _calc_sales_quantity,
    "sellout_quantity": _calc_sellout_quantity,
    "visit_count": _calc_visit_count,
    "sample_quantity": _calc_sample_quantity,
    "collection_value": _calc_collection_value,
}


def _get_manual_achievement_totals(db: Session, target: Target) -> Tuple[Decimal, Decimal]:
    """Return (approved_manual_achieved, pending_manual_achieved) for target (and active child allocations if parent)."""
    target_ids = [target.id]
    if target.scope_type in ("bum", "flm_team"):
        child_ids = db.execute(
            select(Target.id).where(
                Target.parent_target_id == target.id,
                Target.status != "archived",
            )
        ).scalars().all()
        target_ids.extend(child_ids)

    approved = db.execute(
        select(func.coalesce(func.sum(TargetManualAchievement.amount), Decimal("0.00"))).where(
            TargetManualAchievement.target_id.in_(target_ids),
            TargetManualAchievement.status == "approved",
        )
    ).scalar() or Decimal("0.00")
    pending = db.execute(
        select(func.coalesce(func.sum(TargetManualAchievement.amount), Decimal("0.00"))).where(
            TargetManualAchievement.target_id.in_(target_ids),
            TargetManualAchievement.status == "pending",
        )
    ).scalar() or Decimal("0.00")
    return Decimal(str(approved)), Decimal(str(pending))


def compute_achievement_breakdown(db: Session, target: Target) -> Tuple[Decimal, Decimal, Decimal, Decimal, Decimal, str, str, dict]:
    """
    Returns (total_achieved, automatic_achieved, approved_manual, pending_manual, pct, formula, source_table, filters_applied).
    """
    calc = CALCULATORS[target.target_type]
    auto_achieved, formula, source, filters = calc(db, target)
    approved_manual, pending_manual = _get_manual_achievement_totals(db, target)
    total_achieved = Decimal(str(auto_achieved)) + approved_manual
    if target.target_value and target.target_value > 0:
        pct = (total_achieved / Decimal(str(target.target_value))) * Decimal("100")
    else:
        pct = Decimal("0.00")
    return total_achieved, Decimal(str(auto_achieved)), approved_manual, pending_manual, pct, formula, source, filters


def compute_achievement(db: Session, target: Target) -> Tuple[Decimal, Decimal, str, str, dict]:
    """
    Returns (achieved_value, achievement_pct, formula, source_table, filters_applied).
    achievement_pct = (achieved / target_value) * 100
    """
    total_achieved, _, _, _, pct, formula, source, filters = compute_achievement_breakdown(db, target)
    return total_achieved, pct, formula, source, filters


QUANTITY_TARGET_TYPES = ("sales_quantity", "sellout_quantity", "sample_quantity")


def _calc_sellout_monetary_value(db: Session, target: Target) -> Decimal:
    from sqlalchemy import case
    rep_ids = _resolve_scope_rep_ids(db, target)
    net_val_expr = case(
        (SellOutTransaction.transaction_type == "sale", func.coalesce(SellOutLine.total_value_egp, Decimal("0.00"))),
        (SellOutTransaction.transaction_type == "return", -func.coalesce(SellOutLine.total_value_egp, Decimal("0.00"))),
        else_=Decimal("0.00"),
    )
    q = (
        select(func.coalesce(func.sum(net_val_expr), Decimal("0.00")))
        .select_from(SellOutLine)
        .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        .where(
            and_(
                SellOutTransaction.transaction_type.in_(["sale", "return"]),
                SellOutTransaction.sale_date >= target.period_start.astimezone(_CAIRO_TZ).date(),
                SellOutTransaction.sale_date <= target.period_end.astimezone(_CAIRO_TZ).date(),
            )
        )
    )
    if target.scope_type == "territory":
        tids = _resolve_territory_ids(db, target.scope_id)
        if not tids:
            return Decimal("0.00")
        q = q.where(SellOutTransaction.territory_id.in_(tids))
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.00")
        q = q.where(SellOutTransaction.distributor_id == did)
    elif rep_ids is not None:
        q = q.where(SellOutTransaction.rep_id.in_(rep_ids))
    if target.product_id:
        q = q.where(SellOutLine.product_id == target.product_id)
    return Decimal(str(db.execute(q).scalar() or Decimal("0.00"))).quantize(Decimal("0.01"))


def compute_monetary_achievement(db: Session, target: Target) -> Tuple[Optional[Decimal], Optional[Decimal]]:
    """
    For quantity targets, return (actual_invoiced_monetary_value, monetary_achievement_pct).
    Actual achieved value comes from actual invoiced/sellout amounts, never units * target_price.
    For value/count targets, returns (None, None).
    """
    if target.target_type not in QUANTITY_TARGET_TYPES:
        return None, None
    if target.target_type == "sales_quantity":
        achieved_val = _calc_sales_value(db, target)[0].quantize(Decimal("0.01"))
    elif target.target_type == "sellout_quantity":
        achieved_val = _calc_sellout_monetary_value(db, target)
    else:
        achieved_val = Decimal("0.00")

    if target.target_monetary_value and Decimal(str(target.target_monetary_value)) > 0:
        pct = (achieved_val / Decimal(str(target.target_monetary_value))) * Decimal("100")
    else:
        pct = None
    return achieved_val, pct


# ---------------------------------------------------------------------------
# Permission scoping for list
# ---------------------------------------------------------------------------

def _apply_permission_filter(q, current_user: User, db: Session):
    """Apply visibility constraints to a Target query based on user role."""
    role = current_user.role

    if role == "admin":
        return q  # see all

    if role == "marketing_manager":
        # Marketing manager has no access to targets
        from sqlalchemy import literal
        return q.where(literal(False))

    if role == "rep":
        # Only targets explicitly scoped to this rep
        return q.where(
            and_(
                Target.scope_type == "rep",
                Target.scope_id == str(current_user.id),
            )
        )

    if role == "first_line_manager":
        from app.services.org_scope import get_scoped_rep_ids

        rep_ids = get_scoped_rep_ids(db, current_user, include_inactive=True) or set()
        rep_id_strs = [str(r) for r in rep_ids]
        conditions = [
            and_(Target.scope_type == "flm_team", Target.scope_id == str(current_user.id)),
        ]
        if rep_id_strs:
            conditions.append(and_(Target.scope_type == "rep", Target.scope_id.in_(rep_id_strs)))
        return q.where(or_(*conditions))

    if role == "business_unit_manager":
        from app.services.org_scope import get_scoped_flm_ids, get_scoped_rep_ids

        rep_ids = get_scoped_rep_ids(db, current_user, include_inactive=True) or set()
        rep_id_strs = [str(r) for r in rep_ids]
        flm_ids = get_scoped_flm_ids(db, current_user, include_inactive=True) or set()
        flm_id_strs = [str(f) for f in flm_ids]
        conditions = [
            and_(Target.scope_type == "bum", Target.scope_id == str(current_user.id)),
        ]
        if rep_id_strs:
            conditions.append(and_(Target.scope_type == "rep", Target.scope_id.in_(rep_id_strs)))
        if flm_id_strs:
            conditions.append(and_(Target.scope_type == "flm_team", Target.scope_id.in_(flm_id_strs)))
        if not conditions:
            from sqlalchemy import literal
            return q.where(literal(False))
        return q.where(or_(*conditions))

    return q


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------

def _build_target_response(db: Session, target: Target, include_achievement: bool = True) -> dict:
    scope_name = _resolve_scope_name(db, target.scope_type, target.scope_id)
    product_name = None
    if target.product:
        product_name = getattr(target.product, "name", None)

    achieved_value = None
    automatic_achieved = None
    approved_manual_achieved = None
    pending_manual_achieved = None
    achievement_pct = None
    achieved_monetary_value = None
    monetary_achievement_pct = None
    if include_achievement:
        try:
            av, auto_av, app_man, pend_man, ap, _, _, _ = compute_achievement_breakdown(db, target)
            achieved_value = av
            automatic_achieved = auto_av
            approved_manual_achieved = app_man
            pending_manual_achieved = pend_man
            achievement_pct = ap
            achieved_monetary_value, monetary_achievement_pct = compute_monetary_achievement(db, target)
        except Exception:
            pass  # Non-fatal — still return target metadata

    created_by_name = None
    if target.created_by:
        created_by_name = target.created_by.full_name

    allocated_amount = Decimal(
        str(
            db.execute(
                select(func.coalesce(func.sum(Target.target_value), 0)).where(
                    Target.parent_target_id == target.id,
                    Target.status != "archived",
                )
            ).scalar()
            or 0
        )
    )
    unallocated_amount = max(Decimal("0"), Decimal(str(target.target_value)) - allocated_amount)
    remaining_to_achieve = (
        max(Decimal("0"), Decimal(str(target.target_value)) - Decimal(str(achieved_value)))
        if achieved_value is not None
        else None
    )

    return {
        "id": target.id,
        "name": target.name,
        "name_ar": target.name_ar,
        "target_type": target.target_type,
        "scope_type": target.scope_type,
        "scope_id": target.scope_id,
        "scope_name": scope_name,
        "product_id": target.product_id,
        "product_name": product_name,
        "period_type": target.period_type,
        "period_start": target.period_start,
        "period_end": target.period_end,
        "target_value": target.target_value,
        "unit_price": getattr(target, "unit_price", None),
        "target_monetary_value": getattr(target, "target_monetary_value", None),
        "achieved_monetary_value": achieved_monetary_value,
        "monetary_achievement_pct": monetary_achievement_pct,
        "parent_target_id": target.parent_target_id,
        "allocated_amount": allocated_amount,
        "unallocated_amount": unallocated_amount,
        "achieved_value": achieved_value,
        "automatic_achieved": automatic_achieved,
        "approved_manual_achieved": approved_manual_achieved,
        "pending_manual_achieved": pending_manual_achieved,
        "remaining_to_achieve": remaining_to_achieve,
        "achievement_pct": achievement_pct,
        "status": target.status,
        "notes": target.notes,
        "created_by_id": target.created_by_id,
        "created_by_name": created_by_name,
        "updated_by_id": target.updated_by_id,
        "created_at": target.created_at,
        "updated_at": target.updated_at,
    }


def _assert_can_manage_target(
    db: Session,
    current_user: User,
    scope_type: str,
    scope_id: Optional[str],
) -> None:
    from fastapi import HTTPException
    from app.services.org_scope import get_scoped_flm_ids, is_rep_in_scope

    if current_user.role == "admin":
        return
    if current_user.role == "business_unit_manager":
        if scope_type == "flm_team":
            flm_uid = _safe_uuid(scope_id)
            scoped_flms = get_scoped_flm_ids(db, current_user, include_inactive=False) or set()
            if not flm_uid or flm_uid not in scoped_flms:
                raise HTTPException(
                    status_code=403,
                    detail="Cannot assign target to a First Line Manager outside your Business Unit scope.",
                )
            return
        if scope_type == "rep":
            rep_uid = _safe_uuid(scope_id)
            if not rep_uid or not is_rep_in_scope(db, current_user, rep_uid, include_inactive=False):
                raise HTTPException(
                    status_code=403,
                    detail="Cannot set target for a representative outside your organizational scope.",
                )
            return
        raise HTTPException(
            status_code=403,
            detail="Business Unit Managers can only allocate targets to FLMs or Representatives within their scope.",
        )
    if current_user.role == "first_line_manager":
        if scope_type != "rep":
            raise HTTPException(
                status_code=403,
                detail="First Line Managers can only allocate targets to Representatives within their team.",
            )
        rep_uid = _safe_uuid(scope_id)
        if not rep_uid or not is_rep_in_scope(db, current_user, rep_uid, include_inactive=False):
            raise HTTPException(
                status_code=403,
                detail="Cannot set target for a representative outside your organizational scope.",
            )
        return
    raise HTTPException(status_code=403, detail="Only Admins or authorized Managers (for scoped team) can manage targets.")


def _validate_parent_target_cap(
    db: Session,
    current_user: User,
    *,
    scope_type: str,
    target_type: str,
    product_id: Optional[uuid.UUID],
    period_start: datetime,
    period_end: datetime,
    target_value: Decimal,
    exclude_target_id: Optional[uuid.UUID] = None,
) -> None:
    """If an active parent target exists for the manager's scope, ensure scoped rep targets do not exceed it."""
    if current_user.role not in ("business_unit_manager", "first_line_manager") or scope_type != "rep":
        return

    from fastapi import HTTPException
    from app.services.org_scope import get_scoped_rep_ids

    parent_q = select(Target).where(
        Target.status == "active",
        Target.target_type == target_type,
        Target.period_start <= period_start,
        Target.period_end >= period_end,
    )
    if product_id is not None:
        parent_q = parent_q.where(Target.product_id == product_id)
    else:
        parent_q = parent_q.where(Target.product_id.is_(None))

    if current_user.role == "first_line_manager":
        parent_q = parent_q.where(Target.scope_type == "flm_team", Target.scope_id == str(current_user.id))
    else:
        parent_q = parent_q.where(Target.scope_type == "bum", Target.scope_id == str(current_user.id))

    parent_target = db.execute(parent_q.order_by(Target.target_value.desc())).scalar_one_or_none()
    if parent_target is None:
        return

    scoped_rep_ids = [str(r) for r in (get_scoped_rep_ids(db, current_user, include_inactive=True) or set())]
    if not scoped_rep_ids:
        return

    sum_q = select(func.coalesce(func.sum(Target.target_value), 0)).where(
        Target.status == "active",
        Target.target_type == target_type,
        Target.scope_type == "rep",
        Target.scope_id.in_(scoped_rep_ids),
        Target.period_start <= period_end,
        Target.period_end >= period_start,
    )
    if product_id is not None:
        sum_q = sum_q.where(Target.product_id == product_id)
    else:
        sum_q = sum_q.where(Target.product_id.is_(None))
    if exclude_target_id is not None:
        sum_q = sum_q.where(Target.id != exclude_target_id)

    existing_sum = Decimal(str(db.execute(sum_q).scalar() or 0))
    if existing_sum + Decimal(str(target_value)) > Decimal(str(parent_target.target_value)):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Rep target ({target_value}) plus existing scoped rep targets ({existing_sum}) "
                f"exceeds parent target ({parent_target.target_value})."
            ),
        )


def create_target(
    db: Session,
    payload: TargetCreate,
    current_user: User,
    idempotency_key: Optional[str] = None,
) -> dict:
    from fastapi import HTTPException

    _assert_can_manage_target(db, current_user, payload.scope_type, payload.scope_id)

    if payload.scope_type == "bum":
        bum_uid = _safe_uuid(payload.scope_id)
        bum_user = db.get(User, bum_uid) if bum_uid else None
        if not bum_user or not bum_user.is_active or bum_user.role != "business_unit_manager":
            raise HTTPException(
                status_code=400,
                detail="Selected Business Unit Manager must be an active BUM.",
            )

    if payload.period_end <= payload.period_start:
        raise HTTPException(status_code=422, detail="period_end must be after period_start.")

    _validate_parent_target_cap(
        db,
        current_user,
        scope_type=payload.scope_type,
        target_type=payload.target_type,
        product_id=payload.product_id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        target_value=payload.target_value,
    )

    normalized_scope_id: Optional[str] = None
    if payload.scope_type == "company":
        normalized_scope_id = None
    elif payload.scope_type in _UUID_SCOPE_TYPES:
        parsed_scope_uuid = _safe_uuid(payload.scope_id)
        if not parsed_scope_uuid:
            raise HTTPException(
                status_code=422,
                detail=f"scope_id must be a valid UUID for scope_type '{payload.scope_type}'.",
            )
        normalized_scope_id = str(parsed_scope_uuid)

    clean_key = idempotency_key.strip() if idempotency_key else None
    if clean_key:
        now = time.monotonic()
        cache_key = (str(current_user.id), clean_key)
        with _IDEMPOTENCY_LOCK:
            # Prune expired entries
            expired = [k for k, (_, ts) in _IDEMPOTENCY_CACHE.items() if now - ts > _IDEMPOTENCY_TTL_SECONDS]
            for k in expired:
                del _IDEMPOTENCY_CACHE[k]
            existing_entry = _IDEMPOTENCY_CACHE.get(cache_key)
            if existing_entry:
                existing_target = db.get(Target, existing_entry[0])
                if existing_target:
                    return _build_target_response(db, existing_target, include_achievement=False)

    is_qty_target = payload.target_type in QUANTITY_TARGET_TYPES
    unit_price_val = payload.unit_price if is_qty_target else None
    computed_monetary_val = (
        (Decimal(str(payload.target_value)) * Decimal(str(unit_price_val))).quantize(Decimal("0.01"))
        if is_qty_target and unit_price_val is not None
        else None
    )

    target = Target(
        name=payload.name,
        name_ar=payload.name_ar,
        target_type=payload.target_type,
        scope_type=payload.scope_type,
        scope_id=normalized_scope_id,
        product_id=payload.product_id,
        period_type=payload.period_type,
        period_start=payload.period_start,
        period_end=payload.period_end,
        target_value=payload.target_value,
        unit_price=unit_price_val,
        target_monetary_value=computed_monetary_val,
        status="active",
        notes=payload.notes,
        created_by_id=current_user.id,
        updated_by_id=current_user.id,
    )
    db.add(target)
    db.flush()

    log = TargetAuditLog(
        target_id=target.id,
        action="created",
        actor_id=current_user.id,
        old_value=None,
        new_value={
            "name": target.name,
            "target_type": target.target_type,
            "scope_type": target.scope_type,
            "scope_id": target.scope_id,
            "target_value": str(target.target_value),
            "status": target.status,
        },
    )
    db.add(log)
    db.commit()
    db.refresh(target)

    if clean_key:
        with _IDEMPOTENCY_LOCK:
            _IDEMPOTENCY_CACHE[(str(current_user.id), clean_key)] = (target.id, time.monotonic())

    return _build_target_response(db, target, include_achievement=False)


def list_targets(
    db: Session,
    current_user: User,
    target_type: Optional[str] = None,
    scope_type: Optional[str] = None,
    scope_id: Optional[str] = None,
    product_id: Optional[uuid.UUID] = None,
    period_type: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    q = select(Target)
    q = _apply_permission_filter(q, current_user, db)

    if target_type:
        q = q.where(Target.target_type == target_type)
    if scope_type:
        q = q.where(Target.scope_type == scope_type)
    if scope_id:
        q = q.where(Target.scope_id == scope_id)
    if product_id:
        q = q.where(Target.product_id == product_id)
    if period_type:
        q = q.where(Target.period_type == period_type)
    if status:
        q = q.where(Target.status == status)
    else:
        q = q.where(Target.status != "archived")

    total = db.execute(select(func.count()).select_from(q.subquery())).scalar() or 0
    q = q.order_by(Target.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    targets = db.execute(q).scalars().all()

    items = [_build_target_response(db, t, include_achievement=True) for t in targets]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _get_authorized_target(db: Session, target_id: uuid.UUID, current_user: User) -> Target:
    from fastapi import HTTPException

    target = db.get(Target, target_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target not found.")
    visible = db.execute(
        _apply_permission_filter(select(Target).where(Target.id == target_id), current_user, db)
    ).scalar_one_or_none()
    if not visible:
        raise HTTPException(status_code=403, detail="Access denied: target is outside your organizational scope.")
    return visible


def get_target(db: Session, target_id: uuid.UUID, current_user: User) -> dict:
    target = _get_authorized_target(db, target_id, current_user)
    return _build_target_response(db, target, include_achievement=True)


def _serialize_manual_entry(db: Session, entry: TargetManualAchievement) -> dict:
    t = entry.target or db.get(Target, entry.target_id)
    sub = entry.submitter or db.get(User, entry.submitted_by_id)
    app_u = entry.approver or (db.get(User, entry.approved_by_id) if entry.approved_by_id else None)
    return {
        "id": entry.id,
        "target_id": entry.target_id,
        "target_name": t.name if t else None,
        "submitted_by_id": entry.submitted_by_id,
        "submitted_by_name": sub.full_name if sub else None,
        "submitted_by_role": sub.role if sub else None,
        "amount": entry.amount,
        "achievement_date": entry.achievement_date,
        "description": entry.description,
        "invoice_reference": entry.invoice_reference,
        "evidence_filename": entry.evidence_filename,
        "status": entry.status,
        "approved_by_id": entry.approved_by_id,
        "approved_by_name": app_u.full_name if app_u else None,
        "decision_comment": entry.decision_comment,
        "decided_at": entry.decided_at,
        "created_at": entry.created_at,
    }


def _list_invoice_sources(db: Session, target: Target) -> list[dict]:
    if target.target_type != "sales_value":
        return []
    from app.models.hco import HCO

    ELIGIBLE = ("issued", "partially_credited", "fully_credited", "partially_paid", "fully_paid")
    p_start_date = target.period_start.astimezone(_CAIRO_TZ).date()
    p_end_date = target.period_end.astimezone(_CAIRO_TZ).date()
    rep_ids = _resolve_scope_rep_ids(db, target)

    q = (
        select(Invoice, User.full_name.label("salesperson_name"))
        .outerjoin(SellInOrder, SellInOrder.id == Invoice.order_id)
        .outerjoin(User, User.id == func.coalesce(Invoice.employee_id, SellInOrder.rep_id))
        .where(
            and_(
                Invoice.status.in_(ELIGIBLE),
                Invoice.issue_date >= p_start_date,
                Invoice.issue_date <= p_end_date,
            )
        )
        .order_by(Invoice.issue_date.desc())
        .limit(100)
    )
    if target.scope_type == "territory":
        tid = _safe_uuid(target.scope_id)
        if not tid:
            return []
        q = q.outerjoin(Distributor, Distributor.id == Invoice.distributor_id).outerjoin(HCO, HCO.id == Invoice.hco_id).where(
            or_(Distributor.territory_id == tid, HCO.territory_id == tid)
        )
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return []
        q = q.where(Invoice.distributor_id == did)
    elif rep_ids is not None:
        if not rep_ids:
            return []
        q = q.where(func.coalesce(Invoice.employee_id, SellInOrder.rep_id).in_(rep_ids))

    rows = db.execute(q).all()
    return [
        {
            "invoice_id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "customer_name": inv.customer_name,
            "issue_date": inv.issue_date,
            "salesperson_name": sp_name,
            "eligible_net_amount": Decimal(str(inv.total_amount)) - Decimal(str(inv.credited_amount)),
            "status": inv.status,
        }
        for inv, sp_name in rows
    ]


def get_target_achievement(db: Session, target_id: uuid.UUID, current_user: User) -> dict:
    target = _get_authorized_target(db, target_id, current_user)

    achieved, auto_av, app_man, pend_man, pct, formula, source, filters = compute_achievement_breakdown(db, target)
    achieved_monetary_value, monetary_achievement_pct = compute_monetary_achievement(db, target)
    remaining = max(Decimal("0.00"), Decimal(str(target.target_value)) - achieved)

    target_ids = [target.id]
    if target.scope_type in ("bum", "flm_team"):
        target_ids.extend(
            db.execute(
                select(Target.id).where(Target.parent_target_id == target.id, Target.status != "archived")
            ).scalars().all()
        )
    manual_rows = db.execute(
        select(TargetManualAchievement)
        .where(TargetManualAchievement.target_id.in_(target_ids))
        .order_by(TargetManualAchievement.created_at.desc())
    ).scalars().all()

    return {
        "target_id": target.id,
        "target_type": target.target_type,
        "target_value": target.target_value,
        "unit_price": getattr(target, "unit_price", None),
        "target_monetary_value": getattr(target, "target_monetary_value", None),
        "achieved_value": achieved,
        "achieved_monetary_value": achieved_monetary_value,
        "monetary_achievement_pct": monetary_achievement_pct,
        "automatic_achieved": auto_av,
        "approved_manual_achieved": app_man,
        "pending_manual_achieved": pend_man,
        "remaining_target": remaining,
        "achievement_pct": pct,
        "formula": formula,
        "source_table": source,
        "filters_applied": filters,
        "period_start": target.period_start,
        "period_end": target.period_end,
        "invoice_sources": _list_invoice_sources(db, target),
        "manual_entries": [_serialize_manual_entry(db, m) for m in manual_rows],
    }


def submit_manual_achievement(
    db: Session,
    target_id: uuid.UUID,
    payload: Any,
    current_user: User,
) -> dict:
    from fastapi import HTTPException
    from app.services.audit_service import log_action

    if current_user.role not in ("rep", "first_line_manager", "business_unit_manager"):
        raise HTTPException(
            status_code=403,
            detail="Only Rep, FLM, and BUM accounts can submit manual achievement entries.",
        )

    target = _get_authorized_target(db, target_id, current_user)
    if target.status != "active":
        raise HTTPException(status_code=400, detail="Manual achievements can only be submitted against active targets.")

    p_start = target.period_start.astimezone(_CAIRO_TZ).date()
    p_end = target.period_end.astimezone(_CAIRO_TZ).date()
    if payload.achievement_date < p_start or payload.achievement_date > p_end:
        raise HTTPException(
            status_code=400,
            detail=f"Achievement date ({payload.achievement_date}) must fall within the target period ({p_start} to {p_end}).",
        )

    clean_desc = payload.description.strip()
    clean_inv_ref = payload.invoice_reference.strip() if getattr(payload, "invoice_reference", None) else None

    if clean_inv_ref:
        ELIGIBLE = ("issued", "partially_credited", "fully_credited", "partially_paid", "fully_paid")
        existing_inv = db.execute(
            select(Invoice).where(
                func.lower(Invoice.invoice_number) == clean_inv_ref.lower(),
                Invoice.status.in_(ELIGIBLE),
            )
        ).scalar_one_or_none()
        if existing_inv:
            raise HTTPException(
                status_code=409,
                detail=f"Invoice '{clean_inv_ref}' is already an eligible issued invoice counted automatically.",
            )

        dup_ref = db.execute(
            select(TargetManualAchievement).where(
                TargetManualAchievement.target_id == target.id,
                func.lower(TargetManualAchievement.invoice_reference) == clean_inv_ref.lower(),
                TargetManualAchievement.status.in_(("pending", "approved")),
            )
        ).scalar_one_or_none()
        if dup_ref:
            raise HTTPException(status_code=409, detail=f"A manual submission for reference '{clean_inv_ref}' already exists.")

    dup_entry = db.execute(
        select(TargetManualAchievement).where(
            TargetManualAchievement.target_id == target.id,
            TargetManualAchievement.submitted_by_id == current_user.id,
            TargetManualAchievement.achievement_date == payload.achievement_date,
            TargetManualAchievement.amount == payload.amount,
            func.lower(TargetManualAchievement.description) == clean_desc.lower(),
            TargetManualAchievement.status.in_(("pending", "approved")),
        )
    ).scalar_one_or_none()
    if dup_entry:
        raise HTTPException(status_code=409, detail="Duplicate manual achievement submission detected.")

    entry = TargetManualAchievement(
        target_id=target.id,
        submitted_by_id=current_user.id,
        amount=payload.amount,
        achievement_date=payload.achievement_date,
        description=clean_desc,
        invoice_reference=clean_inv_ref,
        evidence_filename=payload.evidence_filename.strip() if getattr(payload, "evidence_filename", None) else None,
        status="pending",
    )
    db.add(entry)
    db.flush()

    db.add(
        TargetAuditLog(
            target_id=target.id,
            action="manual_achievement_submitted",
            actor_id=current_user.id,
            new_value={
                "entry_id": str(entry.id),
                "amount": str(entry.amount),
                "achievement_date": str(entry.achievement_date),
                "status": "pending",
            },
        )
    )
    log_action(
        db=db,
        action="manual_achievement_submitted",
        actor_id=current_user.id,
        target_type="TargetManualAchievement",
        target_id=str(entry.id),
        new_value={"target_id": str(target.id), "amount": str(entry.amount), "status": "pending"},
    )
    db.commit()
    db.refresh(entry)
    return _serialize_manual_entry(db, entry)


def list_pending_manual_achievements(db: Session, current_user: User) -> list[dict]:
    from fastapi import HTTPException

    if current_user.role not in ("admin", "business_unit_manager", "first_line_manager"):
        raise HTTPException(status_code=403, detail="Only managers and Administrators can view pending achievement approvals.")

    q = (
        select(TargetManualAchievement)
        .join(User, User.id == TargetManualAchievement.submitted_by_id)
        .where(TargetManualAchievement.status == "pending")
        .order_by(TargetManualAchievement.created_at.desc())
    )
    if current_user.role != "admin":
        q = q.where(
            User.manager_id == current_user.id,
            User.role.in_(("rep", "first_line_manager")),
        )
    rows = db.execute(q).scalars().all()
    return [_serialize_manual_entry(db, r) for r in rows]


def decide_manual_achievement(
    db: Session,
    entry_id: uuid.UUID,
    payload: Any,
    approver: User,
) -> dict:
    from fastapi import HTTPException
    from app.services.audit_service import log_action

    if approver.role not in ("admin", "business_unit_manager", "first_line_manager"):
        raise HTTPException(status_code=403, detail="You do not have permission to approve or reject achievements.")

    entry = db.execute(
        select(TargetManualAchievement).where(TargetManualAchievement.id == entry_id).with_for_update()
    ).scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Manual achievement submission not found.")

    if entry.submitted_by_id == approver.id:
        raise HTTPException(status_code=403, detail="You cannot approve or reject your own manual achievement submission.")

    if entry.status != "pending":
        raise HTTPException(status_code=409, detail=f"Submission has already been decided (status: {entry.status}).")

    submitter = db.get(User, entry.submitted_by_id)
    if not submitter:
        raise HTTPException(status_code=404, detail="Submitter account not found.")

    if approver.role != "admin":
        if submitter.role == "business_unit_manager":
            raise HTTPException(
                status_code=403,
                detail="Manual achievement submissions by a Business Unit Manager require Administrator approval.",
            )
        if submitter.manager_id != approver.id:
            raise HTTPException(
                status_code=403,
                detail="You are only authorized to approve submissions from your direct reporting subordinates.",
            )

    now = datetime.now(timezone.utc)
    entry.status = payload.decision
    entry.approved_by_id = approver.id
    entry.decision_comment = payload.comment.strip() if getattr(payload, "comment", None) else None
    entry.decided_at = now
    entry.updated_at = now
    db.flush()

    action_name = f"manual_achievement_{payload.decision}"
    db.add(
        TargetAuditLog(
            target_id=entry.target_id,
            action=action_name,
            actor_id=approver.id,
            old_value={"entry_id": str(entry.id), "status": "pending"},
            new_value={
                "entry_id": str(entry.id),
                "status": entry.status,
                "amount": str(entry.amount),
                "comment": entry.decision_comment,
            },
        )
    )
    log_action(
        db=db,
        action=action_name,
        actor_id=approver.id,
        target_type="TargetManualAchievement",
        target_id=str(entry.id),
        old_value={"status": "pending"},
        new_value={"status": entry.status, "amount": str(entry.amount), "comment": entry.decision_comment},
    )
    db.commit()
    db.refresh(entry)
    return _serialize_manual_entry(db, entry)


def update_target(db: Session, target_id: uuid.UUID, payload: TargetUpdate, current_user: User) -> dict:
    target = db.get(Target, target_id)
    if not target:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Target not found.")
    _assert_can_manage_target(db, current_user, target.scope_type, target.scope_id)
    if target.status == "archived":
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="Cannot modify an archived target.")

    old_snapshot = {
        "name": target.name,
        "target_type": target.target_type,
        "scope_type": target.scope_type,
        "scope_id": target.scope_id,
        "target_value": str(target.target_value),
        "status": target.status,
    }

    update_data = payload.model_dump(exclude_unset=True)
    effective_scope_type = update_data.get("scope_type", target.scope_type)
    effective_scope_id = update_data.get("scope_id", target.scope_id)
    effective_start = update_data.get("period_start", target.period_start)
    effective_end = update_data.get("period_end", target.period_end)

    if effective_end <= effective_start:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="period_end must be after period_start.")

    if current_user.role in ("business_unit_manager", "first_line_manager") and effective_scope_type != "rep":
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Managers cannot reassign a target to a higher-level scope.")
    if current_user.role in ("business_unit_manager", "first_line_manager") and effective_scope_id:
        _assert_can_manage_target(db, current_user, effective_scope_type, effective_scope_id)

    effective_status = update_data.get("status", target.status)
    if effective_status == "active":
        _validate_parent_target_cap(
            db,
            current_user,
            scope_type=effective_scope_type,
            target_type=update_data.get("target_type", target.target_type),
            product_id=update_data.get("product_id", target.product_id),
            period_start=effective_start,
            period_end=effective_end,
            target_value=update_data.get("target_value", target.target_value),
            exclude_target_id=target.id,
        )

    if effective_scope_type == "company":
        if "scope_type" in update_data or "scope_id" in update_data:
            update_data["scope_id"] = None
    elif effective_scope_type in _UUID_SCOPE_TYPES:
        parsed_uid = _safe_uuid(effective_scope_id)
        if not parsed_uid:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=422,
                detail=f"scope_id must be a valid UUID for scope_type '{effective_scope_type}'.",
            )
        if "scope_id" in update_data:
            update_data["scope_id"] = str(parsed_uid)

    if target.target_type in QUANTITY_TARGET_TYPES and ("unit_price" in update_data or "target_value" in update_data):
        eff_qty = Decimal(str(update_data.get("target_value", target.target_value)))
        eff_price = update_data.get("unit_price", target.unit_price)
        if eff_price is not None:
            update_data["target_monetary_value"] = (eff_qty * Decimal(str(eff_price))).quantize(Decimal("0.01"))

    for field, value in update_data.items():
        if field == "product_id" and value is not None:
            value = value
        setattr(target, field, value)
    target.updated_by_id = current_user.id

    log = TargetAuditLog(
        target_id=target.id,
        action="updated",
        actor_id=current_user.id,
        old_value=old_snapshot,
        new_value={k: str(v) if isinstance(v, Decimal) else v for k, v in update_data.items()},
    )
    db.add(log)
    db.commit()
    db.refresh(target)
    return _build_target_response(db, target, include_achievement=False)


def archive_target(db: Session, target_id: uuid.UUID, current_user: User) -> dict:
    _assert_admin(current_user)
    target = db.get(Target, target_id)
    if not target:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Target not found.")
    if target.status == "archived":
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="Target is already archived.")

    old_status = target.status
    target.status = "archived"
    target.updated_by_id = current_user.id

    log = TargetAuditLog(
        target_id=target.id,
        action="archived",
        actor_id=current_user.id,
        old_value={"status": old_status},
        new_value={"status": "archived"},
    )
    db.add(log)
    db.commit()
    db.refresh(target)
    return _build_target_response(db, target, include_achievement=False)


def get_summary(db: Session, current_user: User) -> dict:
    base_q = _apply_permission_filter(select(Target), current_user, db)
    active_q = base_q.where(Target.status == "active")
    targets = db.execute(active_q).scalars().all()

    total_target_value = Decimal("0")
    total_achieved_value = Decimal("0")
    total_automatic_achieved = Decimal("0")
    total_approved_manual_achieved = Decimal("0")
    total_pending_manual_achieved = Decimal("0")
    by_type: Dict[str, Dict[str, Any]] = {}
    product_groups_map: Dict[tuple, Dict[str, Any]] = {}
    target_id_set = {t.id for t in targets}

    for t in targets:
        # Avoid double-counting child allocations when parent target is also in scope
        if t.parent_target_id and t.parent_target_id in target_id_set:
            continue
        try:
            achieved, auto_av, app_man, pend_man, pct, _, _, _ = compute_achievement_breakdown(db, t)
        except Exception:
            achieved = Decimal("0")
            auto_av = Decimal("0")
            app_man = Decimal("0")
            pend_man = Decimal("0")

        achieved_mon, _ = compute_monetary_achievement(db, t)

        total_target_value += t.target_value
        total_achieved_value += achieved
        total_automatic_achieved += auto_av
        total_approved_manual_achieved += app_man
        total_pending_manual_achieved += pend_man

        if t.target_type not in by_type:
            by_type[t.target_type] = {
                "target_count": 0,
                "target_value": Decimal("0"),
                "achieved_value": Decimal("0"),
                "attainment_pct": None,
                "target_monetary_value": None,
                "achieved_monetary_value": None,
                "monetary_attainment_pct": None,
            }
        by_type[t.target_type]["target_count"] += 1
        by_type[t.target_type]["target_value"] += t.target_value
        by_type[t.target_type]["achieved_value"] += achieved
        if t.target_type in QUANTITY_TARGET_TYPES:
            if t.target_monetary_value is not None:
                prev_tm = by_type[t.target_type]["target_monetary_value"] or Decimal("0.00")
                by_type[t.target_type]["target_monetary_value"] = prev_tm + Decimal(str(t.target_monetary_value))
            if achieved_mon is not None:
                prev_am = by_type[t.target_type]["achieved_monetary_value"] or Decimal("0.00")
                by_type[t.target_type]["achieved_monetary_value"] = prev_am + Decimal(str(achieved_mon))

        if t.product_id is not None:
            g_key = (
                t.scope_type,
                t.scope_id,
                t.period_type,
                t.period_start,
                t.period_end,
            )
            if g_key not in product_groups_map:
                product_groups_map[g_key] = {
                    "scope_type": t.scope_type,
                    "scope_id": t.scope_id,
                    "scope_name": _resolve_scope_name(db, t.scope_type, t.scope_id),
                    "period_type": t.period_type,
                    "period_start": t.period_start,
                    "period_end": t.period_end,
                    "total_computed_value": None,
                    "total_achieved_value": None,
                    "products": [],
                }
            grp = product_groups_map[g_key]
            is_qty = t.target_type in QUANTITY_TARGET_TYPES
            computed_val = (
                Decimal(str(t.target_monetary_value))
                if (is_qty and t.target_monetary_value is not None)
                else (Decimal(str(t.target_value)) if t.target_type in ("sales_value", "collection_value") else None)
            )
            ach_val = (
                achieved_mon
                if is_qty
                else (achieved if t.target_type in ("sales_value", "collection_value") else None)
            )
            if computed_val is not None:
                grp["total_computed_value"] = (grp["total_computed_value"] or Decimal("0.00")) + computed_val
            if ach_val is not None:
                grp["total_achieved_value"] = (grp["total_achieved_value"] or Decimal("0.00")) + Decimal(str(ach_val))
            grp["products"].append({
                "target_id": t.id,
                "product_id": t.product_id,
                "product_name": getattr(t.product, "name", None) if t.product else None,
                "target_type": t.target_type,
                "units": t.target_value if is_qty else None,
                "unit_price": getattr(t, "unit_price", None) if is_qty else None,
                "computed_value": computed_val,
                "achieved_units": achieved if is_qty else None,
                "achieved_value": ach_val,
            })

    # Compute attainment per type
    for tt, data in by_type.items():
        if data["target_value"] > 0:
            data["attainment_pct"] = (data["achieved_value"] / data["target_value"]) * Decimal("100")
        if data["target_monetary_value"] and data["target_monetary_value"] > 0 and data["achieved_monetary_value"] is not None:
            data["monetary_attainment_pct"] = (data["achieved_monetary_value"] / data["target_monetary_value"]) * Decimal("100")

    # Never aggregate incompatible units (e.g. EGP + visits + base units) into one overall %
    if len(by_type) == 1 and total_target_value > 0:
        overall_pct = (total_achieved_value / total_target_value) * Decimal("100")
    else:
        overall_pct = None
        if len(by_type) > 1:
            total_target_value = Decimal("0")
            total_achieved_value = Decimal("0")
            total_automatic_achieved = Decimal("0")
            total_approved_manual_achieved = Decimal("0")
            total_pending_manual_achieved = Decimal("0")

    active_count = len(targets)
    non_archived_q = base_q.where(Target.status != "archived")
    non_archived_subq = non_archived_q.subquery()
    total_count = db.execute(
        select(func.count(func.distinct(non_archived_subq.c.id)))
    ).scalar() or 0

    return {
        "total_targets": total_count,
        "active_targets": active_count,
        "total_target_value": total_target_value,
        "total_achieved_value": total_achieved_value,
        "total_automatic_achieved": total_automatic_achieved,
        "total_approved_manual_achieved": total_approved_manual_achieved,
        "total_pending_manual_achieved": total_pending_manual_achieved,
        "overall_attainment_pct": overall_pct,
        "by_type": by_type,
        "product_groups": list(product_groups_map.values()),
    }


def get_rep_leaderboard(
    db: Session,
    current_user: User,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> dict:
    if current_user.role not in ("admin", "first_line_manager", "business_unit_manager"):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Insufficient permissions for leaderboard.")

    q = select(Target).where(
        and_(Target.scope_type == "rep", Target.status == "active")
    )
    if period_start:
        q = q.where(Target.period_end >= date.fromisoformat(str(period_start)[:10]))
    if period_end:
        q = q.where(Target.period_start <= date.fromisoformat(str(period_end)[:10]))
    q = _apply_permission_filter(q, current_user, db)
    targets = db.execute(q).scalars().all()

    # Group by rep
    rep_data: Dict[str, dict] = {}
    for t in targets:
        rep_id_str = t.scope_id or ""
        rep_uid = _safe_uuid(rep_id_str)
        if not rep_uid:
            continue
        if rep_id_str not in rep_data:
            u = db.get(User, rep_uid)
            rep_data[rep_id_str] = {
                "rep_id": rep_uid,
                "rep_name": u.full_name if u else rep_id_str,
                "target_count": 0,
                "total_target_value": Decimal("0"),
                "total_achieved_value": Decimal("0"),
            }
        try:
            achieved, _, _, _, _ = compute_achievement(db, t)
        except Exception:
            achieved = Decimal("0")
        rep_data[rep_id_str]["target_count"] += 1
        rep_data[rep_id_str]["total_target_value"] += t.target_value
        rep_data[rep_id_str]["total_achieved_value"] += achieved

    entries = []
    for data in rep_data.values():
        pct = None
        if data["total_target_value"] > 0:
            pct = (data["total_achieved_value"] / data["total_target_value"]) * Decimal("100")
        entries.append({**data, "attainment_pct": pct})

    entries.sort(key=lambda x: x["attainment_pct"] or Decimal("0"), reverse=True)

    return {
        "items": entries,
        "period_start": period_start,
        "period_end": period_end,
    }


def allocate_from_parent_target(
    db: Session,
    parent_target_id: uuid.UUID,
    payload: Any,
    current_user: User,
) -> dict:
    """
    Distribute part or all of a parent target's unallocated amount to an eligible
    subordinate FLM (flm_team) or Rep (rep) within the manager's hierarchy.
    Uses SELECT ... FOR UPDATE on the parent target to prevent concurrent over-allocation.
    """
    from fastapi import HTTPException

    parent = db.execute(
        select(Target).where(Target.id == parent_target_id).with_for_update()
    ).scalar_one_or_none()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent target not found.")
    if parent.status != "active":
        raise HTTPException(status_code=400, detail="Parent target must be active to allocate from.")

    # Verify actor owns/manages the parent target
    if current_user.role == "admin":
        pass
    elif current_user.role == "business_unit_manager":
        if parent.scope_type != "bum" or parent.scope_id != str(current_user.id):
            raise HTTPException(status_code=403, detail="You can only allocate from your own assigned BUM target.")
    elif current_user.role == "first_line_manager":
        if parent.scope_type != "flm_team" or parent.scope_id != str(current_user.id):
            raise HTTPException(status_code=403, detail="You can only allocate from your own FLM team target.")
    else:
        raise HTTPException(status_code=403, detail="Only Admins, BUMs, or FLMs can allocate targets.")

    _assert_can_manage_target(db, current_user, payload.recipient_scope_type, payload.recipient_scope_id)

    already_allocated = Decimal(
        str(
            db.execute(
                select(func.coalesce(func.sum(Target.target_value), 0)).where(
                    Target.parent_target_id == parent.id,
                    Target.status != "archived",
                )
            ).scalar()
            or 0
        )
    )
    available_unallocated = max(Decimal("0"), Decimal(str(parent.target_value)) - already_allocated)
    amount = Decimal(str(payload.amount))

    if amount > available_unallocated:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Allocation amount ({amount}) exceeds remaining unallocated target ({available_unallocated}). "
                f"Assigned: {parent.target_value}, already allocated: {already_allocated}."
            ),
        )

    recipient_name = _resolve_scope_name(db, payload.recipient_scope_type, payload.recipient_scope_id) or payload.recipient_scope_id
    child_name = (payload.name or "").strip() or f"{parent.name} — {recipient_name}"

    child = Target(
        name=child_name,
        name_ar=parent.name_ar,
        target_type=parent.target_type,
        scope_type=payload.recipient_scope_type,
        scope_id=payload.recipient_scope_id,
        product_id=parent.product_id,
        period_type=parent.period_type,
        period_start=parent.period_start,
        period_end=parent.period_end,
        target_value=amount,
        parent_target_id=parent.id,
        status="active",
        notes=payload.notes,
        created_by_id=current_user.id,
        updated_by_id=current_user.id,
    )
    db.add(child)
    db.flush()

    db.add(
        TargetAuditLog(
            target_id=parent.id,
            action="allocated",
            actor_id=current_user.id,
            old_value={"unallocated_amount": str(available_unallocated)},
            new_value={
                "child_target_id": str(child.id),
                "recipient_scope_type": payload.recipient_scope_type,
                "recipient_scope_id": payload.recipient_scope_id,
                "recipient_name": recipient_name,
                "amount": str(amount),
                "remaining_unallocated": str(available_unallocated - amount),
            },
        )
    )
    db.add(
        TargetAuditLog(
            target_id=child.id,
            action="created",
            actor_id=current_user.id,
            old_value=None,
            new_value={
                "parent_target_id": str(parent.id),
                "target_value": str(amount),
                "scope_type": payload.recipient_scope_type,
                "scope_id": payload.recipient_scope_id,
            },
        )
    )
    db.commit()
    db.refresh(child)
    return _build_target_response(db, child, include_achievement=True)


def get_scope_options(db: Session, current_user: User) -> dict:
    """
    Returns selectable target scope options strictly limited to the authenticated user's
    role and organizational hierarchy. Unauthorized roles receive HTTP 403.
    """
    from fastapi import HTTPException
    from app.models.territory import Territory
    from app.models.sell_out import Distributor
    from app.services.org_scope import get_scoped_flm_ids, get_scoped_rep_ids

    role = current_user.role
    if role not in ("admin", "business_unit_manager", "first_line_manager", "rep"):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view target scope options.",
        )

    reps_q = select(User).where(and_(User.role == "rep", User.is_active.is_(True)))
    flms_q = select(User).where(and_(User.role == "first_line_manager", User.is_active.is_(True)))
    bums_q = select(User).where(and_(User.role == "business_unit_manager", User.is_active.is_(True)))

    if role == "admin":
        rep_rows = db.execute(reps_q.order_by(User.full_name)).scalars().all()
        flm_rows = db.execute(flms_q.order_by(User.full_name)).scalars().all()
        bum_rows = db.execute(bums_q.order_by(User.full_name)).scalars().all()
        territories = db.execute(select(Territory).where(Territory.is_active.is_(True)).order_by(Territory.name)).scalars().all()
        distributors = db.execute(select(Distributor).where(Distributor.is_active.is_(True)).order_by(Distributor.name)).scalars().all()
    elif role == "business_unit_manager":
        scoped_rep_ids = list(get_scoped_rep_ids(db, current_user, include_inactive=False) or set())
        scoped_flm_ids = list(get_scoped_flm_ids(db, current_user, include_inactive=False) or set())
        rep_rows = (
            db.execute(reps_q.where(User.id.in_(scoped_rep_ids)).order_by(User.full_name)).scalars().all()
            if scoped_rep_ids
            else []
        )
        flm_rows = (
            db.execute(flms_q.where(User.id.in_(scoped_flm_ids)).order_by(User.full_name)).scalars().all()
            if scoped_flm_ids
            else []
        )
        bum_rows = [current_user] if current_user.is_active else []
        territories = db.execute(select(Territory).where(Territory.is_active.is_(True)).order_by(Territory.name)).scalars().all()
        distributors = db.execute(select(Distributor).where(Distributor.is_active.is_(True)).order_by(Distributor.name)).scalars().all()
    elif role == "first_line_manager":
        scoped_rep_ids = list(get_scoped_rep_ids(db, current_user, include_inactive=False) or set())
        rep_rows = (
            db.execute(reps_q.where(User.id.in_(scoped_rep_ids)).order_by(User.full_name)).scalars().all()
            if scoped_rep_ids
            else []
        )
        flm_rows = [current_user] if current_user.is_active else []
        bum_rows = []
        territories = db.execute(select(Territory).where(Territory.is_active.is_(True)).order_by(Territory.name)).scalars().all()
        distributors = db.execute(select(Distributor).where(Distributor.is_active.is_(True)).order_by(Distributor.name)).scalars().all()
    else:  # rep
        rep_rows = [current_user] if current_user.is_active else []
        flm_rows = []
        bum_rows = []
        territories = []
        distributors = []

    return {
        "reps": [
            {"id": str(u.id), "name": u.full_name, "email": u.email}
            for u in rep_rows
        ],
        "flms": [
            {"id": str(u.id), "name": u.full_name, "email": u.email}
            for u in flm_rows
        ],
        "bums": [
            {"id": str(u.id), "name": u.full_name, "email": u.email}
            for u in bum_rows
        ],
        "territories": [{"id": str(t.id), "name": t.name} for t in territories],
        "distributors": [{"id": str(d.id), "name": d.name} for d in distributors],
    }

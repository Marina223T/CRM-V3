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
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

_CAIRO_TZ = ZoneInfo("Africa/Cairo")

_IDEMPOTENCY_LOCK = threading.Lock()
_IDEMPOTENCY_CACHE: Dict[Tuple[str, str], Tuple[uuid.UUID, float]] = {}
_IDEMPOTENCY_TTL_SECONDS = 300.0
_UUID_SCOPE_TYPES = {"rep", "flm_team", "territory", "distributor"}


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

from app.models.target import Target, TargetAuditLog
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


def _get_bu_rep_ids(db: Session, business_unit: str) -> List[uuid.UUID]:
    """Return UUIDs of all reps belonging to a business unit."""
    rows = db.execute(
        select(User.id).where(
            and_(User.business_unit == business_unit, User.role == "rep")
        )
    ).scalars().all()
    return list(rows)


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
    if st == "business_unit":
        return _get_bu_rep_ids(db, sid) if sid else []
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
    if scope_type == "flm_team":
        uid = _safe_uuid(scope_id)
        if not uid:
            return scope_id
        u = db.get(User, uid)
        return f"Team of {u.full_name}" if u else scope_id
    if scope_type == "business_unit":
        return scope_id  # already the BU name text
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
        tid = _safe_uuid(target.scope_id)
        if not tid:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.outerjoin(Distributor, Distributor.id == Invoice.distributor_id).outerjoin(HCO, HCO.id == Invoice.hco_id).where(
            or_(Distributor.territory_id == tid, HCO.territory_id == tid)
        )
        filters_applied["territory_id"] = target.scope_id
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), formula, source_tbl, filters_applied
        q = q.where(Invoice.distributor_id == did)
        filters_applied["invoice.distributor_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(
            or_(
                Invoice.employee_id.in_(rep_ids),
                and_(Invoice.employee_id.is_(None), Invoice.created_by_id.in_(rep_ids)),
            )
        )
        filters_applied["rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    return Decimal(str(result)), formula, source_tbl, filters_applied


def _calc_sales_quantity(db: Session, target: Target) -> Tuple[Decimal, str, str, dict]:
    """SUM(delivered_quantity in base units) for delivered dispatches in period."""
    rep_ids = _resolve_scope_rep_ids(db, target)

    q = (
        select(
            func.coalesce(
                func.sum(SellInDispatchLine.delivered_quantity),
                Decimal("0.0000"),
            )
        )
        .select_from(SellInDispatchLine)
        .join(SellInDispatch, SellInDispatch.id == SellInDispatchLine.dispatch_id)
        .join(SellInOrder, SellInOrder.id == SellInDispatch.order_id)
        .where(
            and_(
                SellInDispatch.status.in_(["delivered", "partially_delivered"]),
                SellInDispatch.dispatch_date >= target.period_start,
                SellInDispatch.dispatch_date <= target.period_end,
            )
        )
    )

    filters_applied: dict = {
        "dispatch.status": "delivered|partially_delivered",
        "dispatch.dispatch_date": f"{target.period_start}..{target.period_end}",
    }

    if target.scope_type == "territory":
        tid = _safe_uuid(target.scope_id)
        if not tid:
            return Decimal("0.0000"), "SUM(dispatch_line.delivered_quantity) WHERE dispatch.status IN (delivered, partially_delivered)", "sell_in_dispatch_lines ⋈ sell_in_dispatches ⋈ sell_in_orders", filters_applied
        q = q.where(SellInOrder.territory_id == tid)
        filters_applied["order.territory_id"] = target.scope_id
    elif target.scope_type == "distributor":
        did = _safe_uuid(target.scope_id)
        if not did:
            return Decimal("0.0000"), "SUM(dispatch_line.delivered_quantity) WHERE dispatch.status IN (delivered, partially_delivered)", "sell_in_dispatch_lines ⋈ sell_in_dispatches ⋈ sell_in_orders", filters_applied
        q = q.where(SellInOrder.distributor_id == did)
        filters_applied["order.distributor_id"] = target.scope_id
    elif rep_ids is not None:
        q = q.where(SellInOrder.rep_id.in_(rep_ids))
        filters_applied["order.rep_id"] = [str(r) for r in rep_ids]

    if target.product_id:
        q = q.where(SellInDispatchLine.product_id == target.product_id)
        filters_applied["product_id"] = str(target.product_id)

    result = db.execute(q).scalar() or Decimal("0.0000")
    formula = "SUM(dispatch_line.delivered_quantity) WHERE dispatch.status IN (delivered, partially_delivered)"
    return Decimal(str(result)), formula, "sell_in_dispatch_lines ⋈ sell_in_dispatches ⋈ sell_in_orders", filters_applied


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
        tid = _safe_uuid(target.scope_id)
        if not tid:
            return Decimal("0.0000"), "SUM(sell_out_line.quantity) WHERE transaction.transaction_type='sale'", "sell_out_lines ⋈ sell_out_transactions", filters_applied
        q = q.where(SellOutTransaction.territory_id == tid)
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

    if rep_ids is not None:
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

    if rep_ids is not None:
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
        tid = _safe_uuid(target.scope_id)
        if not tid:
            return Decimal("0.0000"), "SUM(cash_receipt_allocations.allocated_amount) WHERE receipt.status='confirmed'", "cash_receipt_allocations ⋈ cash_receipts ⋈ invoices", filters_applied
        q = q.where(SellInOrder.territory_id == tid)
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


def compute_achievement(db: Session, target: Target) -> Tuple[Decimal, Decimal, str, str, dict]:
    """
    Returns (achieved_value, achievement_pct, formula, source_table, filters_applied).
    achievement_pct = (achieved / target_value) * 100
    """
    calc = CALCULATORS[target.target_type]
    achieved, formula, source, filters = calc(db, target)
    if target.target_value and target.target_value > 0:
        pct = (achieved / target.target_value) * Decimal("100")
    else:
        pct = Decimal("0.00")
    return achieved, pct, formula, source, filters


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
        # Targets scoped to their team (flm_team scope pointing at this FLM)
        # or to any rep in their direct team
        rep_ids = _get_subordinate_rep_ids(db, current_user.id)
        rep_id_strs = [str(r) for r in rep_ids]
        return q.where(
            or_(
                and_(Target.scope_type == "flm_team", Target.scope_id == str(current_user.id)),
                and_(Target.scope_type == "rep", Target.scope_id.in_(rep_id_strs)),
            )
        )

    if role == "business_unit_manager":
        bu = current_user.business_unit
        rep_ids = _get_bu_rep_ids(db, bu) if bu else []
        rep_id_strs = [str(r) for r in rep_ids]
        flm_ids = db.execute(
            select(User.id).where(
                and_(User.business_unit == bu, User.role == "first_line_manager")
            )
        ).scalars().all()
        flm_id_strs = [str(f) for f in flm_ids]
        conditions = [
            and_(Target.scope_type == "business_unit", Target.scope_id == bu),
        ]
        if rep_id_strs:
            conditions.append(and_(Target.scope_type == "rep", Target.scope_id.in_(rep_id_strs)))
        if flm_id_strs:
            conditions.append(and_(Target.scope_type == "flm_team", Target.scope_id.in_(flm_id_strs)))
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
    achievement_pct = None
    if include_achievement:
        try:
            av, ap, _, _, _ = compute_achievement(db, target)
            achieved_value = av
            achievement_pct = ap
        except Exception:
            pass  # Non-fatal — still return target metadata

    created_by_name = None
    if target.created_by:
        created_by_name = target.created_by.full_name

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
        "achieved_value": achieved_value,
        "achievement_pct": achievement_pct,
        "status": target.status,
        "notes": target.notes,
        "created_by_id": target.created_by_id,
        "created_by_name": created_by_name,
        "updated_by_id": target.updated_by_id,
        "created_at": target.created_at,
        "updated_at": target.updated_at,
    }


def create_target(
    db: Session,
    payload: TargetCreate,
    current_user: User,
    idempotency_key: Optional[str] = None,
) -> dict:
    from fastapi import HTTPException

    _assert_admin(current_user)

    if payload.period_end <= payload.period_start:
        raise HTTPException(status_code=422, detail="period_end must be after period_start.")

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
    elif payload.scope_type == "business_unit":
        raw_bu = (payload.scope_id or "").strip()
        if not raw_bu:
            raise HTTPException(
                status_code=422,
                detail="scope_id (Business Unit name) is required for scope_type 'business_unit'.",
            )
        normalized_scope_id = raw_bu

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


def get_target(db: Session, target_id: uuid.UUID, current_user: User) -> dict:
    target = db.get(Target, target_id)
    if not target:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Target not found.")
    return _build_target_response(db, target, include_achievement=True)


def get_target_achievement(db: Session, target_id: uuid.UUID, current_user: User) -> dict:
    target = db.get(Target, target_id)
    if not target:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Target not found.")

    achieved, pct, formula, source, filters = compute_achievement(db, target)
    return {
        "target_id": target.id,
        "target_type": target.target_type,
        "target_value": target.target_value,
        "achieved_value": achieved,
        "achievement_pct": pct,
        "formula": formula,
        "source_table": source,
        "filters_applied": filters,
        "period_start": target.period_start,
        "period_end": target.period_end,
    }


def update_target(db: Session, target_id: uuid.UUID, payload: TargetUpdate, current_user: User) -> dict:
    _assert_admin(current_user)
    target = db.get(Target, target_id)
    if not target:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Target not found.")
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
    q = select(Target).where(Target.status == "active")
    q = _apply_permission_filter(q, current_user, db)
    targets = db.execute(q).scalars().all()

    total_target_value = Decimal("0")
    total_achieved_value = Decimal("0")
    by_type: Dict[str, Dict[str, Any]] = {}

    for t in targets:
        try:
            achieved, pct, _, _, _ = compute_achievement(db, t)
        except Exception:
            achieved = Decimal("0")

        total_target_value += t.target_value
        total_achieved_value += achieved

        if t.target_type not in by_type:
            by_type[t.target_type] = {
                "target_count": 0,
                "target_value": Decimal("0"),
                "achieved_value": Decimal("0"),
                "attainment_pct": None,
            }
        by_type[t.target_type]["target_count"] += 1
        by_type[t.target_type]["target_value"] += t.target_value
        by_type[t.target_type]["achieved_value"] += achieved

    # Compute attainment per type
    for tt, data in by_type.items():
        if data["target_value"] > 0:
            data["attainment_pct"] = (data["achieved_value"] / data["target_value"]) * Decimal("100")

    # Never aggregate incompatible units (e.g. EGP + visits + base units) into one overall %
    if len(by_type) == 1 and total_target_value > 0:
        overall_pct = (total_achieved_value / total_target_value) * Decimal("100")
    else:
        overall_pct = None
        if len(by_type) > 1:
            total_target_value = Decimal("0")
            total_achieved_value = Decimal("0")

    active_count = len(targets)
    total_count = db.execute(select(func.count(Target.id))).scalar() or 0

    return {
        "total_targets": total_count,
        "active_targets": active_count,
        "total_target_value": total_target_value,
        "total_achieved_value": total_achieved_value,
        "overall_attainment_pct": overall_pct,
        "by_type": by_type,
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

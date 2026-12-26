"""
Phase 2H — Cash In Service

Business rules enforced here:
1. Cash only. No other payment method.
2. Receipt amount must equal the total of all allocations (fully balanced).
3. Each allocated invoice must belong to the same distributor as the receipt.
4. Allocations can only be made against 'issued' or 'partially_paid' invoices.
   ('draft', 'voided', 'fully_credited' are rejected.)
5. Allocated amount cannot exceed the invoice's remaining receivable at time of payment.
6. Voiding a receipt reverses all allocations and restores invoice remaining_receivable.
7. Concurrency-safe via SELECT … FOR UPDATE on Invoice rows.
8. Idempotency protection on receipt creation.
9. Full audit logging.
"""

import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, and_, cast
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Session

from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.hco import HCO
from app.models.invoice import Invoice, CreditNote
from app.models.sell_out import Distributor
from app.models.user import User
from app.schemas.cash_in import (
    CashReceiptCreate,
    CashReceiptVoidRequest,
)
from app.services.audit_service import log_action
from app.services.financial_reconciliation_service import (
    FinancialIntegrityError,
    FinancialReconciliationService,
)

logger = logging.getLogger("navigen.cash_in")

# Invoice statuses that can accept payment allocations
PAYABLE_STATUSES = {"issued", "partially_credited", "partially_paid"}


# ─── Sequence Generator ────────────────────────────────────────────────────────

def _next_receipt_number(db: Session) -> str:
    total = db.query(func.count(CashReceipt.id)).scalar() or 0
    candidate = f"RCP-{total + 1:04d}"
    idx = 1
    while db.query(CashReceipt.id).filter(CashReceipt.receipt_number == candidate).first():
        candidate = f"RCP-{total + 1 + idx:04d}"
        idx += 1
    return candidate


# ─── Scoping helper ──────────────────────────────────────────────────────────

def _accessible_distributor_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of distributor UUIDs the current user may access.
    Returns None for Admin (unrestricted global access).
    For other roles, scope is based on associated rep territory assignments.
    """
    if current_user.role == "admin":
        return None


    # For rep/bum: scope to distributors linked to their orders
    from sqlalchemy import or_
    from app.models.sell_in import SellInOrder
    from app.models.invoice import Invoice as Inv

    q = db.query(Inv.distributor_id).distinct()

    if current_user.role == "rep":
        q = q.filter(or_(Inv.created_by_id == current_user.id, Inv.employee_id == current_user.id))
    elif current_user.role == "business_unit_manager":
        from app.services.org_scope import get_scoped_rep_ids

        rep_ids = list(get_scoped_rep_ids(db, current_user, include_inactive=True) or set())
        if rep_ids:
            q = q.outerjoin(SellInOrder, Inv.order_id == SellInOrder.id).filter(
                or_(
                    SellInOrder.rep_id.in_(rep_ids),
                    Inv.employee_id.in_(rep_ids),
                    Inv.created_by_id.in_(rep_ids),
                    Inv.created_by_id == current_user.id,
                )
            )
        else:
            q = q.filter(Inv.created_by_id == current_user.id)
    else:
        return []

    return [row[0] for row in q.all()]


# ─── Enrich helpers ───────────────────────────────────────────────────────────

def _enrich_receipt(receipt: CashReceipt) -> Dict[str, Any]:
    allocs = []
    for a in (receipt.allocations or []):
        inv = a.invoice
        allocs.append({
            "id": str(a.id),
            "receipt_id": str(a.receipt_id),
            "invoice_id": str(a.invoice_id),
            "invoice_number": inv.invoice_number if inv else None,
            "order_number": (inv.order_number or inv.invoice_number) if inv else None,
            "distributor_id": str(inv.distributor_id) if (inv and inv.distributor_id) else None,
            "allocated_amount": a.allocated_amount,
            "created_at": a.created_at,
        })
    return {
        "id": str(receipt.id),
        "receipt_number": receipt.receipt_number,
        "distributor_id": str(receipt.distributor_id) if receipt.distributor_id else None,
        "distributor_name": receipt.distributor.name if receipt.distributor else None,
        "hco_id": str(receipt.hco_id) if receipt.hco_id else None,
        "hco_name": receipt.hco.name if receipt.hco else None,
        "receipt_date": receipt.receipt_date,
        "currency": receipt.currency,
        "amount": receipt.amount,
        "unallocated_amount": receipt.unallocated_amount,
        "status": receipt.status,
        "notes": receipt.notes,
        "created_by_id": str(receipt.created_by_id),
        "created_by_name": receipt.creator.full_name if receipt.creator else None,
        "voided_by_id": str(receipt.voided_by_id) if receipt.voided_by_id else None,
        "voided_by_name": receipt.voider.full_name if receipt.voider else None,
        "voided_at": receipt.voided_at,
        "void_reason": receipt.void_reason,
        "idempotency_key": receipt.idempotency_key,
        "allocations": allocs,
        "created_at": receipt.created_at,
        "updated_at": receipt.updated_at,
    }


# ─── Cash In Service ──────────────────────────────────────────────────────────

class CashInService:

    # ── 1. Create Cash Receipt ─────────────────────────────────────────────────

    @staticmethod
    def create_receipt(
        db: Session,
        payload: CashReceiptCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Record a confirmed cash collection:
        - Validates distributor exists and is accessible to the current user.
        - Locks each invoice FOR UPDATE.
        - Validates invoice belongs to the same distributor.
        - Validates invoice is in a payable status.
        - Validates allocated amount ≤ remaining receivable.
        - Validates total allocations == receipt amount (fully balanced).
        - Updates each invoice's remaining_receivable.
        - Transitions invoice status to 'partially_paid' or 'fully_paid'.
        - Full audit log entry.
        """

        # Idempotency check
        if payload.idempotency_key:
            dup = db.query(CashReceipt).filter(
                CashReceipt.idempotency_key == payload.idempotency_key
            ).first()
            if dup:
                return _enrich_receipt(dup)

        # Verify counterparty (either distributor_id OR hco_id)
        accessible = _accessible_distributor_ids(db, current_user)
        if payload.distributor_id is not None:
            distributor = db.query(Distributor).filter(
                Distributor.id == payload.distributor_id
            ).first()
            if not distributor:
                raise HTTPException(status_code=404, detail="Distributor not found.")
            if accessible is not None and payload.distributor_id not in accessible:
                raise HTTPException(
                    status_code=403,
                    detail="You do not have permission to record payments for this distributor.",
                )
        elif payload.hco_id is not None:
            hco = db.query(HCO).filter(HCO.id == payload.hco_id).first()
            if not hco:
                raise HTTPException(status_code=404, detail="HCO / Pharmacy not found.")
        else:
            raise HTTPException(status_code=400, detail="Either distributor_id or hco_id is required.")

        now = datetime.now(timezone.utc)
        receipt_id = uuid.uuid4()
        invoice_updates = []  # (invoice, allocated_amount)
        unallocated_amount = Decimal("0.00")

        if payload.allocations:
            # Explicit manual allocation mode (preserves exact existing behavior)
            seen_invoice_ids = set()
            for al in payload.allocations:
                if al.invoice_id in seen_invoice_ids:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Duplicate allocation for invoice {al.invoice_id} in this request.",
                    )
                seen_invoice_ids.add(al.invoice_id)

            total_allocated = sum(al.allocated_amount for al in payload.allocations)
            if total_allocated != payload.amount:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Total allocations ({total_allocated} EGP) must exactly equal "
                        f"the receipt amount ({payload.amount} EGP). "
                        "Adjust your allocations to fully balance the receipt."
                    ),
                )

            for al in payload.allocations:
                inv = (
                    db.query(Invoice)
                    .filter(Invoice.id == al.invoice_id)
                    .with_for_update()
                    .first()
                )
                if not inv:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Invoice {al.invoice_id} not found.",
                    )

                if payload.distributor_id is not None and inv.distributor_id != payload.distributor_id:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Invoice {inv.invoice_number} belongs to a different distributor. "
                            "Cross-distributor payment allocation is not permitted."
                        ),
                    )
                if payload.hco_id is not None and inv.hco_id != payload.hco_id:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Invoice {inv.invoice_number} belongs to a different HCO / Pharmacy. "
                            "Cross-counterparty payment allocation is not permitted."
                        ),
                    )

                if inv.status not in ("issued", "partially_credited", "partially_paid"):
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Invoice {inv.invoice_number} is in status '{inv.status}' and "
                            "cannot receive payment allocations. Only 'issued', "
                            "'partially_credited', or 'partially_paid' invoices are eligible."
                        ),
                    )

                FinancialReconciliationService.validate_payable_amount(db, inv, al.allocated_amount)
                invoice_updates.append((inv, al.allocated_amount))
        else:
            # Account-level collection: automatic FIFO allocation to oldest open invoices,
            # with any excess retained as unallocated credit balance (رصيد دائن).
            if not getattr(payload, "auto_allocate_fifo", True):
                raise HTTPException(status_code=400, detail="At least one invoice allocation is required.")

            open_q = db.query(Invoice).filter(
                Invoice.status.in_(("issued", "partially_credited", "partially_paid")),
                Invoice.remaining_receivable > Decimal("0.00"),
            )
            if payload.distributor_id is not None:
                open_q = open_q.filter(Invoice.distributor_id == payload.distributor_id)
            else:
                open_q = open_q.filter(Invoice.hco_id == payload.hco_id)

            open_invoices = (
                open_q.order_by(Invoice.issue_date.asc(), Invoice.created_at.asc())
                .with_for_update()
                .all()
            )
            remaining_cash = payload.amount
            for inv in open_invoices:
                if remaining_cash <= Decimal("0.00"):
                    break
                state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)
                if state.remaining_receivable <= Decimal("0.00"):
                    continue
                alloc_amt = min(remaining_cash, state.remaining_receivable)
                if alloc_amt > Decimal("0.00"):
                    invoice_updates.append((inv, alloc_amt))
                    remaining_cash -= alloc_amt
            unallocated_amount = remaining_cash

        # Create receipt record
        receipt = CashReceipt(
            id=receipt_id,
            receipt_number=_next_receipt_number(db),
            distributor_id=payload.distributor_id,
            hco_id=payload.hco_id,
            receipt_date=payload.receipt_date,
            currency="EGP",
            amount=payload.amount,
            unallocated_amount=unallocated_amount,
            status="confirmed",
            notes=payload.notes,
            created_by_id=current_user.id,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(receipt)
        db.flush()

        # Create allocation records
        affected_invoice_ids = set()
        for inv, alloc_amount in invoice_updates:
            alloc = CashReceiptAllocation(
                id=uuid.uuid4(),
                receipt_id=receipt.id,
                invoice_id=inv.id,
                allocated_amount=alloc_amount,
                created_at=now,
            )
            db.add(alloc)
            affected_invoice_ids.add(inv.id)

        db.flush()

        # Authoritatively reconcile each affected invoice's remaining_receivable and status
        for inv_id in affected_invoice_ids:
            FinancialReconciliationService.reconcile_invoice(db, inv_id, for_update=True)

        log_action(
            db=db,
            action="CASH_RECEIPT_CREATED",
            actor_id=current_user.id,
            target_type="CashReceipt",
            target_id=str(receipt.id),
            new_value={
                "receipt_number": receipt.receipt_number,
                "amount": str(payload.amount),
                "distributor_id": str(payload.distributor_id) if payload.distributor_id else None,
                "hco_id": str(payload.hco_id) if payload.hco_id else None,
                "allocations": [
                    {"invoice_id": str(inv.id), "amount": str(alloc_amt)}
                    for inv, alloc_amt in invoice_updates
                ],
                "unallocated_credit": str(unallocated_amount),
            },
        )

        db.commit()
        db.refresh(receipt)
        return _enrich_receipt(receipt)

    # ── 2. Void Receipt ────────────────────────────────────────────────────────

    @staticmethod
    def void_receipt(
        db: Session,
        receipt_id: uuid.UUID,
        payload: CashReceiptVoidRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Authorized reversal of a confirmed receipt.
        - Reps cannot void receipts.
        - Restores each invoice's remaining_receivable from the reversed allocation.
        - Full audit trail.
        """
        if current_user.role == "rep":
            raise HTTPException(
                status_code=403,
                detail="Medical Representatives cannot void cash receipts.",
            )

        receipt = (
            db.query(CashReceipt)
            .filter(CashReceipt.id == receipt_id)
            .with_for_update()
            .first()
        )
        if not receipt:
            raise HTTPException(status_code=404, detail="Cash receipt not found.")

        if receipt.status == "voided":
            raise HTTPException(status_code=400, detail="This receipt has already been voided.")

        # Scope check
        accessible = _accessible_distributor_ids(db, current_user)
        if accessible is not None and receipt.distributor_id is not None and receipt.distributor_id not in accessible:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to void this receipt.",
            )

        now = datetime.now(timezone.utc)

        # Collect affected invoice IDs from allocations
        affected_invoice_ids = {alloc.invoice_id for alloc in (receipt.allocations or [])}

        receipt.status = "voided"
        receipt.voided_by_id = current_user.id
        receipt.voided_at = now
        receipt.void_reason = payload.reason
        receipt.updated_at = now

        db.flush()

        # Authoritatively reconcile each affected invoice's remaining_receivable and status
        for inv_id in affected_invoice_ids:
            FinancialReconciliationService.reconcile_invoice(db, inv_id, for_update=True)

        log_action(
            db=db,
            action="CASH_RECEIPT_VOIDED",
            actor_id=current_user.id,
            target_type="CashReceipt",
            target_id=str(receipt.id),
            new_value={
                "receipt_number": receipt.receipt_number,
                "reason": payload.reason,
            },
        )

        db.commit()
        db.refresh(receipt)
        return _enrich_receipt(receipt)

    # ── 3. List Receipts ───────────────────────────────────────────────────────

    @staticmethod
    def list_receipts(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        status_filter: Optional[str] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        invoice_number: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:

        q = db.query(CashReceipt)

        # Scope
        accessible = _accessible_distributor_ids(db, current_user)
        if accessible is not None:
            if not accessible:
                return {"items": [], "total": 0, "page": page, "page_size": page_size}
            q = q.filter(CashReceipt.distributor_id.in_(accessible))

        if distributor_id:
            q = q.filter(CashReceipt.distributor_id == distributor_id)
        if status_filter:
            q = q.filter(CashReceipt.status == status_filter)
        if date_from:
            q = q.filter(CashReceipt.receipt_date >= date_from)
        if date_to:
            q = q.filter(CashReceipt.receipt_date <= date_to)

        # Filter by invoice number (via allocations join)
        if invoice_number:
            q = q.join(CashReceiptAllocation, CashReceipt.id == CashReceiptAllocation.receipt_id)
            q = q.join(Invoice, CashReceiptAllocation.invoice_id == Invoice.id)
            q = q.filter(Invoice.invoice_number.ilike(f"%{invoice_number}%"))

        total = q.count()
        receipts = (
            q.order_by(CashReceipt.receipt_date.desc(), CashReceipt.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "items": [_enrich_receipt(r) for r in receipts],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    # ── 4. Get Single Receipt ──────────────────────────────────────────────────

    @staticmethod
    def get_receipt(
        db: Session,
        receipt_id: uuid.UUID,
        current_user: User,
    ) -> Dict[str, Any]:

        receipt = db.query(CashReceipt).filter(CashReceipt.id == receipt_id).first()
        if not receipt:
            raise HTTPException(status_code=404, detail="Cash receipt not found.")

        accessible = _accessible_distributor_ids(db, current_user)
        if accessible is not None and receipt.distributor_id is not None and receipt.distributor_id not in accessible:
            raise HTTPException(status_code=403, detail="You do not have access to this receipt.")

        return _enrich_receipt(receipt)

    # ── 5. Dashboard KPIs ──────────────────────────────────────────────────────

    @staticmethod
    def get_kpis(
        db: Session,
        current_user: User,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Real KPIs derived from confirmed database records.
        collection_rate = (total_collected / total_invoiced) * 100 if total_invoiced > 0 else 0
        """

        accessible = _accessible_distributor_ids(db, current_user)

        # Total collected from confirmed receipts in period
        receipts_q = db.query(CashReceipt).filter(CashReceipt.status == "confirmed")
        if accessible is not None:
            if not accessible:
                return {
                    "total_collected": Decimal("0.00"),
                    "receipt_count": 0,
                    "outstanding_receivables": Decimal("0.00"),
                    "overdue_receivables": Decimal("0.00"),
                    "collection_rate": Decimal("0.00"),
                    "period_start": date_from,
                    "period_end": date_to,
                }
            receipts_q = receipts_q.filter(CashReceipt.distributor_id.in_(accessible))
        if date_from:
            receipts_q = receipts_q.filter(CashReceipt.receipt_date >= date_from)
        if date_to:
            receipts_q = receipts_q.filter(CashReceipt.receipt_date <= date_to)

        total_collected = db.query(
            func.coalesce(func.sum(CashReceipt.amount), Decimal("0.00"))
        ).filter(
            CashReceipt.status == "confirmed",
            *(
                [CashReceipt.distributor_id.in_(accessible)]
                if accessible is not None else []
            ),
            *(
                [CashReceipt.receipt_date >= date_from] if date_from else []
            ),
            *(
                [CashReceipt.receipt_date <= date_to] if date_to else []
            ),
        ).scalar() or Decimal("0.00")

        receipt_count = receipts_q.count()

        # Outstanding receivables from issued invoices
        inv_q = db.query(Invoice).filter(
            Invoice.status.in_(["issued", "partially_credited", "partially_paid"])
        )
        if accessible is not None:
            inv_q = inv_q.filter(Invoice.distributor_id.in_(accessible))

        # Compute outstanding as sum of remaining_receivable minus confirmed payments
        outstanding = Decimal("0.00")
        today = date.today()
        overdue = Decimal("0.00")

        invoices = inv_q.all()
        for inv in invoices:
            # live remaining = remaining_receivable (already reduced by prior payments in service)
            if inv.remaining_receivable > Decimal("0.00"):
                outstanding += inv.remaining_receivable
                eff_due = FinancialReconciliationService.effective_due_date(inv)
                if eff_due and eff_due < today:
                    overdue += inv.remaining_receivable

        # Total net invoiced in period (all issued+, minus approved credits)
        total_inv_q = db.query(
            func.coalesce(func.sum(Invoice.total_amount - Invoice.credited_amount), Decimal("0.00"))
        ).filter(
            Invoice.status.in_(["issued", "partially_credited", "partially_paid", "fully_paid", "fully_credited"])
        )
        if accessible is not None:
            total_inv_q = total_inv_q.filter(Invoice.distributor_id.in_(accessible))
        if date_from:
            total_inv_q = total_inv_q.filter(Invoice.issue_date >= date_from)
        if date_to:
            total_inv_q = total_inv_q.filter(Invoice.issue_date <= date_to)

        net_invoiced = total_inv_q.scalar() or Decimal("0.00")

        # Cohort-matched collections: confirmed allocations in period for invoices issued in same period
        cohort_q = (
            db.query(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")))
            .join(CashReceipt, CashReceiptAllocation.receipt_id == CashReceipt.id)
            .join(Invoice, CashReceiptAllocation.invoice_id == Invoice.id)
            .filter(
                CashReceipt.status == "confirmed",
                Invoice.status.in_(["issued", "partially_credited", "partially_paid", "fully_paid", "fully_credited"]),
            )
        )
        if accessible is not None:
            cohort_q = cohort_q.filter(Invoice.distributor_id.in_(accessible))
        if date_from:
            cohort_q = cohort_q.filter(CashReceipt.receipt_date >= date_from, Invoice.issue_date >= date_from)
        if date_to:
            cohort_q = cohort_q.filter(CashReceipt.receipt_date <= date_to, Invoice.issue_date <= date_to)
        cohort_collected = cohort_q.scalar() or Decimal("0.00")

        collection_rate = Decimal("0.00")
        if net_invoiced > Decimal("0.00"):
            collection_rate = (cohort_collected / net_invoiced * Decimal("100")).quantize(Decimal("0.01"))

        credit_q = db.query(
            func.coalesce(func.sum(CashReceipt.unallocated_amount), Decimal("0.00"))
        ).filter(CashReceipt.status == "confirmed")
        if accessible is not None:
            credit_q = credit_q.filter(CashReceipt.distributor_id.in_(accessible))
        credit_balance = credit_q.scalar() or Decimal("0.00")

        return {
            "total_collected": total_collected,
            "receipt_count": receipt_count,
            "outstanding_receivables": outstanding,
            "credit_balance": credit_balance,
            "net_receivables": outstanding - credit_balance,
            "overdue_receivables": overdue,
            "collection_rate": collection_rate,
            "period_start": date_from,
            "period_end": date_to,
        }

    # ── 6. Collection Trend ────────────────────────────────────────────────────

    @staticmethod
    def get_trend(
        db: Session,
        current_user: User,
        granularity: str = "monthly",
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:

        accessible = _accessible_distributor_ids(db, current_user)

        receipts_q = db.query(CashReceipt).filter(CashReceipt.status == "confirmed")
        if accessible is not None:
            if not accessible:
                return {"granularity": granularity, "points": []}
            receipts_q = receipts_q.filter(CashReceipt.distributor_id.in_(accessible))
        if date_from:
            receipts_q = receipts_q.filter(CashReceipt.receipt_date >= date_from)
        if date_to:
            receipts_q = receipts_q.filter(CashReceipt.receipt_date <= date_to)

        receipts = receipts_q.order_by(CashReceipt.receipt_date.asc()).all()

        # Aggregate
        agg: Dict[str, Dict] = {}
        for r in receipts:
            if granularity == "daily":
                label = r.receipt_date.strftime("%Y-%m-%d")
            else:
                label = r.receipt_date.strftime("%Y-%m")
            if label not in agg:
                agg[label] = {"total_collected": Decimal("0.00"), "receipt_count": 0}
            agg[label]["total_collected"] += r.amount
            agg[label]["receipt_count"] += 1

        points = [
            {"period_label": k, "total_collected": v["total_collected"], "receipt_count": v["receipt_count"]}
            for k, v in sorted(agg.items())
        ]
        return {"granularity": granularity, "points": points}

    # ── 7. Distributor AR Summary ──────────────────────────────────────────────

    @staticmethod
    def get_distributor_ar_summary(
        db: Session,
        current_user: User,
    ) -> Dict[str, Any]:
        from app.models.hco import HCO


        accessible = _accessible_distributor_ids(db, current_user)

        dist_q = db.query(Distributor)
        if accessible is not None:
            dist_q = dist_q.filter(Distributor.id.in_(accessible)) if accessible else dist_q.filter(False)

        distributors = dist_q.order_by(Distributor.name.asc()).all()
        today = date.today()
        items = []
        for dist in distributors:
            balances = FinancialReconciliationService.get_distributor_balances(db, dist.id)
            invoices = (
                db.query(Invoice)
                .filter(
                    Invoice.distributor_id == dist.id,
                    Invoice.status.in_(["issued", "partially_credited", "partially_paid"]),
                    Invoice.remaining_receivable > Decimal("0.00"),
                )
                .all()
            )
            overdue = sum(
                inv.remaining_receivable
                for inv in invoices
                if (eff_due := FinancialReconciliationService.effective_due_date(inv)) and eff_due < today
            )
            credit_balance = (
                db.query(func.coalesce(func.sum(CashReceipt.unallocated_amount), Decimal("0.00")))
                .filter(
                    CashReceipt.distributor_id == dist.id,
                    CashReceipt.status == "confirmed",
                )
                .scalar()
            ) or Decimal("0.00")
            receipt_count = (
                db.query(func.count(CashReceipt.id))
                .filter(
                    CashReceipt.distributor_id == dist.id,
                    CashReceipt.status == "confirmed",
                )
                .scalar()
            ) or 0

            items.append({
                "distributor_id": str(dist.id),
                "distributor_name": dist.name,
                "counterparty_id": str(dist.id),
                "counterparty_type": "distributor",
                "eligible_invoices_count": len(invoices),
                "total_invoiced": balances["total_invoiced"],
                "total_credited": balances["total_credited"],
                "total_paid": balances["total_paid"] + credit_balance,
                "outstanding": balances["outstanding"],
                "credit_balance": credit_balance,
                "net_balance": balances["outstanding"] - credit_balance,
                "overdue": overdue,
                "grace_period_days": dist.grace_period_days,
                "receipt_count": receipt_count,
            })

        # Also include HCO counterparties that have non-draft/non-voided invoices or cash receipts
        hco_ids_from_inv = {
            r[0]
            for r in db.query(Invoice.hco_id)
            .filter(Invoice.hco_id.is_not(None), Invoice.status.notin_(["draft", "voided"]))
            .distinct()
            .all()
        }
        hco_ids_from_rcp = {
            r[0]
            for r in db.query(CashReceipt.hco_id)
            .filter(CashReceipt.hco_id.is_not(None), CashReceipt.status == "confirmed")
            .distinct()
            .all()
        }
        hco_ids = hco_ids_from_inv | hco_ids_from_rcp
        if hco_ids:
            hco_q = db.query(HCO).filter(HCO.id.in_(hco_ids)).order_by(HCO.name.asc())
            if current_user.role != "admin":
                if current_user.role in ("business_unit_manager", "rep"):
                    from app.services.org_scope import get_scoped_rep_ids

                    scoped_reps = get_scoped_rep_ids(db, current_user) or set()
                    hco_q = hco_q.filter(HCO.assigned_rep_id.in_(scoped_reps)) if scoped_reps else hco_q.filter(False)
                else:
                    hco_q = hco_q.filter(False)
            for hco in hco_q.all():
                balances = FinancialReconciliationService.get_hco_balances(db, hco.id)
                invoices = (
                    db.query(Invoice)
                    .filter(
                        Invoice.hco_id == hco.id,
                        Invoice.status.in_(["issued", "partially_credited", "partially_paid"]),
                        Invoice.remaining_receivable > Decimal("0.00"),
                    )
                    .all()
                )
                overdue = sum(
                    inv.remaining_receivable
                    for inv in invoices
                    if (eff_due := FinancialReconciliationService.effective_due_date(inv)) and eff_due < today
                )
                credit_balance = (
                    db.query(func.coalesce(func.sum(CashReceipt.unallocated_amount), Decimal("0.00")))
                    .filter(
                        CashReceipt.hco_id == hco.id,
                        CashReceipt.status == "confirmed",
                    )
                    .scalar()
                ) or Decimal("0.00")
                receipt_count = (
                    db.query(func.count(CashReceipt.id))
                    .filter(
                        CashReceipt.hco_id == hco.id,
                        CashReceipt.status == "confirmed",
                    )
                    .scalar()
                ) or 0
                items.append({
                    "distributor_id": str(hco.id),
                    "distributor_name": hco.name,
                    "counterparty_id": str(hco.id),
                    "counterparty_type": "hco",
                    "eligible_invoices_count": len(invoices),
                    "total_invoiced": balances["total_invoiced"],
                    "total_credited": balances["total_credited"],
                    "total_paid": balances["total_paid"] + credit_balance,
                    "outstanding": balances["outstanding"],
                    "credit_balance": credit_balance,
                    "net_balance": balances["outstanding"] - credit_balance,
                    "overdue": overdue,
                    "grace_period_days": None,
                    "receipt_count": receipt_count,
                })

        return {"items": items, "total": len(items)}

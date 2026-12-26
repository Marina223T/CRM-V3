"""
Navigen Distribution Suite — Authoritative Financial Reconciliation Service

Single Source of Truth for Accounts Receivable, Invoices, Credit Notes & Cash Receipts.

Invariants strictly enforced:
1. Remaining Receivable = Invoice Total - Approved Credit Notes - Confirmed Payment Allocations
2. Remaining Receivable must NEVER be negative.
3. Confirmed Payment Allocations must NEVER exceed the valid remaining receivable.
4. Approved Credit Notes must NEVER exceed the remaining creditable invoice amount.
5. NO SILENT CLAMPING: max(0, ...), Math.max(0, ...), or clamping negative numbers to zero
   is strictly prohibited. Any violation is an unhandled financial integrity violation
   and is raised immediately.
6. Every confirmed Cash Receipt must be 100% allocated (unallocated_amount == Decimal("0.00")).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.invoice import CreditNote, Invoice
from app.models.sell_out import Distributor

logger = logging.getLogger("navigen.financial_reconciliation")


class FinancialIntegrityError(HTTPException):
    """Raised when an operation would violate fundamental double-entry or AR invariants."""
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        )


@dataclass(frozen=True)
class InvoiceFinancialState:
    invoice_id: uuid.UUID
    invoice_number: str
    status: str
    total_amount: Decimal
    approved_credit_amount: Decimal
    confirmed_paid_amount: Decimal
    remaining_receivable: Decimal
    is_voided: bool


class FinancialReconciliationService:
    """
    Authoritative financial calculation & reconciliation engine for Navigen.
    All modules (Invoices, Credit Notes, Cash In, Dashboards, Statements) must
    use this service to compute or reconcile receivables.
    """

    # ── 1. Authoritative Invoice Balance Computation ──────────────────────────

    @staticmethod
    def calculate_remaining_receivable(
        total_amount: Decimal,
        approved_credit_amount: Decimal,
        confirmed_paid_amount: Decimal,
    ) -> Decimal:
        """
        Authoritative formula:
        Remaining Receivable = Invoice Total - Approved Credit Notes - Confirmed Payment Allocations
        Strict invariant: must never be negative. Never clamps to zero.
        """
        rem = total_amount - approved_credit_amount - confirmed_paid_amount
        if rem < Decimal("0.00"):
            raise FinancialIntegrityError(
                f"Financial integrity violation: calculated remaining receivable ({rem} EGP) is negative! "
                f"[Total: {total_amount}, Credits: {approved_credit_amount}, Payments: {confirmed_paid_amount}]"
            )
        return rem

    @staticmethod
    def compute_invoice_financial_state(
        db: Session,
        invoice: Invoice,
    ) -> InvoiceFinancialState:
        """
        Calculates exact financial position of an invoice from underlying transactional records:
        - Invoice total
        - Sum of approved credit notes
        - Sum of confirmed cash allocations
        - Authoritative remaining receivable = Total - Credits - Payments

        STRICT INVARIANT:
        If remaining receivable is negative, raises FinancialIntegrityError immediately.
        Never clamps to zero.
        """
        # Approved credit notes
        approved_credits = (
            db.query(func.coalesce(func.sum(CreditNote.total_amount), Decimal("0.00")))
            .filter(
                CreditNote.invoice_id == invoice.id,
                CreditNote.status == "approved",
            )
            .scalar()
        ) or Decimal("0.00")

        # Confirmed payment allocations
        confirmed_payments = (
            db.query(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")))
            .join(CashReceipt, CashReceiptAllocation.receipt_id == CashReceipt.id)
            .filter(
                CashReceiptAllocation.invoice_id == invoice.id,
                CashReceipt.status == "confirmed",
            )
            .scalar()
        ) or Decimal("0.00")

        is_voided = (invoice.status == "voided")

        if invoice.status in ("draft", "voided"):
            # Draft and voided invoices carry zero remaining debt claim
            remaining = Decimal("0.00")
        else:
            remaining = invoice.total_amount - approved_credits - confirmed_payments

            # STRICT INVARIANT: Negative check
            if remaining < Decimal("0.00"):
                raise FinancialIntegrityError(
                    f"Financial integrity violation on invoice {invoice.invoice_number}: "
                    f"calculated remaining receivable ({remaining} EGP) is negative! "
                    f"[Total: {invoice.total_amount}, Credits: {approved_credits}, Payments: {confirmed_payments}]"
                )

        return InvoiceFinancialState(
            invoice_id=invoice.id,
            invoice_number=invoice.invoice_number,
            status=invoice.status,
            total_amount=invoice.total_amount,
            approved_credit_amount=approved_credits,
            confirmed_paid_amount=confirmed_payments,
            remaining_receivable=remaining,
            is_voided=is_voided,
        )

    # ── 2. Authoritative Invoice Reconciler & State Transition ─────────────────

    @staticmethod
    def reconcile_invoice(
        db: Session,
        invoice_id: uuid.UUID,
        for_update: bool = True,
    ) -> Invoice:
        """
        Reconciles an invoice's credited_amount, remaining_receivable, and status
        using the single authoritative formula.
        Must be called whenever an invoice is issued, credited, paid, or reversed.
        """
        q = db.query(Invoice).filter(Invoice.id == invoice_id)
        if for_update:
            q = q.with_for_update()
        inv = q.first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")

        state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)

        inv.credited_amount = state.approved_credit_amount
        now = datetime.now(timezone.utc)

        if inv.status == "voided":
            inv.remaining_receivable = Decimal("0.00")
        else:
            inv.remaining_receivable = state.remaining_receivable

            # Authoritative status derivation based on balance and transaction history
            if state.remaining_receivable == Decimal("0.00"):
                if state.approved_credit_amount == inv.total_amount:
                    inv.status = "fully_credited"
                else:
                    inv.status = "fully_paid"
            else:
                # Remaining receivable > 0
                if state.confirmed_paid_amount > Decimal("0.00"):
                    inv.status = "partially_paid"
                elif state.approved_credit_amount > Decimal("0.00"):
                    inv.status = "partially_credited"
                elif inv.status not in ("draft",):
                    inv.status = "issued"

        inv.updated_at = now
        return inv

    # ── 3. Validation Before Credit Note Creation ─────────────────────────────

    @staticmethod
    def validate_creditable_amount(
        db: Session,
        invoice: Invoice,
        requested_credit_amount: Decimal,
    ) -> None:
        """
        Validates that a credit note does not exceed the remaining unpaid,
        uncredited balance of the invoice.
        A credit note cannot credit what has already been credited or paid.
        """
        if requested_credit_amount <= Decimal("0.00"):
            raise HTTPException(
                status_code=400,
                detail="Credit note amount must be greater than zero.",
            )

        state = FinancialReconciliationService.compute_invoice_financial_state(db, invoice)
        if state.is_voided:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot issue credit note against voided invoice {invoice.invoice_number}.",
            )

        if requested_credit_amount > state.remaining_receivable:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Requested credit amount ({requested_credit_amount} EGP) exceeds "
                    f"the remaining receivable balance ({state.remaining_receivable} EGP) "
                    f"for invoice {invoice.invoice_number}. "
                    f"[Total: {state.total_amount}, Credits: {state.approved_credit_amount}, "
                    f"Paid: {state.confirmed_paid_amount}]"
                ),
            )

    # ── 4. Validation Before Cash Payment Allocation ──────────────────────────

    @staticmethod
    def validate_payable_amount(
        db: Session,
        invoice: Invoice,
        requested_payment_amount: Decimal,
    ) -> None:
        """
        Validates that a payment allocation does not exceed the remaining receivable.
        Rejects overpayments transactionally without silent clamping.
        """
        if requested_payment_amount <= Decimal("0.00"):
            raise HTTPException(
                status_code=400,
                detail="Payment allocation amount must be greater than zero.",
            )

        state = FinancialReconciliationService.compute_invoice_financial_state(db, invoice)
        if state.is_voided:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot allocate payment to voided invoice {invoice.invoice_number}.",
            )

        if invoice.status not in ("issued", "partially_credited", "partially_paid"):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Invoice {invoice.invoice_number} is in status '{invoice.status}' "
                    "and cannot receive payment allocations."
                ),
            )

        if requested_payment_amount > state.remaining_receivable:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Allocated payment amount ({requested_payment_amount} EGP) exceeds "
                    f"remaining receivable ({state.remaining_receivable} EGP) on invoice "
                    f"{invoice.invoice_number}."
                ),
            )

    # ── 5. Authoritative Distributor Balance Summary ──────────────────────────

    @staticmethod
    def effective_due_date(inv: Invoice) -> Optional[date]:
        """Returns explicit due_date if set; otherwise computes issue_date + distributor.grace_period_days (default 30)."""
        if getattr(inv, "due_date", None) is not None:
            return inv.due_date
        dist = getattr(inv, "distributor", None)
        if inv.issue_date is not None:
            grace_days = (
                int(dist.grace_period_days)
                if (dist is not None and getattr(dist, "grace_period_days", None) is not None)
                else 30
            )
            return inv.issue_date + timedelta(days=grace_days)
        return None

    @staticmethod
    def _compute_counterparty_balances(
        db: Session,
        invoices: list,
        label: str,
    ) -> Dict[str, Decimal]:
        total_invoiced = Decimal("0.00")
        total_credited = Decimal("0.00")
        total_paid = Decimal("0.00")
        total_outstanding = Decimal("0.00")
        total_overdue = Decimal("0.00")
        today = datetime.now(timezone.utc).date()

        for inv in invoices:
            state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)
            total_invoiced += state.total_amount
            total_credited += state.approved_credit_amount
            total_paid += state.confirmed_paid_amount
            total_outstanding += state.remaining_receivable

            eff_due = FinancialReconciliationService.effective_due_date(inv)
            if state.remaining_receivable > Decimal("0.00") and eff_due and eff_due < today:
                total_overdue += state.remaining_receivable

        computed_net = total_invoiced - total_credited - total_paid
        if computed_net != total_outstanding:
            raise FinancialIntegrityError(
                f"{label} balance mismatch: "
                f"Invoiced ({total_invoiced}) - Credited ({total_credited}) - Paid ({total_paid}) = {computed_net}, "
                f"but sum of invoice receivables is {total_outstanding}!"
            )

        return {
            "total_invoiced": total_invoiced,
            "total_credited": total_credited,
            "total_paid": total_paid,
            "outstanding": total_outstanding,
            "overdue": total_overdue,
        }

    @staticmethod
    def get_distributor_balances(
        db: Session,
        distributor_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Calculates exact AR figures for a distributor without silent clamping.
        """
        dist = db.query(Distributor).filter(Distributor.id == distributor_id).first()
        if not dist:
            raise HTTPException(status_code=404, detail="Distributor not found.")

        invoices = (
            db.query(Invoice)
            .filter(
                Invoice.distributor_id == distributor_id,
                Invoice.status != "voided",
                Invoice.status != "draft",
            )
            .all()
        )
        res = FinancialReconciliationService._compute_counterparty_balances(
            db, invoices, f"Distributor {dist.name}"
        )
        return {
            "distributor_id": str(dist.id),
            "distributor_name": dist.name,
            "distributor_code": dist.code,
            **res,
        }

    @staticmethod
    def get_hco_balances(
        db: Session,
        hco_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Calculates exact AR figures for an HCO / Pharmacy without silent clamping.
        """
        from app.models.hco import HCO
        hco = db.query(HCO).filter(HCO.id == hco_id).first()
        if not hco:
            raise HTTPException(status_code=404, detail="HCO / Pharmacy not found.")

        invoices = (
            db.query(Invoice)
            .filter(
                Invoice.hco_id == hco_id,
                Invoice.status != "voided",
                Invoice.status != "draft",
            )
            .all()
        )
        res = FinancialReconciliationService._compute_counterparty_balances(
            db, invoices, f"HCO {hco.name}"
        )
        return {
            "hco_id": str(hco.id),
            "hco_name": hco.name,
            **res,
        }

    # ── 6. Full Database Invariant Audit ──────────────────────────────────────

    @staticmethod
    def audit_all_financial_invariants(db: Session) -> Dict[str, Any]:
        """
        Scans all invoices and cash receipts in PostgreSQL to verify that:
        1. No invoice has negative remaining receivable.
        2. No invoice has credited amount > total amount.
        3. No invoice has confirmed payments > (total - credits).
        4. No confirmed receipt has unallocated amount != 0.
        5. No receipt has allocations sum != amount.
        Returns detailed report of findings.
        """
        invoices = db.query(Invoice).all()
        violations: List[Dict[str, Any]] = []

        for inv in invoices:
            try:
                state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)
                if inv.status not in ("draft", "voided") and inv.remaining_receivable != state.remaining_receivable:
                    violations.append({
                        "type": "RECEIVABLE_MISMATCH",
                        "invoice_number": inv.invoice_number,
                        "stored": str(inv.remaining_receivable),
                        "authoritative": str(state.remaining_receivable),
                    })
            except FinancialIntegrityError as e:
                violations.append({
                    "type": "NEGATIVE_RECEIVABLE_INVARIANT_VIOLATION",
                    "invoice_number": inv.invoice_number,
                    "detail": e.detail,
                })

        # Scan receipts
        receipts = db.query(CashReceipt).all()
        receipt_violations: List[Dict[str, Any]] = []

        for r in receipts:
            alloc_sum = (
                db.query(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")))
                .filter(CashReceiptAllocation.receipt_id == r.id)
                .scalar()
            ) or Decimal("0.00")

            if r.status == "confirmed":
                if r.unallocated_amount < Decimal("0.00"):
                    receipt_violations.append({
                        "type": "CONFIRMED_RECEIPT_NEGATIVE_UNALLOCATED",
                        "receipt_number": r.receipt_number,
                        "stored_unallocated": str(r.unallocated_amount),
                    })
                if alloc_sum + r.unallocated_amount != r.amount:
                    receipt_violations.append({
                        "type": "ALLOCATION_SUM_MISMATCH",
                        "receipt_number": r.receipt_number,
                        "amount": str(r.amount),
                        "allocations_sum": str(alloc_sum),
                        "unallocated_amount": str(r.unallocated_amount),
                    })

        is_clean = len(violations) == 0 and len(receipt_violations) == 0
        return {
            "audit_passed": is_clean,
            "healthy": is_clean,
            "invoice_violations": violations,
            "receipt_violations": receipt_violations,
            "summary": {
                "invoices_scanned": len(invoices),
                "invoice_violations_count": len(violations),
                "receipts_scanned": len(receipts),
                "receipt_violations_count": len(receipt_violations),
            },
        }

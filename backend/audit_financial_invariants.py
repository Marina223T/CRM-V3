import sys
from decimal import Decimal
from sqlalchemy import func
from app.db.session import SessionLocal
from app.models.invoice import Invoice, InvoiceLine, CreditNote, CreditNoteLine
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.sell_out import Distributor

db = SessionLocal()

print("=" * 70)
print("FINANCIAL INVARIANT AUDIT REPORT")
print("=" * 70)

invoices = db.query(Invoice).all()
print(f"Total Invoices in DB: {len(invoices)}")

violations = []
for inv in invoices:
    if inv.status in ("draft", "voided"):
        continue
    # 1. Calculate active credit notes for this invoice
    cn_sum = (
        db.query(func.coalesce(func.sum(CreditNote.total_amount), Decimal("0.00")))
        .filter(CreditNote.invoice_id == inv.id, CreditNote.status == "approved")
        .scalar()
    ) or Decimal("0.00")

    # 2. Calculate confirmed payments for this invoice
    paid_sum = (
        db.query(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")))
        .join(CashReceipt, CashReceiptAllocation.receipt_id == CashReceipt.id)
        .filter(CashReceiptAllocation.invoice_id == inv.id, CashReceipt.status == "confirmed")
        .scalar()
    ) or Decimal("0.00")

    # Authoritative formula:
    # Remaining Receivable = Invoice Total - Approved Credit Notes - Confirmed Payment Allocations
    authoritative_remaining = inv.total_amount - cn_sum - paid_sum

    # Check for negative balance
    is_negative = authoritative_remaining < Decimal("0.00")
    # Check for mismatch with stored remaining_receivable
    mismatch = inv.remaining_receivable != authoritative_remaining
    # Check if credited_amount matches cn_sum
    cn_mismatch = inv.credited_amount != cn_sum

    if is_negative or mismatch or cn_mismatch or inv.remaining_receivable < Decimal("0.00"):
        violations.append({
            "invoice_id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "status": inv.status,
            "total_amount": str(inv.total_amount),
            "stored_credited": str(inv.credited_amount),
            "calculated_credited": str(cn_sum),
            "paid_sum": str(paid_sum),
            "stored_remaining": str(inv.remaining_receivable),
            "authoritative_remaining": str(authoritative_remaining),
            "is_negative": is_negative,
            "mismatch": mismatch,
        })

print(f"Invoice Violations Found: {len(violations)}")
for v in violations:
    print(v)

# Check Receipts and unallocated amounts
receipts = db.query(CashReceipt).all()
print(f"\nTotal Cash Receipts in DB: {len(receipts)}")
receipt_violations = []
for r in receipts:
    alloc_sum = (
        db.query(func.coalesce(func.sum(CashReceiptAllocation.allocated_amount), Decimal("0.00")))
        .filter(CashReceiptAllocation.receipt_id == r.id)
        .scalar()
    ) or Decimal("0.00")

    calc_unalloc = r.amount - alloc_sum
    if r.status == "confirmed" and r.unallocated_amount != Decimal("0.00"):
        receipt_violations.append({
            "receipt_id": str(r.id),
            "receipt_number": r.receipt_number,
            "amount": str(r.amount),
            "alloc_sum": str(alloc_sum),
            "stored_unallocated": str(r.unallocated_amount),
            "calc_unallocated": str(calc_unalloc),
            "reason": "Confirmed receipt has non-zero unallocated amount",
        })
    elif alloc_sum > r.amount:
        receipt_violations.append({
            "receipt_id": str(r.id),
            "receipt_number": r.receipt_number,
            "amount": str(r.amount),
            "alloc_sum": str(alloc_sum),
            "reason": "Allocations exceed receipt amount",
        })

print(f"Receipt Violations Found: {len(receipt_violations)}")
for rv in receipt_violations:
    print(rv)

print("=" * 70)
db.close()

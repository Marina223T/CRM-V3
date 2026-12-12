"""Invoice schema + validation (Pydantic v2). Fields follow the real supply invoices."""
from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

TOLERANCE = Decimal("0.5")  # allowed rounding difference


class LineItem(BaseModel):
    product_name: Optional[str] = None
    location: Optional[str] = None
    quantity_raw: Optional[str] = None       # as printed, e.g. "30" or "1+15"
    quantity: Optional[Decimal] = None       # first number (paid quantity)
    bonus_quantity: Optional[Decimal] = None # second number after "+", if any
    batch_no: Optional[str] = None
    expiry_date: Optional[date] = None
    unit_price: Optional[Decimal] = None
    discount_value: Optional[Decimal] = None
    discount_kind: Optional[str] = None      # "percent" | "amount" | None (not matched)
    line_total: Optional[Decimal] = None


class Invoice(BaseModel):
    order_number: Optional[str] = None
    supplier_name: Optional[str] = None
    supply_date_raw: Optional[str] = None
    supply_date: Optional[date] = None
    employee_name: Optional[str] = None
    printed_items_count: Optional[int] = None
    order_total: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    previous_balance: Optional[Decimal] = None
    current_balance: Optional[Decimal] = None
    barcode_number: Optional[str] = None
    items: list[LineItem] = Field(default_factory=list)


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def resolve_discount(item: LineItem) -> Optional[str]:
    """Find which reading of the discount column makes the row's math work.
    Tries quantity as first number and as the sum with the bonus quantity."""
    if None in (item.quantity, item.unit_price, item.line_total):
        return None
    d = item.discount_value or Decimal(0)
    quantities = {item.quantity, item.quantity + (item.bonus_quantity or 0)}
    for q in quantities:
        gross = q * item.unit_price
        if d == 0 and _close(gross, item.line_total):
            return "none"
        if _close(gross * (1 - d / 100), item.line_total):
            return "percent"
        if _close(gross - d, item.line_total):
            return "amount"
    return None


def validate(inv: Invoice) -> list[str]:
    """Issues a human reviewer must check. Empty list = nothing found (not proof of correctness)."""
    issues: list[str] = []

    for name in ("order_number", "supplier_name", "supply_date", "order_total"):
        if getattr(inv, name) is None:
            issues.append(f"{name}: missing")
    if not inv.items:
        issues.append("items: none extracted")

    for i, item in enumerate(inv.items, start=1):
        for name in ("product_name", "quantity", "unit_price", "line_total"):
            if getattr(item, name) is None:
                issues.append(f"item {i} {name}: missing")
        if item.quantity is not None and item.unit_price is not None and item.line_total is not None:
            if item.discount_kind is None:
                issues.append(f"item {i}: quantity, price, discount and total do not match")
        if item.expiry_date and inv.supply_date and item.expiry_date <= inv.supply_date:
            issues.append(f"item {i}: expired at supply date")

    if inv.printed_items_count is not None and inv.printed_items_count != len(inv.items):
        issues.append(f"printed item count {inv.printed_items_count} != extracted {len(inv.items)}")

    totals = [it.line_total for it in inv.items]
    if inv.order_total is not None and totals and None not in totals:
        total_lines = sum(totals)
        if not (_close(total_lines, inv.order_total) or _close(total_lines + (inv.tax or 0), inv.order_total)):
            issues.append("sum of line totals != order total")

    if None not in (inv.previous_balance, inv.current_balance, inv.order_total):
        # the sign of the previous balance depends on debit/credit, so accept both directions
        if not (_close(inv.previous_balance + inv.order_total, inv.current_balance)
                or _close(inv.previous_balance - inv.order_total, inv.current_balance)):
            issues.append("previous balance and order total do not give current balance")
    return issues

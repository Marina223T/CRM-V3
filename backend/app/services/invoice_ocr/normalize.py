"""Layer 5: turn printed strings into typed values. Unclear values become None + an issue."""
import calendar
import re
from datetime import date, datetime
from decimal import Decimal

from .extractor import RawInvoice
from .invoice_schema import Invoice, LineItem, resolve_discount

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
EMPTY = {"", "/", "-", "--", "—", "_", "null", "n/a", "لا يوجد"}


def clean(text: str) -> str:
    return text.translate(DIGITS).strip()


def blank(text: str) -> bool:
    return clean(text).lower() in EMPTY


def to_number(text: str):
    cleaned = re.sub(r"(?i)\b(etb|birr|br)\b\.?|ج\s*\.?\s*م\s*\.?|[%\s]", "", clean(text))
    if re.fullmatch(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?", cleaned):
        return Decimal(cleaned.replace(",", ""))
    return None


def to_int(text: str):
    n = to_number(text)
    return int(n) if n is not None and n == int(n) else None


def to_date(text: str):
    text = clean(text)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


FULL_DATE = re.compile(r"(?<!\d)(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4})(?!\d)")
MONTH_YEAR = re.compile(r"(?<!\d)(0?[1-9]|1[0-2])\s*[/\-.]\s*(\d{4}|\d{2})(?!\d)")


def split_batch_expiry(text: str):
    """One cell may hold a batch, an expiry, or both. Expiry forms: DD/MM/YYYY, MM/YYYY, MM/YY."""
    text = clean(text)
    if text.lower() in EMPTY:
        return None, None
    expiry = None
    m = FULL_DATE.search(text)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))  # assumes day first
        try:
            expiry = date(year, month, day)
        except ValueError:
            pass
    else:
        m = MONTH_YEAR.search(text)
        if m:
            month, year = int(m.group(1)), int(m.group(2))
            year += 2000 if year < 100 else 0
            expiry = date(year, month, calendar.monthrange(year, month)[1])
    if m and expiry:
        text = (text[:m.start()] + " " + text[m.end():]).strip(" /-.,")
    return (text or None), expiry


def split_quantity(text: str):
    parts = [to_number(p) for p in clean(text).split("+")]
    if not parts or parts[0] is None or len(parts) > 2:
        return None, None
    return parts[0], (parts[1] if len(parts) == 2 else None)


def normalize(raw: RawInvoice) -> tuple[Invoice, list[str]]:
    issues: list[str] = []

    def conv(label, text, fn):
        if blank(text):
            return None
        value = fn(text)
        if value is None:
            issues.append(f"{label}: could not parse '{text}'")
        return value

    def txt(s):
        return None if blank(s) else s.strip()

    items = []
    for i, r in enumerate(raw.items, start=1):
        qty, bonus = (None, None)
        if not blank(r.quantity):
            qty, bonus = split_quantity(r.quantity)
            if qty is None:
                issues.append(f"item {i} quantity: could not parse '{r.quantity}'")
        batch, expiry = split_batch_expiry(r.batch_expiry)
        item = LineItem(
            product_name=txt(r.product_name), location=txt(r.location), quantity_raw=txt(r.quantity),
            quantity=qty, bonus_quantity=bonus, batch_no=batch, expiry_date=expiry,
            unit_price=conv(f"item {i} unit_price", r.unit_price, to_number),
            discount_value=conv(f"item {i} discount", r.discount, to_number),
            line_total=conv(f"item {i} line_total", r.line_total, to_number),
        )
        item.discount_kind = resolve_discount(item)
        items.append(item)

    invoice = Invoice(
        order_number=txt(raw.order_number), supplier_name=txt(raw.supplier_name),
        supply_date_raw=txt(raw.supply_date), supply_date=conv("supply_date", raw.supply_date, to_date),
        employee_name=txt(raw.employee_name),
        printed_items_count=conv("printed_items_count", raw.printed_items_count, to_int),
        order_total=conv("order_total", raw.order_total, to_number),
        tax=conv("tax", raw.tax, to_number),
        previous_balance=conv("previous_balance", raw.previous_balance, to_number),
        current_balance=conv("current_balance", raw.current_balance, to_number),
        barcode_number=txt(raw.barcode_number),
        items=items,
    )
    return invoice, issues

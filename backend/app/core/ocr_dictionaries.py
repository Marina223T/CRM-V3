"""
Documented OCR header-alias and stop-keyword dictionaries.
Each entry records its source/rationale; checklist phrases are scoped per document type
so unrelated product rows on other templates are never dropped accidentally.
"""

from __future__ import annotations

from typing import Dict, Tuple

# Ordered longest/most-specific first so "سعر الجمهور" matches before generic "سعر"
# and "سعر الصنف" matches "unit_price" rather than "item".
HEADER_ALIASES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    (
        "public_price",
        (
            "سعر الجمهور",  # Egyptian pharma ERP: consumer/public list price (distinct from selling unit price)
            "سعر جمهور",    # Short form on thermal/ERP prints
            "جمهور",        # Single-word column header on Egyptian pharma POs
            "public price",   # English equivalent
        ),
    ),
    (
        "unit_price",
        (
            "سعر الوحدة",    # Standard Arabic unit price
            "سعر الوحده",    # Normalized taa-marbuta variant
            "سعر التوريد",   # Supply price to distributor
            "سعر البيع",     # Selling price
            "سعر الصنف",     # Item price
            "ثمن الوحدة",    # Classic Arabic unit price
            "ثمن الوحده",    # Normalized variant
            "السعر",         # Generic price column when no public_price ambiguity exists
            "سعر",           # Short form
            "unit price",    # English LTR
            "price",         # English short form
        ),
    ),
    (
        "item",
        (
            "اسم الصنف",     # Standard Arabic item name
            "اسم المنتج",    # Product name
            "الصنف",         # Item
            "الاصناف",       # Plural items
            "البيان",        # Statement/description
            "الوصف",         # Description
            "description",   # English LTR
            "product name",  # English LTR
            "product",       # English LTR
            "item",          # English LTR
        ),
    ),
    (
        "location",
        (
            "كود الموقع",    # Explicit location code header
            "الموقع",        # Warehouse bin/shelf location (e.g. D-34-3 or Z21T)
            "موقع",          # Without definite article
            "ك م",           # Short code for location (كود الموقع)
            "location",      # English LTR
            "bin",           # English short
            "rack",          # English short
        ),
    ),
    (
        "company",
        (
            "الشركة",        # Manufacturer/company column (must never leak into location)
            "الشركه",        # Normalized taa-marbuta variant
            "company",       # English LTR
            "vendor",        # English LTR
        ),
    ),
    (
        "qty",
        (
            "الكمية المطلوبة",  # Purchase-order requested qty
            "الكميه المطلوبه",  # Normalized variant
            "الكمية",           # Standard Arabic qty
            "الكميه",           # Normalized variant
            "كميه",             # Short form
            "العدد",            # Count
            "عدد",              # Short count
            "qty",              # English abbreviation
            "quantity",         # English full
        ),
    ),
    (
        "discount",
        (
            "نسبة الخصم",    # Percentage discount header
            "نسبه الخصم",    # Normalized variant
            "الخصم",         # Discount
            "خصم",           # Short form
            "discount",      # English LTR
            "disc",          # English abbreviation
        ),
    ),
    (
        "tax",
        (
            "الضريبة",       # Tax
            "الضريبه",       # Normalized variant
            "ضريبة",         # Without Al-
            "ضريبه",         # Normalized variant
            "ض.م",           # Sales tax abbreviation
            "tax",           # English LTR
            "vat",           # English VAT
        ),
    ),
    (
        "total",
        (
            "اجمالي الصنف",     # Line total
            "اجمالي السطر",     # Line total
            "الصافي بعد الخصم", # Net after discount
            "الاجمالي",         # Total
            "اجمالي",           # Short total
            "القيمة",           # Value
            "القيمه",           # Normalized variant
            "الصافي",           # Net
            "line total",       # English LTR
            "total",            # English LTR
            "amount",           # English LTR
        ),
    ),
    (
        "batch_expiry",
        (
            "رقم التشغيلة",     # Batch/lot number
            "رقم التشغيله",     # Normalized variant
            "التشغيلة",         # Batch
            "التشغيله",         # Normalized variant
            "تاريخ الصلاحية",   # Expiry date
            "تاريخ الصلاحيه",   # Normalized variant
            "الصلاحية",         # Expiry
            "الصلاحيه",         # Normalized variant
            "رقم التسجيل",      # Pharmaceutical registration number
            "التسجيل",          # Registration short
            "الباتش",           # Arabized "batch"
            "batch",            # English LTR
            "expiry",           # English LTR
            "exp",              # English abbreviation
            "registration",     # English LTR
            "reg. no",          # English abbreviation
        ),
    ),
)

# Dedicated totals/summary vocabulary that terminates the line-item table block
TOTALS_STOP_KEYWORDS: Tuple[str, ...] = (
    "subtotal",
    "sub total",
    "grand total",
    "total amount",
    "tax amount",
    "net total",
    "amount paid",
    "اجمالي الطلب",
    "اجمالي الفاتوره",
    "اجمالي الفانوره",
    "اجمالي الفتوره",
    "اجمالي الفاتور",
    "اجمالي اصناف",
    "اجمالي الاصناف",
    "جميي الاصناف",
    "اجمالي الخصم",
    "لجمايي خصم",
    "اجمالي اصنان",
    "عدد الاصناف",
    "الاجمالي",
    "الصافي",
    "ضريبه",
    "الضريبه",
    "الضريية",
    "ض مبيعات",
    "ض مببعات",
    "الحساب السابق",
    "الحساب الحالي",
    "اجمالي الحساب",
    "الحساب اجمالي",
    "للحسابات",
    "للشكاوى",
    "التحصيل",
    "اخر سداد",
)

# Global summary/footer stop keywords (generic across all invoice templates)
GLOBAL_STOP_KEYWORDS: Tuple[str, ...] = (
    "subtotal",          # Summary subtotal row
    "sub total",         # Spaced subtotal
    "grand total",       # Summary grand total
    "total amount",      # Summary total
    "tax amount",        # Summary tax
    "amount paid",       # Payment summary
    "balance",           # Account balance section
    "payment terms",     # Footer terms
    "اجمالي الطلب",      # Arabic order total
    "اجمالي الفاتوره",   # Arabic invoice total
    "الحساب السابق",     # Previous account balance
    "الحساب الحالي",     # Current account balance
    "ضبه الشاحنه",       # Delivery checklist (never a product)
    "الشاحنه جافه",      # Delivery checklist
    "البالتات سليمه",    # Delivery checklist
    "الكميات مطابقه",    # Delivery checklist
    "الصلاحيات مطابقه",  # Delivery checklist
    "التشغيلات مطابقه",  # Delivery checklist
    "مسئول المشتريات",   # Signature label
    "مسئول الاستلام",    # Signature label
    "تاريخ الاصدار",     # Issue date footer
    "شروط التوريد",      # Supply terms footer
    "روائح كريهه",       # Delivery checklist
    "لا يعتد",           # Stamp/legal disclaimer
    "بختم الشركه",       # Company stamp disclaimer
    "شكرا لاختياركم",    # Thank you footer
    "شكرأ ألاختياركم",   # Thank you footer OCR variant
)

# Per-document-type checklist phrases (only active when doc_type matches)
DOC_TYPE_STOP_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "purchase_order": (
        "العبوات مطابقه",
        "توقيع المستلم",
    ),
    "tax_invoice": (
        "ض مبيعات",
        "ض مببعات",
        "ض نجاريه",
        "ض تجاريه",
        "ضريبه المبيعات",
    ),
}

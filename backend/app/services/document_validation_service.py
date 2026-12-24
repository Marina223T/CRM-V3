"""
Phase 2K — Invoice Document Validation & Product Matching Service

Responsibilities:
- Validate required fields, date relationships, and numeral logic
- Reconcile line totals against quantity * unit_price
- Reconcile sum of lines against invoice subtotal and grand total
- Detect duplicate invoice numbers and duplicate document uploads
- Match line items against Navigen Product catalog (code or description)
- Flag errors and warnings without silently mutating financial figures
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.services.ocr_engine import _arabic_label_normalize, normalize_text_numerals


_UNIT_NORM = {
    "mg": "mg",
    "مجم": "mg",
    "ml": "ml",
    "مل": "ml",
    "mcg": "mcg",
    "مكجم": "mcg",
    "g": "g",
    "جم": "g",
    "iu": "iu",
    "وحدة": "iu",
    "%": "%",
}
_STRENGTH_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(mg|ml|mcg|g|iu|%|مجم|مل|مكجم|جم|وحدة)(?!\w)",
    re.IGNORECASE,
)


def _extract_strength_tokens(text: str) -> List[str]:
    norm = normalize_text_numerals(text or "")
    out: List[str] = []
    for num, unit in _STRENGTH_RE.findall(norm):
        u = _UNIT_NORM.get(unit.lower(), unit.lower())
        n = num.rstrip("0").rstrip(".") if "." in num else num
        out.append(f"{n}{u}")
    return sorted(set(out))


def _strip_bare_integers(text: str) -> str:
    norm = normalize_text_numerals(text or "")
    # Separate digits glued to Arabic letters (e.g. 'قرص30' -> 'قرص 30') before stripping bare integers
    norm = re.sub(r"([\u0600-\u06FF])(\d)", r"\1 \2", norm)
    norm = re.sub(r"(\d)([\u0600-\u06FF])", r"\1 \2", norm)
    # Remove standalone bare integers (pack counts, OCR row numbers) without touching unit-attached strengths
    cleaned = re.sub(r"(?<![A-Za-z0-9.\u0600-\u06FF])\d+(?![A-Za-z0-9.\u0600-\u06FF%])", " ", norm)
    return re.sub(r"\s+", " ", cleaned).strip()


_PACK_SIZE_RE = re.compile(
    r"(?:(\d+)\s*(?:قرص|اقراص|أقراص|كبسوله|كبسولة|كبسولات|امبول|أمبول|امبولة|أمبولة|كيس|اكياس|أكياس|عبوه|عبوة|tablet|tablets|tab|tabs|capsule|capsules|cap|caps|ampoule|amp|vial|sachet|sachets|pcs|pc|box|strip|strips))|(?:(?:box|pack|pack\s*of)\s*(\d+))",
    re.IGNORECASE,
)

_DOSAGE_FORM_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("tablet", ("قرص", "اقراص", "أقراص", "tablet", "tablets", "tab", "tabs")),
    ("capsule", ("كبسوله", "كبسولة", "كبسولات", "capsule", "capsules", "cap", "caps")),
    ("syrup", ("شراب", "معلق", "syrup", "suspension", "susp")),
    ("ampoule", ("امبول", "أمبول", "امبوله", "أمبولة", "حقن", "فيال", "ampoule", "amp", "vial", "injection")),
    ("cream", ("كريم", "مرهم", "جل", "cream", "ointment", "gel")),
    ("drops", ("نقط", "قطره", "قطرة", "drops")),
    ("sachet", ("كيس", "اكياس", "أكياس", "فوار", "sachet", "sachets")),
)


def _extract_package_sizes(text: str) -> List[int]:
    norm = normalize_text_numerals(text or "")
    norm = re.sub(r"([\u0600-\u06FF])(\d)", r"\1 \2", norm)
    norm = re.sub(r"(\d)([\u0600-\u06FF])", r"\1 \2", norm)
    sizes: List[int] = []
    for m in _PACK_SIZE_RE.finditer(norm):
        val = m.group(1) or m.group(2)
        if val:
            try:
                num = int(val)
                if 1 <= num <= 1000:
                    sizes.append(num)
            except ValueError:
                pass
    return sorted(set(sizes))


def _extract_dosage_forms(text: str) -> List[str]:
    norm = normalize_text_numerals(text or "").lower()
    norm = norm.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))
    tokens = set(re.findall(r"[a-z\u0600-\u06FF]+", norm))
    forms: List[str] = []
    for canonical, kws in _DOSAGE_FORM_KEYWORDS:
        for kw in kws:
            kw_n = kw.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})).lower()
            if kw_n in tokens:
                forms.append(canonical)
                break
    return sorted(set(forms))


_ARABIC_PARTY_GENERIC_TOKENS = {
    "مخزن",
    "شركه",
    "لتجاره",
    "تجاره",
    "وتجاره",
    "وتوزيع",
    "لتوزيع",
    "توزيع",
    "الادويه",
    "ادويه",
    "للتجاره",
    "والتوزيع",
    "صيدليه",
    "مستشفي",
    "عياده",
    "مركز",
    "طبي",
    "فرع",
    "مؤسسه",
    "المتحدة",
    "المتحده",
    "pharma",
    "pharm",
    "company",
    "co",
    "ltd",
    "store",
    "warehouse",
    "pharmacy",
    "drug",
    "drugs",
    "trading",
    "distribution",
}

_ARABIC_PARTY_OCR_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("يتوزتع", "وتوزيع"),
    ("يتوزع", "وتوزيع"),
    ("وتوزع", "وتوزيع"),
    ("يتوزيع", "وتوزيع"),
    ("لادويه", "الادويه"),
    ("الادو يه", "الادويه"),
    ("جرند", "جراند"),
    ("اشروق", "شروق"),
    ("الشروق", "شروق"),
    ("وشروق", "شروق"),
)


def _normalize_arabic_party(text: str) -> Tuple[str, List[str], List[str]]:
    """
    Conservative Arabic-aware normalizer for customer/party names.
    Returns (normalized_full_text, all_tokens, distinctive_tokens).
    Never mutates raw OCR text.
    """
    t = normalize_text_numerals(text or "").strip().lower()
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", t)  # strip harakat + tatweel
    t = t.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    t = re.sub(r"[^\w\s\u0600-\u06FF]", " ", t)
    for bad, good in _ARABIC_PARTY_OCR_REPLACEMENTS:
        t = re.sub(rf"(?:(?<=^)|(?<=\s)){re.escape(bad)}(?=\s|$)", good, t)
    t = re.sub(r"\s+", " ", t).strip()
    tokens = [tok for tok in t.split(" ") if len(tok) >= 2]
    distinctive = [tok for tok in tokens if tok not in _ARABIC_PARTY_GENERIC_TOKENS]
    return t, tokens, distinctive


def _score_customer_candidate(raw_query: str, raw_target: str) -> Tuple[float, str]:
    """
    Scores a customer candidate conservatively using Arabic normalization and
    distinctive-token alignment. Prevents false positives on generic words
    like 'مخزن' or 'الأدوية' alone.
    """
    q_norm, _, q_dist = _normalize_arabic_party(raw_query)
    t_norm, _, t_dist = _normalize_arabic_party(raw_target)
    if not q_norm or not t_norm:
        return 0.0, ""

    s_sort = fuzz.token_sort_ratio(q_norm, t_norm)
    s_set = fuzz.token_set_ratio(q_norm, t_norm)
    base_score = 0.55 * s_sort + 0.45 * s_set

    matched_dist: List[str] = []
    if q_dist and t_dist:
        for qt in q_dist:
            for tt in t_dist:
                if qt == tt or fuzz.ratio(qt, tt) >= 80:
                    matched_dist.append(tt)
                    break
        dist_recall = len(matched_dist) / max(len(t_dist), len(q_dist))
        if not matched_dist:
            # Never suggest or auto-match solely on generic legal/industry words
            base_score = min(base_score, 45.0)
        else:
            dist_score = 100.0 * dist_recall
            base_score = max(base_score, 0.55 * dist_score + 0.45 * s_set)
            if len(t_norm) >= 5 and (t_norm in q_norm or q_norm in t_norm):
                base_score = max(base_score, 92.0)
    elif len(t_norm) >= 5 and (t_norm in q_norm or q_norm in t_norm):
        base_score = max(base_score, 90.0)

    reasons: List[str] = []
    if matched_dist:
        reasons.append(f"Distinctive tokens matched: {', '.join(dict.fromkeys(matched_dist))}")
    if any(bad in (raw_query or "") for bad, _ in _ARABIC_PARTY_OCR_REPLACEMENTS):
        reasons.append("Arabic OCR spelling tolerance applied")
    if not reasons:
        reasons.append(f"Arabic-normalized text similarity ({round(base_score, 1)}%)")
    return round(min(base_score, 100.0), 2), "; ".join(reasons)


class DocumentValidationService:
    """Authoritative validation and product-matching engine for OCR extractions."""

    @staticmethod
    def compute_line_financials(line: Any) -> Dict[str, Any]:
        """
        Canonical single-source-of-truth financial calculation for a single line item.
        Never mutates line fields or guesses ambiguous discount types.
        """
        qty = Decimal(str(line.quantity)) if getattr(line, "quantity", None) is not None else None
        unit_price = Decimal(str(line.unit_price)) if getattr(line, "unit_price", None) is not None else None
        line_total = Decimal(str(line.line_total)).quantize(Decimal("0.01")) if getattr(line, "line_total", None) is not None else None
        tax_amount = Decimal(str(line.tax_amount)).quantize(Decimal("0.01")) if getattr(line, "tax_amount", None) is not None else Decimal("0.00")

        gross: Optional[Decimal] = None
        if qty is not None and unit_price is not None:
            gross = (qty * unit_price).quantize(Decimal("0.01"))

        disc_type = getattr(line, "discount_type", None)
        disc_val_raw = getattr(line, "discount_value", None)
        if disc_val_raw is None:
            disc_val_raw = getattr(line, "discount_percent", None) if disc_type == "percentage" else getattr(line, "discount", None)
        disc_val = Decimal(str(disc_val_raw)) if disc_val_raw is not None else None

        discount_amount: Optional[Decimal] = Decimal("0.00")
        discount_ambiguous = False
        discount_invalid_reason: Optional[str] = None

        if disc_type == "percentage":
            if disc_val is None:
                discount_amount = Decimal("0.00")
            elif disc_val < Decimal("0") or disc_val > Decimal("100"):
                discount_amount = None
                discount_invalid_reason = f"Percentage discount ({disc_val}%) must be between 0 and 100."
            elif gross is not None:
                discount_amount = (gross * (disc_val / Decimal("100"))).quantize(Decimal("0.01"))
            else:
                discount_amount = None
        elif disc_type == "fixed":
            if disc_val is None:
                discount_amount = Decimal("0.00")
            elif disc_val < Decimal("0"):
                discount_amount = None
                discount_invalid_reason = f"Fixed discount ({disc_val} EGP) cannot be negative."
            elif gross is not None and disc_val > gross:
                discount_amount = None
                discount_invalid_reason = f"Fixed discount ({disc_val} EGP) exceeds line gross ({gross} EGP)."
            else:
                discount_amount = disc_val.quantize(Decimal("0.01"))
        elif disc_type == "none":
            discount_amount = Decimal("0.00")
        elif disc_type is not None:
            discount_amount = None
            discount_invalid_reason = f"Invalid discount type '{disc_type}'."
        else:
            # discount_type is None
            if disc_val is not None and disc_val > Decimal("0"):
                discount_ambiguous = True
                discount_amount = None
            elif getattr(line, "discount", None) is not None and Decimal(str(line.discount)) > Decimal("0"):
                discount_ambiguous = True
                discount_amount = None

        expected_net: Optional[Decimal] = None
        expected_total: Optional[Decimal] = None
        difference: Optional[Decimal] = None
        if gross is not None and discount_amount is not None:
            expected_net = (gross - discount_amount).quantize(Decimal("0.01"))
            expected_total = (expected_net + tax_amount).quantize(Decimal("0.01"))
            if line_total is not None:
                difference = (line_total - expected_total).quantize(Decimal("0.01"))

        return {
            "line_number": getattr(line, "line_number", None),
            "quantity": qty,
            "unit_price": unit_price,
            "gross": gross,
            "discount_type": disc_type,
            "discount_value": disc_val,
            "discount_amount": discount_amount,
            "discount_ambiguous": discount_ambiguous,
            "discount_invalid_reason": discount_invalid_reason,
            "expected_net": expected_net,
            "tax_amount": tax_amount,
            "expected_total": expected_total,
            "extracted_total": line_total,
            "difference": difference,
        }

    @classmethod
    def compute_document_financials(cls, doc: Any, lines: List[Any]) -> Dict[str, Any]:
        """
        Canonical single-source-of-truth financial reconciliation for the invoice document.
        Computes line-level and document-level totals without mutating OCR-extracted fields.
        """
        line_calcs = [cls.compute_line_financials(ln) for ln in lines]
        sum_gross = sum((lc["gross"] for lc in line_calcs if lc["gross"] is not None), Decimal("0.00")).quantize(Decimal("0.01"))
        sum_line_discounts = sum((lc["discount_amount"] for lc in line_calcs if lc["discount_amount"] is not None), Decimal("0.00")).quantize(Decimal("0.01"))
        sum_expected_net = sum((lc["expected_net"] for lc in line_calcs if lc["expected_net"] is not None), Decimal("0.00")).quantize(Decimal("0.01"))
        sum_line_tax = sum((lc["tax_amount"] for lc in line_calcs if lc["tax_amount"] is not None), Decimal("0.00")).quantize(Decimal("0.01"))
        sum_extracted_lines = sum((lc["extracted_total"] for lc in line_calcs if lc["extracted_total"] is not None), Decimal("0.00")).quantize(Decimal("0.01"))

        header_discount = Decimal(str(doc.discount_total)).quantize(Decimal("0.01")) if getattr(doc, "discount_total", None) is not None else Decimal("0.00")
        total_discount = header_discount if header_discount > Decimal("0.00") else sum_line_discounts
        header_tax = Decimal(str(doc.tax_amount)).quantize(Decimal("0.01")) if getattr(doc, "tax_amount", None) is not None else Decimal("0.00")
        charges = Decimal(str(doc.additional_charges)).quantize(Decimal("0.01")) if getattr(doc, "additional_charges", None) is not None else Decimal("0.00")
        vat_inclusive = bool((getattr(doc, "extra_fields", None) or {}).get("vat_inclusive_lines"))
        effective_tax = Decimal("0.00") if (vat_inclusive and sum_line_tax == Decimal("0.00")) else (
            header_tax if header_tax > Decimal("0.00") else sum_line_tax
        )

        extracted_subtotal = Decimal(str(doc.subtotal)).quantize(Decimal("0.01")) if getattr(doc, "subtotal", None) is not None else None
        extracted_total = Decimal(str(doc.total_amount)).quantize(Decimal("0.01")) if getattr(doc, "total_amount", None) is not None else None

        # Expected grand total based on canonical line net + tax + charges - any extra header discount
        extra_header_disc = max(Decimal("0.00"), total_discount - sum_line_discounts)
        expected_grand_from_lines = (sum_expected_net - extra_header_disc + (header_tax if sum_line_tax == Decimal("0.00") else sum_line_tax) + charges).quantize(Decimal("0.01"))

        return {
            "sum_gross": sum_gross,
            "sum_line_discounts": sum_line_discounts,
            "sum_expected_net": sum_expected_net,
            "sum_line_tax": sum_line_tax,
            "sum_extracted_lines": sum_extracted_lines,
            "header_discount": header_discount,
            "total_discount": total_discount,
            "header_tax": header_tax,
            "effective_tax": effective_tax,
            "charges": charges,
            "vat_inclusive_lines": vat_inclusive,
            "extracted_subtotal": extracted_subtotal,
            "extracted_total": extracted_total,
            "expected_grand_from_lines": expected_grand_from_lines,
            "line_calculations": line_calcs,
        }

    @classmethod
    def validate_and_match(
        cls,
        db: Session,
        document: InvoiceDocument,
        lines: List[InvoiceDocumentLine],
    ) -> Tuple[List[str], List[str]]:
        """
        Validates the extracted invoice document and matches its lines to the Product catalog.
        Returns (errors, warnings).
        """
        errors: List[str] = []
        warnings: List[str] = []

        # 1. Fixed supplier identity & canonical header fields
        document.supplier_id = "NAVIGEN_PHARM"
        document.supplier_name = "Navigen Pharm"

        order_num = document.order_number or document.extracted_invoice_number
        supply_dt = document.supply_date or document.extracted_invoice_date
        if order_num and not document.order_number:
            document.order_number = order_num
        if supply_dt and not document.supply_date:
            document.supply_date = supply_dt

        if not order_num:
            warnings.append("Order number (رقم الطلب) was not detected.")
        elif not document.order_number and document.extracted_invoice_number:
            ef_doc = dict(document.extra_fields or {})
            ef_doc["supplier_uses_invoice_number_as_order_number"] = True
            document.extra_fields = ef_doc
        if not supply_dt:
            warnings.append("Supply date (تاريخ التوريد) was not detected.")
        if document.total_amount is None:
            errors.append("Grand total amount is missing.")

        # 2. Match customer/account (Distributor / Warehouse / HCO), Supplier, and Employee BEFORE required check
        cls._match_customer_account(db, document)
        cls._match_supplier_account(db, document)
        cls._match_employee(db, document)
        cls._match_products(db, lines, document=document)
        cls._validate_and_suggest_batches(db, lines, document=document)

        if not document.distributor_id and not document.hco_id and not document.distributor_warehouse_id:
            warnings.append(
                "Customer / account was not confidently matched to an active customer record — select the customer before approval."
            )
        if document.employee_name and not document.employee_id:
            warnings.append(
                f"Optional employee/contact '{document.employee_name}' is not a Navigen CRM user (preserved for audit; does not block sale approval)."
            )

        # 3. Duplicate Document Hash Check
        dup_doc = (
            db.query(InvoiceDocument)
            .filter(
                InvoiceDocument.file_hash == document.file_hash,
                InvoiceDocument.id != document.id,
            )
            .first()
        )
        if dup_doc:
            warnings.append(
                f"Duplicate document detected: Identical file already uploaded as {dup_doc.document_number}."
            )
            doc_extra = dict(document.extra_fields or {})
            doc_extra["duplicate_document_id"] = str(dup_doc.id)
            doc_extra["duplicate_document_number"] = dup_doc.document_number
            document.extra_fields = doc_extra

        # 4. Duplicate Order / Invoice Number Check
        if order_num:
            from sqlalchemy import or_
            dup_inv_q = db.query(Invoice).filter(
                or_(
                    Invoice.order_number == order_num,
                    Invoice.invoice_number == order_num,
                ),
                Invoice.status != "voided",
                or_(
                    Invoice.source_ocr_document_id.is_(None),
                    Invoice.source_ocr_document_id != document.id,
                ),
            )
            if document.created_draft_invoice_id:
                dup_inv_q = dup_inv_q.filter(Invoice.id != document.created_draft_invoice_id)
            existing_issued = dup_inv_q.first()
            if existing_issued:
                warnings.append(
                    f"Invoice / Order number '{order_num}' already exists in Navigen issued invoices."
                )

            existing_doc = (
                db.query(InvoiceDocument)
                .filter(
                    or_(
                        InvoiceDocument.order_number == order_num,
                        InvoiceDocument.extracted_invoice_number == order_num,
                    ),
                    InvoiceDocument.id != document.id,
                    InvoiceDocument.status.in_(["approved", "confirmed", "extracted", "needs_review"]),
                )
                .first()
            )
            if existing_doc:
                warnings.append(
                    f"Order / Invoice number '{order_num}' previously submitted in document {existing_doc.document_number}."
                )

        # 5. Line Items Calculations & Total Reconciliation
        sum_lines = Decimal("0.00")
        sum_gross = Decimal("0.00")
        sum_line_discounts = Decimal("0.00")
        sum_line_tax = Decimal("0.00")
        incomplete_count = 0
        for idx, line in enumerate(lines, start=1):
            line_label = line.product_name or line.description or "Item"
            if line.quantity is not None and line.unit_price is not None:
                expected_sub = (line.quantity * line.unit_price).quantize(Decimal("0.01"))
                sum_gross += expected_sub
                disc_val = line.discount_value if line.discount_value is not None else line.discount
                disc_type = line.discount_type
                if disc_type == "percentage" and disc_val is not None:
                    discount = (expected_sub * (disc_val / Decimal("100"))).quantize(Decimal("0.01"))
                elif disc_type == "fixed" and disc_val is not None:
                    discount = disc_val
                elif disc_type in (None, "none") and line.discount is not None:
                    discount = line.discount
                else:
                    discount = Decimal("0.00")

                if disc_type is None and disc_val is not None and disc_val > Decimal("0"):
                    warnings.append(
                        f"Line #{idx} '{line_label}': Discount value ({disc_val}) detected without confirmed percentage/fixed type — verify before approval."
                    )

                tax = line.tax_amount or Decimal("0.00")
                sum_line_discounts += discount
                sum_line_tax += tax
                expected_tot = expected_sub - discount + tax

                if line.line_total is not None:
                    diff = abs(line.line_total - expected_tot)
                    if diff > Decimal("0.05") and not (disc_type is None and disc_val is not None and disc_val > Decimal("0")):
                        warnings.append(
                            f"Line #{idx} '{line_label}': Extracted total ({line.line_total}) differs from expected calculated total ({expected_tot})."
                        )
                    # Clear stale OCR cell_warnings for any numeric role whose persisted field is now valid,
                    # while preserving raw_numeric_strings and cell_assignments for audit.
                    ln_ex = dict(line.extra_fields or {})
                    cw = dict(ln_ex.get("cell_warnings") or {})
                    changed_cw = False
                    if line.quantity is not None and line.quantity > 0 and "qty" in cw:
                        cw.pop("qty", None)
                        changed_cw = True
                    if line.unit_price is not None and line.unit_price > 0 and "unit_price" in cw:
                        cw.pop("unit_price", None)
                        changed_cw = True
                    if line.line_total is not None and line.line_total >= 0 and "total" in cw:
                        cw.pop("total", None)
                        changed_cw = True
                    if disc_type in ("percentage", "fixed", "none") and "discount" in cw:
                        cw.pop("discount", None)
                        changed_cw = True
                    if line.tax_amount is not None and "tax" in cw:
                        cw.pop("tax", None)
                        changed_cw = True
                    if changed_cw:
                        if cw:
                            ln_ex["cell_warnings"] = cw
                        else:
                            ln_ex.pop("cell_warnings", None)
                        line.extra_fields = ln_ex
                    sum_lines += line.line_total
                else:
                    incomplete_count += 1
                    warnings.append(
                        f"Line #{idx} '{line_label}': Incomplete numeric fields (missing: line_total) — manual review required."
                    )
            else:
                incomplete_count += 1
                missing = []
                if line.quantity is None:
                    missing.append("quantity")
                if line.unit_price is None:
                    missing.append("unit_price")
                if line.line_total is None:
                    missing.append("line_total")
                warnings.append(
                    f"Line #{idx} '{line_label}': Incomplete numeric fields (missing: {', '.join(missing)}) — manual review required."
                )
                if line.line_total is not None:
                    sum_lines += line.line_total

        if lines and document.subtotal is not None:
            discount_amt = document.discount_total or Decimal("0.00")
            gross_diff = abs(sum_gross - document.subtotal)
            if gross_diff > Decimal("0.10"):
                warnings.append(
                    f"Subtotal discrepancy: Sum of (qty x unit_price) ({sum_gross} {document.currency}) does not match extracted subtotal ({document.subtotal} {document.currency}). Difference: {gross_diff} {document.currency}."
                )
            has_line_discounts = abs(sum_gross - sum_lines) >= Decimal("0.01")
            if sum_line_discounts > Decimal("0.00"):
                expected_net_lines = (document.subtotal - sum_line_discounts + sum_line_tax).quantize(Decimal("0.01"))
                net_diff = abs(sum_lines - expected_net_lines)
                if net_diff > Decimal("0.10"):
                    warnings.append(
                        f"Net lines discrepancy: Sum of line totals ({sum_lines} {document.currency}) does not match subtotal minus line discounts ({expected_net_lines} {document.currency}). Difference: {net_diff} {document.currency}."
                    )
            elif has_line_discounts:
                expected_net_lines = document.subtotal - discount_amt
                net_diff = abs(sum_lines - expected_net_lines)
                if net_diff > Decimal("0.10"):
                    warnings.append(
                        f"Net lines discrepancy: Sum of line totals ({sum_lines} {document.currency}) does not match subtotal minus discount ({expected_net_lines} {document.currency}). Difference: {net_diff} {document.currency}."
                    )

        if document.total_amount is not None:
            discount_amt = document.discount_total or Decimal("0.00")
            total_discount = discount_amt if (document.discount_total is not None and discount_amt > Decimal("0.00")) else sum_line_discounts
            if document.subtotal is not None:
                expected_grand = (
                    document.subtotal
                    - total_discount
                    + (document.tax_amount or Decimal("0.00"))
                    + (document.additional_charges or Decimal("0.00"))
                )
                grand_diff = abs(expected_grand - document.total_amount)
                if grand_diff > Decimal("0.10"):
                    warnings.append(
                        f"Total reconciliation discrepancy: Subtotal - Discount + Tax + Charges ({expected_grand} {document.currency}) does not match grand total ({document.total_amount} {document.currency})."
                    )
            elif lines:
                expected_from_lines = (
                    sum_lines
                    - (document.discount_total or Decimal("0.00"))
                    + (document.tax_amount or Decimal("0.00"))
                    + (document.additional_charges or Decimal("0.00"))
                )
                diff_lines_only = abs(sum_lines - document.total_amount)
                diff_with_adjustments = abs(expected_from_lines - document.total_amount)
                if min(diff_lines_only, diff_with_adjustments) > Decimal("0.10"):
                    suffix = f" ({incomplete_count} incomplete line(s) excluded from sum)" if incomplete_count else ""
                    warnings.append(
                        f"Reconciliation discrepancy: Sum of lines ({sum_lines} {document.currency}) does not match invoice total ({document.total_amount} {document.currency}). Difference: {diff_lines_only} {document.currency}{suffix}."
                    )

        # 5B. Account Statement Balance Consistency Warning (never modifies extracted figures)
        if (
            document.previous_account_balance is not None
            and document.current_account_balance is not None
            and document.total_amount is not None
        ):
            expected_curr_add = document.previous_account_balance + document.total_amount
            expected_curr_sub = document.previous_account_balance - document.total_amount
            if (
                abs(expected_curr_add - document.current_account_balance) > Decimal("1.00")
                and abs(expected_curr_sub - document.current_account_balance) > Decimal("1.00")
            ):
                warnings.append(
                    f"Account balance check: Previous balance ({document.previous_account_balance}) +/- invoice total ({document.total_amount}) differs from printed current balance ({document.current_account_balance})."
                )

        if document.overall_confidence is not None and document.overall_confidence < Decimal("70.00"):
            warnings.append(
                f"Low OCR confidence ({document.overall_confidence}%): Human verification required."
            )

        return errors, warnings

    @classmethod
    def _match_distributor(cls, db: Session, document: InvoiceDocument) -> None:
        cls._match_customer_account(db, document)

    @classmethod
    def rank_customer_candidates(
        cls,
        db: Session,
        query_name: str,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """
        Ranks active Distributor, DistributorWarehouse, and HCO records against query_name
        using conservative Arabic-aware matching.
        """
        q = (query_name or "").strip()
        active_dists = db.query(Distributor).filter(Distributor.is_active.is_(True)).all()
        active_whs = db.query(DistributorWarehouse).filter(DistributorWarehouse.is_active.is_(True)).all()
        active_hcos = db.query(HCO).filter(HCO.is_active.is_(True)).all()
        dist_by_id = {d.id: d for d in active_dists}

        candidates: List[Dict[str, Any]] = []

        for dist in active_dists:
            best_s = 0.0
            best_exp = ""
            if q:
                for d_name in filter(None, [dist.name_ar, dist.name]):
                    s, exp = _score_customer_candidate(q, d_name)
                    if s > best_s:
                        best_s, best_exp = s, exp
            candidates.append(
                {
                    "id": str(dist.id),
                    "kind": "distributor",
                    "exact_name": dist.name_ar or dist.name,
                    "name": dist.name,
                    "name_ar": dist.name_ar,
                    "distributor_id": str(dist.id),
                    "distributor_name": dist.name_ar or dist.name,
                    "warehouse_id": None,
                    "warehouse_name": None,
                    "hco_type": None,
                    "score": best_s,
                    "explanation": best_exp or "Active distributor account",
                }
            )

        for wh in active_whs:
            parent_dist = dist_by_id.get(wh.distributor_id)
            parent_name = (parent_dist.name_ar or parent_dist.name) if parent_dist else None
            best_s = 0.0
            best_exp = ""
            if q:
                for w_label in filter(None, [wh.name_ar, wh.name]):
                    s, exp = _score_customer_candidate(q, w_label)
                    if s > best_s:
                        best_s, best_exp = s, exp
            candidates.append(
                {
                    "id": str(wh.id),
                    "kind": "distributor_warehouse",
                    "exact_name": wh.name_ar or wh.name,
                    "name": wh.name,
                    "name_ar": wh.name_ar,
                    "distributor_id": str(wh.distributor_id) if wh.distributor_id else None,
                    "distributor_name": parent_name,
                    "warehouse_id": str(wh.id),
                    "warehouse_name": wh.name_ar or wh.name,
                    "hco_type": None,
                    "score": best_s,
                    "explanation": best_exp or "Active distributor warehouse",
                }
            )

        for hco in active_hcos:
            best_s = 0.0
            best_exp = ""
            if q:
                for h_name in filter(None, [hco.name_ar, hco.name]):
                    s, exp = _score_customer_candidate(q, h_name)
                    if s > best_s:
                        best_s, best_exp = s, exp
            candidates.append(
                {
                    "id": str(hco.id),
                    "kind": "hco",
                    "exact_name": hco.name_ar or hco.name,
                    "name": hco.name,
                    "name_ar": hco.name_ar,
                    "distributor_id": None,
                    "distributor_name": None,
                    "warehouse_id": None,
                    "warehouse_name": None,
                    "hco_type": hco.hco_type,
                    "score": best_s,
                    "explanation": best_exp or f"Active HCO ({hco.hco_type})",
                }
            )

        candidates.sort(key=lambda item: (item["score"], item["exact_name"] or ""), reverse=True)
        return candidates[:limit]

    @classmethod
    def _match_customer_account(cls, db: Session, document: InvoiceDocument) -> None:
        """
        Conservatively matches customer_name / buyer_name against active database
        Distributors, DistributorWarehouses, and HCOs.
        Never silently selects weak or ambiguous matches; preserves raw OCR text.
        """
        candidates_raw = [
            c.strip()
            for c in (document.customer_name, document.buyer_name)
            if c and len(c.strip()) >= 3
        ]
        extra = dict(document.extra_fields or {})
        if candidates_raw and not extra.get("raw_ocr_customer_name"):
            extra["raw_ocr_customer_name"] = candidates_raw[0]

        if document.distributor_id or document.hco_id or document.distributor_warehouse_id:
            document.extra_fields = extra
            return
        if not candidates_raw:
            document.extra_fields = extra
            return

        ranked = cls.rank_customer_candidates(db, candidates_raw[0], limit=5)
        if not ranked and len(candidates_raw) > 1:
            ranked = cls.rank_customer_candidates(db, candidates_raw[1], limit=5)

        from app.core.config import settings
        auto_th = float(settings.OCR_MATCH_AUTO_THRESHOLD)
        sugg_th = float(settings.OCR_MATCH_SUGGEST_THRESHOLD)

        suggested_list = [c for c in ranked if c["score"] >= sugg_th]
        if suggested_list:
            extra["suggested_customer_matches"] = suggested_list
        else:
            extra.pop("suggested_customer_matches", None)

        best = ranked[0] if ranked else None
        second = ranked[1] if len(ranked) > 1 else None
        is_ambiguous = bool(
            best and second and best["score"] >= auto_th and second["score"] >= auto_th and (best["score"] - second["score"]) < 5.0
        )

        if best and best["score"] >= auto_th and not is_ambiguous:
            if best["kind"] == "distributor_warehouse":
                document.distributor_warehouse_id = uuid.UUID(best["id"])
                document.distributor_id = uuid.UUID(best["distributor_id"]) if best["distributor_id"] else None
            elif best["kind"] == "distributor":
                document.distributor_id = uuid.UUID(best["id"])
            elif best["kind"] == "hco":
                document.hco_id = uuid.UUID(best["id"])
            extra["customer_match"] = {
                "raw_ocr_value": candidates_raw[0],
                "corrected_value": best["exact_name"],
                "kind": best["kind"],
                "score": best["score"],
                "explanation": best["explanation"],
            }
            extra.pop("suggested_customer_match", None)
            if not document.customer_name:
                document.customer_name = best["exact_name"]
        elif best and best["score"] >= sugg_th:
            extra["suggested_customer_match"] = {
                "raw_ocr_value": candidates_raw[0],
                "suggested_value": best["exact_name"],
                "kind": best["kind"],
                "matched_id": best["id"],
                "score": best["score"],
                "explanation": best["explanation"],
                "ambiguous": is_ambiguous,
            }
            extra["needs_review"] = True
        else:
            extra.pop("suggested_customer_match", None)
        document.extra_fields = extra

    @classmethod
    def _match_supplier_account(cls, db: Session, document: InvoiceDocument) -> None:
        """
        Fuzzy-matches detected_seller_name / seller_name against known CRM supplier records
        and proposes a correction in extra_fields['suggested_seller_match'] without overwriting.
        """
        extra = dict(document.extra_fields or {})
        raw_seller = (extra.get("detected_seller_name") or document.seller_name or "").strip()
        if len(raw_seller) < 3:
            return

        # Known CRM supplier records (organization supplier + active distributors)
        known_suppliers: List[Tuple[str, str]] = [
            ("Navigen Pharm", "شركة نافيجين"),
        ]
        for dist in db.query(Distributor).filter(Distributor.is_active.is_(True)).all():
            if dist.name or dist.name_ar:
                known_suppliers.append((dist.name or dist.name_ar or "", dist.name_ar or dist.name or ""))

        s_norm = _arabic_label_normalize(raw_seller).lower().strip()
        best_label: Optional[str] = None
        best_score = 0.0
        for en_name, ar_name in known_suppliers:
            for cand in filter(None, [ar_name, en_name]):
                c_norm = _arabic_label_normalize(cand).lower().strip()
                if not c_norm:
                    continue
                s_sort = fuzz.token_sort_ratio(s_norm, c_norm) / 100.0
                s_set = fuzz.token_set_ratio(s_norm, c_norm) / 100.0
                s_part = (fuzz.partial_ratio(c_norm, s_norm) / 100.0) * 0.92
                score = max(0.6 * s_sort + 0.4 * s_set, s_part)
                if len(c_norm) >= 5 and (c_norm in s_norm or s_norm in c_norm):
                    score = max(score, 0.90)
                if score > best_score:
                    best_score = score
                    best_label = ar_name or en_name

        from app.core.config import settings
        sugg_th = settings.OCR_MATCH_SUGGEST_THRESHOLD / 100.0
        if best_score >= sugg_th and best_label:
            extra["suggested_seller_match"] = {
                "raw_ocr_value": raw_seller,
                "suggested_value": best_label,
                "score": round(best_score * 100.0, 2),
            }
            document.extra_fields = extra

    @classmethod
    def _match_employee(cls, db: Session, document: InvoiceDocument) -> None:
        """
        Resolves extracted employee_name or whatsapp phone against active approved Users (>= 0.85).
        Never assigns an HCP/doctor to employee_id; preserves raw OCR text for audit.
        """
        emp_name = (document.employee_name or "").strip()
        whatsapp = (document.whatsapp or "").strip()
        extra = dict(document.extra_fields or {})
        if emp_name and not extra.get("raw_ocr_employee_name"):
            extra["raw_ocr_employee_name"] = emp_name

        if document.employee_id:
            document.extra_fields = extra
            return
        if not emp_name and not whatsapp:
            document.extra_fields = extra
            return

        active_users = (
            db.query(User)
            .filter(User.is_active.is_(True), User.approval_status == "approved")
            .all()
        )
        if whatsapp:
            digits = "".join(ch for ch in whatsapp if ch.isdigit())
            for u in active_users:
                u_digits = "".join(ch for ch in (u.phone or "") if ch.isdigit())
                if digits and len(digits) >= 8 and u_digits and digits.endswith(u_digits[-10:]):
                    document.employee_id = u.id
                    if not document.employee_name:
                        document.employee_name = u.full_name
                    extra["employee_hcp_distinction"] = {
                        "raw_ocr_value": emp_name or whatsapp,
                        "classification": "crm_user_whatsapp_match",
                        "matched_user_id": str(u.id),
                        "is_optional_for_sale": True,
                    }
                    document.extra_fields = extra
                    return

        if len(emp_name) < 3:
            document.extra_fields = extra
            return

        e_norm = _arabic_label_normalize(emp_name).lower().strip()
        # Strip doctor honorifics when checking HCP vs User
        e_clean = re.sub(r"^(?:د/|د\.|دكتور|dr\.?\s+)", "", e_norm, flags=re.IGNORECASE).strip()
        has_doctor_prefix = bool(re.match(r"^(?:د/|د\.|دكتور|dr\.?\s+)", emp_name.strip(), flags=re.IGNORECASE))

        best_user: Optional[User] = None
        best_score = 0.0
        for u in active_users:
            if not u.full_name:
                continue
            u_norm = _arabic_label_normalize(u.full_name).lower().strip()
            score = fuzz.token_sort_ratio(e_clean or e_norm, u_norm) / 100.0
            if len(u_norm) >= 5 and (u_norm in (e_clean or e_norm) or (e_clean or e_norm) in u_norm):
                score = max(score, 0.90)
            if score > best_score:
                best_score = score
                best_user = u

        if best_user and best_score >= 0.85 and not has_doctor_prefix:
            document.employee_id = best_user.id
            document.employee_name = best_user.full_name
            extra["employee_hcp_distinction"] = {
                "raw_ocr_value": emp_name,
                "classification": "crm_user_match",
                "matched_user_id": str(best_user.id),
                "is_optional_for_sale": True,
            }
            document.extra_fields = extra
            return

        # Check active HCPs (never assign an HCP to employee_id)
        active_hcps = db.query(HCP).filter(HCP.is_active.is_(True)).all()
        best_hcp: Optional[HCP] = None
        best_hcp_score = 0.0
        for hcp in active_hcps:
            for h_name in filter(None, [hcp.full_name_ar, hcp.full_name]):
                h_norm = _arabic_label_normalize(h_name).lower().strip()
                h_clean = re.sub(r"^(?:د/|د\.|دكتور|dr\.?\s+)", "", h_norm, flags=re.IGNORECASE).strip()
                s = fuzz.token_sort_ratio(e_clean or e_norm, h_clean or h_norm) / 100.0
                if s > best_hcp_score:
                    best_hcp_score = s
                    best_hcp = hcp

        if best_hcp and best_hcp_score >= 0.80:
            extra["employee_hcp_distinction"] = {
                "raw_ocr_value": emp_name,
                "classification": "hcp_matched",
                "matched_hcp_id": str(best_hcp.id),
                "matched_hcp_name": best_hcp.full_name_ar or best_hcp.full_name,
                "score": round(best_hcp_score * 100.0, 2),
                "is_optional_for_sale": True,
            }
        else:
            extra["employee_hcp_distinction"] = {
                "raw_ocr_value": emp_name,
                "classification": "doctor_prefix_unmatched_user" if has_doctor_prefix else "unmatched_external",
                "is_optional_for_sale": True,
            }
        document.extra_fields = extra

    @classmethod
    def rank_product_candidates(
        cls,
        db: Session,
        desc_raw: str,
        product_code: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Ranks active catalog products against an OCR line description/code,
        checking strength, package-size, and dosage-form conflicts.
        """
        active_products = db.query(Product).filter(Product.is_active == True).all()
        if not active_products:
            return []

        packagings_by_prod: Dict[Any, List[ProductPackaging]] = {}
        for pkg in db.query(ProductPackaging).all():
            packagings_by_prod.setdefault(pkg.product_id, []).append(pkg)

        desc_norm = _arabic_label_normalize(_strip_bare_integers(desc_raw or "")).lower().strip()
        line_strengths = _extract_strength_tokens(desc_raw or "")
        line_packs = _extract_package_sizes(desc_raw or "")
        line_forms = _extract_dosage_forms(desc_raw or "")
        code_q = (product_code or "").strip().lower()

        ranked: List[Dict[str, Any]] = []
        for p in active_products:
            pkgs = packagings_by_prod.get(p.id, [])
            exact_code_match = bool(
                code_q
                and (
                    (p.code and p.code.lower() == code_q)
                    or (p.barcode and p.barcode.lower() == code_q)
                    or any(pkg.barcode and pkg.barcode.lower() == code_q for pkg in pkgs)
                )
            )
            prod_text_all = " ".join(
                filter(None, [p.name, p.name_ar, p.generic_name, p.strength, p.dosage_form, p.standard_pack])
            )
            prod_strengths = _extract_strength_tokens(prod_text_all)
            prod_packs = _extract_package_sizes(prod_text_all)
            for pkg in pkgs:
                if pkg.units_per_pack and pkg.units_per_pack > 1:
                    prod_packs.append(pkg.units_per_pack)
            prod_packs = sorted(set(prod_packs))
            prod_forms = _extract_dosage_forms(prod_text_all)

            strength_conflict = bool(line_strengths and prod_strengths and line_strengths != prod_strengths)
            package_size_conflict = bool(line_packs and prod_packs and set(line_packs) != set(prod_packs))
            dosage_form_conflict = bool(line_forms and prod_forms and set(line_forms) != set(prod_forms))

            if exact_code_match:
                prod_best = 99.0
            elif desc_norm:
                names = [n for n in (p.name, p.name_ar, p.generic_name) if n]
                prod_best = 0.0
                for raw_name in names:
                    name = _arabic_label_normalize(_strip_bare_integers(raw_name)).lower().strip()
                    if not name:
                        continue
                    score = 0.6 * fuzz.token_sort_ratio(desc_norm, name) + 0.4 * fuzz.token_set_ratio(desc_norm, name)
                    if score > prod_best:
                        prod_best = score
            else:
                prod_best = 0.0

            if prod_best > 0.0 or exact_code_match:
                explanations: List[str] = []
                if exact_code_match:
                    explanations.append(f"Exact code/barcode match ({p.code})")
                else:
                    explanations.append(f"Name similarity {round(prod_best, 1)}%")
                if package_size_conflict:
                    explanations.append(f"Package size conflict: extracted {line_packs} vs catalog {prod_packs}")
                if dosage_form_conflict:
                    explanations.append(f"Dosage form conflict: extracted {line_forms} vs catalog {prod_forms}")
                if strength_conflict:
                    explanations.append(f"Strength conflict: extracted {line_strengths} vs catalog {prod_strengths}")

                ranked.append(
                    {
                        "product_id": str(p.id),
                        "code": p.code,
                        "name": p.name,
                        "name_ar": p.name_ar,
                        "dosage_form": p.dosage_form,
                        "strength": p.strength,
                        "standard_pack": p.standard_pack,
                        "score": round(prod_best, 2),
                        "exact_code_match": exact_code_match,
                        "strength_conflict": strength_conflict,
                        "package_size_conflict": package_size_conflict,
                        "dosage_form_conflict": dosage_form_conflict,
                        "explanation": "; ".join(explanations),
                    }
                )

        ranked.sort(
            key=lambda item: (
                item["exact_code_match"],
                item["score"] >= 85.0
                and not (
                    item["strength_conflict"]
                    or item["package_size_conflict"]
                    or item["dosage_form_conflict"]
                ),
                item["score"],
            ),
            reverse=True,
        )
        return ranked[:limit]

    @classmethod
    def _match_products(
        cls,
        db: Session,
        lines: List[InvoiceDocumentLine],
        document: Optional[InvoiceDocument] = None,
    ) -> None:
        """
        Matches each line item description / product code against existing active Products.
        Prevents automatic acceptance on low confidence (<85%) or any strength,
        package-size, or dosage-form conflict.
        """
        active_products = db.query(Product).filter(Product.is_active == True).all()
        if not active_products:
            return

        for line in lines:
            ln_ex = dict(line.extra_fields or {})
            if line.matched_product_id and (line.is_manually_corrected or ln_ex.get("manually_matched")):
                continue
            if line.matched_product_id:
                continue

            desc_raw = line.product_name or line.description or ""
            if desc_raw and not ln_ex.get("raw_ocr_product_name"):
                ln_ex["raw_ocr_product_name"] = desc_raw

            ranked = cls.rank_product_candidates(db, desc_raw, product_code=line.product_code, limit=5)
            best = ranked[0] if ranked else None
            best_conflict = bool(
                best
                and (
                    best["strength_conflict"]
                    or best["package_size_conflict"]
                    or best["dosage_form_conflict"]
                )
            )

            ranked_second_conflict = bool(
                len(ranked) > 1
                and (
                    ranked[1]["strength_conflict"]
                    or ranked[1]["package_size_conflict"]
                    or ranked[1]["dosage_form_conflict"]
                )
            )
            ambiguous_multi = bool(
                best
                and len(ranked) > 1
                and not best["exact_code_match"]
                and (best_conflict or not ranked_second_conflict)
                and (ranked[1]["score"] >= 85.0 or (best["score"] - ranked[1]["score"]) < 5.0)
            )

            if best and (best["exact_code_match"] or best["score"] >= 85.0) and not best_conflict and not ambiguous_multi:
                line.matched_product_id = uuid.UUID(best["product_id"])
                line.match_confidence = Decimal(str(best["score"]))
                ln_ex.pop("suggested_product_match", None)
                ln_ex.pop("suggested_product_matches", None)
                ln_ex["product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "corrected_value": best["name_ar"] or best["name"],
                    "score": best["score"],
                    "explanation": best["explanation"],
                }
            elif best and (best["score"] >= 55.0 or best_conflict or ambiguous_multi):
                top_candidates = [
                    c
                    for c in ranked[:3]
                    if c["score"] >= 55.0
                    or c["strength_conflict"]
                    or c["package_size_conflict"]
                    or c["dosage_form_conflict"]
                ] or [best]
                if ambiguous_multi:
                    reason = "ambiguous_multiple_matches"
                elif best["package_size_conflict"]:
                    reason = "package_size_conflict"
                elif best["dosage_form_conflict"]:
                    reason = "dosage_form_conflict"
                elif best["strength_conflict"]:
                    reason = "strength_conflict"
                else:
                    reason = "suggestion_band"

                sug_name = best["name_ar"] or best["name"]
                ln_ex["suggested_product_matches"] = top_candidates
                ln_ex["suggested_product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "suggested_value": sug_name,
                    "matched_product_id": best["product_id"],
                    "score": best["score"],
                    "reason": reason,
                    "explanation": best["explanation"],
                    "package_size_conflict": best["package_size_conflict"],
                    "dosage_form_conflict": best["dosage_form_conflict"],
                    "strength_conflict": best["strength_conflict"],
                }
                if document is not None:
                    doc_ex = dict(document.extra_fields or {})
                    doc_ex["suggested_product_match"] = True
                    doc_ex["needs_review"] = True
                    document.extra_fields = doc_ex
            else:
                ln_ex.pop("suggested_product_match", None)
                ln_ex.pop("suggested_product_matches", None)

            if line.matched_product_id is None:
                ln_ex.setdefault("cell_warnings", {})["product_name"] = (
                    "Product name not confidently matched to catalog"
                )
                ln_ex["needs_review"] = True
            line.extra_fields = ln_ex

    @classmethod
    def _validate_and_suggest_batches(
        cls,
        db: Session,
        lines: List[InvoiceDocumentLine],
        document: Optional[InvoiceDocument] = None,
    ) -> None:
        """
        Validates printed batch numbers against active, non-expired warehouse inventory
        and attaches FEFO-ordered available_batches for manual selection without ever
        inventing or silently substituting a batch.
        """
        if document is None or not getattr(document, "source_warehouse_id", None):
            for line in lines:
                ln_ex = dict(line.extra_fields or {})
                if "available_batches" in ln_ex:
                    ln_ex.pop("available_batches", None)
                    line.extra_fields = ln_ex
            return

        from datetime import date
        from app.models.inventory import Batch, StockBalance

        wh_id = document.source_warehouse_id
        today = date.today()
        is_sale = (getattr(document, "direction", None) or "").lower() == "sale"

        for line in lines:
            ln_ex = dict(line.extra_fields or {})
            cell_warnings = dict(ln_ex.get("cell_warnings") or {})
            if not line.matched_product_id:
                ln_ex.pop("available_batches", None)
                line.extra_fields = ln_ex
                continue

            rows = (
                db.query(StockBalance, Batch)
                .join(Batch, StockBalance.batch_id == Batch.id)
                .filter(
                    StockBalance.warehouse_id == wh_id,
                    StockBalance.product_id == line.matched_product_id,
                    StockBalance.batch_id.isnot(None),
                    Batch.status == "healthy",
                )
                .order_by(Batch.expiry_date.asc().nullslast(), Batch.batch_number.asc())
                .all()
            )
            avail_list: List[Dict[str, Any]] = []
            for sb, b in rows:
                if b.expiry_date is not None and b.expiry_date < today:
                    continue
                avail = (sb.quantity or Decimal("0")) - (sb.reserved_quantity or Decimal("0"))
                if avail <= 0:
                    continue
                avail_list.append(
                    {
                        "batch_number": b.batch_number,
                        "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
                        "available_qty": float(avail),
                        "is_fefo_recommended": len(avail_list) == 0,
                    }
                )
            ln_ex["available_batches"] = avail_list
            total_avail_qty = round(sum(float(ab["available_qty"]) for ab in avail_list), 4)
            req_qty_val = float(line.quantity or 0)
            ln_ex["available_qty_total"] = total_avail_qty
            ln_ex["required_qty"] = req_qty_val

            printed_batch = (line.batch_number or "").strip()
            if is_sale:
                if not avail_list and not printed_batch:
                    cell_warnings["batch_expiry"] = (
                        "No available stock in the selected source warehouse for this product"
                    )
                    ln_ex["batch_validation_state"] = "no_available_stock"
                    ln_ex["needs_review"] = True
                elif not printed_batch:
                    cell_warnings["batch_expiry"] = (
                        "Batch number missing — select an available warehouse batch (FEFO)"
                    )
                    ln_ex["batch_validation_state"] = "missing_batch"
                    ln_ex["needs_review"] = True
                else:
                    matched_b = next(
                        (ab for ab in avail_list if ab["batch_number"].strip().lower() == printed_batch.lower()),
                        None,
                    )
                    req_qty = float(line.quantity or 0)
                    if matched_b is None:
                        cell_warnings["batch_expiry"] = (
                            f"Batch '{printed_batch}' is not available in the selected source warehouse"
                            if avail_list
                            else f"No available stock in the selected source warehouse for batch '{printed_batch}'"
                        )
                        ln_ex["batch_validation_state"] = "batch_not_found" if avail_list else "no_available_stock"
                        ln_ex["needs_review"] = True
                    elif req_qty > 0 and matched_b["available_qty"] < req_qty:
                        cell_warnings["batch_expiry"] = (
                            f"Insufficient stock in batch '{printed_batch}' ({matched_b['available_qty']} available, {req_qty} required)"
                        )
                        ln_ex["batch_validation_state"] = "insufficient_stock"
                        ln_ex["needs_review"] = True
                    else:
                        ln_ex["batch_validation_state"] = "valid"
                        if cell_warnings.get("batch_expiry"):
                            cell_warnings.pop("batch_expiry", None)

            if cell_warnings:
                ln_ex["cell_warnings"] = cell_warnings
            else:
                ln_ex.pop("cell_warnings", None)
            line.extra_fields = ln_ex

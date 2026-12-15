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
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from app.models.hco import HCO
from app.models.invoice import Invoice
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine
from app.models.product import Product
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


class DocumentValidationService:
    """Authoritative validation and product-matching engine for OCR extractions."""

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
        if not supply_dt:
            warnings.append("Supply date (تاريخ التوريد) was not detected.")
        if document.total_amount is None:
            errors.append("Grand total amount is missing.")

        # 2. Match customer/account (Distributor / Warehouse / HCO), Supplier, and Employee BEFORE required check
        cls._match_customer_account(db, document)
        cls._match_supplier_account(db, document)
        cls._match_employee(db, document)
        cls._match_products(db, lines, document=document)

        if not document.distributor_id:
            warnings.append(
                "Customer / account was not confidently matched to an active customer record — select the customer before approval and Cash-In."
            )
        if document.employee_name and not document.employee_id:
            warnings.append(
                f"Employee '{document.employee_name}' could not be matched automatically to an active user."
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
            existing_issued = (
                db.query(Invoice)
                .filter(
                    or_(
                        Invoice.order_number == order_num,
                        Invoice.invoice_number == order_num,
                    ),
                    Invoice.status != "voided",
                )
                .first()
            )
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
                    InvoiceDocument.status.in_(["approved", "extracted", "needs_review"]),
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
                expected_tot = expected_sub - discount + tax

                if line.line_total is not None:
                    diff = abs(line.line_total - expected_tot)
                    if diff > Decimal("0.05") and not (disc_type is None and disc_val is not None and disc_val > Decimal("0")):
                        warnings.append(
                            f"Line #{idx} '{line_label}': Extracted total ({line.line_total}) differs from expected calculated total ({expected_tot})."
                        )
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
            if has_line_discounts:
                expected_net_lines = document.subtotal - discount_amt
                net_diff = abs(sum_lines - expected_net_lines)
                if net_diff > Decimal("0.10"):
                    warnings.append(
                        f"Net lines discrepancy: Sum of line totals ({sum_lines} {document.currency}) does not match subtotal minus discount ({expected_net_lines} {document.currency}). Difference: {net_diff} {document.currency}."
                    )

        if document.total_amount is not None:
            if document.subtotal is not None:
                expected_grand = (
                    document.subtotal
                    - (document.discount_total or Decimal("0.00"))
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
    def _match_customer_account(cls, db: Session, document: InvoiceDocument) -> None:
        """
        Matches customer_name / buyer_name against active database Distributors,
        DistributorWarehouses (linking parent distributor_id), and HCOs only
        when similarity meets >= 0.85. Never picks an arbitrary first customer.
        """
        if document.distributor_id:
            return
        candidates = [
            c.strip()
            for c in (document.customer_name, document.buyer_name)
            if c and len(c.strip()) >= 3
        ]
        if not candidates:
            return

        # Normalize ignoring supplier terms just in case
        active_dists = db.query(Distributor).filter(Distributor.is_active.is_(True)).all()
        active_whs = db.query(DistributorWarehouse).filter(DistributorWarehouse.is_active.is_(True)).all()
        active_hcos = db.query(HCO).filter(HCO.is_active.is_(True)).all()

        best_dist: Optional[Distributor] = None
        best_wh: Optional[DistributorWarehouse] = None
        best_hco: Optional[HCO] = None
        best_score = 0.0

        def _party_score(a: str, b: str) -> float:
            s_sort = fuzz.token_sort_ratio(a, b) / 100.0
            s_set = fuzz.token_set_ratio(a, b) / 100.0
            score = 0.6 * s_sort + 0.4 * s_set
            if len(b) >= 5 and (b in a or a in b):
                score = max(score, 0.90)
            return score

        for raw_party in candidates:
            p_norm = _arabic_label_normalize(raw_party).lower().strip()
            for dist in active_dists:
                for d_name in filter(None, [dist.name, dist.name_ar]):
                    d_norm = _arabic_label_normalize(d_name).lower().strip()
                    if not d_norm:
                        continue
                    score = _party_score(p_norm, d_norm)
                    if score > best_score:
                        best_score = score
                        best_dist = dist
                        best_wh = None
                        best_hco = None

            for wh in active_whs:
                for w_label in filter(None, [wh.name, wh.name_ar]):
                    w_norm = _arabic_label_normalize(w_label).lower().strip()
                    if not w_norm:
                        continue
                    score = _party_score(p_norm, w_norm)
                    if score > best_score:
                        best_score = score
                        best_wh = wh
                        best_dist = None
                        best_hco = None

            for hco in active_hcos:
                for h_name in filter(None, [hco.name, hco.name_ar]):
                    h_norm = _arabic_label_normalize(h_name).lower().strip()
                    if not h_norm:
                        continue
                    score = _party_score(p_norm, h_norm)
                    if score > best_score:
                        best_score = score
                        best_hco = hco
                        best_dist = None
                        best_wh = None

        from app.core.config import settings
        auto_th = settings.OCR_MATCH_AUTO_THRESHOLD / 100.0
        sugg_th = settings.OCR_MATCH_SUGGEST_THRESHOLD / 100.0
        extra = dict(document.extra_fields or {})
        matched_label = best_wh.name if best_wh else (best_dist.name if best_dist else (best_hco.name if best_hco else None))
        if best_score >= auto_th:
            if best_wh:
                document.distributor_warehouse_id = best_wh.id
                document.distributor_id = best_wh.distributor_id
            elif best_dist:
                document.distributor_id = best_dist.id
            elif best_hco:
                document.hco_id = best_hco.id
            if matched_label:
                extra["customer_match"] = {
                    "raw_ocr_value": candidates[0],
                    "corrected_value": matched_label,
                    "score": round(best_score * 100.0, 2),
                }
                if not document.customer_name:
                    document.customer_name = matched_label
        elif best_score >= sugg_th and matched_label:
            extra["suggested_customer_match"] = {
                "raw_ocr_value": candidates[0],
                "suggested_value": matched_label,
                "score": round(best_score * 100.0, 2),
            }
            extra["needs_review"] = True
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
        """Resolves extracted employee_name or whatsapp phone against active Users (>= 0.85)."""
        if document.employee_id:
            return
        emp_name = (document.employee_name or "").strip()
        whatsapp = (document.whatsapp or "").strip()
        if not emp_name and not whatsapp:
            return

        active_users = db.query(User).filter(User.is_active.is_(True)).all()
        if whatsapp:
            digits = "".join(ch for ch in whatsapp if ch.isdigit())
            for u in active_users:
                u_digits = "".join(ch for ch in (u.phone or "") if ch.isdigit())
                if digits and len(digits) >= 8 and u_digits and digits.endswith(u_digits[-10:]):
                    document.employee_id = u.id
                    if not document.employee_name:
                        document.employee_name = u.full_name
                    return

        if len(emp_name) < 3:
            return
        e_norm = _arabic_label_normalize(emp_name).lower().strip()
        best_user: Optional[User] = None
        best_score = 0.0
        for u in active_users:
            if not u.full_name:
                continue
            u_norm = _arabic_label_normalize(u.full_name).lower().strip()
            score = fuzz.token_sort_ratio(e_norm, u_norm) / 100.0
            if len(u_norm) >= 5 and (u_norm in e_norm or e_norm in u_norm):
                score = max(score, 0.90)
            if score > best_score:
                best_score = score
                best_user = u

        if best_user and best_score >= 0.85:
            document.employee_id = best_user.id
            document.employee_name = best_user.full_name

    @classmethod
    def _match_products(
        cls,
        db: Session,
        lines: List[InvoiceDocumentLine],
        document: Optional[InvoiceDocument] = None,
    ) -> None:
        """Fuzzy matches each line item description / product code against existing active Products."""
        active_products = db.query(Product).filter(Product.is_active == True).all()
        if not active_products:
            return

        prod_by_code = {p.code.lower(): p for p in active_products if p.code}

        for line in lines:
            ln_ex = dict(line.extra_fields or {})
            if line.matched_product_id and (line.is_manually_corrected or ln_ex.get("manually_matched")):
                continue
            if line.matched_product_id:
                continue

            # 1. Exact match on Product Code
            if line.product_code and line.product_code.lower() in prod_by_code:
                line.matched_product_id = prod_by_code[line.product_code.lower()].id
                line.match_confidence = Decimal("99.00")
                continue

            # 2. Match description similarity (Arabic/English normalized, ignoring bare integers)
            desc_raw = line.product_name or line.description or ""
            desc = _arabic_label_normalize(_strip_bare_integers(desc_raw)).lower().strip()
            if not desc:
                continue

            line_strengths = _extract_strength_tokens(desc_raw)
            scored_candidates: List[Tuple[Product, float, bool]] = []

            for p in active_products:
                names = [p.name]
                if p.name_ar:
                    names.append(p.name_ar)
                prod_strengths = _extract_strength_tokens(
                    " ".join(filter(None, [p.name, p.name_ar, p.strength]))
                )
                # Product with no strength must not require one from the line
                strength_conflict = bool(line_strengths and prod_strengths and line_strengths != prod_strengths)

                prod_best = 0.0
                for raw_name in names:
                    name = _arabic_label_normalize(_strip_bare_integers(raw_name)).lower().strip()
                    if not name:
                        continue
                    score = (
                        0.6 * fuzz.token_sort_ratio(desc, name)
                        + 0.4 * fuzz.token_set_ratio(desc, name)
                    )
                    if score > prod_best:
                        prod_best = score
                if prod_best > 0.0:
                    scored_candidates.append((p, prod_best, strength_conflict))

            scored_candidates.sort(key=lambda item: item[1], reverse=True)
            best_match, best_score, best_conflict = scored_candidates[0] if scored_candidates else (None, 0.0, False)

            if best_match and best_score >= 85.0 and not best_conflict:
                line.matched_product_id = best_match.id
                line.match_confidence = Decimal(str(round(best_score, 2)))
                ln_ex.pop("suggested_product_match", None)
                ln_ex.pop("suggested_product_matches", None)
                ln_ex["product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "corrected_value": best_match.name_ar or best_match.name,
                    "score": round(best_score, 2),
                }
            elif best_match and best_score >= 55.0:
                top_3 = [
                    {
                        "product_id": str(p.id),
                        "name": p.name,
                        "name_ar": p.name_ar,
                        "score": round(s, 2),
                        "strength_conflict": conflict,
                    }
                    for p, s, conflict in scored_candidates[:3]
                    if s >= 55.0 or conflict
                ]
                if not top_3:
                    top_3 = [
                        {
                            "product_id": str(best_match.id),
                            "name": best_match.name,
                            "name_ar": best_match.name_ar,
                            "score": round(best_score, 2),
                            "strength_conflict": best_conflict,
                        }
                    ]
                reason = "strength_conflict" if best_conflict else "suggestion_band"
                sug_name = best_match.name_ar or best_match.name
                ln_ex["suggested_product_matches"] = top_3
                ln_ex["suggested_product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "suggested_value": sug_name,
                    "matched_product_id": str(best_match.id),
                    "score": round(best_score, 2),
                    "reason": reason,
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
                ln_ex.setdefault("cell_warnings", {})["product_name"] = "Product name not confidently matched to catalog"
                ln_ex["needs_review"] = True
            line.extra_fields = ln_ex

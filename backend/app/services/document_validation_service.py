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


def _extract_numeric_tokens(text: str) -> List[str]:
    norm = normalize_text_numerals(text or "")
    return re.findall(r"\d+(?:\.\d+)?", norm)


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

        # 2. Match customer/account (Distributor / Warehouse / HCO) and Employee BEFORE required check
        cls._match_customer_account(db, document)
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
        incomplete_count = 0
        for idx, line in enumerate(lines, start=1):
            line_label = line.product_name or line.description or "Item"
            if line.quantity is not None and line.unit_price is not None:
                expected_sub = (line.quantity * line.unit_price).quantize(Decimal("0.01"))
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
            sub_diff = abs(sum_lines - document.subtotal)
            if sub_diff > Decimal("0.10"):
                warnings.append(
                    f"Subtotal discrepancy: Sum of lines ({sum_lines} {document.currency}) does not match extracted subtotal ({document.subtotal} {document.currency}). Difference: {sub_diff} {document.currency}."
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

        for raw_party in candidates:
            p_norm = _arabic_label_normalize(raw_party).lower().strip()
            for dist in active_dists:
                for d_name in filter(None, [dist.name, dist.name_ar]):
                    d_norm = _arabic_label_normalize(d_name).lower().strip()
                    if not d_norm:
                        continue
                    score = fuzz.token_sort_ratio(p_norm, d_norm) / 100.0
                    if len(d_norm) >= 5 and (d_norm in p_norm or p_norm in d_norm):
                        score = max(score, 0.90)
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
                    score = fuzz.token_sort_ratio(p_norm, w_norm) / 100.0
                    if len(w_norm) >= 5 and (w_norm in p_norm or p_norm in w_norm):
                        score = max(score, 0.90)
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
                    score = fuzz.token_sort_ratio(p_norm, h_norm) / 100.0
                    if len(h_norm) >= 5 and (h_norm in p_norm or p_norm in h_norm):
                        score = max(score, 0.90)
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
            if line.matched_product_id:
                continue

            # 1. Exact match on Product Code
            if line.product_code and line.product_code.lower() in prod_by_code:
                line.matched_product_id = prod_by_code[line.product_code.lower()].id
                line.match_confidence = Decimal("99.00")
                continue

            # 2. Match description similarity (Arabic/English normalized)
            desc_raw = line.product_name or line.description or ""
            desc = _arabic_label_normalize(normalize_text_numerals(desc_raw)).lower().strip()
            if not desc:
                continue

            best_match: Optional[Product] = None
            best_score = 0.0
            second_valid_score = 0.0
            best_nums_equal = False
            desc_nums = _extract_numeric_tokens(desc_raw)

            for p in active_products:
                names = [p.name]
                if p.name_ar:
                    names.append(p.name_ar)

                prod_best = 0.0
                prod_nums_eq = False
                for raw_name in names:
                    name = _arabic_label_normalize(normalize_text_numerals(raw_name)).lower().strip()
                    if not name:
                        continue
                    score = (
                        0.6 * fuzz.token_sort_ratio(desc, name)
                        + 0.4 * fuzz.token_set_ratio(desc, name)
                    )
                    nums_eq = desc_nums == _extract_numeric_tokens(raw_name)
                    if score > prod_best:
                        prod_best = score
                        prod_nums_eq = nums_eq

                if prod_best > best_score:
                    if best_nums_equal:
                        second_valid_score = best_score
                    best_score = prod_best
                    best_match = p
                    best_nums_equal = prod_nums_eq
                elif prod_nums_eq and prod_best > second_valid_score:
                    second_valid_score = prod_best

            from app.core.config import settings
            auto_th = settings.OCR_MATCH_AUTO_THRESHOLD
            sugg_th = settings.OCR_MATCH_SUGGEST_THRESHOLD
            margin_ok = (second_valid_score == 0.0) or ((best_score - second_valid_score) >= settings.OCR_MATCH_MARGIN)
            ln_ex = dict(line.extra_fields or {})

            if best_match and best_score >= auto_th and best_nums_equal and margin_ok:
                line.matched_product_id = best_match.id
                line.match_confidence = Decimal(str(round(best_score, 2)))
                ln_ex["product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "corrected_value": best_match.name_ar or best_match.name,
                    "score": round(best_score, 2),
                }
            elif best_match and best_score >= sugg_th:
                reason = (
                    "numeric_token_mismatch"
                    if not best_nums_equal
                    else ("ambiguous_margin" if not margin_ok else "below_auto_threshold")
                )
                ln_ex["suggested_product_match"] = {
                    "raw_ocr_value": desc_raw,
                    "suggested_value": best_match.name_ar or best_match.name,
                    "matched_product_id": str(best_match.id),
                    "score": round(best_score, 2),
                    "reason": reason,
                }
                if document is not None:
                    doc_ex = dict(document.extra_fields or {})
                    doc_ex["suggested_product_match"] = True
                    doc_ex["needs_review"] = True
                    document.extra_fields = doc_ex
            if line.matched_product_id is None:
                ln_ex.setdefault("cell_warnings", {})["product_name"] = "Product name not confidently matched to catalog"
                ln_ex["needs_review"] = True
            line.extra_fields = ln_ex

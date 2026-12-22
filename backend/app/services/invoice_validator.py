"""
Invoice-level validation for OCR output.

Drop next to ocr_engine.py. Works on ExtractedInvoiceData by duck typing
(no import cycle). Returns errors/warnings, whether the totals reconcile,
and a confidence that reflects the WEAKEST critical field instead of the mean.

v2: line discount may be a PERCENT (e.g. 25 -> 25%) or an AMOUNT. Both readings
are tried; the one that reconciles is recorded in line.extra_fields.
Also checks: previous_balance + total == current_balance (warning only).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import product
import re
from typing import Any, Dict, List, Optional, Tuple

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
LINE_TOL = Decimal("0.50")
MAX_LINE_QUANTITY = Decimal("100000")
REVIEW_CONF_THRESHOLD = 70.0
CRITICAL_FIELD_CONF_THRESHOLD = 80.0

# Supplier-agnostic location code: supports rack-bin (A-12-3) and compact shelf codes (Z21T, ثZ21)
_LOCATION_RE = re.compile(r"^[A-Za-z\u0600-\u06FF][A-Za-z0-9\-]{1,15}$")
_BATCH_RE = re.compile(r"^[A-Za-z0-9\-/]{3,20}$")
_SUPPLIER_CODE_RE = re.compile(r"^\d{3,6}$")
_PRINT_TIME_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d:[0-5]\d(?:\s*(?:AM|PM|ص|م))?$", re.IGNORECASE)
_PHONE_RE = re.compile(r"^\+?2?01[0125]\d{8}$")


def _d(v: Any) -> Optional[Decimal]:
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _invoice_tolerance(total: Decimal) -> Decimal:
    # 1 EGP or 0.2% of total, whichever is bigger (rounding across many lines)
    return max(Decimal("1.00"), (abs(total) * Decimal("0.002")).quantize(Decimal("0.01")))


def _discount_candidates(line: Any, gross: Decimal) -> List[Tuple[str, Decimal]]:
    """All plausible discount AMOUNTS for this line, labelled by how they were read."""
    cands: List[Tuple[str, Decimal]] = []
    raw = _d(getattr(line, "discount", None))
    if raw is not None and raw != 0:
        cands.append(("amount", raw))
        if ZERO < raw <= HUNDRED:
            cands.append(("percent", (gross * raw / HUNDRED).quantize(Decimal("0.01"))))
    val = _d(getattr(line, "discount_value", None))
    if val is not None and val != 0:
        dtype = (getattr(line, "discount_type", None) or "").lower()
        if "percent" in dtype or "%" in dtype or dtype == "pct":
            if ZERO < val <= HUNDRED:
                cands.append(("percent", (gross * val / HUNDRED).quantize(Decimal("0.01"))))
        else:
            cands.append(("amount", val))
    pct = _d(getattr(line, "discount_percent", None))
    if pct is not None and ZERO < pct <= HUNDRED:
        cands.append(("percent", (gross * pct / HUNDRED).quantize(Decimal("0.01"))))
    if not cands:
        cands.append(("none", ZERO))
    return cands


def check_line(line: Any) -> List[str]:
    """Returns problems for a single line. Empty list == line is arithmetically sound."""
    problems: List[str] = []
    n = getattr(line, "line_number", "?")
    extra = getattr(line, "extra_fields", None)
    if extra is None:
        extra = {}
    missing = extra.get("missing_fields")
    if extra.get("quantity_out_of_range"):
        raw_q = extra.get("raw_quantity", "?")
        problems.append(f"line {n}: quantity '{raw_q}' is out of domain bounds [1, {MAX_LINE_QUANTITY}]")
        return problems
    if missing:
        problems.append(f"line {n}: missing {', '.join(missing)}")
        return problems

    qty, price, total = _d(line.quantity), _d(line.unit_price), _d(line.line_total)
    if qty is None or price is None or total is None:
        problems.append(f"line {n}: incomplete numeric fields")
        return problems
    if qty <= 0 or qty > MAX_LINE_QUANTITY:
        problems.append(f"line {n}: quantity '{qty}' is out of domain bounds [1, {MAX_LINE_QUANTITY}]")
        return problems
    if price <= 0:
        problems.append(f"line {n}: unit_price <= 0 ({price})")

    qty_readings: List[Tuple[str, Decimal]] = [("paid_only", qty)]

    tax = _d(getattr(line, "tax_amount", None)) or ZERO
    matched: Optional[str] = None
    matched_qty_kind: str = "paid_only"
    matched_gross = (qty * price).quantize(Decimal("0.01"))
    for q_kind, q_val in qty_readings:
        g_try = (q_val * price).quantize(Decimal("0.01"))
        for kind, amount in _discount_candidates(line, g_try):
            if abs(g_try - amount + tax - total) <= LINE_TOL:
                matched = kind
                matched_qty_kind = q_kind
                matched_gross = g_try
                break
        if matched is not None:
            break
    gross = matched_gross

    if matched is None:
        raw = _d(getattr(line, "discount", None)) or ZERO
        missing_cells = (getattr(line, "extra_fields", None) or {}).get("missing_cells") or []
        if "discount" in missing_cells:
            problems.append(
                f"line {n}: discount unread (qty*price = {gross}, tax = {tax}, line_total = {total})"
            )
        else:
            problems.append(
                f"line {n}: qty*price = {gross}, discount = {raw} (tried amount and percent), "
                f"tax = {tax}; none gives line_total = {total}"
            )
    else:
        if matched == "percent":
            pct_val = _d(getattr(line, "discount_percent", None)) or _d(getattr(line, "discount_value", None)) or _d(getattr(line, "discount", None))
            if pct_val is not None and (pct_val < ZERO or pct_val > HUNDRED):
                problems.append(f"line {n}: discount percent {pct_val} out of range [0, 100]")
        elif matched == "amount":
            amt_val = _d(getattr(line, "discount", None))
            if amt_val is not None and (amt_val < ZERO or amt_val > gross):
                problems.append(f"line {n}: discount amount {amt_val} out of range [0, {gross}]")
        ex_line = getattr(line, "extra_fields", None)
        if isinstance(ex_line, dict):
            ex_line["discount_interpreted_as"] = matched
            bonus_qty = _d(ex_line.get("bonus_quantity"))
            if bonus_qty is not None and bonus_qty > 0:
                ex_line["quantity_interpreted_as"] = matched_qty_kind
    return problems


def totals_reconcile(data: Any) -> Dict[str, Any]:
    """
    Tries every plausible way the printed grand total can be built from the lines:
    sum(lines) [+ tax] [- header discount] [+ charges]. Returns the matching recipe or None.
    """
    for l in data.lines:
        l_ex = getattr(l, "extra_fields", None) or {}
        lq = _d(getattr(l, "quantity", None))
        if l_ex.get("quantity_out_of_range") or (lq is not None and (lq <= 0 or lq > MAX_LINE_QUANTITY)):
            return {
                "checked": False,
                "ok": None,
                "recipe": None,
                "sum_lines": None,
                "refused_reason": "critical_field_out_of_range",
            }
    total = _d(data.total_amount)
    line_totals = [_d(l.line_total) for l in data.lines]
    if total is None or not data.lines or any(t is None for t in line_totals):
        return {"checked": False, "ok": None, "recipe": None, "sum_lines": None}

    base = sum(line_totals, ZERO)
    tax = _d(data.tax_amount)
    disc = _d(data.discount_total)
    chg = _d(data.additional_charges)
    tol = _invoice_tolerance(total)

    # Compute total discount already reflected inside line_totals (sum(qty*price) - sum(line_totals))
    sum_gross = ZERO
    has_all_gross = True
    for l in data.lines:
        lq = _d(getattr(l, "quantity", None))
        lp = _d(getattr(l, "unit_price", None))
        if lq is None or lp is None or lq <= ZERO or lp < ZERO:
            has_all_gross = False
            break
        sum_gross += (lq * lp).quantize(Decimal("0.01"))
    line_disc_applied = max(ZERO, (sum_gross - base).quantize(Decimal("0.01"))) if has_all_gross else ZERO

    vat_inclusive = bool((getattr(data, "extra_fields", None) or {}).get("vat_inclusive_lines"))
    options = []
    if tax is not None and tax != 0 and not vat_inclusive:
        options.append(("+tax", tax))
    if disc is not None and disc != 0:
        options.append(("-discount", -disc))
        if line_disc_applied > ZERO and disc > line_disc_applied + tol:
            extra_header_disc = (disc - line_disc_applied).quantize(Decimal("0.01"))
            options.append(("-extra_header_discount", -extra_header_disc))
    if chg is not None and chg != 0:
        options.append(("+charges", chg))

    best = None
    for mask in product([False, True], repeat=len(options)):
        value = base
        used = []
        for use, (name, amount) in zip(mask, options):
            if use:
                value += amount
                used.append(name)
        gap = abs(value - total)
        if best is None or gap < best[0]:
            best = (gap, ["sum_lines"] + used)
    assert best is not None
    unused_nonzero: List[str] = []
    used_set = set(best[1])
    if tax is not None and tax != 0 and not vat_inclusive and "+tax" not in used_set:
        unused_nonzero.append(f"tax_amount ({tax})")

    # A non-zero header discount_total is legitimately accounted for if:
    # 1) it was deducted as an extra header discount (-discount or -extra_header_discount), OR
    # 2) it equals the sum of line-level discounts already deducted inside sum_lines (no double-counting).
    disc_explained_by_lines = (
        disc is not None
        and disc != 0
        and line_disc_applied > ZERO
        and abs(disc - line_disc_applied) <= tol
        and best[0] <= tol
    )
    if (
        disc is not None
        and disc != 0
        and "-discount" not in used_set
        and "-extra_header_discount" not in used_set
        and not disc_explained_by_lines
    ):
        unused_nonzero.append(f"discount_total ({disc})")

    if chg is not None and chg != 0 and "+charges" not in used_set:
        unused_nonzero.append(f"additional_charges ({chg})")

    return {
        "checked": True,
        "ok": best[0] <= tol,
        "recipe": " ".join(best[1]),
        "gap": best[0],
        "sum_lines": base,
        "unused_nonzero": unused_nonzero,
    }


def check_balances(data: Any) -> Dict[str, Any]:
    """previous + total == current (or previous - total == current). Independent 2nd check on the total."""
    prev = _d(getattr(data, "previous_account_balance", None))
    cur = _d(getattr(data, "current_account_balance", None))
    tot = _d(getattr(data, "total_amount", None))
    if prev is None or cur is None or tot is None:
        return {"checked": False, "ok": None}
    tol = _invoice_tolerance(tot)
    ok = abs(prev + tot - cur) <= tol or abs(prev - tot - cur) <= tol
    return {"checked": True, "ok": ok, "previous": prev, "total": tot, "current": cur}


def validate_invoice(
    data: Any,
    review_conf_threshold: Optional[float] = None,
    critical_conf_threshold: Optional[float] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    format_issues: List[str] = []
    extra = getattr(data, "extra_fields", None) or {}

    if not data.lines:
        errors.append("no line items extracted")

    bad_lines = 0
    line_error_indices: List[int] = []
    for line in data.lines:
        probs = check_line(line)
        if probs:
            bad_lines += 1
            for p_msg in probs:
                line_error_indices.append(len(errors))
                errors.append(p_msg)
        exp = getattr(line, "expiry_date", None)
        if isinstance(exp, date) and exp < date.today():
            warnings.append(f"line {line.line_number}: expiry {exp.isoformat()} is in the past")
        loc = getattr(line, "location", None)
        if loc and not _LOCATION_RE.match(str(loc).strip()):
            format_issues.append(f"line {line.line_number} location '{loc}' has invalid location format")
            ex = getattr(line, "extra_fields", None)
            if isinstance(ex, dict):
                ex.setdefault("cell_warnings", {})["location"] = f"location '{loc}' has invalid location format"
                ex["needs_review"] = True
        raw_row = str((getattr(line, "extra_fields", None) or {}).get("raw_row_text") or "")
        if getattr(line, "expiry_date", None) is None and re.search(r"\b\d{1,2}/\d{4}\b", raw_row):
            ex = getattr(line, "extra_fields", None)
            if isinstance(ex, dict):
                mc = list(ex.get("missing_cells") or [])
                if "expiry_date" not in mc:
                    mc.append("expiry_date")
                ex["missing_cells"] = mc
                ex["needs_review"] = True
        batch = getattr(line, "batch_number", None)
        if batch and not _BATCH_RE.match(str(batch).strip()):
            format_issues.append(f"line {line.line_number} batch_number '{batch}' has implausible format")

    sup_code = extra.get("supplier_code")
    if sup_code and not _SUPPLIER_CODE_RE.match(str(sup_code).strip()):
        format_issues.append(f"supplier_code '{sup_code}' fails digits(3-6) format")
    pt = extra.get("print_time")
    if pt and not _PRINT_TIME_RE.match(str(pt).strip()):
        format_issues.append(f"print_time '{pt}' fails HH:MM:SS format")
    wa = getattr(data, "whatsapp", None)
    if wa and not _PHONE_RE.match(str(wa).strip()):
        format_issues.append(f"whatsapp '{wa}' fails phone format")
    for fi in format_issues:
        warnings.append(f"format check: {fi}")

    # Self-proving VAT-inclusive line check:
    # Accept ONLY when a single rate r = header_tax / header_subtotal fits EVERY line within LINE_TOL.
    if bad_lines > 0 and data.lines:
        htax_v = _d(getattr(data, "tax_amount", None))
        hsub_v = _d(getattr(data, "subtotal", None))
        if htax_v is not None and htax_v > ZERO and hsub_v is not None and hsub_v > ZERO:
            vat_rate = htax_v / hsub_v
            if ZERO < vat_rate < Decimal("0.50"):
                all_vat_fit = True
                for ln_v in data.lines:
                    q_v = _d(getattr(ln_v, "quantity", None))
                    p_v = _d(getattr(ln_v, "unit_price", None))
                    t_v = _d(getattr(ln_v, "line_total", None))
                    if q_v is None or p_v is None or t_v is None or q_v <= ZERO or p_v <= ZERO:
                        all_vat_fit = False
                        break
                    g_v = (q_v * p_v).quantize(Decimal("0.01"))
                    d_v = _d(getattr(ln_v, "discount", None)) or ZERO
                    # Try net * (1 + vat_rate) against line_total
                    matched_vat = False
                    for _, d_cand in _discount_candidates(ln_v, g_v):
                        net_v = g_v - d_cand
                        if abs((net_v * (Decimal("1") + vat_rate)).quantize(Decimal("0.01")) - t_v) <= LINE_TOL:
                            matched_vat = True
                            break
                    if not matched_vat and abs(((g_v - d_v) * (Decimal("1") + vat_rate)).quantize(Decimal("0.01")) - t_v) <= LINE_TOL:
                        matched_vat = True
                    if not matched_vat:
                        all_vat_fit = False
                        break
                if all_vat_fit:
                    if isinstance(getattr(data, "extra_fields", None), dict):
                        data.extra_fields["vat_inclusive_lines"] = True
                        data.extra_fields["vat_rate"] = f"{(vat_rate * HUNDRED).quantize(Decimal('0.01'))}%"
                    for idx_rm in sorted(line_error_indices, reverse=True):
                        errors.pop(idx_rm)
                    bad_lines = 0

    if data.total_amount is None:
        warnings.append("grand total not found")

    rec = totals_reconcile(data)
    if rec.get("refused_reason") == "critical_field_out_of_range":
        errors.append("summary totals refused: critical numeric field out of range")
    elif rec["checked"]:
        if not rec["ok"]:
            errors.append(
                f"grand total {data.total_amount} does not match lines "
                f"(closest recipe: {rec['recipe']} = off by {rec['gap']})"
            )
        for unused in rec.get("unused_nonzero") or []:
            errors.append(f"header {unused} is non-zero but not used to reconcile grand total")
    elif data.total_amount is not None and data.lines:
        warnings.append("could not reconcile grand total (some lines have no total)")

    # Header tax vs sum of line taxes (when lines carry explicit non-zero taxes)
    htax = _d(data.tax_amount)
    if htax is not None and data.lines:
        line_taxes = [_d(getattr(l, "tax_amount", None)) for l in data.lines]
        if any(t is not None and t != 0 for t in line_taxes):
            sum_ltax = sum((t or ZERO for t in line_taxes), ZERO)
            if abs(sum_ltax - htax) > _invoice_tolerance(max(htax, sum_ltax, Decimal("1.00"))):
                warnings.append(f"header tax_amount ({htax}) != sum of line taxes ({sum_ltax})")

    sub = _d(data.subtotal)
    if sub is not None and data.lines:
        line_sub = [_d(l.line_subtotal) for l in data.lines]
        if all(v is not None for v in line_sub):
            s = sum(line_sub, ZERO)
            if abs(s - sub) > _invoice_tolerance(sub):
                warnings.append(f"subtotal {sub} != sum of line subtotals {s}")

    bal = check_balances(data)
    if bal["checked"] and not bal["ok"]:
        warnings.append(
            f"account balances inconsistent: previous {bal['previous']} and total {bal['total']} "
            f"do not give current {bal['current']} (possible misread amount or decimal separator)"
        )

    for key in ("previous_account_balance", "current_account_balance"):
        w = (getattr(data, "extra_fields", None) or {}).get(f"{key}_warning")
        if w:
            warnings.append(w)

    if extra.get("total_amount_unverified") and _d(data.total_amount) is not None:
        warnings.append(f"total_amount ({data.total_amount}) could not be verified against sum of line totals")

    # --- confidence: measured from actually extracted fields ---------------
    fc = getattr(data, "field_confidences", {}) or {}
    crit_thresh = CRITICAL_FIELD_CONF_THRESHOLD if critical_conf_threshold is None else float(critical_conf_threshold)
    low_crit_fields: List[str] = []
    critical: List[float] = []
    covered_fields: List[str] = []
    for k in ("order_number", "invoice_number", "supply_date", "invoice_date", "buyer_name", "customer_name", "total_amount", "previous_account_balance", "current_account_balance"):
        if k in fc:
            val_c = float(fc[k])
            critical.append(val_c)
            covered_fields.append(k)
            if val_c < crit_thresh:
                low_crit_fields.append(f"{k}({val_c:.0f}%)")
    for l in data.lines:
        lc = float(l.confidence)
        critical.append(lc)
        covered_fields.append(f"line_{l.line_number}")
        if lc < crit_thresh:
            low_crit_fields.append(f"line_{l.line_number}({lc:.0f}%)")
            ex = getattr(l, "extra_fields", None)
            if isinstance(ex, dict):
                ex["needs_review"] = True
    if low_crit_fields:
        warnings.append(f"low-confidence critical fields (<{crit_thresh:.0f}%): {', '.join(low_crit_fields)}")
    ex_doc = getattr(data, "extra_fields", None)
    if isinstance(ex_doc, dict):
        ex_doc["low_confidence_critical_fields"] = low_crit_fields
        ex_doc["confidence_fields_covered"] = covered_fields

    weakest = min(critical) if critical else 0.0
    mean_critical = (sum(critical) / len(critical)) if critical else float(data.overall_confidence or 0)

    reconciled = rec.get("ok") is True and bad_lines == 0 and not rec.get("unused_nonzero")
    avg = float(data.overall_confidence or 0)
    if reconciled:
        # every line AND the grand total agree arithmetically: trust it
        final_conf = max(weakest, min(avg, 99.0))
    else:
        # Measured from extracted fields, capped below trust threshold when errors exist
        base_meas = 0.4 * weakest + 0.6 * mean_critical
        penalty = min(20.0, (3.0 * bad_lines) + (4.0 if rec.get("ok") is False else 0.0))
        final_conf = max(10.0, min(95.0, base_meas - penalty))
        if errors:
            final_conf = min(final_conf, 69.0)

    if extra.get("low_resolution"):
        tier = extra.get("low_resolution_tier", "moderate")
        cap = 75.0 if tier == "severe" else 82.0
        final_conf = min(final_conf, cap)

    threshold = REVIEW_CONF_THRESHOLD if review_conf_threshold is None else float(review_conf_threshold)
    ord_num = getattr(data, "order_number", None) or getattr(data, "invoice_number", None)
    bc_val = extra.get("barcode_value")
    barcode_ok = (str(bc_val).strip() == str(ord_num).strip()) if (bc_val and ord_num) else False
    consensus_ok = bool(extra.get("consensus_agreed")) and not bool(extra.get("consensus_disagreed"))
    low_res_all_agree = (
        reconciled
        and (bal.get("ok") is True or not bal.get("checked"))
        and not format_issues
        and not low_crit_fields
        and not extra.get("suggested_customer_match")
        and not extra.get("suggested_product_match")
        and (barcode_ok or consensus_ok)
    )
    needs_review = (
        bool(errors)
        or bool(format_issues)
        or bool(low_crit_fields)
        or (bool(extra.get("low_resolution")) and not low_res_all_agree)
        or (bal.get("checked") and bal.get("ok") is False)
        or bool(extra.get("consensus_disagreed"))
        or bool(extra.get("implausible_header_total_flag"))
        or final_conf < threshold
    )
    return {
        "errors": errors,
        "warnings": warnings,
        "reconciled": reconciled,
        "recipe": rec.get("recipe"),
        "balance_ok": bal.get("ok"),
        "bad_line_count": bad_lines,
        "final_confidence": round(final_conf, 2),
        "needs_review": needs_review,
    }


def apply_validation(
    data: Any,
    review_conf_threshold: Optional[float] = None,
    critical_conf_threshold: Optional[float] = None,
) -> Any:
    """Mutates ExtractedInvoiceData: stores errors/warnings and sets honest confidence."""
    res = validate_invoice(
        data,
        review_conf_threshold=review_conf_threshold,
        critical_conf_threshold=critical_conf_threshold,
    )
    data.validation_errors = res["errors"]
    data.validation_warnings = res["warnings"]
    data.overall_confidence = Decimal(str(res["final_confidence"]))
    data.extra_fields["needs_review"] = res["needs_review"]
    data.extra_fields["totals_reconciled"] = res["reconciled"]
    data.extra_fields["balance_reconciled"] = res["balance_ok"]
    if res["recipe"]:
        data.extra_fields["totals_recipe"] = res["recipe"]
    return data

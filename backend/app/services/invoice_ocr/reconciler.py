"""
Deterministic Local Reconciliation Engine (EasyOCR + Gemini Vision).
Preserves both candidates, raw evidence, conflict status, and review requirements.
Never auto-approves or silently overwrites financial values.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.services.invoice_ocr.gemini_vision import GeminiInvoiceExtraction


def _norm_cmp(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def reconcile_field(
    easyocr_val: Any,
    gemini_val: Any,
    raw_evidence: Optional[str] = None,
    bbox: Optional[List[float]] = None,
) -> Dict[str, Any]:
    e_str = _norm_cmp(easyocr_val)
    g_str = _norm_cmp(gemini_val)

    if e_str is None and g_str is None:
        return {
            "easyocr_candidate": None,
            "gemini_candidate": None,
            "raw_evidence": raw_evidence,
            "bbox": bbox,
            "source_engine": "none",
            "validation_result": "unresolved",
            "conflict_status": "unresolved",
            "requires_review": True,
            "final_value": None,
        }

    if e_str is not None and g_str is not None:
        if e_str == g_str:
            return {
                "easyocr_candidate": e_str,
                "gemini_candidate": g_str,
                "raw_evidence": raw_evidence,
                "bbox": bbox,
                "source_engine": "both",
                "validation_result": "valid",
                "conflict_status": "consistent",
                "requires_review": False,
                "final_value": e_str,
            }
        return {
            "easyocr_candidate": e_str,
            "gemini_candidate": g_str,
            "raw_evidence": raw_evidence,
            "bbox": bbox,
            "source_engine": "both",
            "validation_result": "suspect",
            "conflict_status": "disagreement",
            "requires_review": True,
            "final_value": None,
        }

    src = "easyocr" if e_str is not None else "gemini"
    return {
        "easyocr_candidate": e_str,
        "gemini_candidate": g_str,
        "raw_evidence": raw_evidence,
        "bbox": bbox,
        "source_engine": src,
        "validation_result": "suspect",
        "conflict_status": "single_engine",
        "requires_review": True,
        "final_value": e_str if e_str is not None else g_str,
    }


def reconcile_lines(
    easyocr_lines: List[Dict[str, Any]],
    gemini_lines: List[Any],
) -> List[Dict[str, Any]]:
    line_fields = (
        "product_name",
        "quantity",
        "unit_price",
        "discount_value",
        "discount_type",
        "line_total",
        "batch_number",
        "expiry_date",
        "registration_number",
        "location",
    )
    max_len = max(len(easyocr_lines), len(gemini_lines))
    reconciled_lines: List[Dict[str, Any]] = []
    for idx in range(max_len):
        e_ln = easyocr_lines[idx] if idx < len(easyocr_lines) else {}
        g_ln = gemini_lines[idx] if idx < len(gemini_lines) else None
        row_rec: Dict[str, Any] = {"line_index": idx + 1, "fields": {}}
        for f in line_fields:
            g_val = getattr(g_ln, f, None) if g_ln is not None else None
            row_rec["fields"][f] = reconcile_field(e_ln.get(f), g_val)
        reconciled_lines.append(row_rec)
    return reconciled_lines


def reconcile_invoice(
    easyocr_header: Dict[str, Any],
    gemini_result: Optional[GeminiInvoiceExtraction],
    easyocr_lines: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    fields = (
        "order_number",
        "supply_date",
        "customer_name",
        "employee_name",
        "whatsapp",
        "currency",
        "total_amount",
        "previous_account_balance",
        "current_account_balance",
    )
    header_rec: Dict[str, Any] = {}
    for f in fields:
        g_val = getattr(gemini_result, f, None) if gemini_result else None
        header_rec[f] = reconcile_field(easyocr_header.get(f), g_val)
    gemini_lines = list(gemini_result.lines) if gemini_result and gemini_result.lines else []
    lines_rec = reconcile_lines(easyocr_lines or [], gemini_lines)
    return {"header": header_rec, "lines": lines_rec}

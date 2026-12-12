"""
Evaluates all 3 real invoices (28731, 14294, 25529) across:
- Engines: paddle (primary + batched EasyOCR consensus) vs local (EasyOCR)
- Capture/input resolutions: native, 2x_cubic, 3x_cubic, 2x_lanczos
Measures fields correct/total, needs_review, wrong-but-unflagged (numeric/ID),
auto-accept rate, warm latency, and consensus added latency.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from rapidfuzz import fuzz

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.services.ocr_engine import OCREngine, _arabic_label_normalize, normalize_text_numerals

FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures"
OUT_MD = BACKEND_DIR / "ocr_evaluation" / "benchmark_results" / "real_3_invoices_summary.md"

INVOICES = [
    ("28731", FIXTURES_DIR / "real_invoice_28731.jpeg", FIXTURES_DIR / "real_invoice_28731.json"),
    ("14294", FIXTURES_DIR / "real_invoice_14294.jpeg", FIXTURES_DIR / "real_invoice_14294.json"),
    ("25529", FIXTURES_DIR / "real_invoice_25529.jpeg", FIXTURES_DIR / "real_invoice_25529.json"),
]

NUMERIC_HEADER_FIELDS = {
    "invoice_number",
    "supplier_code",
    "total_amount",
    "tax_amount",
    "previous_account_balance",
    "current_account_balance",
    "whatsapp",
    "invoice_date",
}


def _norm_text(s: Any) -> str:
    if s is None:
        return ""
    t = _arabic_label_normalize(normalize_text_numerals(str(s))).lower().strip()
    t = re.sub(r"\s+", " ", t)
    return t


def _num_eq(got: Any, exp: Any, tol: Decimal = Decimal("0.05")) -> bool:
    if got is None or exp is None:
        return False
    try:
        return abs(Decimal(str(got)) - Decimal(str(exp))) <= tol
    except Exception:
        return False


def _scale_bytes(raw: bytes, mode: str) -> bytes:
    if mode == "native":
        return raw
    arr = np.array(Image.open(io.BytesIO(raw)).convert("RGB"))
    if mode == "2x_cubic":
        up = cv2.resize(arr, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    elif mode == "3x_cubic":
        up = cv2.resize(arr, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
    elif mode == "2x_lanczos":
        up = cv2.resize(arr, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_LANCZOS4)
    else:
        raise ValueError(mode)
    buf = io.BytesIO()
    Image.fromarray(up).save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _score_against_gt(res: Any, gt: Dict[str, Any]) -> Tuple[int, int, bool, List[str]]:
    ef = res.extra_fields or {}
    hdr = gt.get("header") or {}
    correct = 0
    total = 0
    wrong_num = False
    misreads: List[str] = []

    got_hdr_map = {
        "invoice_number": res.order_number or res.invoice_number,
        "supplier_name": res.supplier_name,
        "supplier_code": ef.get("supplier_code"),
        "employee_name": res.employee_name,
        "whatsapp": res.whatsapp,
        "invoice_date": res.invoice_date.isoformat() if res.invoice_date else None,
        "print_date": ef.get("print_date"),
        "print_time": ef.get("print_time"),
        "buyer_name": res.buyer_name or res.customer_name,
        "currency": res.currency,
        "total_amount": res.total_amount,
        "tax_amount": res.tax_amount,
        "previous_account_balance": res.previous_account_balance,
        "previous_account_balance_side": ef.get("previous_account_balance_side"),
        "current_account_balance": res.current_account_balance,
    }

    for k, exp_v in hdr.items():
        total += 1
        got_v = got_hdr_map.get(k)
        ok = False
        if k in {"total_amount", "tax_amount", "previous_account_balance", "current_account_balance"}:
            ok = _num_eq(got_v, exp_v)
        elif k in {"invoice_number", "supplier_code", "whatsapp", "invoice_date", "print_date", "currency"}:
            ok = _norm_text(got_v) == _norm_text(exp_v)
        elif k == "print_time":
            ok = _norm_text(got_v).startswith(_norm_text(exp_v)[:5]) and bool(got_v)
        else:
            sim = fuzz.token_set_ratio(_norm_text(got_v), _norm_text(exp_v))
            ok = sim >= 80
        if ok:
            correct += 1
        else:
            if k in NUMERIC_HEADER_FIELDS:
                wrong_num = True
            misreads.append(f"{k}: exp='{exp_v}' got='{got_v}'")

    gt_lines = gt.get("lines") or []
    for i, gl in enumerate(gt_lines):
        rl = res.lines[i] if i < len(res.lines) else None
        for lk, lv in gl.items():
            if lk == "line_number":
                continue
            total += 1
            if rl is None:
                if lk in {"quantity", "unit_price", "discount_percent", "line_total"}:
                    wrong_num = True
                misreads.append(f"L{i+1}.{lk}: exp='{lv}' got='MISSING'")
                continue
            ok = False
            got_lv = None
            if lk == "description":
                got_lv = rl.description or rl.product_name
                ok = fuzz.token_set_ratio(_norm_text(got_lv), _norm_text(lv)) >= 80
            elif lk == "location":
                got_lv = rl.location or (rl.extra_fields or {}).get("location")
                ok = _norm_text(got_lv) == _norm_text(lv)
            elif lk == "batch_number":
                got_lv = rl.batch_number
                ok = _norm_text(got_lv) == _norm_text(lv)
            elif lk == "expiry_date":
                got_lv = rl.expiry_date.isoformat() if rl.expiry_date else None
                ok = got_lv == lv
            elif lk == "quantity":
                got_lv = rl.quantity
                ok = _num_eq(got_lv, lv)
            elif lk == "unit_price":
                got_lv = rl.unit_price
                ok = _num_eq(got_lv, lv)
            elif lk == "discount_percent":
                got_lv = rl.discount_percent or rl.discount_value
                ok = _num_eq(got_lv, lv)
            elif lk == "line_total":
                got_lv = rl.line_total
                ok = _num_eq(got_lv, lv)
            if ok:
                correct += 1
            else:
                if lk in {"quantity", "unit_price", "discount_percent", "line_total", "batch_number", "expiry_date"}:
                    wrong_num = True
                misreads.append(f"L{i+1}.{lk}: exp='{lv}' got='{got_lv}'")

    needs_review = bool(ef.get("needs_review"))
    wrong_unflagged = wrong_num and (not needs_review)
    return correct, total, wrong_unflagged, misreads


def main() -> None:
    rows: List[str] = []
    rows.append("# 3 Real Invoices Evaluation (Provisional: N=3 < 30)")
    rows.append("")
    rows.append("| Engine | Scale | Invoice | Correct/Total | needs_review | Wrong-Unflagged | Warm Total (ms) | OCR (ms) | Parse+Val (ms) | Consensus (ms) | Pass | Misreads |")
    rows.append("|---|---|---|---:|:---:|:---:|---:|---:|---:|---:|:---:|---|")

    for engine, scales in [
        ("paddle", ["native", "2x_cubic", "3x_cubic", "2x_lanczos"]),
        ("local", ["native", "2x_cubic"]),
    ]:
        settings.OCR_ENGINE = engine
        OCREngine.warmup()
        for scale in scales:
            for inv_id, img_path, gt_path in INVOICES:
                raw = img_path.read_bytes()
                scaled = _scale_bytes(raw, scale)
                gt = json.loads(gt_path.read_text(encoding="utf-8"))
                t0 = time.perf_counter()
                res = OCREngine.extract_document(scaled, mime_type="image/jpeg", filename=img_path.name, bypass_cache=True)
                wall_ms = int((time.perf_counter() - t0) * 1000)
                ef = res.extra_fields or {}
                tm = ef.get("timings_ms") or {}
                correct, total, w_unflagged, misreads = _score_against_gt(res, gt)
                mis_str = "; ".join(misreads[:4]) + (f" (+{len(misreads)-4} more)" if len(misreads) > 4 else "")
                rows.append(
                    f"| {engine} | {scale} | {inv_id} | {correct}/{total} | {bool(ef.get('needs_review'))} | {int(w_unflagged)} | "
                    f"{wall_ms} | {tm.get('ocr', '-')} | {tm.get('parse_validate', '-')} | {ef.get('consensus_ms', 0)} | "
                    f"{ef.get('ocr_pass', '-')} | {mis_str or 'None'} |"
                )
                print(f"[{engine}/{scale}/{inv_id}] {correct}/{total} review={ef.get('needs_review')} w_unflagged={w_unflagged} {wall_ms}ms cons={ef.get('consensus_ms', 0)}ms")

    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MD}")


if __name__ == "__main__":
    main()

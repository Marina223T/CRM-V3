"""
Held-out synthetic evaluation script (Task 5 + Task 6 overlays).
Runs PaddleOCR and EasyOCR (local) with legacy vs new table parser on all 7 synthetic fixtures,
captures tokens, generates debug overlays, and saves full metrics JSON.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from app.core.config import settings
from app.services.invoice_validator import validate_invoice
from app.services.ocr_engine import OCREngine, OCRToken
from app.services.ocr_patches import decode_invoice_barcode
from ocr_evaluation.debug_columns import generate_debug_overlay

import cv2
import numpy as np

SYNTH_DIR = Path("tests/fixtures/synthetic")
TOK_DIR = Path("tests/fixtures/synthetic_tokens")
OUT_JSON = Path("ocr_evaluation/synthetic_baseline.json")


def _eq_num(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a).strip() == str(b).strip()


def _eq_str(a: Any, b: Any) -> bool:
    return str(a or "").strip() == str(b or "").strip()


def _count_shifted(item: Any, gt_line: Dict[str, Any]) -> int:
    """Count columns on a row where a non-matching value equals another GT numeric column's value."""
    gt_vals = {
        "qty": gt_line.get("quantity"),
        "unit_price": gt_line.get("unit_price"),
        "discount": gt_line.get("discount_percent") if gt_line.get("discount_percent") is not None else gt_line.get("discount_amount"),
        "line_total": gt_line.get("line_total"),
    }
    ext_vals = {
        "qty": item.quantity,
        "unit_price": item.unit_price,
        "discount": item.discount_value if item.discount_value is not None else item.discount,
        "line_total": item.line_total,
    }
    shifted = 0
    for role, val in ext_vals.items():
        if val is None or _eq_num(val, gt_vals.get(role)):
            continue
        for other_role, other_gt in gt_vals.items():
            if other_role != role and other_gt is not None and _eq_num(val, other_gt):
                shifted += 1
                break
    return shifted


def main() -> None:
    TOK_DIR.mkdir(parents=True, exist_ok=True)
    imgs = sorted(SYNTH_DIR.glob("*.jpg"))
    orig_eng = settings.OCR_ENGINE
    orig_parser = settings.OCR_TABLE_PARSER
    results: List[Dict[str, Any]] = []

    try:
        # Warm up both engines on first image (excluded from warm_latency)
        if imgs:
            first_bytes = imgs[0].read_bytes()
            deps = OCREngine.check_dependencies()
            for eng in ("paddle", "local"):
                settings.OCR_ENGINE = eng
                try:
                    OCREngine._process_image(first_bytes, deps, prefer_tesseract=False)
                except Exception as exc:
                    print(f"Warmup {eng} error: {exc}")

        for img_p in imgs:
            gt_p = img_p.with_suffix(".json")
            gt = json.loads(gt_p.read_text(encoding="utf-8"))
            gt_hdr = gt.get("header", {})
            gt_lines = gt.get("lines", [])
            img_bytes = img_p.read_bytes()

            for eng in ("paddle", "local"):
                settings.OCR_ENGINE = eng
                deps = OCREngine.check_dependencies()
                t0 = time.perf_counter()
                raw_text, actual_eng, confs, tokens = OCREngine._process_image(
                    img_bytes, deps, prefer_tesseract=False
                )
                ocr_lat = round(time.perf_counter() - t0, 3)

                tok_file = TOK_DIR / f"{img_p.stem}_{eng}_tokens.json"
                tok_file.write_text(
                    json.dumps(
                        [
                            {
                                "text": t.text,
                                "x_min": t.x_min,
                                "x_max": t.x_max,
                                "y_min": t.y_min,
                                "y_max": t.y_max,
                                "y_mid": t.y_mid,
                                "conf": t.conf,
                                "page": t.page,
                            }
                            for t in (tokens or [])
                        ],
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                # Generate visual proof overlay using cached tokens
                generate_debug_overlay(img_p, eng, Path("debug"), tokens_json=tok_file)

                # Decode barcode if available
                try:
                    bc_img = cv2.imdecode(np.frombuffer(img_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
                    barcode_val = decode_invoice_barcode(bc_img, cv2) if bc_img is not None else None
                except Exception:
                    barcode_val = None

                for mode in ("legacy", "new"):
                    settings.OCR_TABLE_PARSER = mode
                    t_p0 = time.perf_counter()
                    parsed = OCREngine._parse_invoice_text(
                        raw_text,
                        confs,
                        tokens=tokens,
                    )
                    val_res = validate_invoice(parsed)
                    parse_lat = round(time.perf_counter() - t_p0, 3)

                    items = parsed.lines
                    parser_path = items[0].extra_fields.get("table_parser", "legacy") if items else "none"
                    n_gt = len(gt_lines)
                    qty_ok = sum(1 for i, g in enumerate(gt_lines) if i < len(items) and _eq_num(items[i].quantity, g.get("quantity")))
                    price_ok = sum(1 for i, g in enumerate(gt_lines) if i < len(items) and _eq_num(items[i].unit_price, g.get("unit_price")))
                    disc_ok = sum(
                        1
                        for i, g in enumerate(gt_lines)
                        if i < len(items)
                        and _eq_num(
                            items[i].discount_value if items[i].discount_value is not None else items[i].discount,
                            g.get("discount_percent") if g.get("discount_percent") is not None else g.get("discount_amount"),
                        )
                    )
                    batch_ok = sum(1 for i, g in enumerate(gt_lines) if i < len(items) and _eq_str(items[i].batch_number, g.get("batch_number")))
                    exp_ok = sum(
                        1
                        for i, g in enumerate(gt_lines)
                        if i < len(items)
                        and _eq_str(items[i].expiry_date.isoformat() if items[i].expiry_date else "", g.get("expiry_date"))
                    )
                    loc_ok = sum(1 for i, g in enumerate(gt_lines) if i < len(items) and _eq_str(items[i].location, g.get("location")))
                    tot_ok = sum(1 for i, g in enumerate(gt_lines) if i < len(items) and _eq_num(items[i].line_total, g.get("line_total")))
                    shifted = sum(_count_shifted(items[i], gt_lines[i]) for i in range(min(len(items), n_gt)))

                    nr = bool(
                        val_res.get("needs_review")
                        or any(
                            it.extra_fields.get("needs_review")
                            or it.extra_fields.get("cell_warnings")
                            or it.extra_fields.get("missing_cells")
                            for it in items
                        )
                    )
                    all_crit_ok = (
                        len(items) == n_gt
                        and qty_ok == n_gt
                        and price_ok == n_gt
                        and disc_ok == n_gt
                        and tot_ok == n_gt
                        and _eq_str(parsed.order_number, gt_hdr.get("invoice_number"))
                    )
                    wrong_but_unflagged = 1 if (not all_crit_ok and not nr) else 0

                    row_rec = {
                        "image": img_p.stem,
                        "engine": eng,
                        "actual_engine": actual_eng,
                        "parser_mode": mode,
                        "parser_path_used": parser_path,
                        "warm_latency_s": round(ocr_lat + parse_lat, 3),
                        "lines": f"{len(items)}/{n_gt}",
                        "qty": f"{qty_ok}/{n_gt}",
                        "unit_price": f"{price_ok}/{n_gt}",
                        "discount": f"{disc_ok}/{n_gt}",
                        "batch": f"{batch_ok}/{n_gt}",
                        "expiry": f"{exp_ok}/{n_gt}",
                        "location": f"{loc_ok}/{n_gt}",
                        "line_total": f"{tot_ok}/{n_gt}",
                        "shifted_cells": shifted,
                        "needs_review": nr,
                        "wrong_but_unflagged": wrong_but_unflagged,
                        "barcode_decoded": barcode_val,
                        "ocr_invoice_number": parsed.order_number,
                        "gt_invoice_number": gt_hdr.get("invoice_number"),
                        "customer_name": parsed.customer_name,
                        "warnings": list(val_res.get("warnings", [])) + list(parsed.extra_fields.get("warnings", []) or []),
                    }
                    results.append(row_rec)
                    print(
                        f"{img_p.stem:32s} {eng:6s} {mode:6s} path={parser_path:6s} "
                        f"lines={row_rec['lines']} q={row_rec['qty']} p={row_rec['unit_price']} "
                        f"d={row_rec['discount']} b={row_rec['batch']} e={row_rec['expiry']} "
                        f"l={row_rec['location']} tot={row_rec['line_total']} "
                        f"shift={shifted} nr={nr} wbu={wrong_but_unflagged} lat={row_rec['warm_latency_s']}s"
                    )
    finally:
        settings.OCR_ENGINE = orig_eng
        settings.OCR_TABLE_PARSER = orig_parser

    OUT_JSON.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved baseline to {OUT_JSON}")


if __name__ == "__main__":
    main()

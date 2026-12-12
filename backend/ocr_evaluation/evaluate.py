"""
Phase 3 Evaluation Harness: BASELINE vs NEW local OCR comparison.

Replaces the legacy region-crop A/B script (which used private _run_easyocr,
overlapping crops, and only checked header + line count).

Measures:
- Header field exact-match rate per field
- % invoices with a correct grand total
- % lines fully correct (description, quantity, unit_price, line_total)
- Numeric CER (Character Error Rate) on qty/price/total cells
- Wall-clock time per invoice (median and p95, excluding model warmup)
- % invoices flagged needs_review, and among WRONG invoices the % flagged

Usage (from backend/):
  python ocr_evaluation/evaluate.py [--manifest ocr_evaluation/manifests/synthetic_manifest.json]
"""

from __future__ import annotations

import argparse
import difflib
import io
import json
import math
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import pymupdf
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.services.ocr_engine import (
    ImagePreprocessor,
    OCREngine,
    _EASYOCR_INFERENCE_LOCK,
    _arabic_label_normalize,
    normalize_text_numerals,
)


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _dec_str(v: Any) -> str:
    if v is None:
        return ""
    try:
        d = Decimal(str(v))
        return f"{d:.2f}"
    except Exception:
        return str(v).strip()


def _dec_eq(a: Any, b: Any, tol: Decimal = Decimal("0.01")) -> bool:
    if a is None or b is None:
        return False
    try:
        return abs(Decimal(str(a)) - Decimal(str(b))) <= tol
    except Exception:
        return False


def _norm_str(s: Any) -> str:
    if s is None:
        return ""
    return " ".join(_arabic_label_normalize(str(s)).lower().split())


def _fuzzy_desc_ok(pred: Any, gt: Any, threshold: float = 0.85) -> bool:
    p = _norm_str(pred).replace("o", "0").replace("l", "1")
    g = _norm_str(gt).replace("o", "0").replace("l", "1")
    if not p or not g:
        return False
    if g in p or p in g:
        return True
    return difflib.SequenceMatcher(None, p, g).ratio() >= threshold


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] * (c - k) + s[c] * (k - f)


# ─── Synthetic Ground-Truth Generator (separate from unit test fixtures) ─────

SYNTHETIC_CASES = [
    {
        "id": "syn_eng_clean_01",
        "kind": "clean_english",
        "header": {
            "order_number": "INV-SYN-1001",
            "supply_date": "2026-10-12",
            "customer_name": "Nile Valley Pharmacy",
            "total_amount": "855.00",
        },
        "lines": [
            {"product_name": "Ciproflox 500mg", "quantity": "10", "unit_price": "45.00", "line_total": "450.00"},
            {"product_name": "Omeprazole 20mg", "quantity": "9", "unit_price": "45.00", "line_total": "405.00"},
        ],
        "html": """
        <div style="font-family: Arial, sans-serif; font-size: 13px; color: #111;">
          <h2>PHARMA DISTRIBUTION INVOICE</h2>
          <p><b>Invoice Number:</b> INV-SYN-1001</p>
          <p><b>Invoice Date:</b> 2026-10-12</p>
          <p><b>Buyer:</b> Nile Valley Pharmacy</p>
          <pre style="font-family: monospace; font-size: 12px;">
Description               Qty    Unit Price   Total
Ciproflox 500mg            10         45.00  450.00
Omeprazole 20mg             9         45.00  405.00
          </pre>
          <p><b>Grand Total:</b> 855.00 EGP</p>
        </div>
        """,
        "degrade": None,
    },
    {
        "id": "syn_eng_clean_02",
        "kind": "clean_english_tax",
        "header": {
            "order_number": "INV-SYN-1002",
            "supply_date": "2026-10-18",
            "customer_name": "Cairo Care Hospital",
            "total_amount": "1368.00",
        },
        "lines": [
            {"product_name": "Azithromycin 500mg", "quantity": "12", "unit_price": "60.00", "line_total": "720.00"},
            {"product_name": "Metformin 850mg", "quantity": "16", "unit_price": "30.00", "line_total": "480.00"},
        ],
        "html": """
        <div style="font-family: Arial, sans-serif; font-size: 13px; color: #111;">
          <h2>COMMERCIAL INVOICE</h2>
          <p><b>Invoice Number:</b> INV-SYN-1002</p>
          <p><b>Invoice Date:</b> 2026-10-18</p>
          <p><b>Buyer:</b> Cairo Care Hospital</p>
          <pre style="font-family: monospace; font-size: 12px;">
Description               Qty    Unit Price   Total
Azithromycin 500mg         12         60.00  720.00
Metformin 850mg            16         30.00  480.00
          </pre>
          <p><b>Subtotal:</b> 1200.00 EGP</p>
          <p><b>Tax:</b> 168.00 EGP</p>
          <p><b>Grand Total:</b> 1368.00 EGP</p>
        </div>
        """,
        "degrade": None,
    },
    {
        "id": "syn_eng_rot_noisy_01",
        "kind": "rotated_noisy_english",
        "header": {
            "order_number": "INV-SYN-2001",
            "supply_date": "2026-11-02",
            "customer_name": "Alexandria Med Center",
            "total_amount": "960.00",
        },
        "lines": [
            {"product_name": "Losartan 50mg", "quantity": "12", "unit_price": "50.00", "line_total": "600.00"},
            {"product_name": "Atorvastatin 20mg", "quantity": "8", "unit_price": "45.00", "line_total": "360.00"},
        ],
        "html": """
        <div style="font-family: Arial, sans-serif; font-size: 13px; color: #111;">
          <h2>TAX INVOICE</h2>
          <p><b>Invoice Number:</b> INV-SYN-2001</p>
          <p><b>Invoice Date:</b> 2026-11-02</p>
          <p><b>Buyer:</b> Alexandria Med Center</p>
          <pre style="font-family: monospace; font-size: 12px;">
Description               Qty    Unit Price   Total
Losartan 50mg              12         50.00  600.00
Atorvastatin 20mg           8         45.00  360.00
          </pre>
          <p><b>Grand Total:</b> 960.00 EGP</p>
        </div>
        """,
        "degrade": {"angle": 2.5, "noise_std": 6.0, "blur": False},
    },
    {
        "id": "syn_eng_rot_blur_02",
        "kind": "rotated_blurred_english",
        "header": {
            "order_number": "INV-SYN-2002",
            "supply_date": "2026-11-09",
            "customer_name": "Delta Health Clinic",
            "total_amount": "750.00",
        },
        "lines": [
            {"product_name": "Paracetamol 500mg", "quantity": "15", "unit_price": "20.00", "line_total": "300.00"},
            {"product_name": "Cetirizine 10mg", "quantity": "18", "unit_price": "25.00", "line_total": "450.00"},
        ],
        "html": """
        <div style="font-family: Arial, sans-serif; font-size: 13px; color: #111;">
          <h2>INVOICE</h2>
          <p><b>Invoice Number:</b> INV-SYN-2002</p>
          <p><b>Invoice Date:</b> 2026-11-09</p>
          <p><b>Buyer:</b> Delta Health Clinic</p>
          <pre style="font-family: monospace; font-size: 12px;">
Description               Qty    Unit Price   Total
Paracetamol 500mg          15         20.00  300.00
Cetirizine 10mg            18         25.00  450.00
          </pre>
          <p><b>Grand Total:</b> 750.00 EGP</p>
        </div>
        """,
        "degrade": {"angle": -3.0, "noise_std": 5.0, "blur": True},
    },
    {
        "id": "syn_ar_clean_01",
        "kind": "clean_arabic",
        "header": {
            "order_number": "FAT-SYN-3001",
            "supply_date": "2026-11-22",
            "customer_name": "صيدلية النور",
            "total_amount": "1250.00",
        },
        "lines": [
            {"product_name": "كونكور 5 مجم", "quantity": "10", "unit_price": "80.00", "line_total": "800.00"},
            {"product_name": "نيكسيوم 40 مجم", "quantity": "5", "unit_price": "90.00", "line_total": "450.00"},
        ],
        "html": """
        <div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 14px; color: #111;">
          <h2>فاتورة مبيعات</h2>
          <p><b>رقم الفاتورة:</b> FAT-SYN-3001</p>
          <p><b>تاريخ الفاتورة:</b> 2026-11-22</p>
          <p><b>العميل:</b> صيدلية النور</p>
          <hr/>
          <table style="width:100%; border-collapse:collapse; text-align:right;" border="1" cellpadding="6">
            <tr><th>الاجمالي</th><th>السعر</th><th>الكمية</th><th>الصنف</th></tr>
            <tr><td>800.00</td><td>80.00</td><td>10</td><td>كونكور 5 مجم</td></tr>
            <tr><td>450.00</td><td>90.00</td><td>5</td><td>نيكسيوم 40 مجم</td></tr>
          </table>
          <hr/>
          <p><b>الاجمالي النهائي:</b> 1250.00 جنيه مصري</p>
        </div>
        """,
        "degrade": None,
    },
    {
        "id": "syn_ar_rot_02",
        "kind": "rotated_arabic",
        "header": {
            "order_number": "FAT-SYN-3002",
            "supply_date": "2026-11-28",
            "customer_name": "مستشفى السلام",
            "total_amount": "640.00",
        },
        "lines": [
            {"product_name": "اوجمنتين 1 جم", "quantity": "4", "unit_price": "110.00", "line_total": "440.00"},
            {"product_name": "كتافلام 50 مجم", "quantity": "4", "unit_price": "50.00", "line_total": "200.00"},
        ],
        "html": """
        <div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 14px; color: #111;">
          <h2>فاتورة ضريبية</h2>
          <p><b>رقم الفاتورة:</b> FAT-SYN-3002</p>
          <p><b>تاريخ الفاتورة:</b> 2026-11-28</p>
          <p><b>العميل:</b> مستشفى السلام</p>
          <hr/>
          <table style="width:100%; border-collapse:collapse; text-align:right;" border="1" cellpadding="6">
            <tr><th>الاجمالي</th><th>السعر</th><th>الكمية</th><th>الصنف</th></tr>
            <tr><td>440.00</td><td>110.00</td><td>4</td><td>اوجمنتين 1 جم</td></tr>
            <tr><td>200.00</td><td>50.00</td><td>4</td><td>كتافلام 50 مجم</td></tr>
          </table>
          <hr/>
          <p><b>الاجمالي النهائي:</b> 640.00 جنيه مصري</p>
        </div>
        """,
        "degrade": {"angle": 2.0, "noise_std": 4.0, "blur": False},
    },
]


def _render_synthetic_manifest(out_dir: Path) -> Path:
    img_dir = out_dir / "synthetic_images"
    img_dir.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    for idx, case in enumerate(SYNTHETIC_CASES):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_htmlbox(pymupdf.Rect(36, 36, 559, 806), case["html"])
        pix = page.get_pixmap(matrix=pymupdf.Matrix(200 / 72.0, 200 / 72.0), alpha=False)
        png_bytes = pix.tobytes("png")
        doc.close()

        deg = case.get("degrade")
        if deg:
            pil = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            arr = np.array(pil)
            h, w = arr.shape[:2]
            mat = cv2.getRotationMatrix2D((w // 2, h // 2), deg["angle"], 1.0)
            arr = cv2.warpAffine(arr, mat, (w, h), borderValue=(248, 248, 248))
            if deg.get("blur"):
                arr = cv2.GaussianBlur(arr, (3, 3), 0.7)
            rng = np.random.default_rng(100 + idx)
            noise = rng.normal(0, deg["noise_std"], arr.shape).astype(np.int16)
            arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
            buf = io.BytesIO()
            Image.fromarray(arr).save(buf, format="JPEG", quality=72)
            ext = "jpg"
            mime = "image/jpeg"
            raw_bytes = buf.getvalue()
        else:
            ext = "png"
            mime = "image/png"
            raw_bytes = png_bytes

        img_path = img_dir / f"{case['id']}.{ext}"
        img_path.write_bytes(raw_bytes)
        manifest.append({
            "id": case["id"],
            "kind": case["kind"],
            "image_path": str(img_path.relative_to(BACKEND_DIR)),
            "mime_type": mime,
            "verified_by": "synthetic_generator",
            "header": case["header"],
            "lines": case["lines"],
        })

    manifest_path = out_dir / "synthetic_manifest.json"
    # Expand to 32 invoices (22 held-out, 10 tune) using clean, rotated, blurred, noisy, and low-res 1280x626 variants
    expanded: List[Dict[str, Any]] = list(manifest)
    variants = [
        ("lowres_1280", {"size": (1280, 626), "angle": 0.0, "noise": 0.0, "blur": False}),
        ("rot_2deg", {"size": None, "angle": 2.0, "noise": 4.0, "blur": False}),
        ("blur_rot", {"size": None, "angle": -2.0, "noise": 5.0, "blur": True}),
        ("noisy_jpeg", {"size": None, "angle": 1.0, "noise": 8.0, "blur": False}),
    ]
    v_idx = 0
    while len(expanded) < 32:
        base = manifest[v_idx % len(manifest)]
        v_name, v_cfg = variants[(v_idx // len(manifest)) % len(variants)]
        src_path = BACKEND_DIR / base["image_path"]
        arr = cv2.imdecode(np.frombuffer(src_path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if v_cfg["size"]:
            arr = cv2.resize(arr, v_cfg["size"], interpolation=cv2.INTER_AREA)
        if v_cfg["angle"]:
            h, w = arr.shape[:2]
            mat = cv2.getRotationMatrix2D((w // 2, h // 2), v_cfg["angle"], 1.0)
            arr = cv2.warpAffine(arr, mat, (w, h), borderValue=(248, 248, 248))
        if v_cfg["blur"]:
            arr = cv2.GaussianBlur(arr, (3, 3), 0.7)
        if v_cfg["noise"]:
            rng = np.random.default_rng(500 + v_idx)
            noise = rng.normal(0, v_cfg["noise"], arr.shape).astype(np.int16)
            arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        out_p = img_dir / f"{base['id']}_{v_name}_{v_idx}.jpg"
        cv2.imwrite(str(out_p), arr, [cv2.IMWRITE_JPEG_QUALITY, 75])
        expanded.append({
            **base,
            "id": f"{base['id']}_{v_name}_{v_idx}",
            "image_path": str(out_p.relative_to(BACKEND_DIR)),
            "mime_type": "image/jpeg",
        })
        v_idx += 1

    manifest_path.write_text(json.dumps(expanded, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


# ─── Baseline Runner (pre-patch behavior for controlled comparison) ──────────

def _run_baseline(file_bytes: bytes, mime_type: str, filename: str):
    """
    Simulates the pre-patch pipeline:
    - Multi-step resize (2x up to 2400, cap 2600)
    - EasyOCR canvas_size=2000, mag_ratio=1.2, NO refine_numeric_results
    - Old mean-based confidence (no invoice_validator needs_review gating)
    """
    import torch

    pil = Image.open(io.BytesIO(file_bytes)).convert("RGB")
    arr = np.array(pil)
    h, w = arr.shape[:2]
    if w < 2000:
        target_w = min(2400, w * 2)
        scale = float(target_w) / float(w)
        arr = cv2.resize(arr, (target_w, max(1, int(h * scale))), interpolation=cv2.INTER_CUBIC)
        h, w = arr.shape[:2]
    if max(h, w) > 2600:
        scale = 2600.0 / float(max(h, w))
        arr = cv2.resize(arr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)

    reader = OCREngine._get_easyocr_reader()
    with _EASYOCR_INFERENCE_LOCK, torch.inference_mode():
        results = reader.readtext(
            arr,
            detail=1,
            paragraph=False,
            batch_size=32,
            canvas_size=2000,
            mag_ratio=1.2,
            width_ths=0.55,
            ycenter_ths=0.25,
            height_ths=0.35,
        )

    # Reconstruct text/tokens using OCREngine's existing parser without refine_numeric_results
    from app.services.ocr_engine import OCRToken
    tokens = []
    confs = []
    rows_txt = []
    for bbox, text, conf in results or []:
        t = (text or "").strip()
        if not t:
            continue
        xs = [float(p[0]) for p in bbox]
        ys = [float(p[1]) for p in bbox]
        c_pct = round(float(conf) * 100.0, 2)
        confs.append(c_pct)
        tokens.append(OCRToken(t, min(xs), max(xs), min(ys), max(ys), (min(ys) + max(ys)) / 2.0, c_pct, 1))
        rows_txt.append(t)

    # Group tokens into bands like _run_easyocr
    if tokens:
        heights = [max(8.0, t.y_max - t.y_min) for t in tokens]
        y_tol = max(10.0, float(np.median(heights)) * 0.6)
        st = sorted(tokens, key=lambda x: (x.y_mid, x.x_min))
        bands: List[List[OCRToken]] = []
        cur = [st[0]]
        cy = st[0].y_mid
        for tok in st[1:]:
            if abs(tok.y_mid - cy) <= y_tol:
                cur.append(tok)
                cy = cy * 0.7 + tok.y_mid * 0.3
            else:
                bands.append(sorted(cur, key=lambda x: x.x_min))
                cur = [tok]
                cy = tok.y_mid
        bands.append(sorted(cur, key=lambda x: x.x_min))
        raw_text = "\n".join("  ".join(x.text for x in b) for b in bands)
    else:
        raw_text = ""

    parsed = OCREngine._parse_invoice_text(raw_text, token_confidences=confs, tokens=tokens)
    # Baseline had NO invoice_validator needs_review; it only used mean confidence < 70
    c_vals = list(parsed.field_confidences.values()) + [float(l.confidence) for l in parsed.lines]
    mean_conf = round(sum(c_vals) / len(c_vals), 2) if c_vals else 0.0
    parsed.overall_confidence = Decimal(str(mean_conf))
    parsed.extra_fields["needs_review"] = mean_conf < 70.0
    return parsed


def _evaluate_run(samples: List[Dict[str, Any]], runner_fn, label: str) -> Dict[str, Any]:
    hdr_fields = ["order_number", "supply_date", "customer_name", "total_amount"]
    hdr_hits = {f: 0 for f in hdr_fields}
    grand_total_hits = 0
    total_gt_lines = 0
    correct_gt_lines = 0
    cer_edits = 0
    cer_chars = 0
    times: List[float] = []
    flagged_count = 0
    wrong_num_count = 0
    wrong_total_count = 0
    wrong_total_unflagged = 0
    correct_num_count = 0
    correct_flagged = 0
    fast_times: List[float] = []
    heavy_times: List[float] = []
    per_sample = []

    for s in samples:
        img_path = Path(s["image_path"])
        if not img_path.is_absolute():
            img_path = BACKEND_DIR / img_path
        raw = img_path.read_bytes()

        t0 = time.perf_counter()
        res = runner_fn(raw, s.get("mime_type", "image/png"), img_path.name)
        dt = time.perf_counter() - t0
        times.append(dt)

        gt_hdr = s.get("header", {})
        # Header checks
        order_ok = _norm_str(res.order_number or res.invoice_number) == _norm_str(gt_hdr.get("order_number"))
        date_ok = str(res.supply_date or res.invoice_date or "") == str(gt_hdr.get("supply_date") or "")
        cust_ok = _norm_str(res.customer_name or res.buyer_name) == _norm_str(gt_hdr.get("customer_name"))
        tot_ok = _dec_eq(res.total_amount, gt_hdr.get("total_amount"))

        if order_ok:
            hdr_hits["order_number"] += 1
        if date_ok:
            hdr_hits["supply_date"] += 1
        if cust_ok:
            hdr_hits["customer_name"] += 1
        if tot_ok:
            hdr_hits["total_amount"] += 1
            grand_total_hits += 1

        gt_tot_s = _dec_str(gt_hdr.get("total_amount"))
        pred_tot_s = _dec_str(res.total_amount)
        cer_edits += _levenshtein(pred_tot_s, gt_tot_s)
        cer_chars += max(1, len(gt_tot_s))

        # Line checks
        gt_lines = s.get("lines", [])
        total_gt_lines += len(gt_lines)
        sample_lines_ok = True
        for i, gt_l in enumerate(gt_lines):
            pred_l = res.lines[i] if i < len(res.lines) else None
            if pred_l is None:
                sample_lines_ok = False
                for k in ("quantity", "unit_price", "line_total"):
                    gs = _dec_str(gt_l.get(k))
                    cer_edits += len(gs)
                    cer_chars += max(1, len(gs))
                continue

            desc_ok = _fuzzy_desc_ok(pred_l.product_name or pred_l.description, gt_l.get("product_name"))
            q_ok = _dec_eq(pred_l.quantity, gt_l.get("quantity"))
            p_ok = _dec_eq(pred_l.unit_price, gt_l.get("unit_price"))
            lt_ok = _dec_eq(pred_l.line_total, gt_l.get("line_total"))

            if desc_ok and q_ok and p_ok and lt_ok:
                correct_gt_lines += 1
            if not (q_ok and p_ok and lt_ok):
                sample_lines_ok = False

            for gt_k, pred_val in (
                ("quantity", pred_l.quantity),
                ("unit_price", pred_l.unit_price),
                ("line_total", pred_l.line_total),
            ):
                gs = _dec_str(gt_l.get(gt_k))
                ps = _dec_str(pred_val)
                cer_edits += _levenshtein(ps, gs)
                cer_chars += max(1, len(gs))

        if len(res.lines) != len(gt_lines):
            sample_lines_ok = False

        is_wrong_num = not (tot_ok and sample_lines_ok)
        is_flagged = bool((res.extra_fields or {}).get("needs_review"))
        ocr_pass = (res.extra_fields or {}).get("ocr_pass", "fast")
        if ocr_pass == "heavy":
            heavy_times.append(dt)
        else:
            fast_times.append(dt)

        if is_flagged:
            flagged_count += 1
        if not tot_ok:
            wrong_total_count += 1
            if not is_flagged:
                wrong_total_unflagged += 1
        if is_wrong_num:
            wrong_num_count += 1
        else:
            correct_num_count += 1
            if is_flagged:
                correct_flagged += 1

        per_sample.append({
            "id": s["id"],
            "time_s": round(dt, 2),
            "ocr_pass": ocr_pass,
            "tot_ok": tot_ok,
            "lines_num_ok": sample_lines_ok,
            "is_wrong_num": is_wrong_num,
            "needs_review": is_flagged,
            "conf": float(res.overall_confidence or 0),
        })

    n = max(1, len(samples))
    return {
        "label": label,
        "n_invoices": len(samples),
        "header_exact_match": {f: round(100.0 * hdr_hits[f] / n, 1) for f in hdr_fields},
        "grand_total_pct": round(100.0 * grand_total_hits / n, 1),
        "lines_correct_pct": round(100.0 * correct_gt_lines / max(1, total_gt_lines), 1),
        "numeric_cer_pct": round(100.0 * cer_edits / max(1, cer_chars), 2),
        "time_median_s": round(statistics.median(times), 2) if times else 0.0,
        "time_p95_s": round(_percentile(times, 95.0), 2),
        "fast_pass_pct": round(100.0 * len(fast_times) / n, 1),
        "fast_median_s": round(statistics.median(fast_times), 2) if fast_times else 0.0,
        "fast_p95_s": round(_percentile(fast_times, 95.0), 2),
        "heavy_median_s": round(statistics.median(heavy_times), 2) if heavy_times else 0.0,
        "heavy_p95_s": round(_percentile(heavy_times, 95.0), 2),
        "flagged_pct": round(100.0 * flagged_count / n, 1),
        "wrong_total_unflagged": wrong_total_unflagged,
        "wrong_total_count": wrong_total_count,
        "correct_flagged_pct": round(100.0 * correct_flagged / max(1, correct_num_count), 1),
        "correct_num_count": correct_num_count,
        "per_sample": per_sample,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate BASELINE vs NEW local OCR.")
    parser.add_argument("--manifest", type=str, default=None, help="Path to ground-truth JSON manifest.")
    args = parser.parse_args()

    settings.OCR_ENGINE = "local"
    # Warm up model BEFORE timing
    OCREngine.warmup()

    is_synthetic = False
    if args.manifest:
        manifest_path = Path(args.manifest)
    else:
        is_synthetic = True
        manifest_path = _render_synthetic_manifest(BACKEND_DIR / "ocr_evaluation" / "manifests")

    all_samples = json.loads(manifest_path.read_text(encoding="utf-8"))
    if any(s.get("verified_by") in ("synthetic_generator", "synthetic_fixture") for s in all_samples):
        is_synthetic = True
    # Split into tune (first 10) and held-out (remaining); report on held-out only
    samples = all_samples[10:] if len(all_samples) > 10 else all_samples

    baseline = _evaluate_run(samples, _run_baseline, "BASELINE")
    new_run = _evaluate_run(
        samples,
        lambda b, m, fn: OCREngine.extract_document(b, m, fn, bypass_cache=True),
        "NEW",
    )

    dataset_tag = "SYNTHETIC HELD-OUT (rendered pharma-style invoices)" if is_synthetic else "HELD-OUT GROUND TRUTH"
    md_lines = [
        f"# OCR Benchmark Results — {dataset_tag}",
        "",
        f"- Manifest: `{manifest_path}` (held-out: {len(samples)} of {len(all_samples)} invoices)",
        f"- Engine: `local` (EasyOCR, CPU), `OCR_MAX_SIDE={settings.OCR_MAX_SIDE}`",
        "- Note: Warmup excluded from all timings; cache bypassed on NEW run.",
        "",
        "| Metric | BASELINE | NEW |",
        "|---|---:|---:|",
        f"| Header `order_number` exact match | {baseline['header_exact_match']['order_number']}% | {new_run['header_exact_match']['order_number']}% |",
        f"| Header `supply_date` exact match | {baseline['header_exact_match']['supply_date']}% | {new_run['header_exact_match']['supply_date']}% |",
        f"| Header `customer_name` exact match | {baseline['header_exact_match']['customer_name']}% | {new_run['header_exact_match']['customer_name']}% |",
        f"| Header `total_amount` exact match | {baseline['header_exact_match']['total_amount']}% | {new_run['header_exact_match']['total_amount']}% |",
        f"| Grand total correct (%) | {baseline['grand_total_pct']}% | {new_run['grand_total_pct']}% |",
        f"| Lines fully correct (fuzzy desc + exact nums) | {baseline['lines_correct_pct']}% | {new_run['lines_correct_pct']}% |",
        f"| Numeric CER (lower is better) | {baseline['numeric_cer_pct']}% | {new_run['numeric_cer_pct']}% |",
        f"| Wall-clock median / p95 (all) | {baseline['time_median_s']}s / {baseline['time_p95_s']}s | {new_run['time_median_s']}s / {new_run['time_p95_s']}s |",
        f"| Fast-pass resolved (%) | — | {new_run['fast_pass_pct']}% |",
        f"| Fast-pass median / p95 | — | {new_run['fast_median_s']}s / {new_run['fast_p95_s']}s |",
        f"| Heavy-pass median / p95 | — | {new_run['heavy_median_s']}s / {new_run['heavy_p95_s']}s |",
        f"| **Wrong-total invoices NOT flagged** | {baseline['wrong_total_unflagged']} / {baseline['wrong_total_count']} | **{new_run['wrong_total_unflagged']} / {new_run['wrong_total_count']}** |",
        f"| Correct invoices flagged (review burden) | {baseline['correct_flagged_pct']}% ({baseline['correct_num_count']} ok) | {new_run['correct_flagged_pct']}% ({new_run['correct_num_count']} ok) |",
        "",
    ]

    out_dir = BACKEND_DIR / "ocr_evaluation" / "benchmark_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "evaluation_report.md"
    json_path = out_dir / "evaluation_results.json"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    json_path.write_text(
        json.dumps({"synthetic": is_synthetic, "baseline": baseline, "new": new_run}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n".join(md_lines))


if __name__ == "__main__":
    main()

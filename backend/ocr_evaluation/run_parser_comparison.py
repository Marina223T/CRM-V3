"""
Captures real OCR tokens from PaddleOCR and EasyOCR on the 3 real invoice fixtures
(28731, 14294, 25529), saves them to tests/fixtures/real_tokens/, and compares
OCR_TABLE_PARSER=legacy vs OCR_TABLE_PARSER=new against ground-truth JSON.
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

FIXTURES = Path("tests/fixtures")
TOK_DIR = FIXTURES / "real_tokens"
TOK_DIR.mkdir(parents=True, exist_ok=True)


def _num_eq(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a) == str(b)


def main() -> None:
    fixtures = [
        ("28731", FIXTURES / "real_invoice_28731.jpeg", FIXTURES / "real_invoice_28731.json"),
        ("14294", FIXTURES / "real_invoice_14294.jpeg", FIXTURES / "real_invoice_14294.json"),
        ("25529", FIXTURES / "real_invoice_25529.jpeg", FIXTURES / "real_invoice_25529.json"),
    ]
    report: List[Dict[str, Any]] = []
    orig_eng = settings.OCR_ENGINE
    orig_parser = settings.OCR_TABLE_PARSER

    try:
        for inv_id, img_p, gt_p in fixtures:
            gt = json.loads(gt_p.read_text(encoding="utf-8"))
            gt_lines = gt.get("lines", [])
            img_bytes = img_p.read_bytes()

            for eng in ("paddle", "local"):
                settings.OCR_ENGINE = eng
                deps = OCREngine.check_dependencies()
                t0 = time.perf_counter()
                raw_text, actual_eng, confs, tokens = OCREngine._process_image(
                    image_bytes=img_bytes,
                    deps=deps,
                    prefer_tesseract=False,
                )
                lat_ocr = round(time.perf_counter() - t0, 2)
                avg_conf = round(sum(confs) / len(confs), 2) if confs else 80.0

                # Save captured tokens for unit-test replay
                tok_file = TOK_DIR / f"{inv_id}_{eng}_tokens.json"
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

                for pname in ("legacy", "new"):
                    settings.OCR_TABLE_PARSER = pname
                    t1 = time.perf_counter()
                    plines = OCREngine._parse_table_from_tokens(tokens or [], base_ocr_conf=avg_conf)
                    lat_p = round(time.perf_counter() - t1, 4)
                    qty_ok = sum(1 for i, gl in enumerate(gt_lines) if i < len(plines) and _num_eq(plines[i].quantity, gl.get("quantity")))
                    prc_ok = sum(1 for i, gl in enumerate(gt_lines) if i < len(plines) and _num_eq(plines[i].unit_price, gl.get("unit_price")))
                    tot_ok = sum(1 for i, gl in enumerate(gt_lines) if i < len(plines) and _num_eq(plines[i].line_total, gl.get("line_total")))
                    report.append({
                        "invoice": inv_id,
                        "engine": eng,
                        "actual_engine": actual_eng,
                        "parser": pname,
                        "lines_found": len(plines),
                        "lines_expected": len(gt_lines),
                        "qty_exact": f"{qty_ok}/{len(gt_lines)}",
                        "price_exact": f"{prc_ok}/{len(gt_lines)}",
                        "total_exact": f"{tot_ok}/{len(gt_lines)}",
                        "latency_s": round(lat_ocr + lat_p, 2),
                    })
    finally:
        settings.OCR_ENGINE = orig_eng
        settings.OCR_TABLE_PARSER = orig_parser

    out_p = Path("ocr_evaluation/benchmark_results/parser_comparison_3_real.json")
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

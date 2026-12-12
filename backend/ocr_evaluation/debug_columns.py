"""
Debug overlay CLI for geometric table column assignment.

Usage:
    python -m ocr_evaluation.debug_columns <image> --engine paddle|local
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from app.core.config import settings
from app.services.invoice_ocr.table_understanding import extract_table_rows
from app.services.ocr_engine import OCREngine, OCRToken

_ROLE_COLORS: Dict[str, Tuple[int, int, int]] = {
    "item": (255, 140, 0),       # orange-blue in BGR -> blue-orange
    "qty": (0, 180, 0),          # green
    "unit_price": (220, 60, 60), # blue
    "public_price": (180, 100, 220),
    "discount": (0, 165, 255),   # orange
    "total": (0, 0, 220),        # red
    "batch_expiry": (200, 180, 0),
    "location": (128, 0, 128),
}


def _color_for(role: str) -> Tuple[int, int, int]:
    return _ROLE_COLORS.get(role, (120, 120, 120))


def _load_tokens_from_json(path: Path) -> List[OCRToken]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        OCRToken(
            text=t["text"],
            x_min=float(t["x_min"]),
            x_max=float(t["x_max"]),
            y_min=float(t["y_min"]),
            y_max=float(t["y_max"]),
            y_mid=float(t.get("y_mid", (t["y_min"] + t["y_max"]) / 2.0)),
            conf=float(t.get("conf", 0.0)),
            page=int(t.get("page", 1)),
        )
        for t in raw
    ]


def generate_debug_overlay(
    image_path: Path,
    engine: str,
    out_dir: Path,
    tokens_json: Path | None = None,
) -> Tuple[Path, Path]:
    img_bytes = image_path.read_bytes()
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Could not decode image: {image_path}")
    h, w = img.shape[:2]

    if tokens_json and tokens_json.exists():
        tokens = _load_tokens_from_json(tokens_json)
        actual_engine = f"{engine}(cached)"
    else:
        orig_eng = settings.OCR_ENGINE
        try:
            settings.OCR_ENGINE = engine
            deps = OCREngine.check_dependencies()
            _, actual_engine, _, tokens = OCREngine._process_image(
                image_bytes=img_bytes,
                deps=deps,
                prefer_tesseract=False,
            )
        finally:
            settings.OCR_ENGINE = orig_eng

    tu_res = extract_table_rows(tokens or [])
    overlay = img.copy()

    # Draw table block and column bands
    if tu_res.rows and tu_res.column_bounds:
        y_top = int(max(0, min(r.y_min for r in tu_res.rows) - 35))
        y_bot = int(min(h - 1, max(r.y_max for r in tu_res.rows) + 10))
        cv2.rectangle(overlay, (4, y_top), (w - 4, y_bot), (60, 60, 60), 2)

        for role, lb, rb in tu_res.column_bounds:
            x0 = int(max(0, min(w - 1, lb)))
            x1 = int(max(0, min(w - 1, rb)))
            col = _color_for(role)
            cv2.line(overlay, (x0, y_top), (x0, y_bot), col, 1)
            cv2.line(overlay, (x1, y_top), (x1, y_bot), col, 1)
            cv2.putText(
                overlay,
                role,
                (min(w - 80, x0 + 4), max(18, y_top + 18)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                col,
                1,
                cv2.LINE_AA,
            )

    # Draw row bands, token boxes, and missing cell markers
    bounds_map = {r: (lb, rb) for r, lb, rb in tu_res.column_bounds}
    assignments_rows: List[Dict[str, Any]] = []
    for row in tu_res.rows:
        ry0 = int(max(0, row.y_min))
        ry1 = int(min(h - 1, row.y_max))
        cv2.rectangle(overlay, (6, ry0), (w - 6, ry1), (180, 180, 180), 1)

        cells_json: Dict[str, Any] = {}
        for role, clist in row.cells.items():
            col = _color_for(role)
            cells_json[role] = []
            for c in clist:
                bx0, by0, bx1, by1 = [int(v) for v in c.bbox]
                cv2.rectangle(overlay, (bx0, by0), (bx1, by1), col, 2)
                cells_json[role].append(
                    {
                        "text": c.original_text,
                        "normalized": c.normalized_text,
                        "bbox": c.bbox,
                        "header_text": c.header_text,
                        "band_interval": c.band_interval,
                        "assigned_by": c.assigned_by,
                        "confidence": c.confidence,
                        "validation_status": c.validation_status,
                    }
                )

        for m_role in row.missing_cells:
            if m_role in bounds_map:
                mlb, mrb = bounds_map[m_role]
                mx = int(max(8, min(w - 90, (mlb + min(mrb, float(w))) / 2.0 - 25)))
                my = int((ry0 + ry1) / 2.0)
                cv2.putText(
                    overlay,
                    f"MISS:{m_role}",
                    (mx, my),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.4,
                    (0, 0, 255),
                    1,
                    cv2.LINE_AA,
                )

        assignments_rows.append(
            {
                "row_index": row.row_index,
                "y_min": row.y_min,
                "y_max": row.y_max,
                "missing_cells": row.missing_cells,
                "cell_warnings": row.cell_warnings,
                "needs_review": row.needs_review,
                "cells": cells_json,
            }
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{image_path.stem}_{engine}"
    overlay_path = out_dir / f"overlay_{stem}.png"
    assign_path = out_dir / f"assignments_{stem}.json"

    cv2.imwrite(str(overlay_path), overlay)
    assign_path.write_text(
        json.dumps(
            {
                "image": str(image_path),
                "engine_requested": engine,
                "engine_used": actual_engine,
                "column_bounds": [
                    {"role": r, "lb": lb, "rb": rb} for r, lb, rb in tu_res.column_bounds
                ],
                "low_confidence_columns": tu_res.low_confidence_columns,
                "warnings": tu_res.warnings,
                "rows": assignments_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return overlay_path, assign_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate OCR table column debug overlay.")
    parser.add_argument("image", type=Path, help="Path to invoice image")
    parser.add_argument("--engine", choices=["paddle", "local"], default="paddle")
    parser.add_argument("--out-dir", type=Path, default=Path("debug"))
    parser.add_argument("--tokens-json", type=Path, default=None)
    args = parser.parse_args()

    ov, js = generate_debug_overlay(args.image, args.engine, args.out_dir, args.tokens_json)
    print(f"Overlay saved: {ov}")
    print(f"Assignments saved: {js}")


if __name__ == "__main__":
    main()

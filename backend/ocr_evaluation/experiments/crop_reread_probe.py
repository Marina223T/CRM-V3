"""Probe: how well does EasyOCR re-read small crops of the real invoice at 3x/4x? (experiment only)"""
import io
import sys

import cv2
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.services.ocr_engine import OCREngine  # noqa: E402

img = cv2.cvtColor(cv2.imread("tests/fixtures/real_invoice_28731.jpeg"), cv2.COLOR_BGR2RGB)
reader = OCREngine._get_easyocr_reader()

REGIONS = {
    "employee": (930, 190, 1070, 230, None),
    "buyer_box": (65, 75, 465, 132, None),
    "description": (835, 285, 1080, 320, None),
    "location": (640, 294, 730, 324, None),
    "prev_balance_ar": (890, 378, 1060, 410, "٠١٢٣٤٥٦٧٨٩.,،٫"),
    "prev_balance_noallow": (890, 378, 1060, 410, None),
    "tax": (545, 343, 710, 375, "0123456789.,"),
    "discount_cell": (200, 293, 290, 327, "0123456789.%"),
    "batch_expiry": (370, 293, 535, 327, "0123456789/"),
    "invoice_no": (935, 85, 1055, 115, "0123456789"),
    "supplier_code": (975, 160, 1040, 190, "0123456789"),
}

for name, (x0, y0, x1, y1, allow) in REGIONS.items():
    crop = img[y0:y1, x0:x1]
    for scale in (3, 4):
        up = cv2.resize(crop, (crop.shape[1] * scale, crop.shape[0] * scale), interpolation=cv2.INTER_CUBIC)
        h, w = up.shape[:2]
        outs = []
        if allow:
            res = reader.recognize(up, horizontal_list=[[0, w, 0, h]], free_list=[], allowlist=allow, detail=1)
            outs.append(("rec+allow", [(t, round(float(c), 2)) for _, t, c in res]))
        else:
            res = reader.readtext(up, detail=1, paragraph=False, canvas_size=max(w, h) + 64, mag_ratio=1.0)
            res = sorted(res, key=lambda r: -min(p[0] for p in r[0]))
            outs.append(("readtext", [(t, round(float(c), 2)) for _, t, c in res]))
            res2 = reader.recognize(up, horizontal_list=[[0, w, 0, h]], free_list=[], detail=1)
            outs.append(("rec-whole", [(t, round(float(c), 2)) for _, t, c in res2]))
        for kind, o in outs:
            print(f"{name:22s} x{scale} {kind:10s} {o}")

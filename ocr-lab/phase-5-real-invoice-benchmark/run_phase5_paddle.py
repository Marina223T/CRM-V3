import json
import time
from pathlib import Path

from paddleocr import PaddleOCR

SAMPLES = [
    {"id": "sanitized_arabic_01", "path": "backend/uploads/invoices/20261209/129680c0-b3cb-4a76-ab96-db6a23c6465a_sanitized_arabic.png", "lang": "ar"},
    {"id": "sanitized_english_01", "path": "backend/uploads/invoices/20261209/1fb0a220-751c-4467-bd6f-c58a5478356a_sanitized_english.png", "lang": "en"},
    {"id": "arabic_erp_10_20_06", "path": str(next(Path("backend/uploads/invoices").rglob("*10.20.06*.jpeg"))), "lang": "ar"},
    {"id": "arabic_po_10_20_05", "path": "backend/uploads/invoices/20261209/2c8f0440-2465-4e70-9ab1-6df353eb02a1_WhatsApp_Image_2026-11-09_at_10.20.05_PM__1_.jpeg", "lang": "ar"},
]


def main() -> None:
    out_dir = Path("ocr-lab/phase-5-real-invoice-benchmark")
    out_dir.mkdir(parents=True, exist_ok=True)

    ocr_ar = PaddleOCR(lang="ar", use_angle_cls=True, show_log=False)
    ocr_en = PaddleOCR(lang="en", use_angle_cls=True, show_log=False)

    results = []
    for s in SAMPLES:
        eng = ocr_ar if s["lang"] == "ar" else ocr_en
        t0 = time.perf_counter()
        out = eng.ocr(s["path"], cls=True)
        dt = round(time.perf_counter() - t0, 2)
        texts = []
        for page in out or []:
            for line in page or []:
                if line and len(line) >= 2 and line[1]:
                    texts.append({"text": line[1][0], "conf": round(float(line[1][1]), 4)})
        results.append({"id": s["id"], "lang": s["lang"], "time_s": dt, "tokens": texts})

    (out_dir / "paddle_raw_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps([{"id": r["id"], "time_s": r["time_s"], "token_count": len(r["tokens"])} for r in results], indent=2))


if __name__ == "__main__":
    main()

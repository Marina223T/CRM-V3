"""
Isolated Python 3.12 PaddleOCR 2.9.1 worker.
Supports persistent JSON-line stdin/stdout mode (--serve) so models load ONCE,
plus single-shot CLI mode. No DB access, no secrets, no network calls.
"""

from __future__ import annotations

import json
import sys
import time

from paddleocr import PaddleOCR


def _run_one(ocr_ar: PaddleOCR, ocr_en: PaddleOCR, img_path: str, lang: str) -> dict:
    eng = ocr_en if lang == "en" else ocr_ar
    t0 = time.perf_counter()
    out = eng.ocr(img_path, cls=True)
    dt = round(time.perf_counter() - t0, 2)
    tokens = []
    for page in out or []:
        for line in page or []:
            if line and len(line) >= 2 and line[1]:
                tokens.append({
                    "bbox": line[0],
                    "text": line[1][0],
                    "conf": round(float(line[1][1]), 4),
                })
    return {"engine": "paddleocr-2.9.1", "lang": lang, "time_s": dt, "tokens": tokens}


def _info() -> dict:
    import os
    import platform
    from importlib import metadata

    def _v(pkg: str) -> str:
        try:
            return metadata.version(pkg)
        except Exception:
            return "unknown"

    return {
        "pid": os.getpid(),
        "python": platform.python_version(),
        "venv": sys.prefix,
        "paddleocr": _v("paddleocr"),
        "paddlepaddle": _v("paddlepaddle"),
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 2 and sys.argv[1] == "--serve":
        import os
        unclip = float(os.environ.get("OCR_PADDLE_UNCLIP_RATIO", "1.9"))
        box_th = float(os.environ.get("OCR_PADDLE_BOX_THRESH", "0.5"))
        ocr_ar = PaddleOCR(
            lang="ar", use_angle_cls=True, show_log=False,
            det_db_unclip_ratio=unclip, det_db_box_thresh=box_th,
        )
        ocr_en = PaddleOCR(
            lang="en", use_angle_cls=True, show_log=False,
            det_db_unclip_ratio=unclip, det_db_box_thresh=box_th,
        )
        sys.stdout.write(json.dumps({"status": "ready"}) + "\n")
        sys.stdout.flush()
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                if req.get("cmd") == "ping":
                    sys.stdout.write(json.dumps({"status": "pong"}) + "\n")
                    sys.stdout.flush()
                    continue
                if req.get("cmd") == "info":
                    sys.stdout.write(json.dumps(_info()) + "\n")
                    sys.stdout.flush()
                    continue
                res = _run_one(ocr_ar, ocr_en, req["image_path"], req.get("lang", "ar"))
                sys.stdout.write(json.dumps(res, ensure_ascii=True) + "\n")
            except Exception as exc:
                sys.stdout.write(json.dumps({"error": str(exc)}) + "\n")
            sys.stdout.flush()
        return

    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: paddle_worker.py <image_path> <lang> | --serve"}))
        sys.exit(2)

    img_path = sys.argv[1]
    lang = sys.argv[2] if sys.argv[2] in ("ar", "en") else "ar"
    ocr = PaddleOCR(lang=lang, use_angle_cls=True, show_log=False)
    print(json.dumps(_run_one(ocr, ocr, img_path, lang), ensure_ascii=False))


if __name__ == "__main__":
    main()

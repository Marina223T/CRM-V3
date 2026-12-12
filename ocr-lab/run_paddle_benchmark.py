import json
import sys
import time
from pathlib import Path

from paddleocr import PaddleOCR


def main() -> None:
    manifest_path = Path(sys.argv[1])
    samples = json.loads(manifest_path.read_text(encoding="utf-8"))

    t_init = time.perf_counter()
    ocr_ar = PaddleOCR(lang="ar", enable_mkldnn=False)
    init_ar_s = round(time.perf_counter() - t_init, 2)

    t_init_en = time.perf_counter()
    ocr_en = PaddleOCR(lang="en", enable_mkldnn=False)
    init_en_s = round(time.perf_counter() - t_init_en, 2)

    results = []
    for s in samples:
        img_path = Path("backend") / s["image_path"]
        engine = ocr_ar if "arabic" in s["id"] else ocr_en
        t0 = time.perf_counter()
        out = engine.predict(str(img_path))
        dt = round(time.perf_counter() - t0, 2)
        texts = []
        for page in out or []:
            if isinstance(page, dict) and "rec_texts" in page:
                texts.extend(page["rec_texts"])
        results.append({
            "id": s["id"],
            "lang": "ar" if "arabic" in s["id"] else "en",
            "time_s": dt,
            "texts": texts,
        })

    payload = {
        "paddleocr_version": "3.8.0",
        "paddlepaddle_version": "3.3.1",
        "init_ar_s": init_ar_s,
        "init_en_s": init_en_s,
        "results": results,
    }
    out_path = Path("backend/ocr_evaluation/benchmark_results/phase_4_execution_results.json")
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

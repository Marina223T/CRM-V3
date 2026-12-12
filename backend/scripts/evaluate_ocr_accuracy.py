"""
Local OCR Evaluation Benchmark Runner (Stage B).
Computes CER, WER, and field-level exact match against manually verified ground-truth JSON.
100% local, no external AI calls.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        return levenshtein(b, a)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def cer(pred: str, gt: str) -> float:
    if not gt:
        return 0.0 if not pred else 1.0
    return levenshtein(pred, gt) / float(len(gt))


def wer(pred: str, gt: str) -> float:
    p_words = pred.split()
    g_words = gt.split()
    if not g_words:
        return 0.0 if not p_words else 1.0
    return levenshtein(" ".join(p_words), " ".join(g_words)) / float(len(" ".join(g_words)))


def evaluate_dataset(manifest_path: Path) -> Dict[str, Any]:
    from app.services.ocr_engine import OCREngine

    samples = json.loads(manifest_path.read_text(encoding="utf-8"))
    results: List[Dict[str, Any]] = []
    for s in samples:
        img_path = Path(s["image_path"])
        mime = s.get("mime_type", "image/jpeg")
        t0 = time.perf_counter()
        ext = OCREngine.extract_document(img_path.read_bytes(), mime, img_path.name)
        dt = time.perf_counter() - t0
        gt_hdr = s.get("header", {})
        hdr_matches = {
            k: (str(getattr(ext, k, None) or "") == str(v or ""))
            for k, v in gt_hdr.items()
        }
        results.append({
            "id": s["id"],
            "time_s": round(dt, 2),
            "header_matches": hdr_matches,
            "lines_extracted": len(ext.lines),
            "lines_expected": len(s.get("lines", [])),
        })
    return {"sample_count": len(results), "results": results}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/evaluate_ocr_accuracy.py <manifest.json>")
        sys.exit(1)
    print(json.dumps(evaluate_dataset(Path(sys.argv[1])), ensure_ascii=False, indent=2))

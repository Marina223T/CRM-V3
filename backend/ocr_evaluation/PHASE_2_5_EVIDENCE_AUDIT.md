# Phase 2.5 — Independent Evidence Audit

## 1. Verified Facts (Experimentally Executed)
- **EasyOCR 1.7.2** (`ar,en`, CPU, `torch 2.15.0`) is the **only** OCR engine installed and executed in this environment (`backend\.venv`, Python 3.13.15).
- **Baseline run** (`easyocr_baseline.json`): Executed on **2** synthetic/sanitized PNGs (`sanitized_arabic_01`: `47.65s`, 4/4 header, 1/1 line; `sanitized_english_01`: `33.04s`, 4/4 header, 2/2 lines).
- **Real-image diagnostics** (executed in earlier turns): `10.20.06` (`61.45s`), `10.20.05` (`49.00s`), `7a22609c` (`68.19s`), `03e208e9` (`58s`).

## 2. Unsupported / Unverified Claims
- **No comparative local engine benchmark exists**: PaddleOCR, PP-OCRv5, PP-StructureV3, and Tesseract were **not installed** and **not executed**; their table/Arabic capabilities in `ENGINE_COMPARISON.md` are **documentation-supported only**, not experimentally verified on Navigen invoices.
- **Gemini 2.5 Flash**: Mock-tested only (`test_hybrid_ocr_reconciliation.py`, `test_hybrid_ocr_endpoint.py`); **no real Gemini API benchmark** has been executed.
- **CER / WER / Cell Accuracy**: Not yet computed across a 20–50 invoice ground-truth dataset.

## 3. Audit of Architecture C Recommendation
- Architecture C (EasyOCR + region/table processing + optional Gemini reconciliation) is **partially supported** as a design, but **not yet experimentally proven** to outperform EasyOCR-only on real Egyptian pharmaceutical invoices because:
  1. No multi-engine local benchmark exists yet.
  2. Region-based table cropping has not been A/B tested against full-page EasyOCR on a labeled real-invoice set.

## 4. Minimum Evidence Required Before Implementation
1. Annotate **10–20** representative real/sanitized invoices with ground-truth header + line-item JSON.
2. Run an isolated A/B experiment comparing **full-page EasyOCR** vs **table-region-cropped EasyOCR** on those exact samples, measuring CER, row detection precision/recall, column assignment, and processing time.
3. Only if Python 3.11/3.12 is provisioned in `D:\CRM-V3\ocr-lab\`, benchmark PaddleOCR/PP-StructureV3 on the same manifest.

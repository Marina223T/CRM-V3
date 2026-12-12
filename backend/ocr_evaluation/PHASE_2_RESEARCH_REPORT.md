# Phase 2 Research Report — Navigen OCR

## 1. Baseline Inspection
- `backend/scripts/evaluate_ocr_accuracy.py` ran against `backend/ocr_evaluation/manifests/sanitized_manifest.json` using `easyocr 1.7.2` (`ar,en`, CPU, `torch 2.15.0`).
- **Results**:
  - `sanitized_arabic_01`: `47.65s`, 4/4 header exact match, 1/1 lines.
  - `sanitized_english_01`: `33.04s`, 4/4 header exact match, 2/2 lines.
- **Limitation**: 2 sanitized samples are insufficient to claim real-world accuracy; 20–50 manually verified real invoices are required.

## 2. Compatibility & Isolation Findings
- `py -0p` confirmed only **Python 3.13** (`C:\Program Files\Python313\python.exe`) is installed on this machine.
- `backend\.venv` was **not modified**; `navigen_db` was **not modified**; no external AI calls were made.

## 3. Final Decision
**C. Use a hybrid multi-engine architecture with confidence-aware selection** (local EasyOCR as default + region/table-aware preprocessing + optional user-confirmed Gemini Vision reconciliation).

# Phase 3 Report — Region-Based OCR vs. Full-Page EasyOCR (A/B Experiment)

## 1. Dataset & Command
- **Dataset**: `backend/ocr_evaluation/manifests/sanitized_manifest.json` (2 sanitized samples: `sanitized_arabic_01`, `sanitized_english_01`).
- **Command**: `.\.venv\Scripts\python.exe ocr_evaluation/experiments/region_ocr/ab_benchmark.py ocr_evaluation/manifests/sanitized_manifest.json`

## 2. A/B Results
| Sample | Variant A (Full-Page EasyOCR) | Variant B (3-Region Crops) |
|---|---|---|
| `sanitized_arabic_01` | `55.31s` \| 4/4 header \| 1/1 line | `86.03s` (`header: 28.7s`, `table: 28.38s`, `totals: 28.95s`) |
| `sanitized_english_01` | `48.05s` \| 4/4 header \| 2/2 lines | `83.04s` (`header: 32.21s`, `table: 32.87s`, `totals: 17.96s`) |

## 3. Decision Gate
1. **Does region-based extraction outperform full-page EasyOCR?** On clean sanitized samples, Variant A already achieves 100% header/line-count accuracy in `48–55s`, whereas running 3 separate EasyOCR passes (Variant B) increases CPU time by ~65% (`83–86s`) without improving accuracy on clean inputs.
2. **Is a second OCR engine justified?** Yes—for dense, compressed Arabic ERP screenshots, EasyOCR's text detector still merges vertically stacked rows; a dedicated table-structure / multimodal engine (e.g., PaddleOCR PP-StructureV3 in a Python 3.11/3.12 `ocr-lab` or explicit user-confirmed Gemini 2.5 Flash) is justified.

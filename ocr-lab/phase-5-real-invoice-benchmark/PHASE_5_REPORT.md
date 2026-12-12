# Phase 5 Report — Real-World Arabic/English Invoice OCR Accuracy Benchmark

## 1. Speed Comparison (4 Representative Invoices)
- **EasyOCR 1.7.2 (CPU)**: `47.65s`, `33.04s`, `61.32s`, `49.00s` (avg **47.75s**/page).
- **PaddleOCR 2.9.1 + PaddlePaddle 2.6.2 (CPU)**: `1.53s`, `1.28s`, `2.47s`, `3.65s` (avg **2.23s**/page — **~21× faster**).

## 2. Arabic RTL & Accuracy Findings
- **English**: PaddleOCR 2.9.1 achieved 100% exact match on `Amoxicillin 500mg` / `Ibuprofen 400mg` (EasyOCR had `50 Omg` / `4 0 Omg`).
- **Arabic**: PaddleOCR 2.9.1 (`arabic_PP-OCRv3_rec`) outputs Arabic tokens in visual order (requiring safe RTL token reversal), and extracts more granular tokens on `10.20.06` (69 tokens) and `10.20.05` (87 tokens).

## 3. Final Decision
**PaddleOCR 2.9.1 (`paddlepaddle==2.6.2`, Python 3.12) is a strong candidate for isolated integration testing** (21× faster on CPU and cleaner English/numeric recognition), provided Arabic visual-order normalization is applied and tested before any production integration.

*`backend\.venv`, `navigen_db`, and production OCR defaults remain untouched. Stopped here.*

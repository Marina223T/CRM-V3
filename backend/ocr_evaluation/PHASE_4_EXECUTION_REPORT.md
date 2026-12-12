# Phase 4 Execution Report — Isolated PaddleOCR Benchmark

## 1. Environment & Models
- **Runtime**: `D:\CRM-V3\ocr-lab\python312\python.exe` (`Python 3.12.9`) + `D:\CRM-V3\ocr-lab\.venv`.
- **Packages**: `paddlepaddle 3.3.1`, `paddleocr 3.8.0`, `paddlex 3.8.0`.
- **Models Downloaded**: `PP-OCRv5_server_det`, `arabic_PP-OCRv5_mobile_rec`, `PP-OCRv6_medium_det`, `PP-OCRv6_medium_rec`, `PP-LCNet_x1_0_doc_ori`, `UVDoc`, `PP-LCNet_x1_0_textline_ori`.

## 2. Benchmark Execution & Blocker
- **Run 1 (`enable_mkldnn=True`, default)**: Failed with `NotImplementedError: (Unimplemented) ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>] (onednn_instruction.cc:118)`.
- **Run 2 (`enable_mkldnn=False`)**: Loaded all cached models, then exited with code 1 during `engine.predict(...)` on Windows CPU.
- **Comparison**: `EasyOCR 1.7.2` remains the only operational local engine on this Windows CPU machine (`47.65s` / `33.04s` on `sanitized_manifest.json`, 4/4 header exact match).

## 3. Final Decision
- **Keep `EasyOCR 1.7.2` as the local production baseline** (do not integrate `paddlepaddle 3.3.1` / `paddleocr 3.8.0` into production on Windows CPU).
- For dense Arabic pharmaceutical tables, use **explicit user-confirmed Gemini 2.5 Flash hybrid reconciliation** (already implemented behind `GEMINI_ENABLED=false`) or evaluate `paddlepaddle==2.6.x` / `3.0.x` in `ocr-lab` separately.

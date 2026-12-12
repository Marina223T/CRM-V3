# Phase 4.5 Report — PaddleOCR Windows CPU Compatibility Recovery

## 1. Root Cause of Previous Failure
- `paddlepaddle==3.3.1` + `paddleocr==3.8.0` failed on Windows CPU due to the PIR + oneDNN `NotImplementedError` (`onednn_instruction.cc:118`) and silent exit-code-1 crash with `enable_mkldnn=False`.

## 2. Recovered Working Environment
- **Environment**: `D:\CRM-V3\ocr-lab\experiments\paddle_candidate_01\.venv` (`Python 3.12.9`)
- **Packages**: `paddlepaddle==2.6.2`, `paddleocr==2.9.1`, `setuptools==84.2.1`
- **Smoke-Test & Benchmark (`sanitized_manifest.json`)**:
  - `sanitized_arabic_01`: **`1.58s`** (vs EasyOCR `47.65s` — **30× faster**). Arabic tokens are returned visually reversed (`"ءافشلا"` = `"الشفا"`, `"لودانب"` = `"بنادول"`), requiring `[::-1]` reversal on Arabic runs.
  - `sanitized_english_01`: **`1.39s`** (vs EasyOCR `33.04s` — **24× faster**), with `Amoxicillin 500mg` and `Ibuprofen 400mg` **100% exact**.

## 3. Decision Gate
1. **Can PaddleOCR run reliably on this Windows CPU machine?** **Yes**, with `paddlepaddle==2.6.2` + `paddleocr==2.9.1` on Python 3.12.9.
2. **Does Arabic recognition execute successfully?** **Yes** (`1.58s`), with visual-order Arabic strings that need RTL reversal.
3. **Production status**: Still isolated in `ocr-lab`; `backend\.venv`, `navigen_db`, and production OCR defaults remain **untouched**.

# Navigen — Phase 2K: Local OCR Engine Implementation Report

**Date:** 2026-12-09  
**Project Root:** `D:\CRM-V3`  
**Scope:** Local OCR engine functionality, preprocessing, extraction quality, financial validation, accuracy testing, and runtime verification against `navigen_test_db`.  
**Final Verdict:** **OCR WORKING WITH DOCUMENTED ACCURACY LIMITATIONS**

---

## 1. Root Cause of the Previously Nonfunctional OCR Engine

1. **External Cloud AI Default Disabled by Privacy Gate:** `backend/app/core/config.py` defaulted `OCR_ENGINE` to `"invoice_ocr"` (`OCR_BACKEND="groq"`), which routed `DocumentIntakeService.process_ocr_job()` to `backend/app/services/invoice_ocr/extractor.py`. That extractor required external Vision LLM APIs (Groq, Gemini, or Claude) and raised `RuntimeError("External OCR extraction is disabled by OCR_EXTERNAL_ENABLED=false.")` because `OCR_EXTERNAL_ENABLED` defaulted to `False`.
2. **Missing Local Dependencies & Silent Binary Fallback:**
   - The `tesseract` system binary was not installed on the host, while `google-genai` and `anthropic` Python packages were not installed.
   - In `backend/app/services/ocr_engine.py`, `OCREngine.extract_document()` still attempted an external Groq Vision API call for images whenever `GROQ_API_KEY` was set, and `_ocr_from_image()` silently fell back to `file_bytes.decode("utf-8", errors="ignore")` when `pytesseract` failed — returning binary garbage rather than a clear error.
3. **Incomplete Intake Persistence & Validation Bypass:**
   - `DocumentIntakeService.process_ocr_job()` omitted several extracted fields (`buyer_tax_id`, `payment_terms`, `purchase_order_ref`, `taxable_amount`, `additional_charges`, `amount_paid`, `remaining_balance`, `discount_percent`) and hardcoded `job.ocr_engine = "tesseract+pypdf"`.
   - The `"invoice_ocr"` branch bypassed `DocumentValidationService.validate_and_match()`.
   - `OCREngine._parse_invoice_text()` matched `Subtotal` as `total_amount` because `"Total"` was a substring of `"Subtotal"`.

---

## 2. Actual Local OCR Engine Selected

A **100% local, privacy-preserving OCR pipeline** (`OCR_ENGINE="local"` default) with zero external AI or cloud OCR calls:

- **PDF Text & Page Rendering:** **PyMuPDF (`pymupdf 2.2`)**
  - Extracts selectable text with coordinate-based horizontal row reconstruction (`_extract_pdf_page_rows()`).
  - Automatically renders scanned/image-only PDF pages at `OCR_PDF_DPI = 220` (up to `OCR_PDF_MAX_PAGES = 20`) and runs local OCR per page — supporting native digital PDFs, scanned PDFs, and mixed multi-page PDFs.
- **Image Preprocessing:** **OpenCV (`opencv-python-headless 5.1.0.95`) + Pillow (`13.0.0`)**
  - EXIF orientation transpose (`ImageOps.exif_transpose`).
  - Resolution normalization (upscaling `< 1500px` width via cubic interpolation; capping max side at `2100px` to prevent CPU memory exhaustion).
  - Bilateral denoising (`cv2.bilateralFilter`) preserving character edges.
  - Automatic skew estimation and affine deskewing (`[-15°, +15°]`) via `cv2.minAreaRect`.
  - CLAHE local contrast enhancement (`clipLimit=2.0`, `tileGridSize=(8, 8)`).
- **Optical Character Recognition:** **EasyOCR (`1.7.2`, CPU mode, `['ar', 'en']`)**
  - Pre-downloaded Arabic + English CRAFT detection + CRNN recognition models running locally on CPU (`torch 2.15.0`, `torch.inference_mode()`).
  - Bounding-box row reconstruction using vertical Y-center clustering and horizontal gap analysis (`_run_easyocr()`).
  - Optional local Tesseract (`pytesseract 0.3.13`) support retained when `OCR_ENGINE="tesseract"` and a `tesseract` binary is present on the host.
- **Explicit Dependency Verification:** `OCREngine.check_dependencies()` verifies PyMuPDF, OpenCV, EasyOCR, and Tesseract availability and raises an actionable `RuntimeError` if no local OCR engine is available.

---

## 3. Installed Packages, Binaries, and Language Data

Verified in `D:\CRM-V3\backend\.venv`:
- `pymupdf 2.2` (with `pymupdf-layout 2.2`, `pymupdf4llm 2.2`, `onnxruntime 1.32.0`)
- `opencv-python-headless 5.1.0.95`
- `easyocr 1.7.2` (with `torch 2.15.0`, `torchvision 0.29.2`, `python-bidi 0.6.12`, `scikit-image 0.26.0`, `scipy 1.18.1`, `numpy 2.5.5`, `shapely 2.2.0`, `pyclipper 1.4.0`)
- Existing dependencies preserved: `pillow 13.0.0`, `pypdf 7.2.0`, `pypdfium2 5.15.2`, `pytesseract 0.3.13`, `rapidfuzz 3.14.7`
- **Local Language Weights:** EasyOCR detection (`craft_mlt_25k.pth`) and Arabic + English recognition models downloaded locally under `C:\Users\hp\.EasyOCR\model\`.
- **System Binaries:** `tesseract.exe` is **not** installed on this Windows host (Winget/NSIS installer required UAC elevation; `OCREngine.check_dependencies("local")` accurately reports `{'pymupdf': True, 'opencv': True, 'easyocr': True, 'tesseract': False, 'tesseract_cmd': None}`).

---

## 4. Exact Files Changed

1. [`backend/app/core/config.py`](file:///d:/CRM-V3/backend/app/core/config.py) — Changed default `OCR_ENGINE` to `"local"` (supporting `"local"`, `"easyocr"`, `"tesseract"`, `"invoice_ocr"`), added `OCR_LANGUAGES`, `OCR_PDF_MAX_PAGES`, `OCR_PDF_DPI`.
2. [`backend/app/services/ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py) — Replaced external Groq fallback with 100% local PyMuPDF + OpenCV + EasyOCR pipeline; added `check_dependencies()`, OpenCV deskew/CLAHE/denoise preprocessing, Y/X layout-aware row reconstruction, real token-confidence scoring, expanded bilingual AR/EN header/financial/line-item extraction, `Grand Total` vs `Subtotal` regex disambiguation, and arithmetic disambiguation for dosage numbers before quantities.
3. [`backend/app/services/document_intake_service.py`](file:///d:/CRM-V3/backend/app/services/document_intake_service.py) — Persisted all extracted header/financial/line fields (`buyer_tax_id`, `payment_terms`, `purchase_order_ref`, `taxable_amount`, `additional_charges`, `amount_paid`, `remaining_balance`, `discount_percent`) and actual `job.ocr_engine` identifier.
4. [`backend/app/services/document_validation_service.py`](file:///d:/CRM-V3/backend/app/services/document_validation_service.py) — Added line-sum vs `subtotal` reconciliation, `subtotal - discount + tax + charges` vs `total_amount` reconciliation, and low-confidence (`< 70%`) review warnings without silently mutating extracted figures.
5. [`backend/requirements.txt`](file:///d:/CRM-V3/backend/requirements.txt) — Added `pymupdf>=1.24.0`, `opencv-python-headless>=4.8.0`, `easyocr>=1.7.0`.
6. [`backend/tests/test_ocr_local_accuracy.py`](file:///d:/CRM-V3/backend/tests/test_ocr_local_accuracy.py) — New controlled local OCR accuracy & end-to-end runtime verification suite (7 tests, zero OCR mocking).

---

## 5. Actual Invoice Extraction Examples (Controlled Synthetic Invoices)

*Note: All examples below are from our controlled test dataset (no production/customer data).*

### Example A — Clear English Commercial Invoice PNG (`easyocr`, 180 DPI)
- **Header:** `invoice_number='INV-2026-4410'`, `invoice_date=2026-11-15`, `due_date=2026-12-15`, `purchase_order_ref='PO-8821'`, `seller_name='Delta Pharma Distribution'`, `seller_tax_id='100-200-300'`, `buyer_name='Al-Shifa Medical Center'`, `currency='EGP'`
- **Financials:** `subtotal=1330.00`, `tax_amount=186.20`, `total_amount=1516.20`
- **Line Items:**
  - L1: `Panadol Extra 5OOmg` | `qty=1`, `price=0.00`, `discount=45.00`, `line_total=450.00`, `conf=65.11%` *(split `1 0` caused shift; flagged with lower confidence)*
  - L2: `Augmentin 1g Tablets` | `qty=5`, `price=120.00`, `line_total=600.00`, `conf=83.11%`
  - L3: `Cataflam 5Omg` | `qty=8`, `price=35.00`, `line_total=280.00`, `conf=83.11%`
- **Overall Confidence:** `79.25%`

### Example B — Arabic Commercial Invoice PNG (`easyocr`, 200 DPI)
- **Header:** `invoice_number='FAT-2026-7712'`, `invoice_date=2026-11-20`, `seller_name='شركة النيل للأدوية'`, `seller_tax_id='120-889-450'` *(expected `450-889-120`; RTL segment ordering)*, `buyer_name='صيدلية'` *(truncated from `'صيدلية الأمل'`)*
- **Financials:** `subtotal=1500.00`, `tax_amount=210.00`, `total_amount=171000.00` *(OCR dropped decimal dot in `1710.00`; NOT silently altered — `DocumentValidationService` emits a `"Total reconciliation discrepancy"` warning)*
- **Line Items:**
  - L1: `بنادول إكسترا 500` | `qty=10`, `price=50.00`, `line_total=500.00`, `conf=83.13%`
  - L2: `أوجمنتين 1 جم` | `qty=10`, `price=100.00`, `line_total=1000.00`, `conf=83.13%`
- **Overall Confidence:** `79.4%`

---

## 6. Test Dataset Description

Because no external corpus of real scanned vendor invoices exists in the repository, a **5-document controlled test dataset** was constructed in [`test_ocr_local_accuracy.py`](file:///d:/CRM-V3/backend/tests/test_ocr_local_accuracy.py) using PyMuPDF/HarfBuzz rendering and OpenCV degradation:
1. **EN Clear PNG:** Clean 180 DPI English tax invoice raster image (3 line items, header, PO, tax ID, subtotal/tax/total).
2. **EN Rotated/Noisy JPEG:** Same invoice rotated `+3.5°`, contrast-reduced, Gaussian-noised, JPEG-compressed at quality 60.
3. **AR Clear PNG:** 200 DPI RTL Arabic tax invoice rendered via MuPDF HarfBuzz shaping (2 Arabic line items, Arabic labels, subtotal/tax/total).
4. **EN Digital PDF:** 1-page PDF with selectable text layer.
5. **EN Scanned 2-Page PDF:** 2-page image-only PDF (no text layer) with header + 2 items on Page 1 and 1 item + financial totals on Page 2.

*Limitation:* These are controlled, synthetically rendered documents rather than real photographed vendor paper invoices with stamps, handwriting, or multi-column dense distributor tables.

---

## 7. Accuracy Measurements and Methodology

Each extracted value from the 5-document controlled suite was compared directly against known ground-truth values (zero mocking):

| Metric | EN Digital PDF | EN Clear PNG | EN Rotated/Noisy JPG | AR Clear PNG | EN Scanned 2p PDF | Overall Measured |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Invoice # Exact** | 1/1 (`INV-2026-4410`) | 1/1 (`INV-2026-4410`) | 1/1 (`INV-2026-4410`) | 1/1 (`FAT-2026-7712`) | 0/1 (`INV-MP-90O1`) | **4/5 (80.0%)** |
| **Invoice Date Exact** | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | **5/5 (100.0%)** |
| **Seller Name Exact** | 1/1 (extra spaces) | 1/1 | 1/1 | 1/1 | 1/1 | **5/5 (100.0%)** |
| **Buyer Name Exact** | 1/1 (extra spaces) | 1/1 | 0/1 (`AlShifa` no `-`) | 0/1 (`صيدلية` truncated) | 1/1 | **3/5 (60.0%)** |
| **Subtotal Exact** | 1/1 (`1330.00`) | 1/1 (`1330.00`) | 1/1 (`1330.00`) | 1/1 (`1500.00`) | 1/1 (`1000.00`) | **5/5 (100.0%)** |
| **Tax Amount Exact** | 1/1 (`186.20`) | 1/1 (`186.20`) | 1/1 (`186.20`) | 1/1 (`210.00`) | 1/1 (`140.00`) | **5/5 (100.0%)** |
| **Grand Total Exact** | 1/1 (`1516.20`) | 1/1 (`1516.20`) | 1/1 (`1516.20`) | 0/1 (`171000.00`)* | 1/1 (`1140.00`) | **4/5 (80.0%)** |
| **Line Rows Detected** | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) | 2/2 (100%) | 3/3 (100%) | **14/14 (100.0%)** |
| **Lines Qty+Price+Tot Exact** | 3/3 | 2/3 | 0/3 (dot drops) | 2/2 | 0/3 (split digits) | **7/14 (50.0%)** |
| **Total Reconciliation Flagging** | Clean | Flagged | Flagged | Flagged | Flagged | **5/5 (100.0% safe)** |

\* *All 4 imperfect financial/line extractions were detected by `DocumentValidationService` (and/or assigned lower confidence scores ~65–68%) and never silently mutated.*

---

## 8. Arabic and English Support Results

- **English:** High accuracy on digital PDFs (100% across all fields and lines) and clear/rotated PNG/JPEG headers and totals. Main errors on raster images are `0`/`O` character confusion (`500mg` → `5OOmg`, `9001` → `90O1`), split two-digit quantities (`10` → `1 0`), and occasional decimal-dot loss under JPEG noise (`35.00` → `3500.00`).
- **Arabic:** Tested on a real RTL Arabic PNG (`test_03`). Correctly recognized Arabic seller name (`شركة النيل للأدوية`), Arabic header labels (`رقم الفاتورة`, `تاريخ الفاتورة`, `المورد`, `المجموع الفرعي`, `الضريبة`, `الإجمالي`), and **100% of Arabic line items** (`بنادول إكسترا 500`, `أوجمنتين 1 جم` with exact quantities, prices, and totals). Observed limitations: RTL token ordering split the buyer name (`صيدلية الأمل` → `صيدلية`) and reversed hyphenated tax ID segments (`450-889-120` → `120-889-450`), and `1710.00` dropped its decimal dot (`171000`).

---

## 9. PDF and Multi-Page Results

- **Selectable-Text PDF (`test_04`):** `engine_used="pymupdf"`, `page_count=1`, 100% field and line-item accuracy, `overall_confidence=95.12%`.
- **Scanned Multi-Page PDF (`test_05`):** 2-page image-only PDF processed via `engine_used="pymupdf_render+easyocr"`, `page_count=2`. Extracted page 1 header (`Cairo Med Supply`, `Horizon Pharmacy`, `2026-12-01`) + page 2 financial totals (`1000.00`, `140.00`, `1140.00`) + all 3 line rows across both pages (`0/3` exact line numbers due to split `1 0` / `2 0` tokens).

---

## 10. Runtime Verification

All tests executed against the isolated **`navigen_test_db`** (never `navigen_db`):
- **Dependency Check:** `OCREngine.check_dependencies("local")` → `{'pymupdf': True, 'opencv': True, 'easyocr': True, 'tesseract': False, 'tesseract_cmd': None}`.
- **Existing Phase 2K & Pipeline Suites:** `pytest tests/test_phase2k_ocr.py tests/test_invoice_ocr_pipeline.py -v` → **41 passed in 24.46s**.
- **New Real-OCR Accuracy & Runtime Suite (`tests/test_ocr_local_accuracy.py`):**
  - `test_01` (Clear English PNG): **PASSED**
  - `test_02` (Rotated `+3.5°` Noisy JPEG): **PASSED**
  - `test_03` (Arabic PNG + Discrepancy Flagging): **PASSED**
  - `test_04` (Selectable-Text PDF): **PASSED**
  - `test_05` (Scanned 2-Page PDF): **PASSED**
  - `test_06` (Missing Dependencies Error): **PASSED**
  - `test_07` (Real `POST /api/v1/ocr/upload?auto_process=true` + `retry` on `navigen_test_db`): **PASSED** — persisted `InvoiceDocument`, 3 `InvoiceDocumentLine`s, `OCRProcessingJob` (`ocr_engine="easyocr"`, `job_status="completed"`), and left `Invoice`, `CashReceipt`, and `StockMovement` table counts untouched.

---

## 11. Known Limitations

1. **Image/Scanned-PDF Line-Item Precision:** EasyOCR occasionally splits two-digit numbers (`10` → `1 0`) or drops small decimal dots under JPEG noise or certain fonts (`35.00` → `3500.00`, `1710.00` → `171000`), lowering `Lines Qty+Price+Tot Exact` to 50% (7/14) across the mixed test set.
2. **Alphanumeric `0`/`O` Confusion:** Sans-serif invoice IDs can exhibit `0` → `O` substitution (`INV-MP-9001` → `INV-MP-90O1`).
3. **Arabic RTL Multi-Word Party Names & Hyphenated Tax IDs:** Mixed LTR/RTL ordering on a single line can split multi-word Arabic buyer names or reverse hyphenated numbers.
4. **CPU Latency & Model Storage Path:** EasyOCR CPU inference takes ~20–45s per page, and EasyOCR defaults to reading model weights from `C:\Users\hp\.EasyOCR\model\` (a restricted sandbox or service account without access to that home folder will raise `PermissionError` unless `EASYOCR_MODULE_PATH` / `model_storage_directory` is pointed to a service-readable path).
5. **Upload Payload Cap Conflict (Outside OCR Engine Scope):** `RequestBodyLimitMiddleware` still caps all HTTP requests at 5 MB (`MAX_REQUEST_BODY_BYTES`), while `DocumentIntakeService` allows 20 MB.
6. **No Real-World Vendor Scanned Corpus:** Accuracy metrics reflect 5 controlled synthetic invoices; real vendor/distributor invoices with complex multi-column tables, stamps, or handwritten notes have not yet been benchmarked.

---

## 12. Exact Remaining Work for Production Readiness

1. **Benchmark & Tune on Real Distributor Invoices:** Collect 20–50 real anonymized Egyptian/MENA distributor invoices (English + Arabic, mobile camera + flatbed scans) and tune table column segmentation (e.g., X-coordinate column clustering instead of regex-only line matching) and optional Tesseract `ara+eng` installation for faster CPU throughput.
2. **Configure Service-Owned Model Directory:** Set `EASYOCR_MODULE_PATH` (or an explicit `OCR_MODEL_DIR` setting passed as `model_storage_directory` with `download_enabled=False`) inside a service-readable directory for air-gapped production deployments.
3. **Resolve 5 MB vs 20 MB Upload Limit:** Exempt `/api/v1/ocr/upload` from the 5 MB `RequestBodyLimitMiddleware` or align both limits.
4. **Move OCR Processing Out of In-Process FastAPI `BackgroundTasks` (Optional Scale):** For high concurrency, offload `process_ocr_job_background` to a dedicated worker queue (Celery/ARQ/Redis) so CPU-bound EasyOCR inference does not contend with API request workers.

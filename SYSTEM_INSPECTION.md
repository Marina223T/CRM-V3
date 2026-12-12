# OCR System Inspection Report (Read-Only)

**Inspection Date:** 2026-12-12  
**Scope:** Read-only inspection of the live OCR system, configuration, end-to-end pipeline, stage outputs, accuracy vs. ground truth, silent-failure scan, and prioritized issues. No code, config, data, or database was modified.

---

## 1. Live Configuration & Environment

### 1.1 Active Processes Serving API, Frontend, Database & Workers

Observed via `Get-CimInstance Win32_Process` and `netstat -ano` on `2026-12-12`:

| Component | PID(s) | Listening Port | Executable / Venv | Start Command | Working Dir / Notes |
|---|---|---|---|---|---|
| **Backend API** | `21308` (reloader), `23276` (server), `28172` (mp spawn) | `127.0.0.1:8000` | `D:\CRM-V3\backend\.venv\Scripts\python.exe` (Python `3.13.15`) | `"D:\CRM-V3\backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload` | `d:\CRM-V3\backend` (PID `28172` spawned from `C:\Program Files\Python313\python.exe`) |
| **Frontend (Next.js)** | `16944` (pnpm), `27344` (`next dev`), `24964` (server), `26160` (turbopack) | `0.0.0.0:3000`, `[::]:3000` | `C:\nvm4w\nodejs\node.exe` | `pnpm dev` -> `next dev` (`next@16.5.0`) | `d:\CRM-V3` |
| **PostgreSQL** | `10676` (+ worker children) | `0.0.0.0:5432`, `[::]:5432` | `postgres.exe` | Windows service | Database: `navigen_db` (`backend/.env` line 3) |
| **PaddleOCR Worker #1** | `16352` | stdio (persistent) | `D:\CRM-V3\ocr-lab\experiments\paddle_candidate_01\.venv\Scripts\python.exe` (Python `3.12.9`) | `paddle_worker.py --serve` | Spawned by `PaddleWorkerAdapter` |
| **PaddleOCR Worker #2** | `20892` | stdio (persistent) | `D:\CRM-V3\ocr-lab\python312\python.exe` | `paddle_worker.py --serve` | Orphaned/duplicate lab worker process |

### 1.2 Effective OCR Configuration

Verified by importing `app.core.config.settings` in `D:\CRM-V3\backend\.venv\Scripts\python.exe` and cross-checking `backend/app/core/config.py`, `backend/.env`, and OS environment variables:

| Setting | Effective Value | Source | Notes |
|---|---|---|---|
| `APP_ENV` | `'development'` | `backend/.env` line 2 | Matches `config.py` default |
| `DATABASE_URL` | `.../navigen_db` | `backend/.env` line 3 | PostgreSQL on `localhost:5432` |
| `OCR_ENGINE` | `'paddle'` | `config.py:78` default | **Note:** Not overridden in `.env`; `PHASE_6_REPORT.md` claimed `'local'` was default |
| `OCR_TABLE_PARSER` | `'legacy'` | `config.py:79` default | `'new'` (`table_understanding.py`) is inactive |
| `OCR_LANGUAGES` | `'ar,en'` | `config.py:86` default | Used by EasyOCR; PaddleWorker hardcodes `lang="ar"` in `_process_image` |
| `OCR_MAX_SIDE` | `2400` | `config.py:89` default | Used for resize + EasyOCR `canvas_size` |
| `OCR_MAX_CONCURRENCY` | `2` | `config.py:90` default | Enforced via `_OCR_CONCURRENCY_SEM = BoundedSemaphore(2)` (`ocr_engine.py:431`) |
| `OCR_REVIEW_CONFIDENCE_THRESHOLD` | `70.0` | `config.py:91` default | Below 70% triggers `needs_review=True` |
| `OCR_CRITICAL_FIELD_CONF_THRESHOLD` | `80.0` | `config.py:92` default | Critical fields below 80% flagged in `low_confidence_critical_fields` |
| `OCR_MATCH_AUTO_THRESHOLD` | `92.0` | `config.py:93` default | Auto-match threshold for customer & product |
| `OCR_MATCH_SUGGEST_THRESHOLD` | `75.0` | `config.py:94` default | Suggest-match threshold (sets `needs_review=True`) |
| `OCR_MATCH_MARGIN` | `5.0` | `config.py:95` default | Minimum margin over 2nd-best product match |
| `OCR_PRODUCT_MATCH_THRESHOLD` | `75.0` | `config.py:97` default | Used only in `invoice_ocr` external branch (`document_intake_service.py:403`) |
| `OCR_PDF_DPI` | `220` | `config.py:88` default | Render DPI for scanned PDF pages |
| `OCR_PDF_MAX_PAGES` | `20` | `config.py:87` default | Max PDF pages processed |
| `OCR_TIMEOUT_SECONDS` | `45` | `config.py:96` default | Used for interrupted job recovery (`2 * 45s`) |
| `PADDLE_TEST_ENABLED` | `False` | `config.py:85` default | Gates `/reprocess-paddle-test` endpoint |
| `OCR_EXTERNAL_ENABLED` | `True` | `backend/.env` line 14 | Overrides `config.py:82` (`False`) |
| `GEMINI_ENABLED` | `True` | `backend/.env` line 15 | Overrides `config.py:83` (`False`) |
| `GEMINI_MODEL` | `'gemini-2.5-flash'` | `backend/.env` line 16 | Matches `config.py:84` |
| `GEMINI_API_KEY` | Present (len=53) | `backend/.env` line 17 | Active in `.env` |
| `OCR_BACKEND` / `OCR_MODEL` | `'groq'` / `''` | `config.py:80-81` default | Used only if `OCR_ENGINE == 'invoice_ocr'` |
| **OCR Cache** | In-memory `_LRU(size=32)` | `ocr_patches.py:136-161` | Hardcoded; no TTL; key = `f"{engine}:{sha256(file_bytes)}"` |
| **Auto-Accept Setting** | **None (disabled)** | `document_intake_service.py:550` | `doc.status` is always set to `"needs_review"`; human approval required |

### 1.3 Installed Versions, Offline Model Availability & Threading

- **CPU count:** `8` (`os.cpu_count()`), `OMP_NUM_THREADS=None`, `MKL_NUM_THREADS=None`, `OPENBLAS_NUM_THREADS=None`
- **PyTorch threads:** `torch.get_num_threads() = 4`, `torch.get_num_interop_threads() = 4` (raised to `min(8, cpu_cnt) = 8` inside `OCREngine._get_easyocr_reader`, `ocr_engine.py:497`)
- **Tesseract binary:** `None` (not installed in `PATH` or `TESSERACT_CMD`)

| Package | `backend\.venv` (Python 3.13.15) | `paddle_candidate_01\.venv` (Python 3.12.9) |
|---|---|---|
| `paddleocr` | Not installed | `2.9.1` |
| `paddlepaddle` (`paddle`) | Not installed | `2.6.2` |
| `easyocr` | `1.7.2` | Not checked / unused |
| `torch` | `2.15.0+cpu` | Not installed |
| `opencv` (`cv2`) | `5.1.0` (`opencv-python-headless 5.1.0.95`) | `4.11.0` |
| `numpy` | `2.5.5` | `1.26.4` |
| `pillow` (`PIL`) | `13.0.0` | `13.0.0` |
| `pymupdf` (`fitz`) | `2.2` | Not installed |
| `zxing-cpp` | `3.2.2` | Not installed |
| `pyzbar` | `0.1.9` | Not installed |
| `pytesseract` | `0.3.13` (no binary) | Not installed |
| `rapidfuzz` | `3.14.7` | Not installed |

**Offline model loading:**
- **EasyOCR:** Loads offline from `C:\Users\hp\.EasyOCR\model\` (`arabic.pth`, `craft_mlt_25k.pth`). Note: inside the restricted terminal sandbox, reading `C:\Users\hp\.EasyOCR` fails with `PermissionError` because it is outside the workspace; in the live host process it loads offline without network.
- **PaddleOCR:** Loads offline from `C:\Users\hp\.paddleocr\whl\` (`ch_ppocr_mobile_v2.0_cls_infer`, `en_PP-OCRv3_det_infer`, `Multilingual_PP-OCRv3_det_infer`, `arabic_PP-OCRv4_rec_infer`, `en_PP-OCRv4_rec_infer`).

---

## 2. End-to-End OCR Pipeline (Step-by-Step Trace)

### 2.1 Pipeline Flow Diagram

```mermaid
flowchart TD
    A["POST /api/v1/ocr/upload (ocr_documents.py:84)"] --> B["DocumentIntakeService.save_uploaded_document (document_intake_service.py:123)"]
    B --> C["validate_file: ext, MIME, magic bytes, 20MB limit (:70)"]
    C --> D["SHA-256 duplicate check -> HTTP 409 if exists (:140-185)"]
    D --> E["Save to uploads/invoices/YYYYMMDD/ & create InvoiceDocument (:188-227)"]
    E --> F["BackgroundTasks -> process_ocr_job_background (:231, :239)"]
    F --> G["process_ocr_job: create OCRProcessingJob (:279-319)"]
    G --> H{"OCR_ENGINE == 'invoice_ocr'?"}
    H -- "Yes (external AI)" --> I["invoice_ocr/extractor.py -> normalize -> schema validate (:327-450)"]
    H -- "No (current: 'paddle')" --> J["OCREngine.extract_document (ocr_engine.py:534)"]
    J --> K{"!bypass_cache & OCR_CACHE hit?"}
    K -- Hit --> L["Return copy.deepcopy(hit) (:552)"]
    K -- Miss --> M{"CSV / XLSX?"}
    M -- Yes --> N["_parse_structured_spreadsheet (:559)"]
    M -- No --> O["Acquire _OCR_CONCURRENCY_SEM(2) & check_dependencies (:570-571)"]
    O --> P{"is_pdf?"}
    P -- Yes --> Q["_process_pdf: PyMuPDF text >=30 chars or render@220dpi -> _process_image (:1270)"]
    P -- No --> R["_process_image (:1379)"]
    R --> S["ImagePreprocessor.preprocess_for_ocr (:336) [ALWAYS RUNS]"]
    S --> T{"OCR_ENGINE == 'paddle'?"}
    T -- Yes --> U["PaddleWorkerAdapter.run_ocr(raw image_bytes, lang='ar') (:1397)"]
    U -- "Exception (silent fallback)" --> V["_run_easyocr(rgb_arr) -> 'easyocr(fallback)' (:1458-1463)"]
    T -- No --> W{"prefer_tesseract or easyocr?"}
    W --> X["_run_easyocr(rgb_arr) or _run_tesseract (:1464-1472)"]
    U --> Y["Band grouping & RTL/LTR ordering (:1431-1457)"]
    V --> Y2["Band grouping & RTL phrase ordering (:1609-1679)"]
    X --> Y2
    Y --> Z["_parse_invoice_text (:1714)"]
    Y2 --> Z
    Z --> AA{"OCR_TABLE_PARSER == 'new'?"}
    AA -- "Yes (inactive)" --> AB["table_understanding.extract_table_rows (:2459)"]
    AA -- "No (current: 'legacy')" --> AC["_parse_table_from_tokens (:2623) -> fallback _parse_table_lines (:2314)"]
    AB --> AD["apply_validation (invoice_validator.py:363)"]
    AC --> AD
    AD --> AE["decode_invoice_barcode (zxing-cpp -> pyzbar) (:619-634)"]
    AE --> AF{"needs_targeted & deps['easyocr']?"}
    AF -- Yes --> AG["_apply_targeted_rereads via EasyOCR batched_recognize_crops (:652-660)"]
    AF -- No --> AH["Barcode vs order_number cross-check (:662-669)"]
    AG --> AH
    AH --> AI["OCR_CACHE.put & return ExtractedInvoiceData (:679-680)"]
    AI --> AJ["Persist InvoiceDocument & InvoiceDocumentLine (document_intake_service.py:459-531)"]
    AJ --> AK["DocumentValidationService.validate_and_match: DB matching & 2nd validation (:534)"]
    AK --> AL["status='needs_review', commit, audit log (:543-565)"]
    AL --> AM["Frontend OcrDocumentReviewDrawer.tsx -> review(correct/approve/reject) -> create-draft-invoice"]
```

### 2.2 Detailed Step-by-Step Trace

1. **Upload Endpoint:** `upload_invoice_document` (`backend/app/api/v1/ocr_documents.py:84-105`) checks role via `_check_ocr_access` (`:50-56`, blocks `marketing_manager`), reads bytes, and calls `DocumentIntakeService.save_uploaded_document`.
2. **Validation & Duplicate Check:** `DocumentIntakeService.validate_file` (`backend/app/services/document_intake_service.py:70-120`) enforces non-empty, `MAX_FILE_SIZE_BYTES = 20 MB`, allowed extensions (`.pdf, .jpg, .jpeg, .png, .csv, .xlsx`), MIME normalization, magic-byte signatures, and filename sanitization. `save_uploaded_document` (`:140-185`) computes SHA-256 `file_hash` and raises HTTP `409 DUPLICATE_DOCUMENT` if already uploaded.
3. **Storage & Job Creation:** Saves file to `backend/uploads/invoices/YYYYMMDD/<uuid>_<safe_name>` (`:188-197`), creates `InvoiceDocument` (`status="queued"` when `auto_process=True`), logs `"uploaded"`, commits, and queues `process_ocr_job_background` (`:230-231`). `process_ocr_job` (`:279-319`) guards against concurrent `"running"` jobs, sets `doc.status = "processing"`, and creates `OCRProcessingJob`.
4. **Engine Routing Flag:** `document_intake_service.py:327` checks `settings.OCR_ENGINE == "invoice_ocr"` (currently `False`; `OCR_ENGINE='paddle'`). Otherwise calls `OCREngine.extract_document` (`:452`).
5. **Cache Lookup:** `OCREngine.extract_document` (`ocr_engine.py:548-552`) computes `cache_key(file_bytes, settings.OCR_ENGINE)` (`ocr_patches.py:160`) and returns `copy.deepcopy(hit)` from `OCR_CACHE` (`_LRU(size=32)`) unless `bypass_cache=True`.
6. **PDF vs. Image Decision:** Under `_OCR_CONCURRENCY_SEM` (`max=2`, `:570`), `check_dependencies(settings.OCR_ENGINE)` (`:439-484`) verifies `pymupdf`, `opencv`, `easyocr`, `tesseract` (note: does **not** verify PaddleOCR). For PDFs, `_process_pdf` (`:1270-1334`) extracts text per page via `page.get_text("words")` (`:1337`); if `len(text.strip()) >= 30`, uses text layer (`conf=98.0`), else renders at `OCR_PDF_DPI=220` and calls `_process_image`.
7. **Preprocessing (`ImagePreprocessor.preprocess_for_ocr`, `ocr_engine.py:336-411`):** Always runs in `_process_image` (`:1389`), even when `OCR_ENGINE == "paddle"`:
   - EXIF transpose (`ImageOps.exif_transpose`, `:343`), convert to `"RGB"` (`:347`).
   - `low_resolution = max(w, h) < 1600` (`:354`).
   - `resize_to_long_side(arr, cv2, settings.OCR_MAX_SIDE)` (`:363`, `2400px`, `INTER_CUBIC` if upscaling, `INTER_AREA` if downscaling).
   - Skew estimation via `estimate_skew_fast` (`:369`, `ocr_patches.py:36`, 900px downscaled Canny + HoughLinesP).
   - **Skip gate (`:371`):** If `(p95 - p5) >= 100 and p85 >= 165 and abs(skew_angle) < 0.4`, skips denoising/deskew/CLAHE (`clahe_skipped=True`).
   - Otherwise: `cv2.bilateralFilter(d=5, sigmaColor=40, sigmaSpace=40)` (`:377`), `cv2.warpAffine` deskew if `abs(skew_angle) >= 0.4` (`:380-391`), and `cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))` (`:394-398`).
8. **Engine Selection & Fallback (`ocr_engine.py:1397-1473`):**
   - If `settings.OCR_ENGINE == "paddle"`: calls `PaddleWorkerAdapter.run_ocr(image_bytes, suffix=".png", lang="ar", timeout_s=45)` (`paddle_worker_adapter.py:67`), passing **raw `image_bytes`** (not `rgb_arr`) to the persistent Python 3.12 `paddle_worker.py --serve` subprocess. Applies `normalize_paddle_arabic_visual_order` (`paddle_worker_adapter.py:29`) and `m_rev` RTL comma-number fix (`ocr_engine.py:1416`).
   - **Silent fallback (`:1458-1463`):** Any `Exception` from `PaddleWorkerAdapter` falls back to `cls._run_easyocr(rgb_arr)` with `engine_used="easyocr(fallback)"`.
   - Else if `prefer_tesseract and deps["tesseract"]`: `_run_tesseract` (`:1464`).
   - Else if `deps["easyocr"]`: `_run_easyocr` (`:1467`) — crops blank margins (`crop_blank_margins`, `ocr_patches.py:274`), runs `reader.readtext(..., canvas_size=2400, mag_ratio=1.0, width_ths=0.55, ycenter_ths=0.25, height_ths=0.35)` (`:1554`), and optionally `refine_numeric_results` (disabled here via `run_refine=False` at `:590`).
9. **Header, Amount/Date & Table Parsing (`_parse_invoice_text`, `ocr_engine.py:1714-2357`):**
   - Normalizes numerals (`EASTERN_TO_WESTERN_DIGITS`, `ocr_engine.py:36`) and Arabic labels (`_ARABIC_LABEL_REPLACEMENTS`, `:133-195`).
   - Extracts header fields via regex (`supplier_code`, `po_ref`, `order_number`, `supply_date`, `print_date`, `print_time`, `seller_name`, `buyer_name`, `employee_name`, `whatsapp`, `total_amount`, `tax_amount`, `previous_account_balance`, `current_account_balance`, `currency`).
   - **Table parser selection (`:2311-2314`, `:2459`):** Calls `_parse_table_from_tokens(tokens)`. Since `OCR_TABLE_PARSER == "legacy"` (`config.py:79`), the `"new"` branch (`table_understanding.extract_table_rows`, `:2459-2621`) is **skipped** and the legacy band/column-header parser (`:2623-2964`) runs; if it returns `[]`, falls back to `_parse_table_lines` (`:2966`).
10. **Pass 1 Validation, Barcode & Pass 2 Rereads (`ocr_engine.py:605-670`):**
    - `apply_validation` (`invoice_validator.py:363`) checks line arithmetic (`LINE_TOL = 0.50`), grand total recipes, balance consistency, format regexes, and computes weakest-link `overall_confidence` and `needs_review`.
    - `decode_invoice_barcode` (`ocr_patches.py:359`) runs `zxingcpp.read_barcodes` then `pyzbar.decode` on full image and bottom-half crops (1x/2x/3x). Uses raw `file_bytes` when `engine_used.startswith("paddle")`.
    - If `needs_targeted` (`:638-651`) and `deps.get("easyocr")`, sets `ocr_pass = "heavy"` and runs `_apply_targeted_rereads` (`:940-1267`) using **EasyOCR** `batched_recognize_crops` (`ocr_patches.py:411`).
    - Cross-checks `barcode_value` vs `order_number` (`:662-669`).
11. **Persistence & Master-Data Matching (`document_intake_service.py:459-565`):**
    - Maps `ExtractedInvoiceData` to `InvoiceDocument` and `InvoiceDocumentLine` rows (hardcoding `supplier_id="NAVIGEN_PHARM"`).
    - Runs `DocumentValidationService.validate_and_match` (`document_validation_service.py:39`), which performs fuzzy matching against `Distributor` / `DistributorWarehouse` / `HCO` (`92%` auto, `75%` suggest), `User` (`85%`), and `Product` (`92%` auto + numeric token equality + `5%` margin, `75%` suggest), plus duplicate document/order checks and a **second** arithmetic validation (`0.05` / `0.10` tolerances).
    - Merges `validation_errors` and `validation_warnings`, sets `doc.status = "needs_review"`, commits, and logs `"extracted"`.
12. **Review, Correction & Draft-Invoice Guards:**
    - Frontend `OcrDocumentReviewDrawer.tsx` displays extracted header/lines, `reprocessPaddleTest` (disabled while `PADDLE_TEST_ENABLED=False`), `reprocessHybrid` (enabled when `OCR_EXTERNAL_ENABLED=True` & `GEMINI_ENABLED=True`), and calls `POST /api/v1/ocr/documents/{id}/review` (`ocr_documents.py:196`) with `approve`, `reject`, `correct`, or `retry`.
    - `correct` (`document_intake_service.py:667, 728-1031`) logs field-level diffs, marks lines `is_manually_corrected=True`, and re-runs both `apply_validation` and `DocumentValidationService.validate_and_match`.
    - `approve` (`:607-647`) requires `status in ["needs_review", "extracted"]`, `total_amount is not None`, empty `validation_errors`, complete line qty/price/total, and resolved `distributor_id`.
    - `create_draft_invoice_from_document` (`:1036-1214`) requires `status == "approved"`, no existing `created_draft_invoice_id`, `totals_reconciled` not False and no `validation_errors` (unless `all_lines_corrected`), valid line qty/price and `matched_product_id` (unless `ln.is_manually_corrected`), resolved `distributor_id`, and no duplicate non-voided `Invoice` for `order_number`.

---

## 3. Stage Outputs on Real Runs

Executed via `OCREngine._process_image` and `OCREngine.extract_document` (cold `bypass_cache=True` and warm `bypass_cache=False`) on `2026-12-12`:

### 3.1 Preprocessing & Image Integrity

| Fixture | Decoded Size / Mode | Preprocessed Shape | `pre_ms` | `skew_angle` | `low_resolution` | `clahe_skipped` | Visual Inspection |
|---|---|---|---|---|---|---|---|
| `real_invoice_28731.jpeg` | `1280x626` RGB (47,901 B) | `(1173, 2400, 3)` | `239 ms` | `0.51°` | `True` | `False` (denoised, deskewed, CLAHE) | **Intact:** crisp Arabic/English text, table borders, and barcode clearly legible |
| `A_L2_1280px_q75.jpg` | `1280x541` RGB (81,314 B) | `(1014, 2400, 3)` | `145 ms` | `0.0°` | `True` | `True` | **Intact:** clean synthetic layout, all cells and barcode sharp |

### 3.2 Stage Outputs Comparison (`local` EasyOCR vs. `paddle` PaddleOCR 2.9.1)

| Metric / Stage | `28731` (`local`) | `28731` (`paddle`) | `A_L2_1280px_q75` (`local`) | `A_L2_1280px_q75` (`paddle`) |
|---|---|---|---|---|
| **`engine_used`** | `easyocr` | `paddleocr-2.9.1` | `easyocr` | `paddleocr-2.9.1` |
| **Tokens / Mean Conf** | `63` / `69.59%` | `69` / `87.50%` | `75` / `80.17%` | `83` / `89.00%` |
| **Table Header Band** | Band #4 (`y=507.3`), 7 cols | Band #3 (`y=268.2`), 7 cols | Band #5 (`y=419.7`), 8 cols | Band #5 (`y=237.3`), 7 cols |
| **OCR Pass** | `heavy` | `heavy` | `heavy` | `heavy` |
| **`order_number` / `barcode`** | `28731` / `28731` | `28731` / `28731` | `51204` / `51204` | `51204` (from barcode) / `51204` |
| **`supplier_code`** | `7782` | `82` (truncated) | `330` (missing `1`) | `None` |
| **`supply_date` / `print_time`** | `2026-11-08` / `16:24:59` | `2026-11-08` / `04:24:59` | `2026-11-15` / `11:42:07` | `2026-11-15` / `None` |
| **`customer_name`** | `مخزن براند مابر وشروق لتجارة وتوذيع الأدوية` | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | `None` | `None` |
| **`employee_name`** | `د/شيرين على` | `د/شيرين على` | `أ/منى حسن` | `امنى حسن` |
| **`total_amount` / `tax_amount`** | `10800.00` / `0.04` | `10800.00` / `4.00` | `4631.40` / `None` | `4631.40` / `None` |
| **`previous_balance` / `current_balance`** | `25972.75` / `46773.75` | `None` / `46773.75` | `2350.25` / `16981.65` | `25.00` / `1981.65` |
| **Parsed Lines** | 1 line: qty=`40`, price=`360.00`, disc=`25.00%`, tot=`10800.00`, batch=`2602`, exp=`2028-09-01`, loc=`0-34-3` | 1 line: qty=`40`, price=`360.00`, disc=`0.00 (none)`, tot=`10800.00`, batch=`602`, exp=`2028-09-01`, loc=`D-34-3` | L1: `25`, `180.00`, `20%`, `3600.00`, `2611`, `2028-05-01`, `8-12-4`; L2: `12`, `95.50`, `10%`, `1031.40`, `3305`, `2028-03-01`, `C-07-1` | L1: `25`, `10.00`, `0.00`, `3600.00`, batch=`01/05/202`, exp=`None`, loc=`-12-4`; L2: qty=`None`, `95.50`, `0.00`, `1031.00`, batch=`01/03/202`, exp=`None`, loc=`C-07-1` |
| **`totals_reconciled` / `balance_reconciled`** | `True` / `False` | `False` / `None` | `True` / `False` | `False` / `False` |
| **Validation Errors** | `[]` | `['line 1: qty*price = 14400.00, discount = 0.00...']` | `[]` | `['line 1: qty*price = 250.00...', 'line 2: missing quantity']` |
| **Overall Conf / `needs_review`** | `69.73%` / `True` | `64.86%` / `True` | `82.00%` / `True` | `30.00%` / `True` |
| **Cold Timings (`ocr` / `parse` / `total`)** | `50,361` / `5,013` / `55,410 ms` | `2,707` / `4,178` / `6,938 ms` | `54,463` / `3,801` / `58,312 ms` | `3,806` / `2,572` / `6,448 ms` |
| **Warm Timing / Cache Hit** | `0 ms` / `True` | `0 ms` / `True` | `1 ms` / `True` | `0 ms` / `True` |

### 3.3 First 10 Tokens Sample (Full 30-Token Lists Recorded in Inspection Scratch)

- **`28731` / `local` (63 tokens):** `#1` `conf=57.68 bbox=[202,144,610,220] 'وشروق لتجارة وتوذيع الأدوية'`, `#2` `47.45 [681,169,843,211] 'مخزن براند'`, `#6` `93.04 [1752,155,1894,203] '28731'`, `#7` `54.08 [2012,154,2232,208] 'رفم الفاتورة'`, `#15` `99.96 [188,254,459,328] '08/11/2026'`, `#19` `99.83 [1833,292,1933,334] '7782'`.
- **`28731` / `paddle` (69 tokens):** `#1` `90.97 [108,71,165,107] 'الأدوية'`, `#11` `81.75 [940,87,1009,111] '28731'`, `#12` `87.52 [1063,86,1153,113] ':الفاتورة'`, `#20` `99.02 [889,120,1015,151] 'شركة نافيجين'`, `#26` `53.93 [981,158,1031,183] '82'` (missed `77`).
- **`A_L2_1280px_q75` / `local` (75 tokens):** `#1` `99.99 [513,55,647,95] '51204'`, `#3` `99.97 [1901,82,2144,131] '15/11/2026'`, `#4` `69.13 [476,116,708,166] 'شركة المثال'`, `#10` `99.98 [567,177,667,217] '3310'`.
- **`A_L2_1280px_q75` / `paddle` (83 tokens):** `#1` `75.25 [292,46,360,66] '1204'` (missed leading `5`), `#4` `81.22 [1036,62,1156,81] '15/11/2026'`, `#16` `89.39 [320,111,372,130] '3310'`.

---

## 4. Health & Accuracy Snapshot vs. Ground Truth & Last Reports

### 4.1 Real Invoice `28731` vs. `fixtures/real_invoice_28731.json`

| Metric | Ground Truth | `local` (Today) | `local` (Last Report `real_invoice_28731_local.md`) | `paddle` (Today) | `paddle` (Last Report `real_invoice_28731_paddle.md`) |
|---|---|---|---|---|---|
| Lines | `1` | `1/1` | `1/1` | `1/1` | `1/1` |
| Qty / Price / Total | `40` / `360` / `10800` | `PASS` / `PASS` / `PASS` | `PASS` / `PASS` / `PASS` | `PASS` / `PASS` / `PASS` | `PASS` / `PASS` / `PASS` |
| Discount | `25%` | `PASS (25.00%)` | `PASS (25.00%)` | **`FAIL (0.00 / none)`** | `PASS (25.00%)` |
| Batch / Expiry / Loc | `2602` / `2028-09-01` / `D-34-3` | `PASS` / `PASS` / `FAIL (0-34-3)` | `PASS` / `PASS` / `FAIL (0-34-3)` | `FAIL (602)` / `PASS` / `PASS` | `FAIL (602)` / `PASS` / `PASS` |
| Invoice # vs Barcode | `28731` == `28731` | `PASS` | `PASS` | `PASS` | `PASS` |
| `previous_balance` | `35973.75` | **`FAIL (25972.75)`** | `PASS (35973.75)` | **`FAIL (None)`** | `FAIL (35973175.00)` |
| `needs_review` | `False` (GT) | **`True`** | `False` | `True` | `True` |
| Shifted / Wrong-Unflagged | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` |
| Latency (cold) | — | `55.41s` | `64.63s` | `6.94s` | `57.37s` (cold worker) |

**Why today differs from the last reports:**
1. **`paddle` on `28731`:** `real_invoice_28731_paddle.md` was generated with cold worker startup (`57.37s`) and captured `discount=25%` and `previous_balance=35973175.00`; today's run used the warm worker (`6.94s`) and missed the `25` discount cell and `previous_balance`, dropping `totals_reconciled` to `False`.
2. **`local` on `28731`:** `real_invoice_28731_local.md` reported `overall_confidence=78.48, needs_review=False, previous_balance=35973.75, tax_amount=5.55`, whereas today's run produced `overall_confidence=69.73, needs_review=True, previous_balance=25972.75, tax_amount=0.04` (EasyOCR reread/crop variation + `low_resolution` cap).

### 4.2 Synthetic Fixtures (`synthetic_baseline.json`, legacy parser) + `A_L2_1280px_q75`

From `backend/ocr_evaluation/synthetic_baseline.json` (7 synthetic fixtures, `OCR_TABLE_PARSER='legacy'`):
- **`local` (EasyOCR):** `66.1s–68.8s` (Arabic) / `57.7s` (English). Line count `100%` (7/7), qty `100%` (15/15), price `86.7%` (13/15), discount `86.7%` (13/15), batch `93.3%` (14/15), expiry `86.7%` (13/15), location `60%` (9/15), line_total `86.7%` (13/15), shifted cells `2` (on `A_phone_photo_rotated`), wrong-but-unflagged `0`.
- **`paddle` (PaddleOCR 2.9.1):** `4.2s–5.8s`. Line count `100%` (7/7), qty `40%` (6/15), price `46.7%` (7/15), discount `53.3%` (8/15), batch `33.3%` (5/15), expiry `33.3%` (5/15), location `66.7%` (10/15), line_total `66.7%` (10/15), shifted cells `2` (on `B_new_layout_vat_amount_discount`), wrong-but-unflagged `0`.
- **`A_L2_1280px_q75` difference today:** In `synthetic_baseline.json`, `paddle` had `ocr_invoice_number=None` because `run_synthetic_eval.py` bypassed `extract_document`'s barcode fallback; today `extract_document` recovered `order_number="51204"` via `zxing-cpp` barcode decode.

---

## 5. Silent-Failure Scan

1. **Silent Engine Fallback (`ocr_engine.py:1458-1463`):** If `OCR_ENGINE == "paddle"` and `PaddleWorkerAdapter.run_ocr` raises *any* exception, it logs a warning and silently falls back to EasyOCR (`engine_used="easyocr(fallback)"`). Meanwhile `check_dependencies("paddle")` (`:439-484`) never checks whether the Python 3.12 Paddle worker exists.
2. **Stale In-Memory Cache (`ocr_patches.py:136-161`):** `OCR_CACHE` key is `f"{engine}:{sha256(file_bytes)}"` — it omits `OCR_TABLE_PARSER`, `OCR_MAX_SIDE`, `OCR_LANGUAGES`, and `OCR_PDF_DPI`. Changing `OCR_TABLE_PARSER` from `legacy` to `new` serves stale cached parses.
3. **Broad `except Exception` Swallowing Errors:**
   - `ocr_engine.py:1266` (`_apply_targeted_rereads`), `:633` (`decode_invoice_barcode`), `:1568` (`refine_numeric_results`), `:344` (`exif_transpose`), `:423` (`_estimate_skew_angle` -> `0.0`).
   - `ocr_patches.py:109, 261, 389, 403, 468` (swallows `reader.recognize` and barcode errors).
   - `invoice_validator.py:39, 139`.
4. **Default Values Masking Missing Data:**
   - `document_intake_service.py:1133-1137, 1174-1179`: `create_draft_invoice_from_document` defaults missing `quantity` -> `1.0000` and `unit_price`/`discount`/`tax` -> `0.00` (reachable if `is_manually_corrected=True` bypasses the guard at `:1077`).
   - `ocr_engine.py:2296`: `currency` defaults to `"EGP"` even with zero currency evidence.
5. **Silent Text/Digit Rewrites:**
   - `paddle_worker_adapter.py:29-36`: `normalize_paddle_arabic_visual_order` reverses pure Arabic runs (`[::-1]`), which can corrupt tokens when PaddleOCR emits logical-order or split tokens (`"كلالسيفيت"`, `":الفاتورة"`).
   - `ocr_engine.py:66`: `[Oo]` adjacent to digits rewritten to `0` in `_canonical_amount_str`.
   - `ocr_engine.py:1416-1418`: `m_rev` rewrites `"800.00,10"` -> `"10,800.00"`.
6. **Dual / Conflicting Code Paths & Leftover Flags:**
   - **Two validators with different tolerances:** `invoice_validator.py` (`LINE_TOL=0.50`, `max(1.00, 0.2%)`) vs. `document_validation_service.py` (`0.05` line diff, `0.10` total diff).
   - **Two table parsers:** `OCR_TABLE_PARSER='legacy'` (`ocr_engine.py:2623`) is active while `table_understanding.py` (`702` lines) is gated behind `'new'`.
   - **External AI enabled in `.env`:** `OCR_EXTERNAL_ENABLED=true` and `GEMINI_ENABLED=true` with a live `GEMINI_API_KEY` in `backend/.env` (exposes `/reprocess-hybrid`), contradicting `PHASE_6_REPORT.md`.
   - **Duplicate `paddle_worker.py --serve` processes:** Both PID `16352` and PID `20892` are running simultaneously.
7. **Tests Passing Without Real OCR:** `test_phase2k_ocr.py`, `test_ocr_safety_and_routing.py`, `test_hybrid_ocr_endpoint.py`, and `test_hybrid_ocr_reconciliation.py` mock `OCREngine.extract_document` or `httpx.Client` (only `test_real_invoice_28731.py` and `test_ocr_local_accuracy.py` exercise real OCR).

---

## 6. Prioritized Known-Issues List

### Critical / High Priority
1. **[HIGH] Production default `OCR_ENGINE='paddle'` has low numeric/table accuracy on real & synthetic invoices (`config.py:78`)**  
   - *Verified:* On `28731`, `paddle` missed discount (`0.00` vs `25%`), `supplier_code` (`82` vs `7782`), `batch_number` (`602` vs `2602`), and `previous_balance` (`None`). On `A_L2_1280px_q75`, `paddle` got `unit_price=10.00` (vs `180.00`), missed L2 qty, and wrote truncated expiry `01/05/202` into `batch_number` (overall conf `30.0%`). Across 7 synthetic fixtures, `paddle` qty accuracy is `40%` (6/15) vs `local` `100%` (15/15).
2. **[HIGH] `OCR_TABLE_PARSER='legacy'` is active, leaving Addendum fixes in `table_understanding.py` unused (`config.py:79`, `ocr_engine.py:2459`)**  
   - *Verified:* Legacy parser wrote `01/05/202` into `batch_number` on `A_L2_1280px_q75` (`paddle`), whereas `ocr_engine.py:2557` (`new` parser) explicitly blocks truncated dates from becoming `batch_number`.
3. **[HIGH] `PaddleWorkerAdapter` receives raw `image_bytes` while `ImagePreprocessor` still runs and Pass 2 rereads run EasyOCR (`ocr_engine.py:1389, 1400, 654`)**  
   - *Verified:* Every `paddle` request pays preprocessing cost for `rgb_arr` (unused by Paddle) and then falls back to EasyOCR for Pass 2 `_apply_targeted_rereads`.

### Medium Priority
4. **[MEDIUM] `OCR_CACHE` key omits parser/preprocessing settings (`ocr_patches.py:160`)**  
   - *Verified:* Key is `f"{engine}:{sha256}"`; toggling `OCR_TABLE_PARSER` or `OCR_MAX_SIDE` serves stale results.
5. **[MEDIUM] Two competing validators with mismatched tolerances (`invoice_validator.py` vs `document_validation_service.py`)**  
   - *Verified:* `0.50`/`1.00` vs `0.05`/`0.10` tolerances can produce conflicting reconciliation verdicts.
6. **[MEDIUM] `backend/.env` enables `OCR_EXTERNAL_ENABLED=true` & `GEMINI_ENABLED=true` with a plaintext API key, and two `paddle_worker.py` processes are running**  
   - *Verified:* `backend/.env` lines 14–17; `Win32_Process` PIDs `16352` and `20892`.

### Low Priority
7. **[LOW] `local` EasyOCR latency is ~55–69s per uncached image on CPU (`4`–`8` threads), and `tesseract` is not installed**  
   - *Verified:* `55.41s` on `28731`, `58.31s` on `A_L2_1280px_q75`.
8. **[LOW] `invoice_validator.py` starts with UTF-8 BOM (`U+FEFF`)**  
   - *Verified:* `ast.parse` failed without `utf-8-sig`.

### What Is Working Well (Verified)
- **Zero wrong-but-unflagged invoices:** Both `local` and `paddle` flagged every arithmetically inconsistent or low-confidence invoice (`needs_review=True`, `wrong_but_unflagged=0` across `28731`, `A_L2_1280px_q75`, and all 7 synthetic fixtures).
- **Local barcode cross-check (`zxing-cpp`):** Decoded `28731` and `51204` accurately on both images, recovering `order_number` even when `paddle` misread `51204` as `1204`.
- **Safety & financial isolation:** `status` always routes to `"needs_review"` (no auto-approve), `approve` and `create_draft_invoice_from_document` enforce strict guards, and warm cache hits return in `0–1 ms`.

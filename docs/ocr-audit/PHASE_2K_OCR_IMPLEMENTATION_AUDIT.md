# Navigen — Phase 2K OCR Implementation Audit (Read-Only)

**Audit Date:** 2026-12-09  
**Target Repository:** `D:\CRM-V3`  
**Scope:** Read-only code, schema, migration, test, frontend, and Telegram integration audit of Phase 2K OCR Invoice Automation.  
**Constraints Respected:** No existing files were modified; no migrations were created or applied; no database writes were performed against `navigen_db`; no packages were installed; no secrets or credentials are exposed.

---

## 1. Executive Verdict

**Overall Status:** **PARTIALLY IMPLEMENTED** (Backend core & DB schema are substantially built; runtime OCR execution, product-matching UI, and Telegram bot deployment have critical gaps).

- **What works in code:** Secure file upload validation (extension + MIME + magic bytes + filename sanitization), SHA-256 hashing, private disk storage (`backend/uploads/invoices/YYYYMMDD/`), `InvoiceDocument` / `InvoiceDocumentLine` / `OCRProcessingJob` / `InvoiceDocumentReviewLog` / `TelegramAccountLink` SQLAlchemy models and Alembic migrations (`m1a2b3c4d5e6` head), human review/correction/approval/rejection workflows with audit logging, strict financial isolation (approval never auto-creates `Invoice`, `CashReceipt`, or `StockMovement`), explicit Draft Invoice conversion, and a real API-backed OCR Inbox + Review Drawer in `InvoicesSellInPage`.
- **What is incomplete, disconnected, or unverified at runtime:**
  1. **OCR Engine Runtime Gaps:** Default `OCR_ENGINE="invoice_ocr"` relies on external Vision LLMs (`OCR_BACKEND="groq"` default) and is **disabled by default** (`OCR_EXTERNAL_ENABLED=False`). `google-genai` and `anthropic` SDKs are **not installed**, and the `tesseract` system binary is **not installed** on the host (only `pytesseract 0.3.13` Python wrapper is installed).
  2. **Validation Bypass on Default Engine:** When `OCR_ENGINE="invoice_ocr"`, `DocumentIntakeService.process_ocr_job()` does **not** invoke `DocumentValidationService.validate_and_match()`, skipping duplicate `file_hash` detection, duplicate `invoice_number` detection, and `InvoiceDocumentLine` math reconciliation.
  3. **Payload Size Mismatch:** `RequestBodyLimitMiddleware` enforces a global **5 MB** limit (`MAX_REQUEST_BODY_BYTES`), blocking files between 5 MB and the 20 MB limit advertised in `DocumentIntakeService` and `OcrUploadModal`.
  4. **Database & Integration Tests Not Executed Live:** PostgreSQL (`127.0.0.1:5432`) was unreachable from the read-only sandbox (`Permission denied`), so only the 5 pure-unit tests in `tests/test_invoice_ocr_pipeline.py` (`--noconftest`) were executed and verified (`5 passed`). All 31 tests in `tests/test_phase2k_ocr.py` and the 5 DB/API tests in `tests/test_invoice_ocr_pipeline.py` mock OCR extraction and were not run live.
  5. **Frontend & Telegram Gaps:** `OcrDocumentReviewDrawer` lacks a product-matching selector UI and uses raw UUID text inputs for Draft Invoice conversion; `UploadInvoiceModal` (used in `App.tsx`) still writes to the client-side mock `addInvoice()` store; Telegram has a webhook endpoint and linking service, but no standalone bot entrypoint, no polling, no offline sync, and accepts unauthenticated webhook requests if `TELEGRAM_WEBHOOK_SECRET` is unset.

---

## 2. Full Invoice Workflow Verification (Step-by-Step)

| Step | Operation | Source File & Function | Status | Connected to Previous Step? | Test Evidence & Gaps |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Upload invoice image or PDF | `backend/app/api/v1/ocr_documents.py` → `upload_invoice_document()` (`POST /api/v1/ocr/upload`) | **IMPLEMENTED BUT NOT VERIFIED** | Yes (entry point) | Tested via `TestClient` in `test_invoice_ocr_pipeline.py::test_10` (mocked extractor). Blocked at >5 MB by `RequestBodyLimitMiddleware`. |
| 2 | Validate file type, size, content | `backend/app/services/document_intake_service.py` → `DocumentIntakeService.validate_file()` | **IMPLEMENTED BUT NOT VERIFIED** | Yes (called by `save_uploaded_document`) | Checks non-empty, `<= 20 MB`, extension (`.pdf`, `.jpg`, `.jpeg`, `.png`), MIME, magic bytes (`%PDF`, `\xff\xd8\xff`, `\x89PNG\r\n\x1a\n`), and sanitizes filename. Covered by `test_phase2k_ocr.py::test_05–09` (not run live). |
| 3 | Store original file securely | `backend/app/services/document_intake_service.py` → `DocumentIntakeService.save_uploaded_document()` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Writes `{uuid}_{safe_name}` to `backend/uploads/invoices/YYYYMMDD/` outside public web root. Verified in `backend/uploads/invoices/`. |
| 4 | Calculate SHA-256 & detect duplicates | `document_intake_service.py` (`hashlib.sha256`), `document_validation_service.py` → `validate_and_match()` | **PARTIALLY IMPLEMENTED** | Partially | Hash is always computed and stored (`file_hash`). Duplicate check runs in `DocumentValidationService` (adds warning, non-blocking), **but is skipped when `OCR_ENGINE == "invoice_ocr"`**. |
| 5 | Create `InvoiceDocument` record | `document_intake_service.py` → `save_uploaded_document()` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Creates `InvoiceDocument` + `"uploaded"` `InvoiceDocumentReviewLog` and commits. |
| 6 | Queue OCR processing job | `document_intake_service.py` → `save_uploaded_document()` & `process_ocr_job_background()` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Uses FastAPI `BackgroundTasks` when `background_tasks` is passed, or runs synchronously otherwise. Startup recovery in `main.py` → `recover_interrupted_jobs()`. |
| 7 | Execute actual OCR engine | `document_intake_service.py` → `process_ocr_job()`; `invoice_ocr/extractor.py` → `extract()`; `ocr_engine.py` → `OCREngine.extract_document()` | **PARTIALLY IMPLEMENTED** | Yes | Two paths: `invoice_ocr` (external VLM, disabled by default via `OCR_EXTERNAL_ENABLED=False`) and `tesseract` (falls back to Groq if `GROQ_API_KEY` set; `tesseract` binary missing on host). |
| 8 | Extract invoice header fields | `invoice_ocr/extractor.py` + `normalize.py`; `ocr_engine.py` → `_parse_invoice_text()` | **PARTIALLY IMPLEMENTED** | Yes | `invoice_ocr` extracts `order_number`, `supplier_name`, `supply_date`, `order_total`, `tax`, balances, `barcode_number`. `tesseract` uses regex for invoice #, dates, seller/buyer, tax ID, totals, currency. |
| 9 | Extract line items, qty, price, discount, tax | `invoice_ocr/normalize.py` + `invoice_schema.py::resolve_discount()`; `ocr_engine.py::_parse_table_lines()` | **PARTIALLY IMPLEMENTED** | Yes | `invoice_ocr` handles `quantity` + `bonus_quantity` (`"1+15"`), `batch_expiry`, `discount_kind` (`percent`/`amount`), `line_total` (no per-line tax). `tesseract` regex expects `desc qty price total` only (no per-line discount/tax). |
| 10 | Match extracted products against catalog | `document_intake_service.py` (lines 293–305) via `rapidfuzz`; `document_validation_service.py::_match_products()` via `difflib` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | `invoice_ocr` path matches against all `Product` rows using `normalize_arabic` + `rapidfuzz.fuzz.token_sort_ratio` (`>= 75.0`). `tesseract` path matches active `Product` rows by `code` or `difflib` (`>= 0.65`). |
| 11 | Calculate field & overall confidence | `ocr_engine.py` → `_parse_invoice_text()`; `document_intake_service.py` (line 266, 320) | **PARTIALLY IMPLEMENTED** | Yes (tesseract only) | `tesseract` path sets heuristic confidences (70–95) and averages them. **`invoice_ocr` path sets `overall_confidence = None` and `line_confidence = None`.** |
| 12 | Validate extracted totals & discrepancies | `invoice_ocr/invoice_schema.py::validate()`; `document_validation_service.py::validate_and_match()` | **PARTIALLY IMPLEMENTED** | Yes | `invoice_ocr` checks missing fields, `discount_kind`, expiry <= supply date, item count, line sum vs `order_total` (`TOLERANCE = 0.5`), balance reconciliation. `DocumentValidationService` checks `0.05` line tolerance and `0.10` header tolerance (not called in `invoice_ocr` path). |
| 13 | Present extracted data for human review | `ocr_documents.py` (`GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/file`) & `OcrDocumentReviewDrawer.tsx` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Backend returns `InvoiceDocumentDetailResponse` with lines, jobs, logs, and serves original file. |
| 14 | Save manual corrections & review logs | `document_intake_service.py::review_document(..., action="correct")` & `_apply_corrections()` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Updates header & line fields, sets `is_manually_corrected=True`, logs per-field `previous_value` → `new_value` in `InvoiceDocumentReviewLog`, re-runs `DocumentValidationService.validate_and_match()`. |
| 15 | Approve or reject document | `document_intake_service.py::review_document(..., action="approve"\|"reject")` | **IMPLEMENTED BUT NOT VERIFIED** | Yes | Role-gated (`admin`, `business_unit_manager`, `first_line_manager`, `bum`, `flm`). Reject requires non-empty `rejection_reason`. |
| 16 | Create Draft Invoice via authorized workflow | `ocr_documents.py::convert_document_to_draft_invoice()` → `DocumentIntakeService.create_draft_invoice_from_document()` | **PARTIALLY IMPLEMENTED** | Yes | Requires `doc.status == "approved"`, prevents double conversion, creates `Invoice(status="draft")`. **Gap:** Bypasses `InvoiceService.create_draft()`, creates no `InvoiceLine` or `InvoiceDeliveryAllocation` rows, and lacks `_check_document_scoping()` in the router. |
| 17 | Verify approval & financial posting remain separate | `document_intake_service.py` (`review_document` vs `create_draft_invoice_from_document`) | **IMPLEMENTED BUT NOT VERIFIED** | Yes | `approve` only updates `InvoiceDocument.status = "approved"`. Draft creation always sets `status="draft"`. Issuing (`InvoiceService.issue_invoice`) is a separate endpoint. Verified in `test_phase2k_ocr.py::test_20–22` (not run live). |

---

## 3. OCR Engine Verification

- **Configured Engines (`backend/app/core/config.py`):**
  - `OCR_ENGINE` defaults to `"invoice_ocr"` (options: `"invoice_ocr"`, `"tesseract"`).
  - `OCR_BACKEND` defaults to `"groq"` (options: `"groq"`, `"gemini"`, `"claude"`).
  - `OCR_EXTERNAL_ENABLED` defaults to `False` (privacy gate blocking external API calls unless explicitly enabled).
- **Installed Packages (`D:\CRM-V3\backend\.venv`):**
  - `pypdf 7.2.0` (installed)
  - `pypdfium2 5.15.2` (installed)
  - `pillow 13.0.0` (installed)
  - `pytesseract 0.3.13` (installed, **but `tesseract` system binary is NOT installed** in `PATH` or `C:\Program Files\Tesseract-OCR\`)
  - `rapidfuzz 3.14.7` (installed)
  - `groq 1.7.0` (installed)
  - `google-genai`: **NOT installed** (`OCR_BACKEND="gemini"` will fail with `ModuleNotFoundError`)
  - `anthropic`: **NOT installed** (`OCR_BACKEND="claude"` will fail with `ModuleNotFoundError`)
- **PDF Text & Scanned PDF Support:**
  - `OCREngine` (`ocr_engine.py`): Uses `pypdf.PdfReader` to extract embedded text; if empty, `_ocr_from_pdf_stream()` extracts embedded `page.images` and passes them to `_ocr_from_image()`. Does **not** rasterize full PDF pages if text is vector-drawn without embedded images.
  - `invoice_ocr/extractor.py`: Converts PDFs up to `MAX_PAGES = 5` into PNG images at `scale=2` via `pypdfium2.PdfDocument` for Groq; passes raw PDF bytes to Gemini/Claude.
- **Image Preprocessing:**
  - `OCREngine` (`ImagePreprocessor.preprocess_image()`): EXIF transpose, grayscale (`"L"`), contrast `1.8x`, sharpness `1.5x`, LANCZOS upscale to min 1500px width.
  - `invoice_ocr/extractor.py` (`shrink()`): Downscales images `> 3.5 MB` to max `2400x2400` JPEG (quality 90).
- **Multi-page Handling:**
  - `OCREngine` processes all pages of a PDF (`page_count = len(reader.pages)`).
  - `invoice_ocr/extractor.py` caps Groq PDF rendering at `MAX_PAGES = 5`.
- **Arabic & English Support:**
  - `normalize_text_numerals()` (`ocr_engine.py`) and `clean()` (`invoice_ocr/normalize.py`) translate Eastern Arabic/Persian digits (`٠-٩`, `۰-۹`) and decimal/thousands separators (`٫`, `٬`).
  - `invoice_ocr/arabic.py` normalizes Arabic alef/ya/ta-marbuta/diacritics for `rapidfuzz` matching.
  - `OCREngine` requests `lang="ara+eng"` from Tesseract (unusable until Tesseract + `ara` traineddata are installed).
- **Error Handling & Retry:**
  - `process_ocr_job()` catches exceptions, sets `doc.status = "failed"`, `job.job_status = "failed"`, and records `error_message` + `execution_time_ms`.
  - `review_document(..., action="retry")` resets status to `"queued"` and re-runs `process_ocr_job()`.
  - `recover_interrupted_jobs()` marks `pending`/`running` jobs older than `2 * OCR_TIMEOUT_SECONDS` (90s) as `"interrupted"` and documents as `"failed"` on FastAPI startup.
  - On `pytesseract` failure, `OCREngine._ocr_from_image()` falls back to `file_bytes.decode("utf-8", errors="ignore")`, which silently produces binary garbage for images instead of raising an error.
- **Confidence Scoring:**
  - Heuristic only (hardcoded 70–95% per regex match in `OCREngine`, hardcoded 90% in `_extract_with_groq()`, and `None` in `invoice_ocr` pipeline).

---

## 4. Invoice Accuracy & Financial Safety

- **Decimal Arithmetic:** Used consistently (`Decimal`, `.quantize(Decimal("0.01"))`) across `ocr_engine.py`, `invoice_ocr/normalize.py`, `invoice_ocr/invoice_schema.py`, `document_validation_service.py`, and `document_intake_service.py`.
- **Subtotal / Discount / Tax / Total Reconciliation:**
  - `DocumentValidationService.validate_and_match()` checks `expected_sub = qty * unit_price`, `expected_tot = expected_sub - discount + tax` (tolerance `0.05`), and `sum_lines` vs `document.total_amount` (tolerance `0.10`).
  - `invoice_ocr/invoice_schema.py::validate()` checks `resolve_discount()` (tolerance `0.5`), `sum(line_total)` vs `order_total` (or `+ tax`), and `previous_balance ± order_total` vs `current_balance`.
  - **Gap:** `invoice_ocr` path in `process_ocr_job()` does not call `DocumentValidationService.validate_and_match()`, and `invoice_ocr` does not populate `doc.subtotal` or `doc.discount_total` on `InvoiceDocument`.
- **Currency Handling:** Defaults to `"EGP"` in models and schemas; `OCREngine` detects `USD`, `EUR`, `SAR` via keyword search; `invoice_ocr/normalize.py` strips `ETB`/`Birr`/`ج.م` tokens.
- **Product Matching Confidence:** `rapidfuzz` threshold `75.0` (`OCR_PRODUCT_MATCH_THRESHOLD`) in `invoice_ocr` path; `difflib` threshold `0.65` in `DocumentValidationService`. Both store `match_confidence` on `InvoiceDocumentLine`.
- **Duplicate Prevention:**
  - `InvoiceDocument.file_hash` (SHA-256) and `extracted_invoice_number` are checked in `DocumentValidationService` (warnings only, non-blocking). **Skipped in `invoice_ocr` path.**
- **Financial Isolation Confirmed:**
  - `process_ocr_job()` and `review_document(..., action="approve")` **never** create `Invoice`, `CashReceipt`, or `StockMovement` records and **never** modify `StockBalance`.
  - `create_draft_invoice_from_document()` always creates `Invoice` with `status="draft"` and requires `doc.status == "approved"`.
  - **Accuracy Risk on Draft Conversion:** `create_draft_invoice_from_document()` creates an `Invoice` header with **no `InvoiceLine` rows** and **no `InvoiceDeliveryAllocation` rows**, and uses `doc.subtotal or Decimal("0.00")` (which is `0.00` for `invoice_ocr` documents).

---

## 5. Security & Authorization Findings

- **Upload Authentication & Role Permissions:**
  - `/ocr/upload`, `/ocr/documents`, `/ocr/documents/{id}`, `/ocr/documents/{id}/file`, `/ocr/documents/{id}/review`, `/ocr/telegram/generate-link-token` all require `get_current_user` and call `_check_ocr_access()`, which blocks `marketing_manager` (`403`).
  - `review_document()` restricts `approve`/`reject`/`correct`/`retry` to `admin`, `business_unit_manager`, `first_line_manager`, `bum`, `flm`.
  - `convert_document_to_draft_invoice()` restricts creation to `admin`, `business_unit_manager`, `first_line_manager`, `bum`, `flm`.
- **Authorization Scoping Gaps:**
  - `convert_document_to_draft_invoice()` (`ocr_documents.py:222`) does **not** call `_check_document_scoping(doc, current_user, db)` — a BUM/FLM in one business unit could convert an approved document from another business unit if they know its UUID.
  - `_check_document_scoping()` (`ocr_documents.py:75`) only blocks cross-BU access if **both** `submitter.business_unit` and `current_user.business_unit` are truthy; if either is `None`, access is permitted.
- **File Size & MIME Validation:**
  - `DocumentIntakeService.validate_file()` validates extension, MIME, magic bytes, and `20 MB` size.
  - **Conflict:** `RequestBodyLimitMiddleware` (`middleware.py:52`) rejects any request `> 5 MB` (`MAX_REQUEST_BODY_BYTES`) with HTTP 413 before reaching the upload handler.
- **Storage & Path Traversal:**
  - Files are stored in `backend/uploads/invoices/YYYYMMDD/{uuid}_{safe_filename}`, outside `public/`. `os.path.basename` + regex `[^A-Za-z0-9_.\-]` prevents path traversal.
- **Telegram Webhook Security Gap:**
  - `ocr_documents.py:276-278`: `if expected_secret and x_telegram_bot_api_secret_token != expected_secret:` — if `TELEGRAM_WEBHOOK_SECRET` environment variable is unset/empty, the webhook accepts **unauthenticated** POST requests from any caller.
- **Audit Logging:**
  - `InvoiceDocumentReviewLog` logs `uploaded`, `extracted`, `corrected` (with `field_name`, `previous_value`, `new_value`), `approved`, `rejected`, `retried`, and `draft_invoice_created`. Unlike `audit_logs` (protected by `e4a1b2c3d4e5`), `invoice_document_review_logs` has no DB-level immutability trigger.

---

## 6. Database & Migration Verification

- **Alembic Head:** `m1a2b3c4d5e6 (head)` (verified via `alembic.exe heads`).
- **OCR Migrations:**
  1. `backend/migrations/versions/k9e0f1g2h3i4_phase2k_ocr_telegram.py` (revises `j8d9e0f1g2h3`) creates all 5 tables: `invoice_documents`, `invoice_document_lines`, `ocr_processing_jobs`, `invoice_document_review_logs`, `telegram_account_links`, with matching foreign keys and indexes.
  2. `backend/migrations/versions/m1a2b3c4d5e6_add_ocr_discount_percent_and_extra_fields.py` (revises `k9e0f1g2h3i4`) adds `invoice_documents.extra_fields`, `invoice_document_lines.discount_percent`, `invoice_document_lines.extra_fields`, and alters `invoice_document_lines.discount` to `nullable=True`.
- **Model Consistency:** All columns, types, nullability, foreign keys, and indexes in `backend/app/models/ocr_document.py` match the two migrations.
- **Live DB Status:** `alembic current` could not be verified because TCP connections to `127.0.0.1:5432` are blocked in the read-only sandbox (`Permission denied`).

---

## 7. Frontend Integration

- **Connected Production UI (`src/ui/pages/invoices-sell-in/index.tsx` → `activeTab === 'ocr'`):**
  - `OcrDocumentInbox.tsx`: Lists real documents via `ocrApi.getDocuments()`, filters by status/source/search, polls while `queued`/`processing` (100s timeout), opens `OcrDocumentReviewDrawer` and `TelegramLinkModal`.
  - `OcrUploadModal.tsx`: Drag-and-drop / file picker for `.jpg`, `.jpeg`, `.png`, `.pdf` (20 MB client check), uploads via `ocrApi.uploadDocument()`.
  - `OcrDocumentReviewDrawer.tsx`: Displays confidence, validation errors/warnings, extra fields, original PDF/image preview (`ocrApi.getDocumentFileUrl()`), audit logs, inline header/line editing (`ocrApi.reviewDocument(..., 'correct')`), `approve`, `reject` (mandatory reason), `retry`, and `createDraftInvoice`.
  - `TelegramLinkModal.tsx`: Calls `ocrApi.generateTelegramLinkToken()` and displays `/link <TOKEN>` with copy button.
- **Frontend Gaps:**
  - **No Product Matching Selector:** `OcrDocumentReviewDrawer.tsx` displays `matched_product_name` as a read-only badge; reviewers cannot search or assign `matched_product_id` in the UI.
  - **Raw UUID Inputs for Draft Conversion:** `OcrDocumentReviewDrawer.tsx` requires manually typing `Distributor ID` and `Sell-in Order ID` UUIDs instead of searchable dropdowns.
  - **Legacy/Mock Modal Still Active:** `src/ui/App.tsx` renders `UploadInvoiceModal.tsx`, which uploads to `ocrApi.uploadDocument()` (with `mockOcrService.ts` fallback) and then saves into the client-side mock `addInvoice()` store instead of the backend Draft Invoice API.
  - `src/ui/pages/invoices/index.tsx` does not include the OCR Inbox tab (only `invoices-sell-in/index.tsx` does).

---

## 8. Telegram Status

**Status:** **PARTIALLY IMPLEMENTED**

- **Implemented:**
  - Webhook endpoint: `POST /api/v1/ocr/telegram/webhook` (`ocr_documents.py`).
  - Expiring single-use 32-char hex linking token (`15 min` TTL) via `TelegramAccountLink` (`telegram_service.py`).
  - Sender identity verification via `telegram_user_id` lookup (`is_verified == True` and `User.is_active == True`), rejecting unlinked users and `marketing_manager` role.
  - Photo & document download from Telegram Bot API (`httpx`) and ingestion via `DocumentIntakeService.save_uploaded_document(..., source="telegram", auto_process=True)`.
- **Missing / Incomplete:**
  - **No Bot Entrypoint or Polling:** No standalone bot runner or `getUpdates` polling loop; relies solely on an externally configured webhook.
  - **Webhook Secret Not Mandatory:** If `TELEGRAM_WEBHOOK_SECRET` is unset, webhook requests are accepted without signature verification.
  - **In-Memory Deduplication Only:** `_PROCESSED_UPDATES = set()` in `telegram_service.py` is process-local, unbounded, and lost on restart.
  - **No Offline Upload Synchronization:** No offline queue or sync mechanism exists.
  - **No Dedicated Telegram Webhook Tests:** `test_phase2k_ocr.py` tests token generation/linking/expiry (`test_26–29`), and `test_invoice_ocr_pipeline.py::test_07` tests `background_tasks` wiring, but `POST /api/v1/ocr/telegram/webhook` and `process_telegram_update()` have no automated tests.

---

## 9. Tests & Runtime Evidence

- **Test Files Inspected:**
  1. `backend/tests/test_phase2k_ocr.py` — **31 tests** (`test_01`–`test_31` in `TestPhase2KOCR`): covers regex parsing, file validation, duplicate warnings, mocked OCR extraction, review/approval/rejection/correction, financial isolation, draft invoice conversion, Telegram token lifecycle, product matching, and API RBAC. **All extraction tests mock `OCREngine.extract_document`.** Not run live due to DB requirement (`setUpClass` writes to `navigen_db`).
  2. `backend/tests/test_invoice_ocr_pipeline.py` — **10 tests** (`test_01`–`test_10` in `TestInvoiceOCRPipeline`):
     - **Executed in this audit (read-only, `--noconftest`):** `test_01` through `test_05` **PASSED** (`5 passed, 5 deselected in 8.68s`), proving numeral/currency parsing, `1+15` quantity/bonus splitting, batch/expiry splitting, Arabic normalization, and the `OCR_EXTERNAL_ENABLED=False` privacy gate.
     - `test_06`–`test_10` require `SessionLocal()` DB access and mock `OCREngine.extract_document` or `invoice_ocr.extractor.extract`; not run live.
- **End-to-End Real OCR Evidence:** **None.** Neither `pytesseract` nor Groq/Gemini/Claude vision extraction has been verified end-to-end in automated tests.

---

## 10. Exact Remaining Work for Production Readiness

1. **Choose & Provision Production OCR Runtime:**
   - Either install `tesseract` + `ara`/`eng` traineddata on the server and set `OCR_ENGINE=tesseract` (and remove the implicit `GROQ_API_KEY` hijack in `OCREngine.extract_document`), **or** enable `OCR_EXTERNAL_ENABLED=True` with a configured `GROQ_API_KEY` (or install `google-genai` / `anthropic` if those backends are desired).
2. **Unify Validation in `invoice_ocr` Path:**
   - Call `DocumentValidationService.validate_and_match()` (or equivalent) inside the `invoice_ocr` branch of `DocumentIntakeService.process_ocr_job()` so duplicate `file_hash` and duplicate `invoice_number` checks always run, and populate `doc.subtotal` / `doc.discount_total` / confidence metadata.
3. **Align Upload Size Limit:**
   - Exempt `/api/v1/ocr/upload` from the 5 MB `RequestBodyLimitMiddleware` (or raise `MAX_REQUEST_BODY_BYTES` / lower `MAX_FILE_SIZE_BYTES` to match).
4. **Fix Authorization & Draft Invoice Integrity:**
   - Add `_check_document_scoping(doc, current_user, db)` to `convert_document_to_draft_invoice()` and handle `None` `business_unit` safely.
   - Route `create_draft_invoice_from_document()` through `InvoiceService.create_draft()` (or create valid `InvoiceLine` rows and check `invoice_number` uniqueness/length `<= 50`).
5. **Harden Telegram Webhook:**
   - Fail closed (HTTP 503/401) when `TELEGRAM_WEBHOOK_SECRET` is not configured, and persist processed `update_id`s in Redis/DB instead of an in-memory `set()`.
   - Add automated tests for `POST /api/v1/ocr/telegram/webhook`.
6. **Complete Frontend Review & Remove Mock Path:**
   - Add product-matching selector and Distributor/Order dropdowns to `OcrDocumentReviewDrawer.tsx`.
   - Retire or rewire `UploadInvoiceModal.tsx` in `App.tsx` so it does not save OCR results to the mock `addInvoice()` store.
7. **Run Full DB & Real-OCR Integration Tests:**
   - Execute `alembic current` and full `pytest` suite against a test PostgreSQL instance, plus at least one non-mocked OCR extraction test.
